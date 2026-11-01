# agents/tactilebot/b2d/tests/test_b2d_audit.py
import h5py
import numpy as np

import b2d_audit as A


def make_episode(path, T=12, sites=("left_thumb", "right_index"), hw=(4, 5), homing=8, sim_step=None,
                 robot_key="multi_ur5_rh56dfx_with_flange", cams=("cam_stereo_left", "cam_wrist_left"),
                 depth_dtype=np.float32, drop=(), d_max=0.015, qpos_frames=None, tac_c=None, act_shape=None,
                 rgb_frames=None, act_frames=None, group_hw=None, site_hw=None, qpos_shape=None, d_step=1):
    sim = np.arange(T, dtype=np.int64) * 2 if sim_step is None else np.asarray(sim_step)
    with h5py.File(path, "w") as f:
        f.create_dataset("time/sim_step", data=sim)
        if "robot_key" not in drop:
            f.create_dataset("meta/robot_key", data=np.bytes_(robot_key))
        if homing is not None:
            f.create_dataset("meta/homing_start_sim_step", data=np.int64(homing))
        f.create_dataset("robot/qpos", data=np.zeros(qpos_shape or (qpos_frames or T, 3), np.float32))
        f.create_dataset("action/commanded", data=np.zeros(act_shape or (act_frames or T, 3), np.float32))
        for c in cams:
            f.create_dataset(f"cameras/{c}/rgb", data=np.zeros((rgb_frames or T, 2, 2, 3), np.uint8))
        f.create_dataset("robot/tactile/meta/site_names", data=np.array([s.encode() for s in sites]))
        if "max_distance_m" not in drop:
            f.create_dataset("robot/tactile/meta/max_distance_m", data=np.float64(d_max))
        if "resolution_step" not in drop:
            f.create_dataset("robot/tactile/meta/resolution_step", data=np.int64(d_step))
        for g, dt in (("tacmap", np.uint8), ("distance_along_normal_m", depth_dtype), ("contact_mask", np.bool_)):
            for s in sites:
                if (g, s) in drop or f"robot/tactile/{g}/{s}" in f:
                    continue
                shp = (site_hw or {}).get(s) or (group_hw or {}).get(g) or hw
                extra = (tac_c,) if (g == "tacmap" and tac_c) else ()
                f.create_dataset(f"robot/tactile/{g}/{s}", data=np.zeros((T, *shp, *extra), dt))
    return path


def test_valid_episode_passes(tmp_path):
    r = A.audit_episode(make_episode(tmp_path / "e.hdf5"))
    assert r.ok, r.errors
    assert r.frames == 12 and r.tactile_sites == ("left_thumb", "right_index")
    assert r.tactile_shapes["distance_along_normal_m"] == (4, 5)
    assert r.homing_step == 8 and r.kept_frames == 4          # sim_step = 0,2,4,6,8,... -> first >= 8 is index 4
    assert r.cameras == {"cam_stereo_left": 12, "cam_wrist_left": 12}


def test_kept_frames_semantics():
    """Review focus 3: the first frame whose sim_step >= marker, and everything after it, is dropped."""
    assert A.kept_frames(np.array([0, 2, 4, 6, 8]), 4) == 2
    assert A.kept_frames(np.array([0, 2, 4, 6, 8]), 5) == 3
    assert A.kept_frames(np.array([0, 2, 4]), 100) == 3          # marker after the last frame: keep all
    assert A.kept_frames(np.array([0, 2, 4]), 0) == 0


def test_missing_marker_and_below_minus_one_marker_are_errors(tmp_path):
    r = A.audit_episode(make_episode(tmp_path / "a.hdf5", homing=None))
    assert any("homing_start_sim_step" in e for e in r.errors)
    r = A.audit_episode(make_episode(tmp_path / "b.hdf5", homing=-2))
    assert any("homing_start_sim_step" in e for e in r.errors)


def test_minus_one_marker_is_official_no_homing_warning(tmp_path):
    r = A.audit_episode(make_episode(tmp_path / "a.hdf5", homing=-1))
    assert r.ok, r.errors
    assert r.kept_frames == r.frames == 12
    assert any("no homing marker (-1)" in w for w in r.warnings)


def test_marker_at_first_frame_leaves_nothing_to_train_on(tmp_path):
    r = A.audit_episode(make_episode(tmp_path / "c.hdf5", homing=0))
    assert any("no frames left" in e for e in r.errors)


def test_marker_after_last_frame_is_a_warning(tmp_path):
    r = A.audit_episode(make_episode(tmp_path / "d.hdf5", homing=10_000))
    assert r.ok and any("after the last frame" in w for w in r.warnings)


def test_length_mismatches_are_errors(tmp_path):
    r = A.audit_episode(make_episode(tmp_path / "e.hdf5", qpos_frames=11))
    assert any("robot/qpos" in e for e in r.errors)


def test_tactile_contract_violations(tmp_path):
    r = A.audit_episode(make_episode(tmp_path / "f.hdf5", depth_dtype=np.uint8))
    assert any("floating" in e for e in r.errors)
    r = A.audit_episode(make_episode(tmp_path / "g.hdf5", sites=("a", "a")))
    assert any("unique" in e for e in r.errors)
    r = A.audit_episode(make_episode(tmp_path / "h.hdf5", drop={("contact_mask", "right_index")}))
    assert any("contact_mask" in e and "right_index" in e for e in r.errors)
    r = A.audit_episode(make_episode(tmp_path / "i.hdf5", d_max=0.0))
    assert any("max_distance_m" in e for e in r.errors)


def test_non_monotonic_sim_step_is_error(tmp_path):
    r = A.audit_episode(make_episode(tmp_path / "j.hdf5", sim_step=[0, 2, 1, 6, 8, 10, 12, 14, 16, 18, 20, 22]))
    assert any("non-decreasing" in e for e in r.errors)


def test_audit_dir_flags_cross_episode_differences(tmp_path):
    make_episode(tmp_path / "episode_000000.hdf5")
    make_episode(tmp_path / "episode_000001.hdf5", sites=("right_index", "left_thumb"))
    make_episode(tmp_path / "episode_000002.hdf5", hw=(6, 5))
    reports, cross = A.audit_dir(tmp_path)
    assert len(reports) == 3 and all(r.ok for r in reports)
    assert any("site_names" in c for c in cross) and any("shape" in c for c in cross)


import subprocess
import sys
from pathlib import Path

AUDIT = Path(__file__).resolve().parents[1] / "harness" / "b2d_audit.py"


def run_cli(d):
    return subprocess.run([sys.executable, str(AUDIT), str(d)], capture_output=True, text=True)


def test_meta_required(tmp_path):
    r = A.audit_episode(make_episode(tmp_path / "a.hdf5", drop={"max_distance_m"}))
    assert any("missing robot/tactile/meta/max_distance_m" in e for e in r.errors)
    r = A.audit_episode(make_episode(tmp_path / "b.hdf5", drop={"resolution_step"}))
    assert any("missing robot/tactile/meta/resolution_step" in e for e in r.errors)


def test_cross_episode_dmax_and_step(tmp_path):
    make_episode(tmp_path / "episode_000000.hdf5")
    make_episode(tmp_path / "episode_000001.hdf5", d_max=0.02, d_step=2)
    _, cross = A.audit_dir(tmp_path)
    assert any("d_max" in c for c in cross) and any("resolution_step" in c for c in cross)


def test_group_hw_mismatch_is_error(tmp_path):
    r = A.audit_episode(make_episode(tmp_path / "a.hdf5", group_hw={"contact_mask": (6, 5)}))
    assert any("H×W" in e for e in r.errors)


def test_per_site_hw_mismatch_is_error(tmp_path):
    r = A.audit_episode(make_episode(tmp_path / "a.hdf5", site_hw={"right_index": (6, 5)}))
    assert any("differs between sites" in e for e in r.errors)


def test_empty_dir_fails(tmp_path):
    _, cross = A.audit_dir(tmp_path)
    assert any("no episode_*.hdf5 files" in c for c in cross)
    assert run_cli(tmp_path).returncode == 1


def test_cli_valid_dir_exit_0(tmp_path):
    make_episode(tmp_path / "episode_000000.hdf5")
    assert run_cli(tmp_path).returncode == 0


def test_corrupt_file_does_not_abort(tmp_path):
    make_episode(tmp_path / "episode_000000.hdf5")
    (tmp_path / "episode_000001.hdf5").write_bytes(b"garbage" * 100)
    reports, _ = A.audit_dir(tmp_path)
    assert len(reports) == 2 and any("cannot read" in e for e in reports[1].errors)


def test_tacmap_layouts(tmp_path):
    for i, c in enumerate((None, 3)):
        r = A.audit_episode(make_episode(tmp_path / f"t{i}.hdf5", tac_c=c))
        assert r.ok, r.errors
        assert r.tactile_shapes["tacmap"] == (4, 5)
    with h5py.File(make_episode(tmp_path / "bad.hdf5"), "a") as f:
        del f["robot/tactile/tacmap/left_thumb"]
        f.create_dataset("robot/tactile/tacmap/left_thumb", data=np.zeros((12, 4), np.uint8))
    assert any("tacmap" in e for e in A.audit_episode(tmp_path / "bad.hdf5").errors)


def test_scalar_site_names_clean_error(tmp_path):
    p = make_episode(tmp_path / "a.hdf5")
    with h5py.File(p, "a") as f:
        del f["robot/tactile/meta/site_names"]
        f.create_dataset("robot/tactile/meta/site_names", data=np.bytes_("solo"))
    r = A.audit_episode(p)
    assert any("site_names" in e for e in r.errors)


def test_camera_dataset_skipped_with_warning(tmp_path):
    p = make_episode(tmp_path / "a.hdf5")
    with h5py.File(p, "a") as f:
        f.create_dataset("cameras/stray", data=np.zeros(3))
    r = A.audit_episode(p)
    assert r.ok and any("stray" in w for w in r.warnings)


def test_empty_and_missing_robot_key(tmp_path):
    r = A.audit_episode(make_episode(tmp_path / "a.hdf5", robot_key=""))
    assert any("robot_key" in e for e in r.errors)
    r = A.audit_episode(make_episode(tmp_path / "b.hdf5", drop={"robot_key"}))
    assert any("robot_key" in e for e in r.errors)


def test_qpos_must_be_2d_nonempty_but_action_may_be_empty_width(tmp_path):
    r = A.audit_episode(make_episode(tmp_path / "a.hdf5", qpos_shape=(12, 0)))
    assert any("robot/qpos" in e for e in r.errors)
    r = A.audit_episode(make_episode(tmp_path / "b.hdf5", qpos_shape=(12,)))
    assert any("robot/qpos" in e for e in r.errors)
    r = A.audit_episode(make_episode(tmp_path / "c.hdf5", act_shape=(12, 0)))
    assert r.ok, r.errors
    assert r.action_dim == 0 and any("action/commanded has no columns" in w for w in r.warnings)
    r = A.audit_episode(make_episode(tmp_path / "d.hdf5", act_shape=(12,)))
    assert r.ok and r.action_dim == 0 and any("no columns" in w for w in r.warnings)


def test_zero_cameras_is_error(tmp_path):
    r = A.audit_episode(make_episode(tmp_path / "a.hdf5", cams=()))
    assert any("no cameras" in e for e in r.errors)


def test_rgb_and_action_frame_mismatch(tmp_path):
    r = A.audit_episode(make_episode(tmp_path / "a.hdf5", rgb_frames=11))
    assert any("cameras/cam_stereo_left/rgb" in e for e in r.errors)
    r = A.audit_episode(make_episode(tmp_path / "b.hdf5", act_frames=11))
    assert any("action/commanded" in e for e in r.errors)


def test_cross_episode_robot_key(tmp_path):
    make_episode(tmp_path / "episode_000000.hdf5")
    make_episode(tmp_path / "episode_000001.hdf5", robot_key="other")
    _, cross = A.audit_dir(tmp_path)
    assert any("robot_key" in c for c in cross)


def test_cli_prints_warnings_and_more_marker(tmp_path):
    for i in range(7):
        make_episode(tmp_path / f"episode_{i:06d}.hdf5", homing=None)
    out = run_cli(tmp_path)
    assert out.returncode == 1 and "and 2 more" in out.stdout
    d2 = tmp_path / "w"
    d2.mkdir()
    make_episode(d2 / "episode_000000.hdf5", homing=10_000)
    out = run_cli(d2)
    assert out.returncode == 0 and "after the last frame" in out.stdout


def test_report_records_dims_and_dtypes(tmp_path):
    r = A.audit_episode(make_episode(tmp_path / "a.hdf5"))
    assert r.qpos_dim == 3 and r.action_dim == 3
    assert r.tactile_dtypes["tacmap"] == "uint8" and r.tactile_dtypes["contact_mask"] == "bool"
    assert r.ok, r.errors     # dtype is recorded, never an error by itself


def test_cross_episode_camera_qpos_action_dtype_drift(tmp_path):
    make_episode(tmp_path / "episode_000000.hdf5")
    make_episode(tmp_path / "episode_000001.hdf5", cams=("cam_stereo_left",))
    make_episode(tmp_path / "episode_000002.hdf5", act_shape=(12, 5))
    make_episode(tmp_path / "episode_000003.hdf5", qpos_shape=(12, 4))
    p = make_episode(tmp_path / "episode_000004.hdf5")
    with h5py.File(p, "a") as f:
        for s in ("left_thumb", "right_index"):
            del f[f"robot/tactile/tacmap/{s}"]
            f.create_dataset(f"robot/tactile/tacmap/{s}", data=np.zeros((12, 4, 5), np.float32))
    reports, cross = A.audit_dir(tmp_path)
    assert all(r.ok for r in reports), [r.errors for r in reports]
    for name, word in (("000001", "camera"), ("000002", "action"), ("000003", "qpos"), ("000004", "dtype")):
        assert any(name in c and word in c for c in cross), (name, cross)


def test_robot_key_one_element_array_and_none(tmp_path):
    p = make_episode(tmp_path / "a.hdf5")
    with h5py.File(p, "a") as f:
        del f["meta/robot_key"]
        f.create_dataset("meta/robot_key", data=np.array([b"abc"]))
    r = A.audit_episode(p)
    assert r.ok, r.errors
    assert r.robot_key == "abc"
    p = make_episode(tmp_path / "b.hdf5")
    with h5py.File(p, "a") as f:
        del f["meta/robot_key"]
        f.create_dataset("meta/robot_key", data=h5py.Empty("S1"))
    assert any("robot_key is None" in e for e in A.audit_episode(p).errors)


def test_max_distance_per_site_array(tmp_path):
    p = make_episode(tmp_path / "a.hdf5")
    with h5py.File(p, "a") as f:
        del f["robot/tactile/meta/max_distance_m"]
        f.create_dataset("robot/tactile/meta/max_distance_m", data=np.array([0.015, 0.015]))
    r = A.audit_episode(p)
    assert r.ok, r.errors
    assert r.d_max_m == 0.015
    with h5py.File(p, "a") as f:
        del f["robot/tactile/meta/max_distance_m"]
        f.create_dataset("robot/tactile/meta/max_distance_m", data=np.array([0.015, 0.02]))
    assert any("max_distance_m differs between sites" in e for e in A.audit_episode(p).errors)


def test_zero_size_hw_is_error(tmp_path):
    r = A.audit_episode(make_episode(tmp_path / "a.hdf5", hw=(0, 5)))
    assert any("zero" in e for e in r.errors)


def test_cli_no_args_prints_usage_exit_2():
    r = subprocess.run([sys.executable, str(AUDIT)], capture_output=True, text=True)
    assert r.returncode == 2 and "usage" in (r.stdout + r.stderr).lower()
