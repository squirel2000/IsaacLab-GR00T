import json
from types import SimpleNamespace as NS

import cv2
import numpy as np
import pytest

from hdmi_skill import __main__ as cli
from hdmi_skill.common import ACT, B4, load, read
from hdmi_skill.record.encode import collection_source_times, composite, encode_hdf5, freshness
from hdmi_skill.record.video import VideoCapture, tap_source
from hdmi_skill.rollout.worker import act_only_tree, recording_tree
from hdmi_skill.tools import gpu_summary
from hdmi_skill.tools.gpu_summary import TOLERANCES, head_change, neutrality


def test_freshness_excludes_warmup_and_gates_each_camera():
    times = np.arange(25) / 10
    stamps = np.repeat(times[:, None], 4, axis=1)
    stamps[:5, 0] -= 0.6
    stamps[5, 0] -= 0.25
    stamps[6, 0] -= 0.26
    stale, stats = freshness(times, stamps)
    assert stale[:7, 0].tolist() == [True] * 5 + [False, True]
    assert stats["record_ok"] is True
    assert stats["frames_after_warmup"] == 20
    assert stats["cameras"]["head"] == {
        "max_age_s": pytest.approx(0.6), "stale_fraction": 0.05, "stale_fraction_all_frames": 0.24,
    }
    stamps[7, 1] = np.nan
    stamps[8, 1] -= 0.3
    _, stats = freshness(times, stamps)
    assert stats["cameras"]["wrist"]["stale_fraction"] == 0.1
    assert stats["record_ok"] is False


def test_composite_labels_source_and_stale_tiles(monkeypatch):
    texts = []
    original = cv2.putText

    def put_text(board, value, position, *args):
        texts.append((value, position))
        return original(board, value, position, *args)

    monkeypatch.setattr(cv2, "putText", put_text)
    rgb = np.zeros((10, 20, 3), dtype=np.uint8)
    composite([rgb] * 4, "fh_approach", 1.0, [.6, 1.0, .7, 1.0], [True, False, True, False])
    assert [pos for text, pos in texts if text == "camera not updated"] == [(17, 49), (17, 329)]
    assert [text for text, _ in texts if "source" in text] == [
        "Head  |  source 0.600 s", "Wrist  |  source 1.000 s",
        "Tactile L  |  source 0.700 s", "Tactile R  |  source 1.000 s",
    ]


def test_collection_ages_use_publication_time_on_diagnostic_clock():
    stamps = collection_source_times(np.array([12., 13., 14., 15.]), np.array([3., 3., 4., 4.]))
    assert stamps.tolist() == [-np.inf, -np.inf, 14., 14.]


def test_act_tap_preserves_query_result_and_raw_camera_clocks():
    calls = []
    result = {"cam_head": np.zeros((256, 256, 3), dtype=np.uint8)}
    rgb = np.full((270, 480, 3), 25, dtype=np.uint8)
    source = NS(cameras=NS())

    def observer(sequence, include_wrench):
        assert include_wrench

        def query():
            calls.append("query")
            source.cameras.images = dict.fromkeys(("head", "wrist"), rgb)
            source.cameras.render_tick = 3 + len(calls)
            return result

        return query

    source.observer = observer
    capture = NS(error=None, latest=None)
    tap_source(source, capture)
    query = source.observer(NS(b=NS(task=NS(cfg=NS(sim=NS(dt=.01))))), include_wrench=True)
    assert calls == []
    assert query() is result and calls == ["query"]
    images, times = capture.latest
    assert times == [0.04, 0.04]
    assert [image.shape for image in images] == [rgb.shape, rgb.shape]
    assert [image[0, 0, 0] for image in images] == [25, 25]
    rgb.fill(80)
    assert images[0][0, 0, 0] == 25
    assert query() is result and capture.latest[0][0][0, 0, 0] == 80


def test_recording_hooks_compile_for_both_frozen_evaluators(monkeypatch):
    monkeypatch.syspath_prepend(str(B4))
    adapter = load("_test_video_b4", B4 / "adapter_b4.py")
    for tree in (adapter.entry_tree(), act_only_tree(ACT / "entry_delta.py", adapter.replace)):
        compile(recording_tree(tree, adapter.replace), "<recorded>", "exec")


def test_native_cadence_and_render_physics_setting(tmp_path, monkeypatch):
    capture = VideoCapture(tmp_path / "video.hdf5", mode="deploy")
    calls = []
    setting = "/app/player/playSimulations"
    settings = {setting: True}
    task = NS(sim=NS(get_setting=settings.__getitem__, set_setting=settings.__setitem__))
    rgb = np.zeros((8, 8, 3), dtype=np.uint8)
    cameras = NS(images=dict.fromkeys(("head", "wrist"), rgb), render_tick=109)
    tactile = NS(images=dict.fromkeys(("left", "right"), {"rgb_marker": rgb}), source_tick=109)

    def camera_sample(task, tick, dt):
        assert settings[setting] is False
        calls.append(tick)
        cameras.render_tick = tick

    cameras.sample = camera_sample
    tactile.sample = lambda task, tick, dt: setattr(tactile, "source_tick", tick)
    capture.source = NS(cameras=cameras)
    capture.tactile = tactile
    capture.latest = ([rgb] * 2, [109 / 120] * 2)
    appended = []
    monkeypatch.setattr(capture, "append", lambda *frame: appended.append(frame))
    for tick in range(110, 141):
        if tick == 115:
            capture.handover["handover_sim_s"] = tick / 120
        capture.sample(task, {"tick": tick, "phase": "fh_approach"}, 1 / 120)
    assert settings[setting] is True
    assert calls == [120, 130, 140]
    assert [frame[0] for frame in appended] == [tick / 120 for tick in (110, 120, 130, 140)]
    assert appended[0][-1] == [109 / 120] * 2 + [110 / 120] * 2
    assert appended[-1][-1] == [140 / 120] * 4


def test_video_encoding_accounts_for_frozen_tile_and_head_change(tmp_path):
    path = tmp_path / "frames.hdf5"
    capture = VideoCapture(path, mode="act_only")
    black = np.zeros((40, 60, 3), dtype=np.uint8)
    for index in range(20):
        time = index / 12
        updated = np.full_like(black, 10 * index)
        capture.append(time, "fh_insert", [updated, black, updated, updated], [time, 0, time, time])
    capture.finish()
    output = tmp_path / "test.mp4"
    stats = encode_hdf5(path, output, collection=False)
    assert stats["record_ok"] is False
    assert stats["cameras"]["head"]["stale_fraction"] == 0
    assert stats["cameras"]["wrist"]["stale_fraction"] == 1
    assert head_change(output) > 100


def test_cli_publishes_stale_status_without_overwriting_task_outcome(tmp_path, monkeypatch):
    monkeypatch.setattr(cli, "RUNS", tmp_path)
    monkeypatch.setattr(cli.pins, "check", lambda *_: None)
    monkeypatch.setattr(cli.subprocess, "check_output", lambda *a, **kw: "revision")

    def invoke(attempt, command, log):
        result = attempt / "episode" / "results.json"
        result.parent.mkdir()
        cli.write(result, [{"outcome": "seated", "truth_seated": True}])
        capture = VideoCapture(attempt / "video_frames.hdf5", mode=None)
        rgb = np.zeros((12, 12, 3), dtype=np.uint8)
        for index in range(10):
            capture.append(index / 12, "fh_insert", [rgb] * 4, [0.] * 4)
        capture.finish()
        return 0

    monkeypatch.setattr(cli, "invoke", invoke)
    assert cli.main(["episode", "--slot", "1", "--record", "--out", "record"]) == 1
    root = tmp_path / "record"
    row = read(root / "episodes.jsonl")
    assert row["outcome"] == "seated" and row["seated"] and row["finished"]
    assert row["record_ok"] is False
    assert read(root / "run_meta.json")["recordings"]["00001"] == row["recording"]


def test_neutrality_checks_all_required_metrics():
    base = dict.fromkeys(TOLERANCES, 1.) | {"outcome": "seated", "seated": True, "peak_cap3_n": None}
    tolerated = base | {key: 1. + limit for key, limit in TOLERANCES.items() if key != "peak_cap3_n"}
    checks, _ = neutrality(base, tolerated)
    assert all(checks.values())
    checks, deltas = neutrality(base, tolerated | {"peak_withdraw_n": 1.06, "seated": False})
    assert not checks["peak_withdraw_n"] and not checks["seated"]
    assert deltas["peak_withdraw_n"] == pytest.approx(0.06)


def test_gpu_summary_gates_collection_pair_and_recorded_imprint(tmp_path, monkeypatch):
    monkeypatch.setattr(gpu_summary, "head_change", lambda path: 3.)
    row = dict.fromkeys(TOLERANCES, 1.) | {
        "id": "00001", "outcome": "seated", "seated": True, "finished": True,
        "record_ok": True, "tactile_fresh": True, "attempt": "episodes/00001/attempt1",
        "recording": {"tactile_imprint": {"passed": True}},
    }
    for name in gpu_summary.RUNS:
        root = tmp_path / name
        root.mkdir()
        cli.atomic_text(root / "episodes.jsonl", json.dumps(row) + "\n")
        cli.write(root / "run_meta.json", {
            "selected_rows_sha256": "paired",
            "flags": {"record": name not in ("episode", "collect"), "nominal": name == "collect"},
        })
    handover = tmp_path / "deploy" / row["attempt"] / "episode/handover.json"
    handover.parent.mkdir(parents=True)
    cli.write(handover, {})
    assert gpu_summary.main(tmp_path, [0] * 5) == 0

    cli.atomic_text(tmp_path / "collect/episodes.jsonl",
                    json.dumps(row | {"tactile_fresh": False, "truth_depth_mm": 1.03}) + "\n")
    cli.atomic_text(tmp_path / "episode_record/episodes.jsonl",
                    json.dumps(row | {"recording": {"tactile_imprint": {"passed": False}}}) + "\n")
    assert gpu_summary.main(tmp_path, [0] * 5) == 1
    result = read(tmp_path / "SUMMARY.json")["checks"]
    assert not result["collect_tactile_fresh"]
    assert not result["collect_paired_truth_depth_mm"]
    assert not result["episode_record_tactile_imprint"]
