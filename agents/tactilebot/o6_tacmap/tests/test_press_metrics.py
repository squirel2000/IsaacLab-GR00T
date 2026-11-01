import numpy as np

from o6_tacmap import press_metrics as pm


def _blob(peak, radius=20, size=240):
    yy, xx = np.mgrid[:size, :size]
    r2 = (yy - 100) ** 2 + (xx - 120) ** 2
    return np.where(r2 <= radius ** 2, peak * (1 - np.sqrt(r2) / radius), 0.0).astype(np.float32)


def test_zero_map():
    stats = pm.depth_stats(np.zeros((240, 240), np.float32))
    assert stats["peak_m"] == 0.0 and stats["nonzero_frac"] == 0.0 and stats["area_px"] == 0
    assert pm.check_zero(stats)


def test_blob_statistics():
    stats = pm.depth_stats(_blob(0.003))
    assert abs(stats["peak_m"] - 0.003) < 1e-4
    assert 900 < stats["area_px"] < 1400                      # ~ pi * 20^2
    assert abs(stats["centroid_rc"][0] - 100) < 1.5 and abs(stats["centroid_rc"][1] - 120) < 1.5
    assert not pm.check_zero(stats)


def test_check_peak_tolerance_and_saturation():
    assert pm.check_peak(pm.depth_stats(_blob(0.0035)), 0.003)                  # within 1 mm
    assert pm.check_peak(pm.depth_stats(_blob(0.0035)), 0.0035)                 # exact
    assert not pm.check_peak(pm.depth_stats(_blob(0.0035)), 0.0015)             # 2 mm off, tolerance 1 mm
    assert not pm.check_peak(pm.depth_stats(_blob(0.0075)), 0.006)              # 1.5 mm off
    assert pm.check_peak(pm.depth_stats(_blob(0.015)), 0.020)                   # delta beyond d_max -> expected peak is d_max
    assert not pm.check_peak(pm.depth_stats(_blob(0.010)), 0.020)


def test_monotonic_area():
    assert pm.is_non_decreasing([0, 5, 5, 40, 90])
    assert not pm.is_non_decreasing([0, 50, 40, 90])


def test_expected_depth_model_flat_and_tilted():
    n_out = np.array([1.0, 0.0, 0.0])
    pts = np.array([[0.010, 0.0, 0.0], [0.010, 0.001, 0.0], [0.008, 0.0, 0.0]])
    nrm = np.array([[-1.0, 0, 0], [-1.0, 0, 0], [-0.5, 0.0, 0.0]])          # unit-ish; third point is steeply tilted
    nrm[2] = [-0.6, 0.8, 0.0]
    ref = 0.010
    d = pm.expected_depth(pts, nrm, n_out, ref, delta=0.001, d_max=0.015)
    assert np.allclose(d[:2], 0.001)                                          # plate inner face at x = 9 mm
    assert d[2] == 0.0                                                         # x = 8 mm is outside the plate
    d2 = pm.expected_depth(pts, nrm, n_out, ref, delta=0.004, d_max=0.015)
    assert np.isclose(d2[2], 0.002 / 0.6)                                      # penetration / cos(theta)
    d3 = pm.expected_depth(pts, nrm, n_out, ref, delta=0.0095 + 0.0, d_max=0.0001)
    assert np.all(d3 == 0.0)                                                   # beyond max distance: no hit -> 0, not clipped
    assert np.all(pm.expected_depth(pts, nrm, n_out, ref, delta=-0.002, d_max=0.015) == 0.0)
