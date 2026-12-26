"""SATA cable bag and cable-tie bag: per-pouch constants of perception, the pick perturbation and the skill overrides
(the Q-Latch values are unchanged)."""
import numpy as np
import pytest

from openarm_agent.perception import pouch as PP
from openarm_agent.runtime import pick_perturb as PK
from openarm_agent.runtime import skill_overrides as SO

POUCHES = ("m2_qlatch", "sata_cable", "tie_bag")
SIZES_MM = {"m2_qlatch": (50.0, 81.2), "sata_cable": (40.7, 119.0), "tie_bag": (73.3, 108.9)}  # first-look medians


def _tray(xy=(0.31, -0.01), extent_mm=(113.0, 119.0)):
    return {"ok": True, "pos": np.array([*xy, PP.TABLE_TOP_Z + 0.001]), "extent_m": [e / 1000 for e in extent_mm]}


def size_ok(pouch, fp_mm):
    (s, l), (ts, tl) = PP.FOOTPRINT_M[pouch], PP.FOOTPRINT_TOL_M
    return abs(fp_mm[0] / 1000 - s) <= ts and abs(fp_mm[1] / 1000 - l) <= tl


def loose_ok(pouch, fp_mm):
    (s0, s1), (l0, l1) = PP.LOOSE_M[pouch]
    return s0 <= fp_mm[0] / 1000 <= s1 and l0 <= fp_mm[1] / 1000 <= l1


def test_every_pouch_has_its_perception_constants():
    for table in (PP.SAM3_PROMPTS, PP.FOOTPRINT_M, PP.HALF_THICKNESS_M, PP.LYING_CENTROID_DZ, PP.LOOSE_M):
        assert set(POUCHES) <= set(table)
    assert PP.FOOTPRINT_M["m2_qlatch"] == (0.050, 0.081) and PP.LYING_CENTROID_DZ["m2_qlatch"] == 0.0018


@pytest.mark.parametrize("pouch", POUCHES)
def test_size_tests_pick_exactly_their_own_bag(pouch):
    for other, fp in SIZES_MM.items():
        assert size_ok(pouch, fp) == (other == pouch)
        assert loose_ok(pouch, fp) == (other == pouch)  # the loose range excludes the other bags' untouched sizes
    assert not loose_ok(pouch, (103.0, 108.0))  # the empty tray floor


def test_plan_pose_height_is_the_pouchs_resting_centroid():
    for pouch, dz in (("sata_cable", 0.0069), ("tie_bag", 0.0014)):
        p = PP.PouchPerception(sam3=None, pouch=pouch)
        c = {"ok": True, "pos": np.array([0.25, -0.22, PP.TABLE_TOP_Z + 0.004]), "yaw": 0.3, "quat": PP.yaw_quat(0.3),
             "score": 0.8, "footprint_mm": SIZES_MM[pouch], "size_ok": True}
        tray = _tray()
        p.observe = lambda cap, c=c, tray=tray: {"camera": {"ok": True}, "cands": [c], "tray": tray}
        poses, _ = p.plan_poses({}, first=True)
        assert poses["pouch"][2] == pytest.approx(PP.TABLE_TOP_Z + dz)


def test_pick_perturbation_uses_each_pouchs_grasp_function():
    O6 = pytest.importorskip("utils.constants.openarm_linkerhand_o6")
    from utils import constants as C

    for obj, fn in (("sata_cable", O6.pouch_tripod), ("tie_bag", O6.pouch_pinch)):
        pattern, t0 = PK.PINCH[obj]
        before = dict(C.FINGER_PATTERNS[pattern])
        with PK.applied(PK.PickDelta(dclose=0.02), obj=obj):
            assert C.FINGER_PATTERNS[pattern] == fn(t0 + 0.02)
        assert C.FINGER_PATTERNS[pattern] == before
    assert PK.OBJECT_OF_SKILL["right_sata_cable_tripod"] == "sata_cable"


def test_skill_override_slots_cover_the_three_pouches():
    for obj in POUCHES:
        slot = f"pick.pouch.{obj}"
        skill, side, pattern, fn = SO.SKILL_SLOTS[slot]
        assert skill == PK.PICK_SKILL[obj] and pattern == PK.PINCH[obj][0] and fn == PK.PINCH_FN[obj] and side == "right"


def _perception(pouch, cands, tray_xy=(0.31, -0.01)):
    p = PP.PouchPerception(sam3=None, pouch=pouch)
    tray = _tray(tray_xy)
    p.observe = lambda cap: {"camera": {"ok": True}, "cands": cands, "tray": tray}
    return p


def _cand(xy, fp_mm, pouch, dz=0.004, score=0.8):
    return {"ok": True, "pos": np.array([*xy, PP.TABLE_TOP_Z + dz]), "yaw": 0.0, "quat": PP.yaw_quat(0.0),
            "score": score, "footprint_mm": fp_mm, "size_ok": size_ok(pouch, fp_mm)}


@pytest.mark.parametrize("pouch", ("sata_cable", "tie_bag"))
def test_first_look_takes_a_partly_covered_bag_but_never_another_bag(pouch):
    s, l = SIZES_MM[pouch]
    covered = _cand((0.28, -0.33), (s - 11.0, l), pouch)  # S4 2317: the rest-pose fingers cover one side
    others = [_cand((0.21 + 0.06 * i, -0.17), SIZES_MM[o], pouch) for i, o in enumerate(POUCHES) if o != pouch]
    poses, look = _perception(pouch, [covered, *others]).plan_poses({}, first=True)
    assert look["partial"] and poses["pouch"][:2] == pytest.approx(covered["pos"][:2])
    for o in others:  # the other bags' untouched sizes never pass the partial range
        assert _perception(pouch, [o]).plan_poses({}, first=True)[0] is None
    p = _perception(pouch, [covered])
    p.others = [{"xy": np.array([0.0, 0.5]), "fp": np.array([0.05, 0.08])}]
    assert not p.classify(p.observe({}), partial_ok=False)["partial"]  # re-plans never use it


def test_qlatch_first_look_is_strict_and_its_bag_may_lean_in_the_tray():
    s, l = SIZES_MM["m2_qlatch"]
    p = _perception("m2_qlatch", [_cand((0.28, -0.33), (s - 11.0, l), "m2_qlatch")])
    assert p.plan_poses({}, first=True)[0] is None
    q = _perception("m2_qlatch", [_cand((0.31, -0.01), (s, l), "m2_qlatch", dz=0.023)])
    q.others = [{"xy": np.array([0.0, 0.5]), "fp": np.array([0.07, 0.11])}]
    assert q.where({})[0] == "in_tray"  # v3 9536: on the wall, estimate 18.6 mm up, was "not found" -> repick lost


@pytest.mark.parametrize("pouch", ("sata_cable", "tie_bag"))
def test_a_bag_bunched_in_the_tray_is_in_the_tray(pouch):
    s, l = SIZES_MM[pouch]
    leaning = _cand((0.31, -0.01), (s, l * 0.77), pouch, dz=0.023)  # S4 2308: on the wall, centroid 23.3 mm up
    p = _perception(pouch, [leaning])
    p.others = [{"xy": np.array([0.0, 0.5]), "fp": np.array([0.05, 0.08])}]
    assert p.where({})[0] == "in_tray"
    high = _cand((0.31, -0.01), (s, l), pouch, dz=0.06)  # 6 cm up: not lying anywhere
    p2 = _perception(pouch, [high]); p2.others = p.others
    assert p2.where({})[0] == "not_found"


def test_new_pouches_take_the_extent_centre_qlatch_keeps_the_mean():
    assert PP.CENTRE == {"m2_qlatch": "mean", "sata_cable": "extent", "tie_bag": "extent"}
    rng = np.random.default_rng(0)
    xy = rng.uniform([-0.02, -0.06], [0.02, 0.06], (4000, 2))
    xy = np.vstack([xy, xy[xy[:, 1] > 0.03]])  # the near end seen with twice the pixels
    pts = np.c_[xy, np.full(len(xy), PP.TABLE_TOP_Z + 0.013)]
    mean = PP.pouch_from_points(pts, 0.007)["pos"][:2]
    ext = PP.pouch_from_points(pts, 0.007, "extent")["pos"][:2]
    assert mean[1] > 0.005 and abs(ext[1]) < 0.002 and abs(ext[0]) < 0.002


def test_sata_leaning_in_the_tray_passes_the_loose_size():
    assert loose_ok("sata_cable", (52.8, 146.1))  # S4 2203 home view
    assert not loose_ok("sata_cable", (52.8, 160.0))


@pytest.mark.parametrize("pouch", ("sata_cable", "tie_bag"))
def test_a_confident_bag_shape_in_the_tray_is_in_the_tray_but_the_empty_floor_is_not(pouch):
    others = [{"xy": np.array([0.0, 0.5]), "fp": np.array([0.05, 0.08])}]
    p = _perception(pouch, [_cand((0.31, -0.01), (62.7, 142.0), pouch, dz=0.026, score=0.48)])  # S4 2212
    p.others = others
    assert p.where({})[0] == "in_tray"
    for fp, score in (((110.8, 114.2), 0.5), ((62.7, 142.0), 0.08)):  # tray floor; weak instance
        q = _perception(pouch, [_cand((0.31, -0.01), fp, pouch, dz=0.002, score=score)])
        q.others = others
        assert q.where({})[0] == "not_found"


@pytest.mark.parametrize("pouch", ("sata_cable", "tie_bag"))
def test_a_bag_beside_a_partly_covered_qlatch_is_not_taken_for_it(pouch):
    """S7 place misses 3650 / 3651 / 3750: the bag lands next to (or onto) the Q-Latch, which then shows only part of
    itself; the bag is larger than the Q-Latch's first-look footprint, so it is not the Q-Latch."""
    qlatch_xy, target_xy = (0.253, -0.207), (0.297, -0.208)
    first = [_cand((0.21, -0.33), SIZES_MM[pouch], pouch), _cand(qlatch_xy, SIZES_MM["m2_qlatch"], pouch)]
    p = _perception(pouch, first)
    assert p.plan_poses({}, first=True)[0] is not None and len(p.others) == 1
    covered_qlatch = _cand(qlatch_xy, (27.6, 82.8), pouch, score=0.6)
    target = _cand(target_xy, SIZES_MM[pouch], pouch, score=0.48)
    p.observe = lambda cap: {"camera": {"ok": True}, "cands": [covered_qlatch, target],
                             "tray": _tray()}
    poses, _ = p.plan_poses({})
    assert poses is not None and poses["pouch"][:2] == pytest.approx(target["pos"][:2])
    assert p.where({})[0] == "outside"
    assert p.carry({})[1]["n_lying"] == 0  # the carry check stays strict: anything near a first-look bag is that bag
    # a piece no larger than the Q-Latch next to it is still the Q-Latch (an arm can cut a bag down, never up)
    piece = _cand(target_xy, SIZES_MM["m2_qlatch"], pouch, score=0.48)
    p.observe = lambda cap: {"camera": {"ok": True}, "cands": [covered_qlatch, piece],
                             "tray": _tray()}
    assert p.where({})[0] == "not_found"
    assert PP.larger_than_other(np.array(SIZES_MM[pouch]) / 1000, np.array(SIZES_MM["m2_qlatch"]) / 1000)


@pytest.mark.parametrize("pouch", ("sata_cable", "tie_bag"))
def test_hold_sees_a_missed_bag_the_hand_cuts_short(pouch):
    """S8 SATA 9109: the hand at the hold point hid half of the missed bag (38.8 x 65.4 mm instance, 31 mm from where
    it lay); the target cut short near where it lay is the missed bag, never another bag or a weak instance."""
    s, l = SIZES_MM[pouch]
    first = [_cand((0.19, -0.09), (s, l), pouch), _cand((0.19, -0.16), SIZES_MM["m2_qlatch"], pouch)]
    p = _perception(pouch, first)
    assert p.plan_poses({}, first=True)[0] is not None and len(p.others) == 1
    cut = _cand((0.20, -0.062), (s - 2.0, l * 0.55), pouch, dz=0.007, score=0.57)
    p.observe = lambda cap: {"camera": {"ok": True}, "cands": [cut], "tray": None}
    outcome, look = p.hold({})
    assert outcome == "missed" and look["cut"]
    for c in (_cand((0.20, -0.062), (s - 2.0, l * 0.55), pouch, score=0.1),         # weak
              _cand((0.20, -0.062), (s - 2.0, l * 0.55), pouch, dz=0.05),           # held up in the hand
              _cand((0.26, -0.09), (s - 2.0, l * 0.55), pouch),                     # 70 mm away
              _cand((0.20, -0.062), (s - 2.0, 30.0), pouch),                        # a sliver
              _cand((0.19, -0.135), (SIZES_MM["m2_qlatch"][0], 60.0), pouch)):       # the Q-Latch, cut, 45 mm off
        p.observe = lambda cap, c=c: {"camera": {"ok": True}, "cands": [c], "tray": None}
        assert p.hold({})[0] == "held"


def test_qlatch_hold_keeps_its_admitted_rule():
    s, l = SIZES_MM["m2_qlatch"]
    p = _perception("m2_qlatch", [_cand((0.19, -0.09), (s, l), "m2_qlatch")])
    assert p.plan_poses({}, first=True)[0] is not None
    p.observe = lambda cap: {"camera": {"ok": True}, "cands": [_cand((0.19, -0.07), (s, l * 0.6), "m2_qlatch")],
                             "tray": None}
    assert p.hold({})[0] == "held"


@pytest.mark.parametrize("pouch", ("sata_cable", "tie_bag"))
def test_a_bag_resting_on_the_tray_wall_is_found_outside_but_not_while_carried(pouch):
    """S8 tie bag 9211: placed onto the tray wall (centroid estimate 18.7 mm up, 71.8 mm from the tray centre)."""
    s, l = SIZES_MM[pouch]
    tray_xy = (0.3046, -0.012)
    on_wall = _cand((0.282, -0.0838), (s - 4.0, l - 6.0), pouch, dz=0.0187)
    p = _perception(pouch, [on_wall], tray_xy=tray_xy)
    p.others = [{"xy": np.array([0.0, 0.5]), "fp": np.array([0.05, 0.08])}]
    assert p.where({})[0] == "outside"
    poses, _ = p.plan_poses({})
    assert poses is not None and poses["pouch"][:2] == pytest.approx(on_wall["pos"][:2])
    assert p.carry({})[1]["n_lying"] == 0 and p.hold({})[0] == "held"  # not in the hold / carry checks
    far = _cand((0.282, -0.17), (s - 4.0, l - 6.0), pouch, dz=0.0187)  # beyond the rim band
    q = _perception(pouch, [far], tray_xy=tray_xy); q.others = p.others
    assert q.where({})[0] == "not_found"
    loose = _cand((0.282, -0.0838), (54.7, 139.0), pouch, dz=0.026, score=0.17)  # S7 3600: loose sizes keep the cap
    r = _perception(pouch, [loose], tray_xy=tray_xy); r.others = p.others
    assert r.where({})[0] == "not_found"
    qp = _perception("m2_qlatch", [_cand((0.282, -0.0838), SIZES_MM["m2_qlatch"], "m2_qlatch", dz=0.0187)], tray_xy)
    qp.others = p.others
    assert qp.where({})[0] == "not_found"  # Q-Latch keeps its admitted rules


@pytest.mark.parametrize("pouch", POUCHES)
def test_an_unseen_tray_is_where_the_plan_look_saw_it(pouch):
    """S8 r2 tie bag 9294: no tray mask at the tray gate with the bag in the tray 25.7 mm off centre -> 'outside' ->
    repick lost. The checks fall back on the plan look's tray (a fixed fixture)."""
    s, l = SIZES_MM[pouch]
    tray_xy = (0.296, -0.039)
    start = _cand((0.20, -0.289), (s, l), pouch)
    in_tray = _cand((0.3148, -0.0393), (s, l), pouch, dz=0.006)
    seen = _tray(tray_xy)
    p = PP.PouchPerception(sam3=None, pouch=pouch)
    views = iter([{"camera": {"ok": True}, "cands": [start], "tray": seen},
                  {"camera": {"ok": True}, "cands": [in_tray], "tray": None},
                  {"camera": {"ok": True}, "cands": [in_tray], "tray": None}])
    p.observe = lambda cap: next(views)
    assert p.plan_poses({}, first=True)[0] is not None
    where, look = p.where({})
    assert where == "in_tray" and look["tray_mem"] and look["tray_xy_mm"] == pytest.approx([296.0, -39.0])
    q = PP.PouchPerception(sam3=None, pouch=pouch)  # nothing to fall back on before a plan look found the tray
    q.observe = lambda cap: {"camera": {"ok": True}, "cands": [start], "tray": None}
    assert q.plan_poses({}, first=True)[0] is None


@pytest.mark.parametrize("pouch, bag_xy, dz, tray_now, extent_now", (
    ("sata_cable", (0.2466, 0.0061), 0.013, (0.3179, 0.0047), (58.0, 118.0)),    # v3 9583: the bag splits the tray mask
    ("m2_qlatch", (0.267, -0.100), 0.0186, (0.2912, -0.0357), (113.0, 137.0))))  # v3 9536: a leaning bag stretches it
def test_a_partly_seen_tray_is_where_the_plan_look_saw_it(pouch, bag_xy, dz, tray_now, extent_now):
    """The bag lay in the tray and the tray gate said outside: the tray's centre was 26 / 17 mm off."""
    whole = {"sata_cable": (0.2886, 0.0056), "m2_qlatch": (0.2874, -0.0444)}[pouch]  # the plan looks of 9583 / 9536
    start = _cand((0.19, -0.27), SIZES_MM[pouch], pouch)
    placed = _cand(bag_xy, SIZES_MM[pouch], pouch, dz=dz)
    for extent, moved in ((extent_now, False), ((113.0, 119.0), True)):
        p = PP.PouchPerception(sam3=None, pouch=pouch)
        views = iter([{"camera": {"ok": True}, "cands": [start], "tray": _tray(whole)},
                      {"camera": {"ok": True}, "cands": [placed], "tray": _tray(tray_now, extent)}])
        p.observe = lambda cap, views=views: next(views)
        assert p.plan_poses({}, first=True)[0] is not None
        where, look = p.where({})
        assert look["tray_mem"] is not moved
        # a whole tray seen elsewhere is believed (somebody moved it); a partly seen one is not
        assert where == "in_tray" if not moved else look["tray_xy_mm"] == pytest.approx([1000 * v for v in tray_now])


def test_replan_keeps_the_whole_tray():
    """A re-plan look at a partly covered tray must not overwrite the tray the place target comes from."""
    start = _cand((0.19, -0.27), SIZES_MM["sata_cable"], "sata_cable")
    p = PP.PouchPerception(sam3=None, pouch="sata_cable")
    views = iter([{"camera": {"ok": True}, "cands": [start], "tray": _tray((0.29, 0.004))},
                  {"camera": {"ok": True}, "cands": [start], "tray": _tray((0.318, 0.005), (58.0, 118.0))}])
    p.observe = lambda cap: next(views)
    p.plan_poses({}, first=True)
    poses, _look = p.plan_poses({})
    assert poses["plate"][:2] == pytest.approx([0.29, 0.004]) and p.tray_plan["pos"][0] == pytest.approx(0.29)


def test_a_bag_leaning_on_the_outside_of_the_wall_is_found():
    """Isaac Lab 3.1 SATA 8114: dropped beside the tray, one end up on its wall; centre 136 mm out, estimate 16.7 mm up."""
    s, l = (1000 * x for x in PP.FOOTPRINT_M["sata_cable"])
    leaning = _cand((0.267, -0.139), (s, l), "sata_cable", dz=0.0167)
    p = _perception("sata_cable", [leaning], tray_xy=(0.283, -0.003))
    where, look = p.where({})
    assert where == "outside" and look["n_lying"] == 1
    assert p.plan_poses({})[0] is not None
    assert PP.rim_band("sata_cable") < PP.FOOTPRINT_M["sata_cable"][1]  # never a whole bag beyond the opening
