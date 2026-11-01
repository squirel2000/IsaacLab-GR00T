import zipfile

import pytest
import validate_ckpt as V


def _zip(path, payload=b"x" * 4096):
    with zipfile.ZipFile(path, "w", compression=zipfile.ZIP_STORED) as z:
        z.writestr("policy_last/data/0", payload)
        z.writestr("policy_last/data.pkl", b"meta")


def test_good_checkpoint_passes(tmp_path):
    _zip(tmp_path / "policy_last.ckpt")
    assert V.find_bad([tmp_path / "policy_last.ckpt"]) == []


def test_flipped_bytes_inside_a_member_are_reported(tmp_path):
    _zip(tmp_path / "policy_last.ckpt")
    raw = bytearray((tmp_path / "policy_last.ckpt").read_bytes())
    for i in range(200, 260):
        raw[i] ^= 0xFF   # inside the stored payload: same size, wrong CRC
    (tmp_path / "policy_last.ckpt").write_bytes(bytes(raw))
    bad = V.find_bad([tmp_path / "policy_last.ckpt"])
    assert len(bad) == 1 and "corrupt" in bad[0][1]


def test_truncated_file_is_reported(tmp_path):
    _zip(tmp_path / "policy_last.ckpt")
    raw = (tmp_path / "policy_last.ckpt").read_bytes()
    (tmp_path / "policy_last.ckpt").write_bytes(raw[: len(raw) // 2])
    assert len(V.find_bad([tmp_path / "policy_last.ckpt"])) == 1


def test_missing_file_is_reported(tmp_path):
    assert len(V.find_bad([tmp_path / "nope.ckpt"])) == 1


def test_sweep_requires_valid_checkpoint(tmp_path):
    _zip(tmp_path / "policy_last.ckpt")
    V.require_valid(tmp_path / "policy_last.ckpt")
    raw = bytearray((tmp_path / "policy_last.ckpt").read_bytes())
    raw[220] ^= 0xFF
    (tmp_path / "policy_last.ckpt").write_bytes(bytes(raw))
    with pytest.raises(ValueError, match="corrupt"):
        V.require_valid(tmp_path / "policy_last.ckpt")
