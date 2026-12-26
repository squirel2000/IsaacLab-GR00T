"""Packing M3a, offline: the execution graph (runtime/packing_graph.py) on a toy pouch model, no simulator.

- graph.collect.packing.v1 is statically valid (every outcome has one edge, every node reaches an end);
- the plan is cut at the right actions (segment starts command their waypoints) and the nominal path plays exactly
  the M2.3 runner's actions, unmodified;
- every branch: hold miss -> regrasp, carry drop onto the table -> re-pick, drop into the tray -> home, place miss
  -> re-pick, and the attempt budget -> end_exhausted;
- skill_overrides patches the pinch t from a registry node and restores it.

Toy pouch: the wrist follows the command at once; the pouch rests on the table, is held (rigidly in the hand frame)
when the pinch closes and the script says that attempt pinches, and falls to the table or the tray floor (keeping
only its yaw, like the planar pouch pose) when the hand opens.
"""

import numpy as np
import pytest

from openarm_agent.runtime import quat

if quat.SIM_QUAT_ORDER != "xyzw":
    pytest.skip("Isaac Lab 3.0 gr00t_script not loaded (legacy snapshot run)", allow_module_level=True)

from openarm_agent.graph import exec_graph  # noqa: E402
from openarm_agent.runtime import packing_graph as pg  # noqa: E402
from openarm_agent.runtime import skill_overrides  # noqa: E402
from openarm_agent.runtime.action_coord import adjust_action_coord  # noqa: E402
from openarm_agent.runtime.motion_variants import MotionChoice, plan_motion, player_config  # noqa: E402
from openarm_agent.runtime.pick_perturb import PickDelta, applied as pick_applied  # noqa: E402
from openarm_agent.runtime.robo_api import PacedTrajectoryPlayer  # noqa: E402
from openarm_agent.runtime.task_spec import PACKING_SCENE_0  # noqa: E402
from openarm_agent.runtime.trace import collector_initial_poses  # noqa: E402
from openarm_agent.tests.packing.test_task_runner_offline import Row, fake_env  # noqa: E402
from utils import constants as C  # noqa: E402
from utils.constants.openarm_linkerhand_o6 import pouch_pinch  # noqa: E402

ENV_ID = PACKING_SCENE_0.env_id
FLOW = ["right_m2_qlatch_pinch", "right_tray_m2_qlatch_place", "home"]
CHOICE = MotionChoice(pinch_dwell=True, paced=True, place_clearance=True, place_carry=True)
TABLE_Z, PLATE = 0.598, np.array([0.30, -0.01, 0.597])
V2_NODE = {"id": "pick.pouch.m2_qlatch.v2", "slot": "pick.pouch.m2_qlatch",
           "config": {"pinch_t": 0.56, "target_rel_pose": {"pos_m": [-0.08964, 0.00607, 0.14633],
                                                           "euler_xyz_deg": [-104.329, 35.918, -8.3]}}}
OVERRIDES = [skill_overrides.from_node(V2_NODE)]


class ToyBackend:
    """Wrist = command; pouch on the table / held / dropped (see the module docstring)."""

    def __init__(self, pouch_xy=(0.266, -0.199), yaw_deg=20.0, pinches=(True,)):
        home = C.TASK_HOME_POSES[ENV_ID]
        self.left = (np.asarray(home["left_eef_pos"], float), np.asarray(home["left_eef_quat"], float))
        self.wrist = np.asarray(home["right_eef_pos"], float)
        self.wrist_q = np.asarray(home["right_eef_quat"], float)
        q = quat.from_rotation(__import__("scipy").spatial.transform.Rotation.from_euler("z", yaw_deg, degrees=True))
        self.pouch = np.r_[pouch_xy, TABLE_Z, q]
        self.pinches = list(pinches)  # per pick attempt: does the pinch hold?
        self.attempt = 0
        self.held = False
        self.closed = False
        self.actions = []
        self.observers = []
        open_t, close_t = pouch_pinch(0.31)["index_mcp_pitch"], pouch_pinch(0.56)["index_mcp_pitch"]
        self.close_level = 0.5 * (open_t + close_t)
        self._obs()

    def _obs(self):
        self.obs = {
            "robot_obs": {"left_eef_pos": Row([self.left[0]]), "left_eef_quat": Row([self.left[1]]),
                          "right_eef_pos": Row([self.wrist]), "right_eef_quat": Row([self.wrist_q]),
                          "robot_joint_pos": Row([np.zeros(26)])},
            "scene_obs": {"target_pouch_pose": Row([self.pouch.copy()]),
                          "plate_pose": Row([np.r_[PLATE, quat.identity()]])},
        }

    def _support_z(self, xy):
        inside = np.abs(np.asarray(xy) - PLATE[:2]).max() < pg.TRAY_INNER_HALF_M
        return PLATE[2] + 0.004 if inside else TABLE_Z

    def step(self, action):
        a = np.asarray(action, float)
        self.actions.append(a.copy())
        self.wrist, self.wrist_q = a[7:10].copy(), a[10:14].copy()
        closed = a[20] >= self.close_level
        Rw = quat.to_rotation(self.wrist_q)
        if closed and not self.closed:  # pinch closes
            self.attempt += 1
            near = np.linalg.norm(self.wrist[:2] - self.pouch[:2]) < 0.15
            self.held = near and (self.pinches[min(self.attempt, len(self.pinches)) - 1])
            if self.held:  # pouch pose in the hand frame
                self.in_hand = (Rw.inv().apply(self.pouch[:3] - self.wrist), Rw.inv() * quat.to_rotation(self.pouch[3:7]))
        if not closed and self.held:  # released: falls to the support below, lies flat
            self.held = False
            self.pouch[2] = self._support_z(self.pouch[:2])
            yaw = quat.to_rotation(self.pouch[3:7]).as_euler("ZYX")[0]
            self.pouch[3:7] = quat.from_rotation(__import__("scipy").spatial.transform.Rotation.from_euler("z", yaw))
        self.closed = closed
        if self.held:
            self.pouch[:3] = self.wrist + Rw.apply(self.in_hand[0])
            self.pouch[3:7] = quat.from_rotation(Rw * self.in_hand[1])
        self._obs()
        return self.obs


def planner(obs, flow, offsets, faults, prefix, restart=False, poses=None):
    if poses is not None:
        from openarm_agent.runtime.motion_variants import _PoseRow

        obs = {**obs, "scene_obs": {**obs["scene_obs"], "target_pouch_pose": _PoseRow(poses["pouch"]),
                                    "plate_pose": _PoseRow(poses["plate"])}}
    delta = PickDelta(**faults["pick_delta"]) if faults.get("pick_delta") else None
    with pick_applied(delta, t0=0.56):
        choice = CHOICE if flow[0] == FLOW[0] else MotionChoice(paced=True)
        wps, labels, _ = plan_motion(obs, flow, collector_initial_poses(obs), ENV_ID, offsets, choice, "target_pouch_pose")
        if restart:
            wps[0] = {**wps[0], "right_release_pattern": "m2_qlatch_pinch_open"}
        if prefix:
            wps = [pg.closed_prefix(wps[0], prefix)] + wps
            labels = [{"step": "open_in_place", "index": 0}] + labels
        player = PacedTrajectoryPlayer(fake_env(), initial_obs=obs, **player_config(choice))
        player.set_waypoints(wps)
        player.prepare_playback_trajectory(is_continuation=False)
        actions = [adjust_action_coord(a) for a in player.playback_trajectory_actions]
        lengths = pg.segment_lengths(player, wps)
    assert sum(lengths) == len(actions)
    return pg.Plan(flow, wps, labels, actions, pg.starts_from_lengths(lengths), info={"motion": choice.as_dict()})


O6 = ("index_mcp_pitch", "middle_mcp_pitch", "ring_mcp_pitch", "pinky_mcp_pitch", "thumb_cmc_pitch", "thumb_cmc_yaw")
RELEASE = np.asarray([C.FINGER_PATTERNS["m2_qlatch_pinch_open"].get(k, 0.0) for k in O6])


def run(backend, faults=None):
    ex = pg.PackingGraph(backend, planner, FLOW, None, open_hand=RELEASE, grasp_pattern="m2_qlatch_pinch", faults=faults)
    with skill_overrides.applied(OVERRIDES):
        out = exec_graph.run(pg.graph_v1(), ex.handlers(), {})
    return out, ex


def outcomes(ex):
    return [f"{e['node']}:{e['outcome']}" for e in ex.events]


NOMINAL = ["plan:planned", "pick:lifted", "hold_check:held", "carry:carried", "place:released", "tray_gate:in_tray",
           "home:done"]


def test_graph_is_valid():
    g = pg.graph_v1()
    assert exec_graph.check_graph(g) == []
    assert not g["deployable"] and all(e["gt"] for e in g["edges"] if e["verifier"])


def test_skill_override_sets_the_pinch_and_restores_it():
    before = dict(C.FINGER_PATTERNS["m2_qlatch_pinch"])
    with skill_overrides.applied(OVERRIDES):
        assert C.FINGER_PATTERNS["m2_qlatch_pinch"] == pouch_pinch(0.56)
        with pick_applied(PickDelta(dz=0.01), t0=skill_overrides.pinch_t(OVERRIDES, "m2_qlatch_pinch")):
            assert C.FINGER_PATTERNS["m2_qlatch_pinch"] == pouch_pinch(0.56)
        assert C.FINGER_PATTERNS["m2_qlatch_pinch"] == pouch_pinch(0.56)
    assert C.FINGER_PATTERNS["m2_qlatch_pinch"] == before


def test_plan_starts_command_their_waypoints():
    b = ToyBackend()
    with skill_overrides.applied(OVERRIDES):
        p = planner(b.obs, FLOW, None, {}, None)
    for k, s in enumerate(p.starts):
        np.testing.assert_allclose(p.actions[s][7:10], p.waypoints[k]["right_eef"][:3], atol=1e-9)
    assert p.starts[-1] == len(p.actions) - 1


def test_nominal_path_plays_the_m2_actions_unchanged():
    b = ToyBackend()
    with skill_overrides.applied(OVERRIDES):
        ref = planner(ToyBackend().obs, FLOW, None, {}, None).actions
    out, ex = run(b)
    assert out["result"] == "success" and outcomes(ex) == NOMINAL
    assert len(b.actions) == len(ref)
    np.testing.assert_array_equal(np.array(b.actions), np.array(ref))
    hold = next(e for e in ex.events if e["node"] == "hold_check")
    assert hold["rise_mm"] >= 40 and hold["wrist_rise_mm"] >= 50
    assert ex.tray_state()["in_tray"]


def test_hold_miss_regrasps_and_succeeds():
    b = ToyBackend(pinches=(False, True))
    out, ex = run(b)
    assert out["result"] == "success"
    assert outcomes(ex)[:5] == ["plan:planned", "pick:lifted", "hold_check:missed", "regrasp:retry", "pick:lifted"]
    assert ex.pick_attempts == 2 and ex.plans[1]["prefix_open"] and ex.plans[1]["reason"] == "missed"
    miss = ex.events[2]
    assert miss["rise_mm"] < 10
    # the re-plan starts by opening the hand in place
    p = ex.plans[1]["waypoints"]
    assert p[0]["step"] == "open_in_place" and p[0]["right_hand_bool"] == 1 and p[1]["right_hand_bool"] == 0
    np.testing.assert_allclose(p[0]["right_eef"], p[1]["right_eef"])


def test_drop_on_the_table_is_detected_and_repicked():
    b = ToyBackend()
    out, ex = run(b, faults={"drop": {"after_hold_steps": 5}})
    assert out["result"] == "success"
    oc = outcomes(ex)
    assert oc[:5] == ["plan:planned", "pick:lifted", "hold_check:held", "carry:dropped", "recover_drop:retry"]
    drop = ex.events[3]
    assert drop["injected_drop_step"] is not None and drop["max_growth_mm"] > 30
    assert ex.events[3]["step"] - drop["injected_drop_step"] <= pg.DROP_OPEN_STEPS + pg.DROP_STEPS
    assert ex.pick_attempts == 2 and not ex.plans[1]["prefix_open"]  # the hand is already open


def test_drop_over_the_tray_goes_home():
    b = ToyBackend()
    out, ex = run(b, faults={"drop": {"at": "carry_hold"}})
    assert out["result"] == "success"
    assert outcomes(ex) == ["plan:planned", "pick:lifted", "hold_check:held", "carry:dropped", "recover_drop:in_tray",
                            "home:done"]
    assert ex.plans[1]["flow"] == ["home"] and ex.pick_attempts == 1


def test_place_miss_is_repicked_and_placed_again():
    b = ToyBackend()
    out, ex = run(b, faults={"place_shift": [0.0, -0.15, 0.0]})
    assert out["result"] == "success"
    oc = outcomes(ex)
    assert oc[:7] == NOMINAL[:5] + ["tray_gate:outside", "repick:retry"]
    assert ex.events[5]["cheb_mm"] > 60.5
    assert ex.place_attempts == 2 and ex.plans[0]["faults"] == {"place_shift": [0.0, -0.15, 0.0]}
    assert ex.plans[1]["faults"] == {}  # the shift applies to the first plan only


def test_attempt_budget_ends_in_failure():
    b = ToyBackend(pinches=(False,))
    out, ex = run(b)
    assert out["end"] == "end_exhausted" and out["result"] == "failure"
    assert ex.pick_attempts == pg.MAX_PICK_ATTEMPTS
    assert outcomes(ex).count("hold_check:missed") == pg.MAX_PICK_ATTEMPTS


def test_step_cap_raises():
    b = ToyBackend()
    ex = pg.PackingGraph(b, planner, FLOW, None, open_hand=np.zeros(6), grasp_pattern="m2_qlatch_pinch", max_steps=50)
    with skill_overrides.applied(OVERRIDES), pytest.raises(pg.StepCap):
        exec_graph.run(pg.graph_v1(), ex.handlers(), {})


def test_snapshots_before_each_plan_and_at_the_tray_gate():
    tags = []
    b = ToyBackend()
    ex = pg.PackingGraph(b, planner, FLOW, None, open_hand=np.zeros(6), grasp_pattern="m2_qlatch_pinch",
                         faults={"place_shift": [0.0, -0.15, 0.0]}, snapshot=tags.append)
    with skill_overrides.applied(OVERRIDES):
        out = exec_graph.run(pg.graph_v1(), ex.handlers(), {})
    assert out["result"] == "success"
    names = [t.split("_", 1)[1] for t in tags]
    assert [n for n in names if n != "carry"] == ["plan", "hold", "tray_gate", "replan_outside", "hold", "tray_gate", "home"]
    assert names.count("carry") >= 4 and tags == [f"{i + 1:02d}_{n}" for i, n in enumerate(names)]


class FlungBackend(ToyBackend):
    """A release that throws the pouch off the table (what an instant full open did in M3a round 1, seeds 3112/3113)."""

    def _support_z(self, xy):
        self.pouch[:2] = (0.10, -1.30)
        return 0.0035


def test_pouch_off_the_table_ends_without_retrying():
    b = FlungBackend()
    out, ex = run(b, faults={"drop": {"after_hold_steps": 5}})
    assert out["end"] == "end_lost" and out["result"] == "failure"
    assert outcomes(ex)[-1] == "recover_drop:lost" and ex.pick_attempts == 1


def test_injected_drop_opens_the_hand_gradually():
    b = ToyBackend()
    out, ex = run(b, faults={"drop": {"after_hold_steps": 5}})
    k = next(e for e in ex.events if e["node"] == "carry")["injected_drop_step"]
    replan = ex.plans[1]["start_step"]
    idx = np.array(b.actions)[k - 2:replan + 5, 20]  # right index finger command, injection -> new plan
    step = np.abs(np.diff(idx))
    full = pouch_pinch(0.56)["index_mcp_pitch"] - RELEASE[0]
    nominal_release_rate = full / 30  # the place's release: one 30-step grasp segment to the same pattern
    assert step[: pg.DROP_OPEN_STEPS + 5].max() <= nominal_release_rate + 1e-6  # never faster than a release
    assert idx[0] - idx[pg.DROP_OPEN_STEPS + 2] > 0.95 * full  # and it does open


# ---------------------------------------------------------------- M3b: graph v2 with a perception stand-in
class FakePerception:
    """PouchPerception's interface answered from the toy state (where the bag lies), so the executor's perceived
    branches run without SAM3. The planner gets the pose as perception would give it (flat, table height)."""

    def __init__(self, backend):
        self.b, self.last_xy, self.streak, self.looks = backend, None, 0, 0

    def _lying(self):
        return not self.b.held and self.b.pouch[2] > 0.5

    def plan_poses(self, cap, first=False):
        self.looks += 1
        if not self._lying():
            return None, {}
        self.last_xy, self.streak = self.b.pouch[:2].copy(), 0
        return {"pouch": self.b.pouch.copy(), "plate": np.r_[PLATE, quat.identity()]}, {"looks": self.looks}

    def hold(self, cap):
        self.looks += 1
        near = self._lying() and np.linalg.norm(self.b.pouch[:2] - self.last_xy) < 0.05
        return ("missed" if near else "held"), {}

    def carry(self, cap):
        self.looks += 1
        self.streak = self.streak + 1 if self._lying() else 0
        return self.streak >= 2, {}

    def where(self, cap):
        self.looks += 1
        if not self._lying():
            return "not_found", {}
        return ("in_tray" if np.abs(self.b.pouch[:2] - PLATE[:2]).max() < pg.TRAY_INNER_HALF_M else "outside"), {}


def test_a_forced_hold_leaves_the_empty_hand_to_the_carry_check():
    """{"blind": "hold"}: the missed pick passes the hold check, the carry check ends it; "blind": true also mutes that."""
    out, ex = run_v2(ToyBackend(pinches=(False, True)), faults={"blind": "hold"})
    assert out["result"] == "success" and outcomes(ex)[2:4] == ["hold_check:held", "carry:dropped"] and ex.pick_attempts == 2
    out, ex = run_v2(ToyBackend(pinches=(False, True)), faults={"blind": True})
    assert outcomes(ex)[2:4] == ["hold_check:held", "carry:carried"]


def test_a_dropped_bag_under_the_arm_is_looked_for_again_from_home():
    b = ToyBackend(pinches=(False, True))
    perc = FakePerception(b)
    seen, calls = perc.where, []

    def where(cap):  # the arm hides the bag in both looks after the drop
        calls.append(b.wrist.copy())
        return ("not_found", {}) if len(calls) <= 2 else seen(cap)

    perc.where = where
    ex = pg.PackingGraph(b, planner, FLOW, None, open_hand=RELEASE, grasp_pattern="m2_qlatch_pinch",
                         faults={"blind": "hold"}, perception=perc, capture=lambda: {})
    with skill_overrides.applied(OVERRIDES):
        out = exec_graph.run(pg.graph_v2(), ex.handlers(), {})
    assert out["result"] == "success" and "recover_drop:retry" in outcomes(ex)
    assert np.linalg.norm(calls[2] - np.asarray(C.TASK_HOME_POSES[ENV_ID]["right_eef_pos"], float)) < 0.05


def test_a_lost_bag_keeps_the_look_that_did_not_find_it():
    out, ex = run_v2(FlungBackend(), faults={"drop": {"after_hold_steps": 5}})
    assert ex.events[-1]["outcome"] == "lost" and "look" in ex.events[-1]


def run_v2(backend, faults=None):
    perc = FakePerception(backend)
    ex = pg.PackingGraph(backend, planner, FLOW, None, open_hand=RELEASE, grasp_pattern="m2_qlatch_pinch",
                         faults=faults, perception=perc, capture=lambda: {})
    with skill_overrides.applied(OVERRIDES):
        out = exec_graph.run(pg.graph_v2(), ex.handlers(), {})
    return out, ex


NOMINAL_V2 = ["plan:planned", "pick:lifted", "hold_check:held", "carry:carried", "place:released", "home:done",
              "tray_gate:in_tray"]


def test_graph_v2_is_deployable_and_valid():
    g = pg.graph_v2()
    assert exec_graph.check_graph(g) == [] and g["deployable"] and not any(e["gt"] for e in g["edges"])
    assert not any(c.endswith("_gt.v0") for n in g["nodes"] for c in n["component"])


def test_graph_for_keeps_the_qlatch_graphs_and_swaps_only_the_skills_per_pouch():
    assert pg.graph_for("m2_qlatch", 1) == pg.graph_v1() and pg.graph_for("m2_qlatch", 2) == pg.graph_v2()
    for pouch in ("sata_cable", "tie_bag"):
        pick, place = pg.POUCH_SKILLS[pouch]
        for v, base in ((1, pg.graph_v1()), (2, pg.graph_v2(relook=True))):
            g = pg.graph_for(pouch, v)
            assert g["id"] == f"graph.collect.packing.{pouch}.v{v}" and exec_graph.check_graph(g) == []
            assert g["edges"] == base["edges"] and g["deployable"] == base["deployable"]
            swap = {pg.PICK: pick, pg.PLACE: place, pg.POSE_PERC: pg.POSE_PERC_V2 if v == 2 else pg.POSE_PERC}
            assert [[swap.get(c, c) for c in n["component"]] for n in base["nodes"]] == \
                [n["component"] for n in g["nodes"]]


def test_graph_v4_changes_only_the_pick_of_v3():
    for pouch, pick in pg.FIRM_PICKS.items():
        old, new = pg.graph_for(pouch, 3), pg.graph_for(pouch, 4)
        assert new["id"].endswith(".v4") and exec_graph.check_graph(new) == [] and new["edges"] == old["edges"]
        swap = {pg.POUCH_SKILLS[pouch][0]: pick}
        assert [[swap.get(c, c) for c in n["component"]] for n in old["nodes"]] == [n["component"] for n in new["nodes"]]
        assert old["nodes"] != new["nodes"] and pg.uses_wrist(new)
    with pytest.raises(ValueError, match="no graph v4 for m2_qlatch"):
        pg.graph_for("m2_qlatch", 4)


def test_relook_adds_only_the_lost_first_look_branch():
    a, b = pg.graph_v2(), pg.graph_v2(relook=True)
    assert exec_graph.check_graph(b) == [] and b["deployable"]
    assert [n for n in b["nodes"] if n["id"] != "relook"] == a["nodes"]
    added = [e for e in b["edges"] if e not in a["edges"]]
    removed = [e for e in a["edges"] if e not in b["edges"]]
    assert removed == [pg._e("plan", "lost", "end_lost")]
    assert added == [pg._e("plan", "lost", "relook"), pg._e("relook", "planned", "pick"),
                     pg._e("relook", "lost", "end_lost")]


class HiddenFirstLook(FakePerception):
    """The resting hand covers the bag at the first look only (S7 tie bag 3701)."""

    def plan_poses(self, cap, first=False):
        if self.looks == 0:
            self.looks += 1
            return None, {}
        return super().plan_poses(cap, first)


def test_relook_goes_home_and_plans_from_a_second_look():
    b = ToyBackend()
    perc = HiddenFirstLook(b)
    ex = pg.PackingGraph(b, planner, FLOW, None, open_hand=RELEASE, grasp_pattern="m2_qlatch_pinch",
                         faults={"place_shift": [0.0, -0.15, 0.0]}, perception=perc, capture=lambda: {})
    with skill_overrides.applied(OVERRIDES):
        out = exec_graph.run(pg.graph_v2(relook=True), ex.handlers(), {})
    assert out["result"] == "success"
    assert outcomes(ex)[:3] == ["plan:lost", "relook:planned", "pick:lifted"]
    assert [p["reason"] for p in ex.plans[:2]] == ["retreat to look", "start"]
    assert ex.plans[1]["faults"] == {"place_shift": [0.0, -0.15, 0.0]}  # still the first pick plan
    home = C.TASK_HOME_POSES[ENV_ID]["right_eef_pos"]
    start = ex.plans[1]["waypoints"][0]["right_eef"][:3]
    assert np.linalg.norm(np.asarray(start) - np.asarray(home)) < 1e-6
    b2 = ToyBackend()
    perc2 = HiddenFirstLook(b2)
    perc2.plan_poses = lambda cap, first=False: (None, {})  # never seen: one relook, then lost
    ex2 = pg.PackingGraph(b2, planner, FLOW, None, open_hand=RELEASE, grasp_pattern="m2_qlatch_pinch",
                          perception=perc2, capture=lambda: {})
    with skill_overrides.applied(OVERRIDES):
        out2 = exec_graph.run(pg.graph_v2(relook=True), ex2.handlers(), {})
    assert out2["end"] == "end_lost" and outcomes(ex2) == ["plan:lost", "relook:lost"]


def test_v2_nominal_plans_on_the_perceived_pose_and_checks_from_home():
    b = ToyBackend()
    out, ex = run_v2(b)
    assert out["result"] == "success" and outcomes(ex) == NOMINAL_V2
    assert "perceived" in ex.plans[0] and "_diag" in ex.events[0]


def test_v2_missed_pinch_and_place_miss_recover():
    out, ex = run_v2(ToyBackend(pinches=(False, True)))
    assert out["result"] == "success" and outcomes(ex)[2:4] == ["hold_check:missed", "regrasp:retry"]
    out, ex = run_v2(ToyBackend(), faults={"place_shift": [0.0, -0.15, 0.0]})
    assert out["result"] == "success"
    assert outcomes(ex)[4:8] == ["place:released", "home:done", "tray_gate:outside", "repick:retry"]


def test_v2_drop_is_seen_lying_and_repicked_or_lost():
    out, ex = run_v2(ToyBackend(), faults={"drop": {"after_hold_steps": 5}})
    assert out["result"] == "success" and "carry:dropped" in outcomes(ex) and "recover_drop:retry" in outcomes(ex)
    out, ex = run_v2(FlungBackend(), faults={"drop": {"after_hold_steps": 5}})
    assert out["end"] == "end_lost"


def test_look_clear_retreats_home_before_a_replan():
    b = ToyBackend(pinches=(False, True))
    ex = pg.PackingGraph(b, planner, FLOW, None, open_hand=RELEASE, grasp_pattern="m2_qlatch_pinch", look_clear=True)
    with skill_overrides.applied(OVERRIDES):
        out = exec_graph.run(pg.graph_v1(), ex.handlers(), {})
    assert out["result"] == "success"
    reasons = [p["reason"] for p in ex.plans]
    assert reasons[:3] == ["start", "retreat to look", "missed"]
    assert ex.plans[1]["prefix_open"] and not ex.plans[2]["prefix_open"]  # opened during the retreat
    home = C.TASK_HOME_POSES[ENV_ID]["right_eef_pos"]
    start = ex.plans[2]["waypoints"][0]["right_eef"][:3]
    assert np.linalg.norm(np.asarray(start) - np.asarray(home)) < 1e-6  # looked and re-planned from the rest pose
