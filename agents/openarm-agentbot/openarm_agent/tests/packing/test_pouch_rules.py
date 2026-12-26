"""PouchPerception decision rules on hand-built observations (no SAM3, no camera): the other-bag identity rule.

Geometry from round-2 seed 3480 (tray-gate view): the dropped Q-Latch lies half under the cable-tie bag, 56 mm from
where the tie bag lay at the first look; the tie bag is segmented on its own (78 x 121 mm, score 0.78).
"""
import numpy as np
import pytest

from openarm_agent.perception import pouch as PP

Z = PP.TABLE_TOP_Z


def cand(x_mm, y_mm, fp_mm, score, size_ok, h_mm=0.0):
    return {"ok": True, "pos": np.array([x_mm / 1000, y_mm / 1000, Z + h_mm / 1000]), "yaw": 0.0,
            "quat": np.array([0.0, 0.0, 0.0, 1.0]), "score": score, "footprint_mm": fp_mm, "size_ok": size_ok}


TRAY = {"ok": True, "pos": np.array([0.3077, -0.0104, Z + 0.001]), "extent_m": [0.113, 0.119]}
TIE_FIRST = {"xy": np.array([0.3018, -0.2001]), "fp": np.array([0.0732, 0.1090])}
SATA_FIRST = {"xy": np.array([0.1951, -0.2879]), "fp": np.array([0.0407, 0.1190])}


def perception():
    p = PP.PouchPerception(sam3=None)
    p.others = [dict(SATA_FIRST), dict(TIE_FIRST)]
    return p


def obs(*cands):
    return {"camera": {"ok": True}, "cands": list(cands), "tray": TRAY}


def test_target_beside_a_seen_other_bag_is_kept():  # round-2 3480 tray gate
    o = obs(cand(271.2, -153.7, (46.2, 77.3), 0.16, True, -2.8),
            cand(195.0, -287.7, (40.7, 119.0), 0.86, False, 10.1),
            cand(296.5, -193.7, (77.8, 120.7), 0.78, False, 0.0))
    lying = perception().classify(o)["lying"]
    assert [tuple(np.round(c["pos"][:2] * 1000, 1)) for c in lying] == [(271.2, -153.7)]
    assert not lying[0]["in_tray"]


def test_shipped_rule_dropped_it():  # the round-2 behaviour, kept for the carry check
    o = obs(cand(271.2, -153.7, (46.2, 77.3), 0.16, True, -2.8),
            cand(296.5, -193.7, (77.8, 120.7), 0.78, False, 0.0))
    assert perception().classify(o, strict_others=True)["lying"] == []


def test_arm_cut_other_bag_stays_discarded():  # an arm over the tie bag leaves a target-sized piece and no full bag
    o = obs(cand(305.0, -190.0, (50.0, 80.0), 0.6, True),
            cand(305.2, -190.1, (50.1, 80.2), 0.06, True))  # SAM3's low-score repeat of the same piece
    assert perception().classify(o)["lying"] == []


def test_other_bag_piece_of_wrong_size_does_not_vouch():  # the other piece of a split bag is not the whole bag
    o = obs(cand(305.0, -190.0, (50.0, 80.0), 0.6, True),
            cand(300.0, -230.0, (60.0, 45.0), 0.5, False))
    assert perception().classify(o)["lying"] == []


def test_weak_or_lifted_instances_do_not_vouch():
    weak = obs(cand(271.2, -153.7, (46.2, 77.3), 0.16, True), cand(296.5, -193.7, (77.8, 120.7), 0.1, False))
    lifted = obs(cand(271.2, -153.7, (46.2, 77.3), 0.16, True), cand(296.5, -193.7, (77.8, 120.7), 0.8, False, 40.0))
    assert perception().classify(weak)["lying"] == []
    assert perception().classify(lifted)["lying"] == []


def test_first_look_records_footprints():
    p = PP.PouchPerception(sam3=None)
    p.observe = lambda cap: obs(cand(214.3, -137.7, (49.3, 80.7), 0.91, True, -1.3),
                                cand(195.1, -287.9, (40.7, 119.0), 0.85, False, 10.0),
                                cand(301.8, -200.1, (73.2, 109.0), 0.70, False, 0.0),
                                cand(304.3, -10.2, (103.5, 108.6), 0.06, False, -1.9))  # empty tray, weak
    poses, _ = p.plan_poses({}, first=True)
    assert poses is not None
    assert len(p.others) == 2
    assert np.allclose(sorted(tuple(o["fp"]) for o in p.others), [(0.0407, 0.119), (0.0732, 0.109)])


def test_off_table_instances_never_lie():  # round 2: bag-sized low-score instances off the table top
    o = obs(cand(162.0, 961.0, (42.2, 92.8), 0.054, True), cand(97.0, 62.0, (53.6, 86.8), 0.06, True))
    p = perception()
    assert p.classify(o)["lying"] == []
    assert p.classify(o, loose_ok=False, strict_others=True)["lying"] == []


# 8121, graph v4 fault run on Isaac Lab 3.1 (2026-12-25): the dropped SATA bag lay with one end on the tray wall, its
# centre 14.7 mm above its flat height. Planned at the flat height the pinch held it by its lower edge: it turned in the
# hand and fell. (camera estimate of the bag, of the tray, the rise in the simulator)
LEANING = {"8121": ((222.5, -64.7), -36.06, (297.1, -20.0), 14.7), "8112": ((299.1, -91.5), 3.07, (298.1, -18.0), 14.8),
           "8118": ((283.0, -83.0), -12.37, (312.9, 4.9), 13.5)}


def leaning_poses(xy, yaw_deg, tray_xy, pouch="sata_cable"):
    fp = {"sata_cable": (40.7, 119.0), "tie_bag": (73.2, 109.0)}[pouch]
    p = PP.PouchPerception(sam3=None, pouch=pouch)
    bag = {**cand(*xy, fp, 0.85, False, 15.0), "yaw": np.radians(yaw_deg)}
    view = obs(bag)
    view["tray"] = {**view["tray"], "pos": np.r_[np.array(tray_xy) / 1000.0, PP.TABLE_TOP_Z + 0.001]}
    p.observe = lambda cap: view
    p.look = lambda cap, **kw: {**view, "lying": [{**bag, "in_tray": False}], "tray_mem": False}
    return p.plan_poses({})[0]


@pytest.mark.parametrize("seed", LEANING)
def test_a_bag_leaning_on_the_tray_wall_is_planned_at_its_height(seed):
    xy, yaw, tray, rise = LEANING[seed]
    poses = leaning_poses(xy, yaw, tray)
    flat = PP.TABLE_TOP_Z + PP.LYING_CENTROID_DZ["sata_cable"]
    assert (poses["pouch"][2] - flat) * 1000 == pytest.approx(rise, abs=2.5)
    assert poses["lean"] == pytest.approx((poses["pouch"][2] - flat) / 0.0595)  # the end on the table is at height 0


def test_a_flat_bag_keeps_its_height():
    flat = PP.TABLE_TOP_Z + PP.LYING_CENTROID_DZ["sata_cable"]
    for xy, yaw, tray in (((257.4, -174.9), 3.5, (294.2, -15.2)),   # 8119: away from the tray
                          ((200.0, -20.0), 0.0, (304.0, 17.0)),     # 8113: beside the wall, long side along it
                          ((297.0, -20.0), 0.0, (297.0, -20.0))):   # in the tray
        poses = leaning_poses(xy, yaw, tray)
        assert poses["pouch"][2] == pytest.approx(flat) and "lean" not in poses
    poses = leaning_poses(*LEANING["8112"][:3], pouch="tie_bag")    # soft film: it bends over the wall
    assert poses["pouch"][2] == pytest.approx(PP.TABLE_TOP_Z + PP.LYING_CENTROID_DZ["tie_bag"]) and "lean" not in poses


def test_the_lean_sign_follows_the_end_on_the_wall():
    up, down = leaning_poses((300.0, -100.0), 0.0, (300.0, -20.0)), leaning_poses((300.0, 60.0), 0.0, (300.0, -20.0))
    assert up["lean"] > 0 > down["lean"] and up["pouch"][2] == pytest.approx(down["pouch"][2])
