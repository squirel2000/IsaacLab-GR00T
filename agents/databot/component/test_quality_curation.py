"""資料清洗的檢查（`components/quality_check_vla/curation/`）接進品質檢查元件後的行為。

每項檢查自己的測試在 IsaacLab-GR00T `agents/databot/tests/`；這裡只測平台這一側：用兩個 YAML 建立流程、排除與隔離、
manifest.json 的宣告、舊流程不受影響。
"""

from __future__ import annotations

import dataclasses
import json
from pathlib import Path

import numpy as np
import pytest

from components.quality_check_vla import component as qc
from components.quality_check_vla import curation_checks
from data_platform.pipeline import engine, media
from data_platform.quality_check import flow_files
from tests.pipeline.test_openarm_conversion import CAMERAS, _session_episode, make_video, session_of, specs_two_episodes
from tests.pipeline import vla_mcap
from tests.pipeline.vla_mcap import write_session_mcap
from tools.component_test.fake_context import FakeContext

CONFIGS = Path(curation_checks.__file__).with_name("curation") / "configs"
#: 合成影片只有 48×32、動作是正弦波，下面只開和影像、宣告有關的檢查
SHOWN = ("camera_files", "declaration", "use_scope", "camera_stuck", "camera_view")


@pytest.fixture(scope="module")
def session():
    specs = specs_two_episodes()
    return specs[0], write_session_mcap(specs), {c: make_video(45, cam=c) for c in CAMERAS}


@pytest.fixture
def flow(pipe, db):
    files = [(n, (CONFIGS / n).read_bytes()) for n in ("check_process.yaml", "thresholds.yaml")]
    return flow_files.build_plan(db, pipe.project.id, files)


def _run(session, flow, *, manifest=None, stuck=None):
    spec, data, videos = session
    files = {"raw/raw_0.mcap": data, **{f"{c}.mp4": v for c, v in videos.items()}}
    if stuck:
        files[f"{stuck}.mp4"] = media.encode_mp4([np.full((32, 48, 3), 90, np.uint8)] * 45, 30)[0]
    inputs = {"raw_mcap_path": "raw/raw_0.mcap", "raw_videos": {c: f"{c}.mp4" for c in videos},
              "session": session_of(spec)}
    if manifest is not None:
        files["manifest.json"], inputs["raw_manifest_path"] = json.dumps(manifest).encode(), "manifest.json"
    c = flow["content"]
    nodes = [{**n, "enabled": n["key"] in SHOWN} for n in c["nodes"]]
    job = {"job_id": "j", "episode_id": "EP-1", "episode_version": "v1", "params_version": "v1", "inputs": inputs,
           "params": {"groups": c["groups"], "nodes": nodes, "thresholds": c["thresholds"]}}
    return qc.run(job, FakeContext(files=files))["data"]


def test_two_yaml_files_make_the_flow(flow):
    """configs/ 的兩個檔案不用改就能「從檔案建立流程」；每一項檢查與每一個門檻平台都認得。"""
    assert [n["key"] for n in flow["content"]["nodes"]] == curation_checks.NAMES and flow["skipped"] == []
    assert flow["threshold_skipped"] == {flow_files.UNKNOWN_SETTING: ["version"]}
    got = flow["content"]["thresholds"]["global"]
    assert {k: got[k] for k in curation_checks.THRESHOLDS} == curation_checks.THRESHOLDS


def test_stuck_camera_is_excluded_not_quarantined(session, flow):
    assert _run(session, flow, manifest={"source": "real_teleop"})["decision"] == "keep"
    d = _run(session, flow, manifest={"source": "real_teleop"}, stuck="wrist_R")
    assert d["decision"] == "exclude" and "wrist_R" in d["reason"]


def test_on_fail_warn_only_reports(session, flow):
    """影子執行：流程把「不通過時」設成警告，同一個問題只留在報告。"""
    next(n for n in flow["content"]["nodes"] if n["key"] == "camera_stuck")["on_fail"] = "warn"
    d = _run(session, flow, manifest={"source": "real_teleop"}, stuck="wrist_R")
    stuck = next(c for c in d["checks"] if c["name"] == "camera_stuck")
    assert d["decision"] == "keep" and stuck["result"] == "WARN" and "wrist_R" in stuck["text"]


def test_camera_training_does_not_take_is_not_judged(session, flow):
    d = _run(session, flow, manifest={"source": "human_retargeted", "use": {"cameras": ["head"]}}, stuck="wrist_R")
    assert d["decision"] == "keep" and d["curation"]["drop_cameras"] == ["wrist_L", "wrist_R"]


def test_unknown_camera_setup_is_reported(session, flow):
    """沒有參考畫面就不能檢查鏡頭接反；這一項不能只顯示通過。"""
    d = _run(session, flow, manifest={"source": "real_teleop", "camera_setup": "typo"})
    view = next(c for c in d["checks"] if c["name"] == "camera_view")
    assert "camera_setup 'typo' is not in configs/baseline.json" in view["note"]


def test_task_name_is_found_when_the_platform_names_the_session_after_the_folder(session):
    """從網頁匯入時 session_id 是資料夾名稱，和 MCAP 事件裡的不同；同組比較仍要找得到任務名稱。"""
    spec, data, _ = session
    files = {"manifest.json": b'{"source": "real_teleop"}'}
    inputs = {"session": {**session_of(spec), "session_id": "my_folder"}, "raw_manifest_path": "manifest.json"}
    c = curation_checks.Curation(data, inputs, "EP-1", files.__getitem__, ["group_numbers"])
    assert c.error is None and c.ep.task == spec.task_text


def test_any_robot(session, flow, monkeypatch):
    """別的機器人：關節名稱不同、沒有左手末端位置。檢查讀 MCAP 裡的關節名稱，不必改程式。"""
    names = tuple(n.replace("openarm", "gallop") for n in vla_mcap.STATE_NAMES)
    monkeypatch.setattr(vla_mcap, "STATE_NAMES", names)
    spec = dataclasses.replace(session[0], skip_topics=("/left_eef_pose",))
    other = (spec, write_session_mcap([spec]), session[2])
    d = _run(other, flow, manifest={"source": "real_teleop", "robot_type": "gallop"})
    assert d["decision"] == "keep" and d["required"] == [] and d["episode"]["task_text"] == spec.task_text
    assert _run(other, flow, manifest={"source": "real_teleop"}, stuck="head")["decision"] == "exclude"


def test_misspelled_declaration_names_the_field(session, flow):
    d = _run(session, flow, manifest={"use": {"camera": ["head"]}})
    assert d["decision"] == "quarantine" and "manifest.json: use.camera" in d["reason"]


def test_engine_hands_over_the_manifest(pipe, db, session):
    spec, data, videos = session
    ep = _session_episode(pipe, db, spec, data, videos)
    assert pipe.store.get_bytes(engine.raw_inputs(db, ep)["raw_manifest_path"]) == b"{}"
