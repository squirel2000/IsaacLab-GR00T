"""CPU tests for the proposed hdmi_gates/fh_checkpoint.py and the skill/backend resume hooks.

Run against a patched copy of hdmi_gates (never the live tree while a batch imports it):
    cd <copy root> && conda run -n env_gr00t python -m pytest -q <this file>
"""
import json
import pickle
from types import SimpleNamespace

import numpy as np
import pytest

from hdmi_gates import fh_checkpoint as FC
from hdmi_gates.vision_entry_skill import VisionEntrySkill, ZERO


def fake_dump(workspace, frame, *, ok=True):
    """Mimic libuipc World.dump(): engine json + per-system buffers named <name>.<frame>."""
    def dump():
        engine = workspace / FC.STATE_ENGINE
        engine.mkdir(parents=True, exist_ok=True)
        (engine / f"state.{frame}.json").write_text(json.dumps(dict(frame=frame, backend="cuda")))
        for system, names in (("cuda/global_geometry/global_vertex_manager.cu", ("positions", "prev_positions")),
                              ("cuda/finite_element/finite_element_method.cu", ("q", "q_v", "q_prev")),
                              ("cuda/affine_body/affine_body_dynamics.cu", ("q", "q_v", "q_prev"))):
            folder = workspace / "dump" / system
            folder.mkdir(parents=True, exist_ok=True)
            for name in names:
                (folder / f"{name}.{frame}").write_bytes(np.arange(frame, frame + 16, dtype=np.float64).tobytes())
        return ok
    return dump


ARGS = dict(config="clean51_force", seeds=[1], eps_velocity=1e-3, diagnostic_d_hat_mm=None, arm_stiffness=1.25e6,
            arm_damping=2500., grasp_depth_mm=[.05], grasp_rot_deg=[0.], wrist_cam_pitch_deg=9.,
            fh_slide_approach_sign=-1, fh_vision_observation_pose=1, fh_vision_verify_closer=False,
            skill_start_offset_mm=.5, skill_start_offset_dir_deg=0., skill_start_tilt_deg=0.,
            skill_start_tilt_dir_deg=0., mass_g=None)
SETUP = dict(offset_mm=[.5, 0., 0.], rotation_deg=[0., 0., 0.])


def save(tmp_path, frame=4106, **kw):
    workspace = tmp_path / "ws"
    # An older frame (the reset's first_frame dump) must not be picked up.
    fake_dump(workspace, 7)()
    state = dict(sim=dict(step_count=4106, joint_pos=np.ones((1, 9))), python=dict(opening=np.eye(4)))
    meta = dict(seed=1, setup=SETUP, identity=FC.identity(ARGS))
    manifest = FC.save(tmp_path / "ckpt", workspace=workspace, frame=frame, dump=fake_dump(workspace, frame, **kw),
                       state=state, meta=meta)
    return workspace, manifest, state


def test_save_collects_only_the_requested_frame(tmp_path):
    _, manifest, _ = save(tmp_path)
    paths = [record["path"] for record in manifest["files"]]
    assert paths[0] == "dump/common/sim_engine.cpp/state.4106.json"
    assert len(paths) == 1 + 2 + 3 + 3
    assert all(path.endswith(".4106") for path in paths[1:])
    assert not (tmp_path / "ckpt.partial").exists()


def test_stage_round_trip_into_fresh_workspace(tmp_path):
    _, manifest, state = save(tmp_path)
    fresh = tmp_path / "fresh"
    assert FC.stage(tmp_path / "ckpt", fresh) == 4106
    for record in manifest["files"]:
        assert (fresh / record["path"]).read_bytes() == (tmp_path / "ckpt" / "uipc" / record["path"]).read_bytes()
    loaded = FC.load_state(tmp_path / "ckpt")
    assert loaded["sim"]["step_count"] == 4106 and np.array_equal(loaded["python"]["opening"], np.eye(4))


def test_failed_dump_and_overwrite_are_refused(tmp_path):
    with pytest.raises(FC.CheckpointError):
        save(tmp_path, ok=False)
    save(tmp_path / "second")
    with pytest.raises(FC.CheckpointError):
        save(tmp_path / "second")


def test_corruption_is_detected(tmp_path):
    _, manifest, _ = save(tmp_path)
    victim = tmp_path / "ckpt" / "uipc" / manifest["files"][3]["path"]
    data = bytearray(victim.read_bytes())
    data[0] ^= 1
    victim.write_bytes(bytes(data))
    with pytest.raises(FC.CheckpointError):
        FC.stage(tmp_path / "ckpt", tmp_path / "fresh")


def test_identity_mismatch_is_refused(tmp_path):
    _, manifest, _ = save(tmp_path)
    manifest = FC.read_manifest(tmp_path / "ckpt")
    FC.require_identity(manifest, SimpleNamespace(**ARGS), 1, SETUP)
    for change in (dict(eps_velocity=1e-4), dict(skill_start_tilt_deg=1.), dict(arm_stiffness=80.)):
        with pytest.raises(FC.CheckpointError, match=next(iter(change))):
            FC.require_identity(manifest, SimpleNamespace(**dict(ARGS, **change)), 1, SETUP)
    with pytest.raises(FC.CheckpointError, match="seed"):
        FC.require_identity(manifest, SimpleNamespace(**ARGS), 2, SETUP)


def trace(n=700, start=4106, drift_deg=0., jitter_n=0., seed=0):
    rng = np.random.default_rng(seed)
    angle = np.radians(np.linspace(0., drift_deg, n))
    quat = np.column_stack((np.cos(angle / 2), np.sin(angle / 2), np.zeros(n), np.zeros(n)))
    pose = np.column_stack((np.full((n, 3), .01), quat))
    pads = np.zeros((n, 2, 6))
    pads[..., 2] = 160. + jitter_n * rng.standard_normal((n, 2))
    return dict(tick=np.arange(start, start + n), plug_in_hand_m_wxyz=pose, pad_wrench_hand_N_Nm=pads)


def test_compare_identical_traces_pass():
    stats = FC.compare_traces(trace(), trace(), 4106, 600)
    assert stats["ticks"] == 600 and stats["rel_deg_max"] < 1e-6 and not FC.resume_gate(stats)


def test_compare_reproduces_the_replay_floor_and_flags_excess():
    # 0.02 deg relative drift and 0.05 N pad jitter sit inside the replay-vs-replay floor ...
    inside = FC.compare_traces(trace(), trace(drift_deg=.02, jitter_n=.05, seed=1), 4106, 600)
    assert not FC.resume_gate(inside)
    # ... a 0.1 deg restore error or 1 N pad offset does not.
    rotated = FC.compare_traces(trace(), trace(drift_deg=.1), 4106, 600)
    assert "rel_deg_max" in FC.resume_gate(rotated)
    noisy = FC.compare_traces(trace(), trace(jitter_n=1., seed=2), 4106, 600)
    assert "force_n_p95" in FC.resume_gate(noisy)


def test_compare_requires_the_start_tick():
    with pytest.raises(FC.CheckpointError):
        FC.compare_traces(trace(), trace(start=4110), 4106, 600)


class Plant:
    dt, substeps, period_s = 1 / 120, 6, .05

    def __init__(self):
        self.clock, self.phase, self.tip, self.tares = 0, "", np.array([0., 0., 1.]), 0

    def set_phase(self, phase):
        self.phase = phase

    def step(self, delta, turn):
        self.clock += self.substeps
        self.tip = self.tip + delta
        return [(ZERO, ZERO)] * self.substeps, None

    def sim_time(self):
        return self.clock * self.dt

    def tip_est_mm(self):
        return self.tip.copy()

    def rezero_bias(self, steps, settle_steps=0):
        self.tares += 1
        self.clock += steps + settle_steps


def test_skill_checkpoint_hook_and_resume_entry(monkeypatch):
    events = []
    plant = Plant()
    skill = VisionEntrySkill(plant, capture=lambda attempt, index: None,
                             checkpoint=lambda attempt: events.append(("checkpoint", attempt, plant.tares)))
    monkeypatch.setattr(skill, "observe", lambda capture, reference=None: SimpleNamespace(relative=np.zeros(4)))
    monkeypatch.setattr(skill, "approach", lambda observation: True)
    monkeypatch.setattr(skill, "descend", lambda rim_z: events.append(("descend", skill.filter.y)) or "cap")
    assert skill.run() == "cap"
    assert events == [("checkpoint", 0, 1), ("descend", None)]
    assert [call.name for call in skill.calls] == ["pre_descent_tare"]

    # Resume: no observe, approach or tare; the descent state is reset exactly as after the tare.
    events.clear()
    resumed = VisionEntrySkill(Plant(), capture=None, checkpoint=lambda attempt: events.append("unexpected"))
    resumed.force = np.ones(3)
    monkeypatch.setattr(resumed, "observe", lambda *a, **k: pytest.fail("observe on resume"))
    monkeypatch.setattr(resumed, "descend", lambda rim_z: events.append(("descend", resumed.force.copy())) or "cap")
    assert resumed.run(resume_attempt=0) == "cap"
    assert len(events) == 1 and np.array_equal(events[0][1], ZERO) and resumed.b.tares == 0


def test_backend_state_round_trip():
    torch = pytest.importorskip("torch")
    from hdmi_gates.fh_lab_backend import LabBackend

    backend = LabBackend.__new__(LabBackend)
    backend._torch = torch
    backend.q = torch.arange(7, dtype=torch.float64)
    backend.p, backend.R, backend.tip_in_ee, backend.H = np.ones(3), np.eye(3), np.r_[0., 0., .1], np.eye(3)
    backend.t0, backend.start_xy, backend.bias = 3.5, np.zeros(2), (np.ones(3), np.zeros(3))
    backend.phase, backend.cap_n, backend.substeps, backend.pad_squeeze_n = "fh_pre_descent_hold", 3., 6, np.ones(2)
    backend.frame_pose = SimpleNamespace(p=np.r_[.5, 0., .1], q=np.r_[1., 0., 0., 0.])
    state = pickle.loads(pickle.dumps(backend.export_state()))

    other = LabBackend.__new__(LabBackend)
    other._torch, other.q, other.frame_pose = torch, torch.zeros(7, dtype=torch.float64), None
    other.restore_state(state, lambda p, q: SimpleNamespace(p=p, q=q))
    assert torch.equal(other.q, backend.q) and other.phase == backend.phase and other.substeps == 6
    assert np.array_equal(other.bias[0], backend.bias[0]) and np.array_equal(other.frame_pose.p, backend.frame_pose.p)
    backend.p[0] = 9.  # restored arrays are copies
    assert other.p[0] == 1.
