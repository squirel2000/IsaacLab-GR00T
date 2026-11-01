import h5py
import numpy as np
import rename_cameras as R


def _episode(path, keys):
    with h5py.File(path, "w") as f:
        for k in keys:
            f.create_dataset(f"observations/images/{k}", data=np.zeros((2, 4, 4, 3), np.uint8))
        f.create_dataset("observations/qpos", data=np.arange(18, dtype=np.float32).reshape(2, 9))
        f.create_dataset("action", data=np.arange(18, dtype=np.float32).reshape(2, 9) + 100)


def test_renames_head_and_wrist_in_every_episode(tmp_path):
    _episode(tmp_path / "episode_0.hdf5", ["cam_head", "cam_wrist", "tac_left"])
    _episode(tmp_path / "episode_1.hdf5", ["cam_head", "cam_wrist", "tac_left"])
    assert R.rename_cameras(tmp_path) == 2
    for name in ("episode_0.hdf5", "episode_1.hdf5"):
        with h5py.File(tmp_path / name) as f:
            assert set(f["observations/images"]) == {"cam_high", "cam_wrist", "tac_left"}
            assert f["observations/images/cam_high"].shape == (2, 4, 4, 3)


def test_idempotent_and_leaves_already_renamed_files(tmp_path):
    _episode(tmp_path / "episode_0.hdf5", ["cam_head", "tac_left"])
    assert R.rename_cameras(tmp_path) == 1
    assert R.rename_cameras(tmp_path) == 0   # second run changes nothing
    with h5py.File(tmp_path / "episode_0.hdf5") as f:
        assert "cam_high" in f["observations/images"] and "cam_head" not in f["observations/images"]


def test_empty_directory_is_an_error(tmp_path):
    import pytest
    with pytest.raises(FileNotFoundError):
        R.rename_cameras(tmp_path)


def test_truncates_qpos_and_action_to_state_dim(tmp_path):
    _episode(tmp_path / "episode_0.hdf5", ["cam_head"])
    R.rename_cameras(tmp_path)
    with h5py.File(tmp_path / "episode_0.hdf5") as f:
        assert f["observations/qpos"].shape == (2, 8) and f["action"].shape == (2, 8)
        assert f["observations/qpos"][0, 7] == 7.0 and f["action"][1, 0] == 109.0


def test_truncation_is_idempotent(tmp_path):
    _episode(tmp_path / "episode_0.hdf5", ["cam_head"])
    assert R.rename_cameras(tmp_path) == 1
    assert R.rename_cameras(tmp_path) == 0
    with h5py.File(tmp_path / "episode_0.hdf5") as f:
        assert f["observations/qpos"].shape == (2, 8)
