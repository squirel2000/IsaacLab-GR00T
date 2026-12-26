"""Wrist in-hand check (perception.in_hand) on hand-built depth images, and its combination with the head camera."""
import numpy as np
import pytest

from openarm_agent.graph import exec_graph
from openarm_agent.perception import in_hand as IH
from openarm_agent.perception import pose
from openarm_agent.perception import pouch as PP
from openarm_agent.runtime import packing_graph as pg

POUCH = "m2_qlatch"
K = np.array([[320.0, 0, 320], [0, 320.0, 240], [0, 0, 1]])
CHECK = IH.InHandCheck(None, POUCH)
GRIP = CHECK.grip_point
K_SHAPE = (480, 640)
V, U = np.mgrid[:480, :640]
AROUND = np.hypot((U - 320) / 320 * GRIP[2] - GRIP[0], (V - 240) / 320 * GRIP[2] - GRIP[1]) < IH.BALL_M
BESIDE = np.argwhere(AROUND & CHECK.outside)      # around the grip point, hand not in the way
CORNER = np.argwhere((V < 100) & (U < 200))       # elsewhere in the image


class Sam:
    """Colour: one bag mask covering ``px`` pixels around the grip point."""

    def __init__(self, px=0):
        self.mask = np.zeros(K_SHAPE, bool)
        self.mask[tuple(BESIDE[:px].T)] = True

    def segment_all(self, rgb, prompt, min_score=0.1, max_instances=8):
        return [(self.mask, {"score": 0.9})] if self.mask.any() else []


def cap(near=0, blank=0, far=0.30, corner=0.0, **extra):
    """The empty hand in front of a table at ``far``, plus near / blank pixels at the grip point."""
    d = np.where(CHECK.hand < 1, np.minimum(CHECK.hand + 0.001, far), far)
    d[tuple(BESIDE[:near].T)] = GRIP[2]
    d[tuple(BESIDE[near:near + blank].T)] = 0.0
    if corner:
        d[tuple(CORNER.T)] = corner
    return {"wrist_rgb": np.zeros((*K_SHAPE, 3), np.uint8), "wrist_depth": d, "wrist_K": K, **extra}


@pytest.mark.parametrize("near, blank, bag, answer", [
    (4000, 0, 0, "in_hand"),        # colour is not needed
    (300, 3000, 0, "in_hand"),      # most of the bag nearer than the sensor can measure
    (0, 4000, 4000, "unsure"),      # nothing measured near: could be glare on a bag that lies on the table
    (0, 0, 0, "empty"),
    (0, 0, 4000, "unsure"),         # colour sees a bag, depth sees through it or it lies on the table
    (1000, 0, 0, "unsure"),
])
def test_answers(near, blank, bag, answer):
    assert IH.InHandCheck(Sam(bag), POUCH).check(cap(near, blank))[0] == answer


def test_something_near_the_camera_but_away_from_the_grip_is_not_the_bag():
    """Tray wall or table corner at the edge of the image, as near as the bag would be (closed loop, seeds 6011 and 6041)."""
    assert IH.InHandCheck(Sam(), POUCH).check(cap(corner=0.10)) == ("empty", {"object_px": 0, "blank_px": 0, "bag_px": 0})


def test_a_bag_in_front_of_the_fingers_counts():
    d = cap()
    hand = np.argwhere(AROUND & (CHECK.hand < 1))
    d["wrist_depth"][tuple(hand.T)] = CHECK.hand[tuple(hand.T)] - 0.012
    assert CHECK.check(d)[1]["object_px"] > 0


def test_every_grasp_has_a_template():
    for name in pg.POUCH_SKILLS:
        c = IH.InHandCheck(None, name)
        assert (~c.outside).mean() > 0.2 and 0.07 < c.grip_point[2] < 0.13


def test_the_template_is_the_one_of_the_grasp_closure():
    """A hand closed elsewhere shows its fingers elsewhere: every closure has its own template, a missing one is an error."""
    from openarm_agent.runtime.pick_perturb import PINCH

    old = IH.InHandCheck(None, "sata_cable", pinch_t=PINCH["sata_cable"][1])
    np.testing.assert_allclose(old.grip_point, [-0.0058, -0.0041, 0.1036])
    with pytest.raises(ValueError, match=r"wrist_grip.json: sata_cable .* 0.565.*not for 0.48"):
        IH.InHandCheck(None, "sata_cable", pinch_t=0.48)


def test_a_new_template_is_added_beside_the_others(tmp_path):
    for t, z in ((0.565, 0.10), (0.53, 0.11)):
        IH.save_template("sata_cable", np.full((4, 4), 0.12), [0, 0, z], pinch_t=t, folder=tmp_path)
    for t, z in ((0.565, 0.10), (0.53, 0.11), (None, 0.11)):  # None: the one made last
        assert IH.InHandCheck(None, "sata_cable", folder=tmp_path, pinch_t=t).grip_point[2] == z


def test_the_closure_is_read_from_the_index_joint():
    from openarm_agent.runtime.pick_perturb import PINCH, PINCH_FN
    from openarm_agent.verify import wrist_template as WT
    from utils.constants import openarm_linkerhand_o6 as O6

    for pouch, (_, t) in PINCH.items():
        joints = np.zeros(26)
        joints[WT.RIGHT_INDEX] = getattr(O6, PINCH_FN[pouch])(t)["index_mcp_pitch"]
        assert WT.closure_t(pouch, joints) == t


def test_template_from_views_of_a_moving_empty_hand():
    views = [np.where(U > 300, 0.12, 0.20 + 0.02 * i) for i in range(8)]
    depth = IH.hand_depth(views)
    assert (depth[:, 310:] == 0.12).all() and (depth[:, :290] == 0).all()


def test_infinite_depth_is_far_not_missing():
    assert IH.InHandCheck(Sam(), POUCH).check(cap(far=np.inf))[0] == "empty"


def test_moved_fingers_make_it_unsure():
    c = IH.InHandCheck(Sam(), POUCH)
    c.remember_grip(np.zeros(12))
    assert c.check(cap(4000, hand_joints=np.zeros(12)))[0] == "in_hand"
    moved = np.zeros(12)
    moved[6] = -0.3
    assert c.check(cap(4000, hand_joints=moved)) == ("unsure", {"fingers_moved_deg": 17.2})


def test_other_image_size_names_the_field():
    with pytest.raises(ValueError, match="wrist_depth: 320 x 240"):
        IH.InHandCheck(Sam(), POUCH).check({"wrist_rgb": None, "wrist_depth": np.ones((240, 320)), "wrist_K": K})


def both(wrist, on_table=False, head="held", monkeypatch=None):
    p = IH.HeadWristPerception(None, in_hand=IH.InHandCheck(None))
    monkeypatch.setattr(p.in_hand, "check", lambda c: (wrist, {}))
    monkeypatch.setattr(PP.PouchPerception, "hold", lambda self, c: (head, {}))
    monkeypatch.setattr(p, "carry_look", lambda c: (on_table, {}))
    return p


@pytest.mark.parametrize("wrist, head, out", [("in_hand", "missed", "held"), ("empty", "held", "missed"),
                                              ("unsure", "missed", "missed"), ("unsure", "held", "held")])
def test_hold_wrist_decides_head_when_unsure(wrist, head, out, monkeypatch):
    outcome, look = both(wrist, head=head, monkeypatch=monkeypatch).hold({})
    assert outcome == out and look["head"] == head and look["wrist"] == wrist


@pytest.mark.parametrize("wrist, on_table, dropped", [("in_hand", True, False), ("empty", False, True),
                                                      ("unsure", True, True), ("unsure", False, False)])
def test_carry_needs_two_looks(wrist, on_table, dropped, monkeypatch):
    p = both(wrist, on_table, monkeypatch=monkeypatch)
    assert p.carry({})[0] is False and p.carry({})[0] is dropped


def lying(score, xy_mm=(300.0, -330.0), in_tray=False):
    return {"lying": [{"xy_mm": list(xy_mm), "score": score, "in_tray": in_tray}]}


@pytest.mark.parametrize("look, out", [
    (lying(0.70), "missed"),                          # new layout 8012: the hand holds the bag beside the target
    (lying(0.061), "held"),                           # v3 9512: a weak false sighting, the target is in the hand
    (lying(0.70, xy_mm=(300.0, -250.0)), "held"),     # not where the target lay
])
def test_a_clear_target_on_the_table_means_another_bag_is_in_the_hand(look, out, monkeypatch):
    p = both("in_hand", monkeypatch=monkeypatch)
    p.last_xy = np.array([0.305, -0.330])
    monkeypatch.setattr(PP.PouchPerception, "hold", lambda self, c: ("missed", look))
    outcome, info = p.hold({})
    assert outcome == out and info["other_bag"] is (out == "missed")


@pytest.mark.parametrize("look, dropped", [
    (lying(0.77), True), (lying(0.098), False), (lying(0.77, in_tray=True), False),
    (lying(0.84, xy_mm=(263.2, -330.0)), False)])  # 9667: the pick dragged the SATA bag, the arm cut it to target size
def test_carry_with_another_bag_in_the_hand(look, dropped, monkeypatch):
    p = both("in_hand", monkeypatch=monkeypatch)
    p.last_xy = np.array([0.305, -0.330])
    monkeypatch.setattr(p, "carry_look", lambda c: (True, look))
    assert p.carry({})[0] is False and p.carry({})[0] is dropped


def test_carry_streak_resets_when_the_bag_is_in_the_hand(monkeypatch):
    p = both("empty", monkeypatch=monkeypatch)
    p.carry({})
    monkeypatch.setattr(p.in_hand, "check", lambda c: ("in_hand", {}))
    p.carry({})
    monkeypatch.setattr(p.in_hand, "check", lambda c: ("empty", {}))
    assert p.carry({})[0] is False


def test_graph_v3_only_adds_the_wrist_check():
    for name in pg.POUCH_SKILLS:
        a, b = pg.graph_for(name, 2), pg.graph_for(name, 3)
        assert exec_graph.check_graph(b) == [] and b["deployable"] and b["id"].endswith(".v3")
        assert a["edges"] == b["edges"] and pg.uses_wrist(b) and not pg.uses_wrist(a)
        for x, y in zip(a["nodes"], b["nodes"]):
            extra = [pg.V_IN_HAND] if x["op"] in ("hold_check", "carry") else []
            assert y == {**x, "component": x["component"] + extra}


def test_depth_noise_of_the_wrist_camera():
    d = np.full((200, 200), 0.10)
    d[:50] = 0.05
    n = pose.camera_depth_noise(d, 320.0, np.random.default_rng(0), "d405")
    assert (n[:45] == 0).all()  # nearer than the D405 measures
    ok = n[60:]
    assert (ok > 0).all() and abs(np.median(ok) - 0.10) < 0.0025 and 1e-5 < ok.std() < 1e-3
    far = pose.camera_depth_noise(np.full((5, 5), np.inf), 320.0, np.random.default_rng(0), "d405")
    assert (far == 0).all()


def test_noisy_size_test_takes_the_whole_sata_bag_and_no_other_bag():
    (s, l), (ts, tl) = PP.size_test("sata_cable", noisy=True)
    fits = lambda a, b: abs(a - s) <= ts and abs(b - l) <= tl  # noqa: E731
    assert fits(0.041, 0.119) and fits(0.053, 0.141)
    assert not fits(0.050, 0.081) and not fits(0.073, 0.109) and not fits(0.103, 0.108)
    assert PP.size_test("sata_cable") == (PP.FOOTPRINT_M["sata_cable"], PP.FOOTPRINT_TOL_M)
    assert PP.size_test("tie_bag", noisy=True) == PP.size_test("tie_bag")


def table_view(scale=1.0, extra=None):
    """Head depth of a level table 1 m below a camera that looks straight down."""
    K = np.array([[500.0, 0, 320], [0, 500.0, 240], [0, 0, 1]])
    d = np.full(K_SHAPE, scale)
    if extra is not None:
        d = extra(d)
    return {"left_K": K, "left_depth": d, "left_pos_w": [0, 0, PP.TABLE_TOP_Z + 1.0], "left_quat_w_ros": [1.0, 0, 0, 0]}


def test_table_fit_survives_a_two_percent_depth_error():
    """The table then lies outside the first band, and what is left in it is not the table (closed loop, seed 6250)."""
    def wall(d):
        d[200:230, :] = np.linspace(0.985, 1.015, 30)[:, None]  # a steep surface through the table height
        return d

    pos, _, info = PP.table_plane_extrinsics(table_view(0.98, wall))
    assert info["ok"] and info["tilt_deg"] < 0.1 and abs(info["dh_mm"] + 20) < 0.1
    pos, _, info = PP.table_plane_extrinsics(table_view(0.7, wall))  # no table at all: the reported pose stays
    assert not info["ok"] and pos[2] == pytest.approx(PP.TABLE_TOP_Z + 1.0)
