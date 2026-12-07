"""Exercise the opt-in hold without a simulator or vision frames."""
from types import SimpleNamespace

import numpy as np
import pytest
from scipy.spatial.transform import Rotation

from hdmi_gates.vision_entry_skill import VisionEntrySkill


def sample(*, position_mm=0., angle_deg=0., force_n=0., moment_nmm=0.):
    pads = np.zeros((2, 6))
    pads[0, 0], pads[1, 3] = force_n, moment_nmm / 1000.
    attitude = Rotation.from_rotvec([angle_deg, 0., 0.], degrees=True).as_matrix()
    return np.array([position_mm / 1000., 0., 0.]), attitude, pads


@pytest.mark.parametrize("change", [
    {"position_mm": .003}, {"angle_deg": .003}, {"force_n": .16}, {"moment_nmm": 4.1},
    {"force_n": float("nan")},
])
def test_capture_restarts_window_on_motion_or_pad_change(change):
    still = sample()
    moving = sample(**change)
    readings = iter([still, still, moving, still, still, still, still, still])
    calls = []
    skill = SimpleNamespace(T=.05, b=SimpleNamespace(capture_settle_sample=lambda: next(readings)),
                            step=lambda phase: calls.append(phase))
    assert VisionEntrySkill.settle_capture(skill) == "settled"
    assert calls == ["observe_hold"] * 7


def test_stationary_capture_retains_legacy_hold_duration():
    still = sample()
    calls = []
    skill = SimpleNamespace(T=.05, b=SimpleNamespace(capture_settle_sample=lambda: still),
                            step=lambda phase: calls.append(phase))
    assert VisionEntrySkill.settle_capture(skill) == "settled"
    assert calls == ["observe_hold"] * 4


@pytest.mark.parametrize("cap,outcome,holds", [(True, "cap", 1), (False, "timeout", 40)])
def test_capture_stops_on_guard_or_timeout(cap, outcome, holds):
    calls = []
    skill = SimpleNamespace(T=.05, b=SimpleNamespace(
        capture_settle_sample=lambda: sample(position_mm=.01 * len(calls))),
        step=lambda phase: calls.append(phase) or cap)
    assert VisionEntrySkill.settle_capture(skill) == outcome
    assert calls == ["observe_hold"] * holds
