# agents/tactilebot/b2d/tests/test_b2d_tactile.py
import numpy as np
import pytest

import b2d_tactile as T

D = 0.015
ENCODINGS = ["zero", "saturated"]
enc = pytest.mark.parametrize("encoding", ENCODINGS)


def background(encoding):
    return 0.0 if encoding == "zero" else D       # value of a pixel with no contact


def depth_with_contact(encoding="zero", frames=10, hw=(8, 8), on=(3, 7), patch=(slice(2, 5), slice(2, 5)),
                       dist=0.004):
    d = np.full((frames, *hw), background(encoding), dtype=np.float32)
    d[on[0]:on[1], patch[0], patch[1]] = dist
    return d


@enc
def test_contact_fraction_is_zero_without_contact_and_counts_patch(encoding):
    f = T.contact_fraction(depth_with_contact(encoding), D, encoding=encoding)
    assert f[0] == 0 and f[9] == 0
    assert np.isclose(f[4], 9 / 64)
    beyond = D * 3 if encoding == "saturated" else 0.0
    assert T.contact_fraction(np.full((2, 4, 4), beyond, np.float32), D, encoding=encoding).max() == 0


@enc
def test_intervals_have_hysteresis(encoding):       # encoding-independent (works on fractions)
    frac = np.array([0, 0, 0.01, 0.01, 0.001, 0.01, 0, 0])
    assert T.contact_intervals(frac) == [(2, 6)]
    assert T.contact_intervals(np.zeros(5)) == []
    assert T.contact_intervals(np.array([0, 0.01, 0.01])) == [(1, 3)]


@enc
def test_pattern_problems(encoding):
    ok = T.contact_fraction(depth_with_contact(encoding), D, encoding=encoding)
    assert T.check_contact_pattern(ok) == []
    assert T.check_contact_pattern(np.zeros(6)) == ["no contact event found"]
    started = np.array([0.02, 0.02, 0.0])
    assert any("first frame" in p for p in T.check_contact_pattern(started))
    holding = T.contact_fraction(depth_with_contact(encoding, on=(3, 10)), D, encoding=encoding)
    assert T.check_contact_pattern(holding) == []
    assert any("not released" in p for p in T.check_contact_pattern(holding, require_release=True))


@enc
def test_centroid_follows_the_patch_and_is_nan_without_contact(encoding):
    d = depth_with_contact(encoding, on=(3, 7))
    c = T.contact_centroid(d, D, encoding=encoding)
    assert np.isnan(c[0]).all() and np.allclose(c[4], [3.0, 3.0])
    moved = d.copy()
    moved[5:7] = background(encoding)
    moved[5:7, 4:7, 4:7] = 0.004
    assert np.allclose(T.contact_centroid(moved, D, encoding=encoding)[5], [5.0, 5.0])


@enc
def test_compare_reference_detects_agreement_and_differences(encoding):
    a = depth_with_contact(encoding)
    same = T.compare_reference(a, a.copy(), D, encoding=encoding)
    assert same["same_shape"] and same["contact_agreement"] == 1.0 and same["max_abs_diff"] == 0.0
    shifted = depth_with_contact(encoding, on=(5, 9))
    diff = T.compare_reference(a, shifted, D, encoding=encoding)
    assert diff["contact_agreement"] < 1.0
    short = T.compare_reference(a, a[:6], D, encoding=encoding)
    assert short["same_shape"] is False and short["frames"] == 6


@enc
def test_images_are_written(tmp_path, encoding):
    cv2 = pytest.importorskip("cv2")
    d = depth_with_contact(encoding)
    T.save_heatmap(d[4], D, tmp_path / "h.png", encoding=encoding)
    rgb = np.zeros((10, 16, 16, 3), np.uint8)
    T.alignment_strip(rgb, d, D, [0, 4, 8], tmp_path / "strip.png", encoding=encoding)
    assert cv2.imread(str(tmp_path / "h.png")) is not None
    assert cv2.imread(str(tmp_path / "strip.png")).shape[1] >= 3 * 16


@enc
def test_nonfinite_input_raises_unless_allowed(encoding):
    for bad in (np.nan, np.inf, -np.inf):
        d = depth_with_contact(encoding)
        d[1, 0, 0] = bad
        for fn in (T.contact_fraction, T.contact_centroid):
            with pytest.raises(ValueError, match="diagnose_depth"):
                fn(d, D, encoding=encoding)
        with pytest.raises(ValueError, match="diagnose_depth"):
            T.compare_reference(d, depth_with_contact(encoding), D, encoding=encoding)
        with pytest.raises(ValueError, match="diagnose_depth"):
            T.compare_reference(depth_with_contact(encoding), d, D, encoding=encoding)
    d = depth_with_contact(encoding)
    d[1, 0, 0] = np.nan
    d[2, 0, 0] = -np.inf          # must NOT count as contact when allowed
    d[3, 0, 0] = np.inf if encoding == "saturated" else np.nan
    f = T.contact_fraction(d, D, encoding=encoding, allow_nonfinite=True)
    assert f[1] == 0 and f[2] == 0 and f[3] == 9 / 64
    c = T.contact_centroid(d, D, encoding=encoding, allow_nonfinite=True)
    assert np.isnan(c[2]).all() and np.allclose(c[4], [3.0, 3.0])
    r = T.compare_reference(d, d, D, encoding=encoding, allow_nonfinite=True)
    assert r["contact_agreement"] == 1.0 and r["max_abs_diff"] == 0.0


@enc
def test_non_3d_input_raises(encoding):
    flat = np.zeros((4, 4), np.float32)
    for fn in (T.contact_fraction, T.contact_centroid):
        with pytest.raises(ValueError, match="ndim"):
            fn(flat, D, encoding=encoding)
    with pytest.raises(ValueError, match="ndim"):
        T.compare_reference(flat, flat, D, encoding=encoding)
    with pytest.raises(ValueError, match="ndim"):
        T.compare_reference(depth_with_contact(encoding), flat, D, encoding=encoding)


def test_diagnose_depth_numbers_saturated():
    d = np.full((2, 5, 10), D, np.float32)      # 100 px
    d[0, 0, :4] = 0.004                          # 4 in contact
    d[0, 1, 0] = np.nan
    d[0, 1, 1] = np.inf
    d[0, 1, 2] = -np.inf
    r = T.diagnose_depth(d, D, encoding="saturated")
    assert np.isclose(r["nan_share"], 0.01) and np.isclose(r["posinf_share"], 0.01)
    assert np.isclose(r["neginf_share"], 0.01) and np.isclose(r["finite_share"], 0.97)
    assert np.isclose(r["min"], 0.004) and np.isclose(r["max"], D)
    assert np.isclose(r["p50"], D) and r["p1"] <= r["p50"] <= r["p99"]
    assert np.isclose(r["frac_saturated"], 93 / 97) and np.isclose(r["frac_contact"], 4 / 97)


def test_diagnose_depth_numbers_zero():
    d = np.zeros((2, 5, 10), np.float32)         # 100 px
    d[0, 0, :4] = 0.004
    d[0, 1, 0] = np.nan
    d[0, 1, 1] = np.inf
    d[0, 1, 2] = -np.inf
    r = T.diagnose_depth(d, D)                    # default encoding is "zero"
    assert np.isclose(r["nan_share"], 0.01) and np.isclose(r["finite_share"], 0.97)
    assert np.isclose(r["min"], 0.0) and np.isclose(r["max"], 0.004) and r["p1"] <= r["p50"] <= r["p99"]
    assert np.isclose(r["frac_zero"], 93 / 97) and np.isclose(r["frac_nonzero"], 4 / 97)
    assert np.isclose(r["frac_contact"], 4 / 97)


def test_hysteresis_and_pattern_thresholds_are_inclusive():
    assert T.contact_intervals(np.array([0, 0.002, 0])) == [(1, 2)]
    assert T.contact_intervals(np.array([0, 0.002, 0.0005, 0])) == [(1, 3)]   # v == off stays inside
    assert any("first frame" in p for p in T.check_contact_pattern(np.array([0.002, 0.0, 0.0])))


@enc
def test_image_write_failures_raise(tmp_path, encoding):
    pytest.importorskip("cv2")
    d = depth_with_contact(encoding)
    rgb = np.zeros((10, 16, 16, 3), np.uint8)
    with pytest.raises(IOError, match="could not write"):
        T.save_heatmap(d[4], D, tmp_path / "h.xyz", encoding=encoding)
    with pytest.raises(IOError, match="could not write"):
        T.alignment_strip(rgb, d, D, [0], tmp_path / "s.xyz", encoding=encoding)
    with pytest.raises(ValueError):
        T.alignment_strip(rgb, d, D, [], tmp_path / "s.png", encoding=encoding)
    T.save_heatmap(d[4], D, str(tmp_path / "sub" / "h.png"), encoding=encoding)
    T.alignment_strip(rgb, d, D, [0, 4], str(tmp_path / "sub" / "s.png"), encoding=encoding)
    assert (tmp_path / "sub" / "h.png").exists() and (tmp_path / "sub" / "s.png").exists()


@enc
def test_compare_reference_catches_mirrored_patch_and_no_contact(encoding):
    a = depth_with_contact(encoding, hw=(8, 16))
    mirrored = a[:, :, ::-1].copy()
    r = T.compare_reference(a, mirrored, D, encoding=encoding)
    assert r["contact_agreement"] == 1.0 and r["both_ever_contact"] is True
    assert r["centroid_dist"] > 8
    same = T.compare_reference(a, a.copy(), D, encoding=encoding)
    assert same["centroid_dist"] == 0.0 and same["both_ever_contact"] is True
    none = np.full((5, 8, 8), background(encoding), np.float32)
    r0 = T.compare_reference(none, none, D, encoding=encoding)
    assert r0["both_ever_contact"] is False and np.isnan(r0["centroid_dist"])
    one = T.compare_reference(a, np.full_like(a, background(encoding)), D, encoding=encoding)
    assert one["both_ever_contact"] is False and np.isnan(one["centroid_dist"])
    hi = T.compare_reference(a, a, D, encoding=encoding, on=0.9)
    assert hi["both_ever_contact"] is False


# ---- encoding="zero" (verified Bench2Dex encoding: 0 = no contact) --------------------------
def test_default_encoding_is_zero():
    zeros = np.zeros((3, 4, 4), np.float32)
    assert T.contact_fraction(zeros, D).max() == 0                 # all-zero -> no contact
    assert np.isnan(T.contact_centroid(zeros, D)).all()
    patch = depth_with_contact("zero")
    assert np.isclose(T.contact_fraction(patch, D)[4], 9 / 64)
    assert np.allclose(T.contact_centroid(patch, D)[4], [3.0, 3.0])
    # under the (wrong-for-this-data) saturated reading, all-zero would be full contact
    assert T.contact_fraction(zeros, D, encoding="saturated").min() == 1.0


def test_zero_encoding_weights_and_tolerance():
    d = np.zeros((1, 1, 3), np.float32)
    d[0, 0, 1] = 0.005
    d[0, 0, 2] = 0.01
    c = T.contact_centroid(d, D)[0]
    assert np.allclose(c, [0.0, (0.005 * 1 + 0.01 * 2) / 0.015])    # weights = clip(depth, 0, d_max)
    tiny = np.full((1, 4, 4), D * 1e-4, np.float32)                  # below tol*d_max -> no contact
    assert T.contact_fraction(tiny, D)[0] == 0
    big = np.full((1, 1, 2), 5 * D, np.float32)                      # beyond d_max clips (weights equal)
    big[0, 0, 0] = 2 * D
    assert np.allclose(T.contact_centroid(big, D)[0], [0.0, 0.5])


def test_zero_encoding_heatmap_png(tmp_path):
    cv2 = pytest.importorskip("cv2")
    d = depth_with_contact("zero")
    T.save_heatmap(d[4], D, tmp_path / "z.png")                      # default encoding
    img = cv2.imread(str(tmp_path / "z.png"))
    assert img is not None and img.shape[:2] == (32, 32)
    assert not np.array_equal(img[8:20, 8:20].reshape(-1, 3)[0], img[0, 0])   # patch differs from background
    flat = T._heat(np.zeros((8, 8), np.float32), D, "zero")           # strength 0 -> JET low end
    assert (flat == flat[0, 0]).all()


def test_invalid_encoding_raises():
    d = depth_with_contact("zero")
    for call in (lambda: T.contact_fraction(d, D, encoding="bogus"),
                 lambda: T.contact_centroid(d, D, encoding="bogus"),
                 lambda: T.compare_reference(d, d, D, encoding="bogus"),
                 lambda: T.diagnose_depth(d, D, encoding="bogus")):
        with pytest.raises(ValueError, match="encoding"):
            call()
    pytest.importorskip("cv2")
    with pytest.raises(ValueError, match="encoding"):
        T.save_heatmap(d[4], D, "/nonexistent_dir_unused/x.png", encoding="bogus")
