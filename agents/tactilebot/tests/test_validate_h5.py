import h5py
import numpy as np
import pytest
import validate_h5 as V


def _good(path):
    with h5py.File(path, "w") as f:
        f.create_dataset("embodiment/joint", data=np.zeros((5, 9)))
        f.create_dataset("tactile/left_tactile/depth", data=np.zeros((5, 4, 4), np.float32))


def test_good_file_passes(tmp_path):
    _good(tmp_path / "1.hdf5")
    assert V.find_bad(tmp_path) == []


def test_truncated_file_is_reported(tmp_path):
    _good(tmp_path / "1.hdf5")
    _good(tmp_path / "2.hdf5")
    raw = (tmp_path / "2.hdf5").read_bytes()
    (tmp_path / "2.hdf5").write_bytes(raw[: len(raw) // 2])
    bad = V.find_bad(tmp_path)
    assert [p.name for p, _why in bad] == ["2.hdf5"]


def test_damaged_structure_is_reported(tmp_path):
    # structural metadata (object headers / B-trees) sits right after the 96-byte superblock;
    # damaging it reproduces the "wrong B-tree signature" failure seen on insert_tube/12.hdf5
    _good(tmp_path / "1.hdf5")
    raw = bytearray((tmp_path / "1.hdf5").read_bytes())
    raw[96:900] = b"\xff" * 804
    (tmp_path / "1.hdf5").write_bytes(bytes(raw))
    assert len(V.find_bad(tmp_path)) == 1


def test_empty_dir_raises(tmp_path):
    with pytest.raises(FileNotFoundError):
        V.find_bad(tmp_path)
