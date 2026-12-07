import ast
from datetime import datetime
import json
from pathlib import Path
import sys
from types import SimpleNamespace

import cv2
import numpy as np
import pytest

from hdmi_skill import __main__ as cli, pins
from hdmi_skill.common import ACT, B4, DEV_BASE, DR, digest, load, read, seed_file, write
from hdmi_skill.record.capture import Capture, IMAGE_KEYS, validate
from hdmi_skill.record.encode import encode_hdf5
from hdmi_skill.rollout.worker import act_only_tree


@pytest.mark.parametrize(("flags", "needle"), [
    (["episode", "--slot", "3", "--out", "dry_l1"], "episodes/00003/attempt1"),
    (["collect", "--episodes", "1", "--out", "dry_collect"], "episodes/00001/attempt1"),
    (["rollout", "--episodes", "1", "--mode", "deploy", "--out", "dry_deploy"],
     "node=pipeline.hdmi_act_transport_skill_insert.v2"),
    (["rollout", "--episodes", "1", "--mode", "act_only", "--out", "dry_act"],
     "node=policy.hdmi_act_transport.v1"),
    (["verify"], "registry/hdmi_insert_v5_1/verify_registry.py"),
])
def test_dry_run_never_starts_a_subprocess(flags, needle, capsys, monkeypatch, tmp_path):
    monkeypatch.setattr(cli, "RUNS", tmp_path)
    monkeypatch.setattr(cli.subprocess, "run", lambda *a, **kw: pytest.fail("dry run started a process"))
    assert cli.main([*flags, "--dry-run"]) == 0
    text = capsys.readouterr().out
    assert needle in text and "cwd=" in text
    if flags[0] != "verify":
        assert "DISPLAY=:0" in text and "-I -B" in text and "_worker" in text
    assert not list(tmp_path.iterdir())


class FixedClock:
    @staticmethod
    def now():
        return datetime(2026, 12, 7, 12, 34, 56)


@pytest.mark.parametrize(("flags", "target", "name"), [
    (["episode"], pins.NATIVE, "20261207-hdmi_insert-episode"),
    (["collect", "--episodes", "1"], pins.NATIVE, "20261207-hdmi_insert-collect"),
    (["rollout", "--mode", "deploy", "--episodes", "1"], pins.PIPELINE,
     "20261207-hdmi_act_transport_skill_insert-rollout"),
    (["rollout", "--mode", "act_only", "--episodes", "1"], pins.POLICY,
     "20261207-hdmi_act_transport-rollout"),
])
def test_default_run_folder_and_collision(flags, target, name, monkeypatch, tmp_path):
    monkeypatch.setattr(cli, "RUNS", tmp_path)
    monkeypatch.setattr(cli, "datetime", FixedClock)
    preview = cli.parse([*flags, "--dry-run"])
    live = cli.parse(flags)
    base = tmp_path / name
    fallback = tmp_path / f"{name}-123456"
    assert cli.output_path(preview, target) == base
    assert not base.exists()
    assert cli.output_path(live, target) == base
    assert base.is_dir()
    assert cli.output_path(preview, target) == fallback
    assert not fallback.exists()
    assert cli.output_path(live, target) == fallback
    assert fallback.is_dir()
    with pytest.raises(ValueError, match="default run folders already exist"):
        cli.output_path(live, target)


def test_collect_can_resume_with_previous_registry_id(monkeypatch, tmp_path):
    monkeypatch.setattr(cli, "RUNS", tmp_path)
    monkeypatch.setattr(pins, "check", lambda target: None)
    monkeypatch.setattr(cli, "plan_rows", lambda args: ([], None))
    monkeypatch.setattr(cli.subprocess, "check_output", lambda *args, **kwargs: "revision")
    args = ["collect", "--episodes", "1", "--out", "resume"]
    assert cli.main(args) == 0
    metadata = tmp_path / "resume/run_meta.json"
    previous = read(metadata)
    nodes, _ = pins.registry()
    previous["node"] = nodes[pins.NATIVE]["aliases"][0]
    write(metadata, previous)
    assert cli.main(args) == 0
    assert read(metadata)["node"] == pins.NATIVE


def test_registry_strict_refuses_tampered_copy(tmp_path, monkeypatch, capsys):
    path = tmp_path / "entry.py"
    path.write_bytes((ACT / "entry_delta.py").read_bytes())
    expected = digest(path)
    path.write_bytes(path.read_bytes() + b"\n# tampered\n")
    original = pins.require_pin

    def replaced(source, sha):
        if source == ACT / "entry_delta.py":
            return original(path, expected)
        return original(source, sha)

    monkeypatch.setattr(pins, "require_pin", replaced)
    monkeypatch.setattr(cli, "RUNS", tmp_path)
    args = ["rollout", "--mode", "act_only", "--episodes", "1", "--out", "x", "--dry-run"]
    assert cli.main(args) == 2
    assert "sha256 mismatch" in capsys.readouterr().err
    assert cli.main([*args, "--no-registry-strict"]) == 0


def test_seed_guard_rejects_sealed_and_symlink(tmp_path):
    private = tmp_path / "sealed_vfake"
    private.mkdir()
    source = private / "values.json"
    source.write_text(json.dumps([DEV_BASE]))
    alias = tmp_path / "dev.json"
    alias.symlink_to(source)
    for path in (source, alias):
        with pytest.raises(ValueError, match="external development input"):
            seed_file(path)
    alias.unlink()
    alias.write_text(json.dumps([DEV_BASE, DEV_BASE]))
    with pytest.raises(ValueError, match="unique"):
        seed_file(alias)
    alias.write_text(json.dumps([DEV_BASE]))
    assert seed_file(alias) == [DEV_BASE]


def create_samples(path):
    writer = Capture(path, None)
    rgb = np.full((40, 60, 3), (180, 80, 30), dtype=np.uint8)
    okay, jpeg = cv2.imencode(".jpg", rgb)
    assert okay
    for i in range(4):
        writer.append(dict.fromkeys(IMAGE_KEYS, jpeg) | {
            "step": 2 * i, "time_s": i / 60, "phase": np.asarray(b"fh_unload"),
            "embodiment/joint": np.zeros(8), "embodiment/ee": np.zeros(7),
            "action/joint_target": np.zeros(8), "action/ee_target_base_m_wxyz": np.zeros(7),
            "estimate/wrench_tip_hole_N_Nmm": np.zeros(6),
        })
    writer.finish()


def test_encoder(tmp_path):
    source = tmp_path / "test.hdf5"
    create_samples(source)
    validate(source)
    target = tmp_path / "video.mp4"
    encode_hdf5(source, target)
    video = cv2.VideoCapture(str(target))
    try:
        success, image = video.read()
        assert success and image.shape == (600, 960, 3)
        assert image[120, 240, 2] > image[120, 240, 0]
    finally:
        video.release()


def test_collect_resume_preserves_completed_attempt(tmp_path):
    root = tmp_path / "resume"
    args = cli.parse(["collect", "--episodes", "1", "--out", "resume"])
    rows, plan = cli.plan_rows(args)
    episode_id, attempt, job, paired_plan, _, skip = cli.make_job(args, root, rows[0], 1, plan, {})
    assert not skip and len({row["seed"] for row in paired_plan}) == 40
    create_samples(Path(job["capture"]))
    prior = {episode_id: {"finished": True, "tactile_fresh": True,
                          "capture": str(Path(job["capture"]).relative_to(root))}}
    assert cli.make_job(args, root, rows[0], 1, plan, prior)[-1]
    with Path(job["capture"]).open("wb") as stream:
        stream.write(b"interrupted")
    _, retry, _, _, _, skip = cli.make_job(args, root, rows[0], 1, plan, prior)
    assert not skip and retry.name == "attempt2"
    assert Path(job["capture"]).read_bytes() == b"interrupted"


def test_frozen_rollout_relocations_compile(monkeypatch):
    monkeypatch.syspath_prepend(str(B4))
    # Loading the B4 adapter and building trees uses the standard library only.
    adapter = load("_test_b4", B4 / "adapter_b4.py")
    b4 = adapter.entry_tree()
    act_only = act_only_tree(ACT / "entry_delta.py", adapter.replace)
    for tree in (b4, act_only):
        compile(tree, "<offline>", "exec")
    normalized = ast.unparse(act_only)
    assert "return run_full(" in normalized and "run_hybrid_b" not in normalized
    assert "registry_d3.json" not in normalized
    assert "omni" not in sys.modules and "isaaclab.app" not in sys.modules


def test_dr_off_paired_development_condition():
    episode, _ = cli.plan_rows(cli.parse(["episode", "--slot", "1"]))
    collect, _ = cli.plan_rows(cli.parse(
        ["collect", "--episodes", "1", "--nominal", "--seed-base", str(DEV_BASE)]))
    assert episode == collect
    assert read(DR)["camera_hz"] == 30


def test_capture_only_reads_published_buffers(tmp_path, monkeypatch):
    class Sensor:
        def __init__(self, key):
            self.image = np.full((1, 8, 16, 3), 100, dtype=np.uint8)
            self._data = SimpleNamespace(output={key: self.image})
            self._timestamp_last_update = np.array([0.1])

        @property
        def data(self):
            pytest.fail("recorder accessed a lazy sensor getter")

    class DiagnosticLog:
        def __init__(self):
            self.rows = []

        def capture(self, backend, row):
            self.rows.append(row)
            return "unchanged"

    class LabBackend(SimpleNamespace):
        def motion_target(self):
            return self.p, self.R

    monkeypatch.setitem(sys.modules, "fh_diag_log", SimpleNamespace(DiagnosticLog=DiagnosticLog))
    monkeypatch.setitem(sys.modules, "hdmi_gates.fh_lab_backend", SimpleNamespace(LabBackend=LabBackend))
    cams = {name: Sensor("rgb") for name in ("head", "wrist")}
    pads = {f"{side}_tactile": SimpleNamespace(sensor=Sensor("marker_rgb")) for side in ("left", "right")}
    task = SimpleNamespace(_camera_manager=SimpleNamespace(cameras=cams),
                           _tactile_manager=SimpleNamespace(tactiles=pads))
    joints = np.zeros((1, 9))
    robot = SimpleNamespace(_arm_ids=np.arange(7), _gripper_ids=np.arange(7, 9),
                            robot=SimpleNamespace(data=SimpleNamespace(
                                joint_pos=joints, joint_pos_target=joints)))
    backend = LabBackend(task=task, robot=robot, dt=1 / 120, p=np.zeros(3), R=np.eye(3))
    capture = Capture(tmp_path / "passive.hdf5", None)

    def sample_tactile(task, tick, dt):
        capture.tactile.images = {
            side: {"rgb_marker": np.full((8, 16, 3), 120, dtype=np.uint8)}
            for side in ("left", "right")
        }
        capture.tactile.source_tick = tick

    capture.tactile = SimpleNamespace(sample=sample_tactile)
    capture.install()
    log = DiagnosticLog()
    requested_position, _ = backend.motion_target()
    assert requested_position is backend.p
    for tick in (2, 4):
        row = dict(tick=tick, phase="fh_unload", hand_world_m_wxyz=np.ones(7),
                   tared_wrench=np.zeros(6), pad_wrench_tared_world_N_Nm=np.zeros((2, 6)))
        assert log.capture(backend, row) == "unchanged"
        assert log.rows[-1] is row
    capture.finish()
    validate(capture.path)
    assert all((sensor.image == 100).all() for sensor in cams.values())
    assert not joints.any()
