"""Exercise keyed pose selection with analytic RGB-D images on CPU."""
from dataclasses import replace
from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path

import numpy as np
import pytest
from scipy.spatial.transform import Rotation

from hdmi_gates import vision_rel_pose as VR
from hdmi_gates.vision_rel_pose import (
    KEYED_COST_RATIO, _keyed_choice, estimate, fit_opening, pose, relative,
)
from test_vision_rel_pose import geometry, look_at, render


ROOT = Path(__file__).resolve().parents[1]
ARCHIVE = ROOT / "var/hdmi_gates/skill"
CAPTURES = sorted((ARCHIVE / "fh_f2b/capture").glob("*/*/wrist_rgbd.npz"))


@pytest.fixture(scope="module")
def coarse_reference():
    if not CAPTURES:
        pytest.skip("archived F2b RGB-D captures unavailable")
    assert len(CAPTURES) == 18
    backup = ARCHIVE / "fh_f4_keyed/backup/hdmi_gates/vision_rel_pose.py"
    if not backup.is_file():
        pytest.skip("pre-keyed estimator backup unavailable")
    spec = spec_from_file_location("f4_pre_keyed_vision_rel_pose", backup)
    previous = module_from_spec(spec)
    spec.loader.exec_module(previous)

    # Run the runtime call without importing the simulator module.
    lab = ROOT / "hdmi_gates/hdmi_lab.py"
    with lab.open() as source:
        call = next(line.strip() for line in source if "opening = VR.fit_opening(head," in line)
    return compile(call, str(lab), "exec"), previous, VR.Geometry.load(ARCHIVE)


@pytest.mark.parametrize("wrist_path", CAPTURES,
                         ids=[f"{p.parent.parent.name}/{p.parent.name}" for p in CAPTURES])
def test_archived_head_coarse_fit(wrist_path, coarse_reference):
    call, previous, archived_geometry = coarse_reference
    head = VR.Camera.load(wrist_path.with_name("head_rgbd.npz"))
    diagnostics = {}
    scope = dict(VR=VR, head=head, geometry=archived_geometry, diagnostics=diagnostics)

    exec(call, scope)

    expected = previous.fit_opening(head, archived_geometry)
    actual = scope["opening"]
    assert actual.dtype == expected.dtype
    assert actual.tobytes() == expected.tobytes()
    assert diagnostics["keyed_orientation"] == "prior_unverified"
    assert "opening_chosen_flip" not in diagnostics
    with pytest.raises(ValueError, match="keyed_orientation_ambiguous: opening"):
        fit_opening(head, archived_geometry)


@pytest.mark.parametrize("opening_flip, plug_flip", [(False, False), (True, False),
                                                     (False, True), (True, True)])
def test_keyed_pose_follows_rendered_parts(geometry, opening_flip, plug_flip):
    half_turn = pose(np.diag([-1., -1., 1.]), np.zeros(3))
    opening = pose(Rotation.from_euler("z", -2.4, degrees=True).as_matrix(), [3.2, -1.1, 14.5])
    plug = opening @ pose(Rotation.from_euler("yz", [-1.2, 1.8], degrees=True).as_matrix(),
                          [-11.2, .8, 5.8])
    wrist_pose = look_at([34, -.6, 101], [19, -.6, 15])
    head_pose = look_at([196, 10, 66], [4, 0, 65])
    seed = np.linalg.solve(wrist_pose, plug @ pose(
        Rotation.from_euler("xyz", [1.3, -1.8, -2.1], degrees=True).as_matrix(), [.4, -.6, .45]))
    if opening_flip:
        opening = opening @ half_turn
    if plug_flip:
        plug = plug @ half_turn

    wrist = render(wrist_pose, geometry, opening, plug, True)
    head = render(head_pose, geometry, opening, plug, False)
    diagnostics = {}
    fitted = estimate(wrist, head, geometry, seed, diagnostics=diagnostics)

    for part, flipped in (("opening", opening_flip), ("plug", plug_flip)):
        assert diagnostics[f"{part}_chosen_flip"] == flipped
        ratio = diagnostics[f"{part}_flip_cost_ratio"]
        assert (1 / ratio if flipped else ratio) >= KEYED_COST_RATIO
    assert diagnostics["head_opening_chosen_flip"] == opening_flip
    tip = plug @ pose(np.eye(3), geometry.tip_offset)
    for truth, result in ((opening, fitted.opening), (tip, fitted.plug_tip)):
        assert (np.abs(relative(truth, result)) < [.3, .3, 1, .3]).all()
    assert abs(relative(opening, fitted.head_opening)[2]) < 1


def test_half_turn_symmetric_opening_is_rejected(geometry):
    symmetric = replace(geometry, hole=np.array([[-3., -8.], [3., -8.], [3., 8.], [-3., 8.]]))
    opening = pose(np.eye(3), [3.2, -1.1, 14.5])
    wrist_pose = look_at([34, -.6, 101], [19, -.6, 15])
    plug = pose(np.eye(3), [-150, 0, 20])
    wrist = render(wrist_pose, symmetric, opening, plug, False)

    diagnostics = {}
    with pytest.raises(ValueError, match="keyed_orientation_ambiguous: opening"):
        fit_opening(wrist, symmetric, diagnostics=diagnostics)
    assert diagnostics["opening_flip_cost_ratio"] == pytest.approx(1.)
    assert np.isnan(diagnostics["opening_chosen_flip"])


@pytest.mark.parametrize("costs", [(1., 1.1), (1.1, 1.), (0., 0.), (1., np.inf)])
def test_plug_does_not_choose_without_two_separated_costs(costs):
    diagnostics = {}
    with pytest.raises(ValueError, match="keyed_orientation_ambiguous: plug"):
        _keyed_choice(*costs, "plug", diagnostics)
    assert np.isnan(diagnostics["plug_chosen_flip"])
