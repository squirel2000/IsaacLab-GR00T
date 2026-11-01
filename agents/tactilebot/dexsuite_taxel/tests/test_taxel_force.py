import torch

from dexsuite_taxel import taxel_force as tf

CFG = dict(k_n=5000.0, f_n_max=25.0, mu=0.8, c=200.0, f_t_max=10.0, step=0.01)


def test_normal_force_is_linear_clipped_and_zero_without_contact():
    d = torch.tensor([0.0, 0.001, 0.002, 0.02, -0.001])
    f = tf.normal_force(d, 5000.0, 25.0)
    assert torch.allclose(f, torch.tensor([0.0, 5.0, 10.0, 25.0, 0.0]))


def test_tangential_force_is_zero_at_rest_and_never_nan():
    f_n = torch.tensor([10.0, 0.0])
    v = torch.zeros(2, 3)
    ft = tf.tangential_force(f_n, v, 0.8, 200.0, 10.0)
    assert torch.isfinite(ft).all() and torch.allclose(ft, torch.zeros(2, 3))


def test_tangential_force_opposes_sliding_saturates_at_the_friction_cone_and_the_range():
    f_n = torch.tensor([10.0, 10.0, 25.0])
    v = torch.tensor([[0.01, 0, 0], [1.0, 0, 0], [0, -1.0, 0]])
    ft = tf.tangential_force(f_n, v, 0.8, 200.0, 10.0)
    assert torch.allclose(ft[0], torch.tensor([-2.0, 0.0, 0.0]))                 # c*|v| = 2 < mu*F_n = 8
    assert torch.allclose(ft[1], torch.tensor([-8.0, 0.0, 0.0]))                 # saturates at mu*F_n
    assert torch.allclose(ft[2], torch.tensor([0.0, 10.0, 0.0]))                 # clipped to +-10 N (mu*25 = 20)


def test_no_normal_force_means_no_tangential_force():
    ft = tf.tangential_force(torch.tensor([0.0]), torch.tensor([[1.0, 1.0, 0.0]]), 0.8, 200.0, 10.0)
    assert torch.allclose(ft, torch.zeros(1, 3))


def test_quantize_rounds_to_the_step():
    x = torch.tensor([0.004, 0.006, 1.234])
    assert torch.allclose(tf.quantize(x, 0.01), torch.tensor([0.0, 0.01, 1.23]), atol=1e-6)


def test_synthesize_combines_normal_and_tangential_in_world_axes():
    depth = torch.tensor([0.002])                                  # F_n = 10 N
    n_w = torch.tensor([[0.0, 0.0, 1.0]])
    v = torch.tensor([[1.0, 0.0, 5.0]])                            # normal component 5 must not leak into the tangential force
    f = tf.synthesize(depth, n_w, v, CFG)
    assert torch.allclose(f, torch.tensor([[-8.0, 0.0, 10.0]]), atol=1e-4)


def test_distribute_preserves_the_resultant_and_weights_by_depth():
    depth = torch.tensor([[0.001, 0.003, 0.0]])                     # 3 taxels, weights 1:3:0
    n_out = torch.tensor([[[0.0, 0.0, 1.0]] * 3])
    f_net = torch.tensor([[0.0, 0.0, -8.0]])                         # force on the finger points into it (-normal)
    f = tf.distribute(depth, n_out, f_net, CFG)
    assert torch.allclose(f[0, 0], torch.tensor([0.0, 0.0, -2.0]), atol=1e-4)
    assert torch.allclose(f[0, 1], torch.tensor([0.0, 0.0, -6.0]), atol=1e-4)
    assert torch.allclose(f[0, 2], torch.zeros(3))
    assert torch.allclose(f.sum(dim=1), f_net, atol=1e-4)


def test_distribute_is_zero_when_no_taxel_sees_the_object_and_never_nan():
    f = tf.distribute(torch.zeros(1, 3), torch.tensor([[[0.0, 0.0, 1.0]] * 3]), torch.tensor([[1.0, 2.0, 3.0]]), CFG)
    assert torch.isfinite(f).all() and torch.allclose(f, torch.zeros(1, 3, 3))


def test_distribute_applies_the_paxini_ranges_per_taxel():
    depth = torch.tensor([[0.002]])
    n_out = torch.tensor([[[0.0, 0.0, 1.0]]])
    f = tf.distribute(depth, n_out, torch.tensor([[30.0, 0.0, -40.0]]), CFG)      # |F_t| 30 N, F_n 40 N on a single taxel
    assert abs(float(f[0, 0, 2]) + 25.0) < 1e-4                                      # normal part clipped to 25 N (into the finger)
    assert abs(float(torch.linalg.norm(f[0, 0, :2])) - 10.0) < 1e-4                  # tangential clipped to 10 N


def test_distribute_masked_gives_the_dropped_taxels_share_to_the_kept_ones():
    depth = torch.tensor([[0.001, 0.003, 0.004]])
    n_out = torch.tensor([[[0.0, 0.0, 1.0]] * 3])
    mask = torch.tensor([True, True, False])                          # the third taxel is a masked corner
    f = tf.distribute_masked(depth, n_out, torch.tensor([[0.0, 0.0, -8.0]]), mask, CFG)
    assert f.shape == (1, 2, 3)
    assert torch.allclose(f.sum(dim=1), torch.tensor([[0.0, 0.0, -8.0]]), atol=1e-4)      # nothing is lost
    assert torch.allclose(f[0, 1], torch.tensor([0.0, 0.0, -6.0]), atol=1e-4)             # 1:3 split over the kept taxels
