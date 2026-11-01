import numpy as np

from dexsuite_taxel import oracle


def _flat_pad():
    pts = np.array([[0.010, 0.0, 0.0], [0.010, 0.002, 0.0]])
    nin = np.array([[-1.0, 0, 0], [-1.0, 0, 0]])
    return pts, nin


def test_object_touching_the_shell_reads_the_skin_thickness():
    pts, nin = _flat_pad()
    d = oracle.expected_depth(pts, nin, skin_h=0.0015, plate_normal=np.array([1.0, 0, 0]), plate_z0=0.010, max_dist=0.015)
    assert np.allclose(d, 0.0015)                                  # plate inner face at the shell surface: gap 0


def test_gap_larger_than_the_skin_reads_zero():
    pts, nin = _flat_pad()
    d = oracle.expected_depth(pts, nin, 0.0015, np.array([1.0, 0, 0]), plate_z0=0.010 + 0.002, max_dist=0.015)
    assert np.allclose(d, 0.0)


def test_partial_penetration_of_the_skin_is_h_minus_gap():
    pts, nin = _flat_pad()
    d = oracle.expected_depth(pts, nin, 0.0015, np.array([1.0, 0, 0]), plate_z0=0.010 + 0.0005, max_dist=0.015)
    assert np.allclose(d, 0.0010)


def test_tilted_normals_divide_by_cos_theta_and_max_dist_drops_to_zero_not_clipped():
    pts = np.array([[0.010, 0.0, 0.0]])
    nin = np.array([[-0.6, -0.8, 0.0]])                            # cos(theta) between inward ray and -plate normal = 0.6
    d = oracle.expected_depth(pts, nin, 0.0015, np.array([1.0, 0, 0]), plate_z0=0.010, max_dist=0.015)
    # skin start is 1.5 mm outside along the outward normal (0.6, 0.8, 0): x-offset 0.9 mm; depth = 0.9 mm / 0.6 = 1.5 mm
    assert np.allclose(d, 0.0015, atol=1e-9)
    d2 = oracle.expected_depth(pts, nin, 0.0015, np.array([1.0, 0, 0]), plate_z0=0.010, max_dist=0.001)
    assert np.allclose(d2, 0.0)                                    # beyond the max distance: no hit -> 0
