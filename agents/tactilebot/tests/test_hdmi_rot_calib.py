"""Regression coverage for the compact-trace inference and cutoff policy."""
from types import SimpleNamespace

import numpy as np

from hdmi_rot_calib import ANCHOR, exposure, inverse_tanh, model_score


def test_inverse_retains_active_wrench_and_censors_zero_and_saturated_commands():
    speed, gain, deadband = .06, .4, .05
    force = np.array([.06, .08])
    rate = force / .1 * speed * np.tanh(gain * (.1 - deadband) / speed)
    actual = inverse_tanh(np.array([[0., 0.], rate, [speed, 0.]]), speed, gain, deadband)
    np.testing.assert_allclose(actual[1], force)
    assert np.isnan(actual[[0, 2]]).all()


def test_contact_exposure_vanishes_in_air_even_with_large_commands():
    shear, pull = exposure(np.array([True, False, True]), np.array([.10, 2., 0.]),
                           np.array([3., 9., 0.]), np.array([.3, 1., 0.]))
    np.testing.assert_allclose(shear, [1.75, 0., 1.])
    np.testing.assert_allclose(pull, [.3, 0., 0.])


def test_r13_gate_requires_real_held_out_unload_endpoint():
    def pair(name, termination):
        return SimpleNamespace(name=name, calls={"unload": {"termination": termination}},
                               loaded=np.array([False, False, True]),
                               lateral=np.full((3, 2), np.nan), moment=np.full((3, 2), np.nan),
                               translation=np.zeros((3, 3)), dt=.1,
                               phases={"pre_contact": (0, 1), "unload": (1, 2)},
                               residual=np.array([[0., 0., 0.], [.3, 0., 0.], [.3, 0., 0.]]))
    fit = pair(ANCHOR, "unloaded")
    for termination, expected in [("timeout", False), ("unloaded", True)]:
        _, gate = model_score([fit, pair("hold", termination)], np.array([.3, 0., 0.]),
                              np.zeros((4, 3)), {"hold"})
        assert gate == expected
