import torch

from dexsuite_taxel import representations as rep

N, F, T = 5, 4, 52


def _f(seed=0):
    g = torch.Generator().manual_seed(seed)
    return torch.randn(N, F, T, 3, generator=g)


def test_dimensions_match_the_spec():
    f = _f()
    xy = torch.randn(F, T, 2)
    assert rep.binary(f, 0.1).shape == (N, 208)
    assert rep.raw(f).shape == (N, 624)
    assert rep.resultant_cop(f, xy).shape == (N, 20)
    assert rep.sum_force(f).shape == (N, 12)


def test_binary_thresholds_the_normal_force_magnitude():
    f = torch.zeros(N, F, T, 3)
    f[0, 0, 3, 2] = 0.5
    b = rep.binary(f, 0.1)
    assert b[0, 3] == 1.0 and b.sum() == 1.0


def test_sum_force_is_the_per_finger_sum_and_resultant_carries_it():
    f = _f()
    s = rep.sum_force(f).view(N, F, 3)
    assert torch.allclose(s, f.sum(dim=2), atol=1e-5)
    xy = torch.randn(F, T, 2)
    r = rep.resultant_cop(f, xy).view(N, F, 5)
    assert torch.allclose(r[..., :3], f.sum(dim=2), atol=1e-5)


def test_cop_is_the_force_weighted_centroid_and_zero_without_contact():
    xy = torch.tensor([[[0.0, 0.0], [2.0, 0.0]]]).repeat(4, 1, 1)               # 2 taxels per finger
    f = torch.zeros(1, 4, 2, 3)
    f[0, :, 0, 2] = 1.0
    f[0, :, 1, 2] = 3.0
    cop = rep.resultant_cop(f, xy).view(1, 4, 5)[..., 3:]
    assert torch.allclose(cop[0, 0], torch.tensor([1.5, 0.0]))                   # (0*1 + 2*3) / 4
    z = rep.resultant_cop(torch.zeros(1, 4, 2, 3), xy)
    assert torch.isfinite(z).all() and torch.allclose(z, torch.zeros_like(z))    # no NaN without contact
