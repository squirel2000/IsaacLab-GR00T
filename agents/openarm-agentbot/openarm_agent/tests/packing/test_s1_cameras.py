"""S1 camera consistency and visibility on synthetic views: no dataset, no simulator."""

import cv2
import numpy as np
import pytest
from scipy.spatial.transform import Rotation
import trimesh
import yaml

from openarm_agent.verify import packing_camera_check as check
from openarm_agent.verify import packing_visibility as vis
from openarm_agent.verify.packing_cameras import SIZE, card_camera, se3, tray_corners
from openarm_agent.workspace import ws_path

FINE = 8  # supersampling of the drawn tray


def drawn(polygon) -> np.ndarray:
    """R - B image of an orange polygon on grey, with anti-aliased edges like a render."""
    big = np.zeros((SIZE[1], SIZE[0]), np.float32)
    lo = np.floor(polygon.min(0)).astype(int).clip(0) - 2
    hi = np.minimum(np.ceil(polygon.max(0)).astype(int) + 2, SIZE)
    lo = np.maximum(lo, 0)
    w, h = hi - lo
    fine = np.zeros((h * FINE, w * FINE), np.uint8)
    cv2.fillPoly(fine, [np.round((polygon - lo) * FINE - 0.5).astype(int)], 1)
    big[lo[1]:hi[1], lo[0]:hi[0]] = fine.reshape(h, FINE, w, FINE).mean((1, 3)) * 200
    return big


@pytest.fixture(scope="module")
def views():
    camera, out = card_camera("right_wrist"), []
    rng = np.random.default_rng(3)
    for k in range(24):
        corners = tray_corners([*rng.uniform(-0.02, 0.02, 2), 0.6, 0, 0, 0, 1])
        height = [0.16, 0.24, 0.34][k % 3]
        look = Rotation.from_euler("xyz", [180 + rng.uniform(-25, 25), rng.uniform(-25, 25), rng.uniform(0, 360)], degrees=True)
        eye = np.array([0, 0, 0.6]) - look.apply([0, 0, height])
        cam = se3(look.as_matrix(), eye)
        polygon = check.outline(corners, camera.K, cam)
        out.append((drawn(polygon), corners, cam @ np.linalg.inv(camera.in_parent), f"e{k}", None))
    return out


def test_right_camera_has_no_error(views):
    row = check.check(views, card_camera("right_wrist"))
    assert row["intrinsics_px"] < 0.5 and row["position_mm"] < 0.5 and row["rotation_deg"] < 0.1


@pytest.mark.parametrize("index, size, key", [(0, 3.0, "intrinsics_px"), (4, 4.0, "position_mm"), (8, 0.6, "rotation_deg")])
def test_wrong_camera_is_measured(views, index, size, key):
    camera = card_camera("right_wrist")
    x = np.zeros(10)
    x[index] = size
    wrong = object.__new__(check.Camera)
    wrong.id, wrong.parent = camera.id, camera.parent
    wrong.K, wrong.in_parent = check.moved(camera.K, camera.in_parent, x)
    assert check.check(views, wrong)[key] == pytest.approx(size, rel=0.2)


def test_edge_behind_a_thumb_is_dropped():
    line = np.stack([np.arange(40.0), np.zeros(40)], 1)
    line[28:, 1] = 5 + np.sin(np.arange(12))  # the thumb's outline
    kept = check.straight(line)
    assert len(kept) == 28 and np.abs(kept[:, 1]).max() < 1e-9
    noise = np.random.default_rng(0).uniform(0, 40, (30, 2))
    assert len(check.straight(noise)) == 0


def test_verdict_separates_unresolved_from_fail():
    limits = dict(intrinsics_px=1.0, position_mm=2.0, rotation_deg=0.2)
    row = dict(intrinsics_px=0.5, position_mm=1.0, rotation_deg=0.1, intrinsics_px_sd=0.3, position_mm_sd=0.1, rotation_deg_sd=0.01)
    assert check.verdict(row, limits) == "pass"
    assert check.verdict(dict(row, intrinsics_px=1.4), limits) == "unresolved"
    assert check.verdict(dict(row, position_mm=3.0), limits) == "fail"
    assert check.verdict({}, limits) == "no data"


def test_too_few_episodes_is_no_data(views):
    assert "intrinsics_px" not in check.check(views[:5], card_camera("right_wrist"))


def card_with(**rule):
    obs = {"signal": "head_cam.pouch_pose", "need": "x", **({"visibility": rule} if rule else {})}
    return {"phases": [{"id": "pinch", "required_obs": [{"signal": "proprio.hand_joints", "need": "x"}, obs]}]}


def test_needs_come_from_the_task_card():
    assert vis.needs(card_with()) == [dict(phase="pinch", target="pouch", streams=["head"], when="whole_phase", view="full")]
    assert vis.needs(card_with(when="phase_start", view="partial", any_of=["head_cam", "wrist_R"])) == [
        dict(phase="pinch", target="pouch", streams=["head", "wrist_R"], when="phase_start", view="partial")]


@pytest.mark.parametrize("rule", [dict(when="start"), dict(view="half"), dict(any_of=[]), dict(any_of=["depth"])])
def test_wrong_visibility_rule_names_the_field(rule):
    with pytest.raises(ValueError, match=r"phases\[0\]\.required_obs\[1\]\.visibility"):
        vis.needs(card_with(**rule))


def test_folded_pouch_keeps_its_centre_and_gets_narrow():
    box = trimesh.creation.box((0.054, 0.089, 0.0075)).subdivide().subdivide()
    out = vis.folded(box.vertices, 0.02)
    assert np.ptp(out[:, 0]) == pytest.approx(0.02, abs=1e-3) and np.ptp(out[:, 1]) == pytest.approx(0.089)
    assert vis.folded(box.vertices, 0.054) == pytest.approx(box.vertices)


@pytest.fixture
def blocked_world(monkeypatch):
    """A flat pouch seen from straight above; one robot link, a plate, covers its +y half."""
    pouch = trimesh.creation.box((0.054, 0.089, 0.0075))
    plate = trimesh.creation.box((0.2, 0.1, 0.002))
    link = np.eye(4)
    link[:3, 3] = [0, 0.05, 0.1]

    class FK:
        def links(self, joints, names=None):
            return {"plate": link}

    scene = vis.scene(pouch.vertices, pouch.faces)
    monkeypatch.setattr(vis, "world", lambda: dict(
        links={"plate": vis.scene(plate.vertices, plate.faces)}, spheres={"plate": vis.bound(plate.vertices)},
        flat=scene, held=scene, tray=vis.scene(*vis.tray_mesh()), fk=FK()))
    K = np.array([[400.0, 0, 320], [0, 400, 240], [0, 0, 1]])
    return K, se3(np.diag([1.0, -1, -1]), [0, 0, 0.5])


def test_occlusion_and_pixels(blocked_world):
    K, cam = blocked_world
    seen = vis.look(K, cam, None, [0, 0, 0, 0, 0, 0, 1], [5, 0, 0, 0, 0, 0, 1], False)["pouch"]
    distance = 0.5 - 0.0075 / 2
    assert seen["in_frame"] == pytest.approx(0.054 * 0.089 * (400 / distance) ** 2, rel=0.03)
    assert 1 - seen["visible"] / seen["in_frame"] == pytest.approx(0.5, abs=0.03)
    assert seen["mask"].sum() == seen["visible"] and seen["out_of_frame"] == 0
    rows = np.flatnonzero(seen["mask"].any(1))
    assert rows.min() >= 239  # +y is up in this image: only the lower half is left


def test_target_partly_and_fully_outside(blocked_world):
    K, cam = blocked_world
    edge = vis.look(K, cam, None, [0.4 * 0.5 * 2, -0.1, 0, 0, 0, 0, 1], [5, 0, 0, 0, 0, 0, 1], False)["pouch"]
    assert edge["out_of_frame"] == pytest.approx(0.5, abs=0.05)
    assert vis.look(K, cam, None, [3, 0, 0, 0, 0, 0, 1], [5, 0, 0, 0, 0, 0, 1], False)["pouch"]["visible"] == 0


LIMITS = dict(min_px=400, max_occlusion=0.3, min_share=0.9)


def shots(stream, visible):
    return [dict(phase="reach", target="pouch", stream=stream, episode="e", frame=k, first=k == 0, visible=v, in_frame=1000,
                 out_of_frame=0.0) for k, v in enumerate(visible)]


def test_summary_counts_frames_that_meet_both_limits():
    row, = vis.summarise(shots("head", (900, 900, 600, 900)), LIMITS)
    assert row["ok_share"] == 0.75 and row["ok_share_first"] == 1.0


@pytest.mark.parametrize("rule, share", [
    (dict(), 0.25), (dict(when="phase_start"), 1.0), (dict(view="partial"), 0.5),
    (dict(any_of=["head_cam", "wrist_R"]), 0.75), (dict(view="partial", any_of=["head_cam", "wrist_R"]), 1.0)])
def test_requirement_follows_the_visibility_rule(rule, share):
    rows = shots("head", (900, 600, 100, 100)) + shots("wrist_R", (0, 0, 900, 900))
    card = {"phases": [{"id": "reach", "required_obs": [{"signal": "head_cam.pouch_pose", "visibility": rule}]}]}
    row, = vis.requirements(rows, vis.needs(card), LIMITS)
    assert row["ok_share"] == share and row["pass"] == (share >= 0.9)


@pytest.mark.parametrize("module, args", [(check, ["--limit_px", "1"]), (vis, ["--min_px", "400"]),
                                          (vis, ["--min_px", "400", "--max_occlusion", "30"])])
def test_incomplete_or_wrong_limits_are_refused(module, args, tmp_path):
    with pytest.raises(SystemExit) as error:
        module.main(["--out", str(tmp_path / "x"), *args])
    assert error.value.code == 2 and not (tmp_path / "x").exists()
