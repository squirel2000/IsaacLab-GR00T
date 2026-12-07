"""IK rotation error map (r8e): transforms3d.mat2axangle returns spurious angles for near-identity
float32 rotations; rotation_log must not."""
import numpy as np
import pytest

from scipy.spatial.transform import Rotation

from hdmi_gates.fh_lab_backend import rotation_log


def _near_identity(rng, n):
    for _ in range(n):
        v = rng.normal(0, 1, 3)
        v *= 10 ** rng.uniform(-9, -5) / np.linalg.norm(v)
        yield Rotation.from_rotvec(v).as_matrix().astype(np.float32).astype(np.float64)


def test_mat2axangle_reproduces_spurious_angle():
    transforms3d = pytest.importorskip("transforms3d")
    rng = np.random.default_rng(0)
    worst = max(abs(transforms3d.axangles.mat2axangle(M)[1]) for M in _near_identity(rng, 20000))
    assert worst > 1e-3  # the failure that jumped the wrist in sim


def test_rotation_log_near_identity_is_tiny():
    rng = np.random.default_rng(0)
    worst = max(np.linalg.norm(rotation_log(M)) for M in _near_identity(rng, 20000))
    assert worst < 1e-5


@pytest.mark.parametrize("angle", [1e-6, 1e-3, .1, 1., 2.5, 3.1])
def test_rotation_log_matches_scipy(angle):
    rng = np.random.default_rng(1)
    for _ in range(50):
        axis = rng.normal(0, 1, 3)
        v = axis / np.linalg.norm(axis) * angle
        M = Rotation.from_rotvec(v).as_matrix()
        np.testing.assert_allclose(rotation_log(M), Rotation.from_matrix(M).as_rotvec(), atol=1e-7)
