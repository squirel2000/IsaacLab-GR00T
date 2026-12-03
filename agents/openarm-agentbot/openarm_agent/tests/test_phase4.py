"""Offline tests for Phase 4: lift-and-shake and 6-DoF perturbation verifiers, recovery library, live-perception calibration."""

import importlib

import numpy as np
import pytest

T = importlib.import_module("test_robo_api")  # installs the stubs and provides FakeBackend
grasp_verify = importlib.import_module("openarm_agent.verify.grasp_verify")
RL = importlib.import_module("openarm_agent.recovery.library")
repair = importlib.import_module("openarm_agent.recovery.repair")
live_perception = importlib.import_module("openarm_agent.perception.live")
SUBTASKS = {"PICK_AND_PLACE_MUG": T.LEFT_MUG_FLOW, "POUR_BOTTLE": ["right_bottle_pick"]}


class CarryingBackend(T.FakeBackend):
    """The mug rides with the left hand at a fixed offset (a firm grasp), or stays put (slip=True)."""

    def __init__(self, slip=False):
        super().__init__()
        self.slip = slip
        self.offset = self.state["mug"][:3] - self.state["left_eef"][:3]

    def step(self, action):
        obs = super().step(action)
        if not self.slip:
            self.state["mug"][:3] = self.state["left_eef"][:3] + self.offset
            self.obs = obs = self._make_obs()
        return obs


@pytest.fixture
def log(tmp_path):
    log = T.run_log.RunLog(tmp_path / "run", meta={"phase": "test"}, caps=T.run_log.Caps(max_cells=4))
    log.begin_episode(3)
    yield log
    log.close()


def test_shake_passes_when_the_mug_follows_the_hand(log):
    api = T.robo_api.RoboAPI(CarryingBackend(), log, task=T.TASK)
    api.backend.state["mug"][2] += 0.03  # already lifted by the pick
    r = grasp_verify.lift_and_shake(api)
    assert r["passed"] and r["drift_m"] < 1e-6 and r["rise_m"] >= grasp_verify.MIN_RISE_M
    assert api.player.steps_per_movement_segment == T.robo_api.TRAJECTORY_PLAYER_CONFIG["steps_per_movement_segment"]


def test_shake_fails_when_the_mug_stays_behind(log):
    api = T.robo_api.RoboAPI(CarryingBackend(slip=True), log, task=T.TASK)
    r = grasp_verify.lift_and_shake(api)
    assert not r["passed"] and r["drift_m"] > grasp_verify.MAX_DRIFT_M


class RigidBackend(T.FakeBackend):
    """The mug keeps its full pose in the hand frame (a firm grasp); drop_deg: it falls to the table once the hand
    turns more than drop_deg from where the grasp started."""

    def __init__(self, drop_deg=None):
        super().__init__()
        self.drop_deg = drop_deg
        self.q0 = self.state["left_eef"][3:].copy()
        self.rel = grasp_verify.relative_pose(self.state["left_eef"][:3], self.q0, self.state["mug"][:3],
                                              self.state["mug"][3:])
        self.dropped = False

    def step(self, action):
        super().step(action)
        hand = self.state["left_eef"]
        turned = np.degrees((grasp_verify._rot(self.q0).inv() * grasp_verify._rot(hand[3:])).magnitude())
        if self.drop_deg is not None and turned > self.drop_deg:
            self.dropped = True
        if self.dropped:
            self.state["mug"][2] = 0.61
        else:
            r_hand = grasp_verify._rot(hand[3:])
            self.state["mug"][:3] = hand[:3] + r_hand.apply(self.rel[0])
            self.state["mug"][3:] = grasp_verify._quat(r_hand * self.rel[1])
        self.obs = self._make_obs()
        return self.obs


def test_perturbed_target_rotates_about_the_hand():
    q = grasp_verify._quat(grasp_verify.Rotation.from_euler("x", 30, degrees=True))
    t = grasp_verify.perturbed_target([0.1, 0.2, 0.9], q, "yaw", 10.0)
    np.testing.assert_allclose(t["pos"], [0.1, 0.2, 0.9])
    turn = (grasp_verify._rot(q).inv() * grasp_verify._rot(t["quat"])).magnitude()
    assert abs(np.degrees(turn) - 10.0) < 1e-6
    np.testing.assert_allclose(grasp_verify.perturbed_target([0.1, 0.2, 0.9], q, "x", -0.03)["pos"], [0.07, 0.2, 0.9])


def test_perturb_test_passes_a_firm_grasp_on_all_axes(log):
    api = T.robo_api.RoboAPI(RigidBackend(), log, task=T.TASK)
    r = grasp_verify.perturb_test(api)
    assert r["passed"] and r["failed_axis"] is None and set(r["per_axis"]) == set(grasp_verify.PERTURB_AXES)
    assert r["drift_mm"] < 1e-3 and r["drift_deg"] < 1e-3 and r["rise_m"] >= grasp_verify.PERTURB_LIFT_M - 1e-6
    assert api.player.steps_per_movement_segment == T.robo_api.TRAJECTORY_PLAYER_CONFIG["steps_per_movement_segment"]


def test_perturb_test_names_the_axis_that_drops_the_mug(log):
    api = T.robo_api.RoboAPI(RigidBackend(drop_deg=5.0), log, task=T.TASK)
    r = grasp_verify.perturb_test(api)
    assert not r["passed"] and r["failed_axis"] == "roll" and list(r["per_axis"]) == ["y", "x", "roll"]


def test_perturb_test_fails_a_slipping_grasp_at_the_first_axis(log):
    api = T.robo_api.RoboAPI(CarryingBackend(slip=True), log, task=T.TASK)
    r = grasp_verify.perturb_test(api, axes=("y", "x"))
    assert not r["passed"] and r["failed_axis"] == "y"


def status(**kw):
    base = {"mug_placed": False, "task_done": False, "mug_dz_cm": 0.0, "mug_tilt_deg": 1.0, "bottle_dz_cm": 0.0,
            "bottle_tilt_deg": 0.5, "holding_mug": False}
    return {**base, **kw}


@pytest.mark.parametrize("st, est, expected", [
    (status(bottle_tilt_deg=90.0), None, "bottle_knocked"),
    (status(bottle_dz_cm=-60.0), None, "bottle_knocked"),
    (status(mug_tilt_deg=91.0), None, "mug_tipped"),
    (status(holding_mug=True), None, "mug_held"),
    (status(mug_placed=True), None, "pour_failed"),
    (status(), {"mug_xy_m": [0.30, 0.02], "mat_xy_m": [0.30, 0.0]}, "mug_near_mat"),
    (status(), {"mug_xy_m": [0.30, 0.20], "mat_xy_m": [0.30, 0.0]}, "mug_on_table"),
    (status(), None, "unknown"),
])
def test_classify(st, est, expected):
    assert RL.classify(st, est) == expected


def test_library_candidate_verify_admit_and_lookup(tmp_path):
    lib = RL.Library(tmp_path / "lib.json")
    rec = RL.parse_record('ok\n```json\n{"trigger": "mug_near_mat", "steps": [["estimate", {}], ["skill_pick", {}], '
                          '["skill_place", {"dx": 0.0}]], "note": "re-grasp"}\n```')
    sk = lib.add(rec, "learn:1")
    assert sk["status"] == "candidate" and lib.lookup("mug_near_mat") is None
    lib.judge(sk["id"], [True] * 18 + [False] * 2, list(range(20)))
    assert RL.Library(tmp_path / "lib.json").lookup("mug_near_mat")["id"] == "recover.mug_near_mat.v1"
    sk2 = lib.add(rec, "learn:2")
    lib.judge(sk2["id"], [True] * 8 + [False] * 2, list(range(10)))
    assert sk2["status"] == "rejected" and lib.lookup("mug_near_mat")["version"] == 1


def test_records_with_unknown_tools_or_triggers_are_refused():
    with pytest.raises(ValueError):
        RL.validate_record({"trigger": "mug_near_mat", "steps": [["api._api", {}]]})
    with pytest.raises(ValueError):
        RL.validate_record({"trigger": "made_up", "steps": [["estimate", {}]]})
    with pytest.raises(ValueError):
        RL.validate_record({"trigger": "mug_near_mat", "steps": []})


def test_abort_admitted_after_two_independent_give_ups(tmp_path):
    lib = RL.Library(tmp_path / "lib.json")
    assert lib.record_abort("bottle_knocked", "run:6")["status"] == "candidate"
    assert lib.record_abort("bottle_knocked", "run:6")["status"] == "candidate"  # same episode twice
    assert lib.record_abort("bottle_knocked", "run:15")["status"] == "admitted"


class RecordingTools:
    def __init__(self, fail_on=None):
        self.trace, self.fail_on = [], fail_on

    def call(self, name, **kwargs):
        self.trace.append([name, kwargs])
        if name == self.fail_on:
            raise RuntimeError("not holding the mug")
        return {"passed": name != "shake_check"}


def test_execute_runs_steps_and_stops_on_errors():
    skill = {"id": "s", "kind": "program", "steps": [["estimate", {}], ["skill_pick", {"dz": 0.01}], ["skill_place", {}]]}
    tools = RecordingTools()
    assert RL.execute(skill, tools)["stop"] == "skill_done" and tools.trace[1] == ["skill_pick", {"dz": 0.01}]
    assert RL.execute(skill, RecordingTools(fail_on="skill_place"))["stop"] == "skill_error"
    assert RL.execute({"id": "a", "kind": "abort", "steps": []}, RecordingTools())["stop"] == "skill_abort"
    shaky = {"id": "s", "kind": "program", "steps": [["skill_pick", {}], ["shake_check", {}], ["skill_place", {}]]}
    tools = RecordingTools()
    assert RL.execute(shaky, tools)["stop"] == "skill_error" and len(tools.trace) == 2


def test_repair_tools_record_calls_and_use_live_perception(log):
    api = T.robo_api.RoboAPI(T.FakeBackend(), log, task=T.TASK)
    data = api._obs_data()
    seen = {"mug": {"pos": data["mug_pos"] + [0.002, 0, 0], "quat": data["mug_quat"]}, "mat": None,
            "_err": {"mug": {"xy_mm": 2.0}}}
    tools = repair.RepairTools(api, SUBTASKS, None, None, 50, None, perceive=lambda: seen)
    out = repair.ToolView(tools).estimate()
    assert "not_found" not in out and abs(out["mug_xy_m"][0] - (data["mug_pos"][0] + 0.002)) < 1e-4
    assert tools.trace == [["estimate", {}]] and tools.perception_err == [{"mug": {"xy_mm": 2.0}}]


def test_calibration_bias_and_handle_offset():
    rows = [{"object": "mug", "est_xy": [0.302, 0.201], "gt_xy": [0.300, 0.200], "handle_yaw_deg": 95.0, "gt_yaw_deg": 5.0},
            {"object": "mug", "est_xy": [0.502, 0.101], "gt_xy": [0.500, 0.100], "handle_yaw_deg": -95.0, "gt_yaw_deg": 175.0},
            {"object": "mug_mat", "est_xy": [0.3, -0.001], "gt_xy": [0.3, 0.0]}]
    cal = live_perception.calibrate(rows)
    np.testing.assert_allclose(cal["mug"]["bias_xy_m"], [0.002, 0.001], atol=1e-9)
    assert abs(cal["mug"]["handle_offset_deg"] - 90.0) < 1e-6
    np.testing.assert_allclose(cal["mug_mat"]["bias_xy_m"], [0.0, -0.001], atol=1e-9)


def test_skill_pick_finishes_a_short_lift(log):
    """A grasp whose DR leave move lifted the mug only 1.5 cm is topped up to 3 cm and counts as holding."""
    api = T.robo_api.RoboAPI(CarryingBackend(), log, task=T.TASK)
    tools = repair.RepairTools(api, SUBTASKS, None, None, 50, None)

    def short_pick(flow, **kw):  # stand-in for the pick skill: the hand (and the mug in it) rise 1.5 cm
        pose = api.hand_pose("left")
        api.move_hand("left", {"pos": pose["pos"] + [0.0, 0.0, 0.015], "quat": pose["quat"]})
    api.run_skills = short_pick
    z0 = api.check_quiet()["mug_dz_m"]
    tools.skill_pick()
    assert abs(api.check_quiet()["mug_dz_m"] - z0 - repair.PICK_LIFT_M) < 1e-6 and tools._holding


def test_code_skill_is_guarded_and_runs_through_the_tool_view(log):
    with pytest.raises(ValueError):
        RL.validate_record({"trigger": "mug_near_mat", "kind": "code", "code": "getattr(api, 'check')()"})
    rec = RL.validate_record({"trigger": "mug_near_mat", "kind": "code",
                              "code": "s = api.estimate()\nif not s['holding_mug']:\n    print('ok', s['mug_placed'])"})
    api = T.robo_api.RoboAPI(T.FakeBackend(), log, task=T.TASK)
    tools = repair.RepairTools(api, SUBTASKS, None, None, 50, None)
    out = RL.execute({"id": "c", **rec}, tools)
    assert out["stop"] == "skill_done" and "ok False" in out["output"] and tools.trace == [["estimate", {}]]
    bad = RL.execute({"id": "c", "kind": "code", "code": "api.pour()"}, tools)
    assert bad["stop"] == "skill_error" and "not placed" in bad["error"]


def test_parse_record_handles_code_with_braces_and_fences():
    text = 'Here:\n```json\n{"trigger": "mug_on_table", "kind": "code", "code": "s = {\\"a\\": 1}\\nprint(s)"}\n```\nThat is all.'
    rec = RL.parse_record(text)
    assert rec["kind"] == "code" and "print(s)" in rec["code"]


def test_save_keeps_records_added_by_another_process(tmp_path):
    path = tmp_path / "lib.json"
    a, b = RL.Library(path), RL.Library(path)
    a.add({"trigger": "mug_near_mat", "steps": [["estimate", {}]]}, "proc-a")
    b.record_abort("bottle_knocked", "proc-b")  # b loaded before a's add
    ids = {s["id"] for s in RL.Library(path).skills}
    assert ids == {"recover.mug_near_mat.v1", "recover.bottle_knocked.v1"}


def test_release_lifts_once_and_skill_pick_starts_from_where_the_hand_is(log):
    """P4b: no stacked lifts before a re-pick (harness release, then the agent's release, then the pick approach)."""
    api = T.robo_api.RoboAPI(CarryingBackend(slip=True), log, task=T.TASK)
    tools = repair.RepairTools(api, SUBTASKS, None, None, 50, None)
    z0 = api.hand_pose("left")["measured_pos"][2]
    tools.call("release", lift_m=0.03, back_m=0.08)
    p1 = api.hand_pose("left")["measured_pos"]
    assert abs(p1[2] - z0 - 0.03) < 1e-6 and p1[0] < 0.05 and p1[1] > 0.25
    out = tools.call("release")
    assert out["note"] == "hand already open"
    np.testing.assert_allclose(api.hand_pose("left")["measured_pos"], p1)
    starts = []
    api.run_skills = lambda flow, **kw: starts.append(api.hand_pose("left")["measured_pos"].copy())
    tools.skill_pick()
    np.testing.assert_allclose(starts[0], p1)  # the pick skill starts where the release left the hand


def test_shake_check_no_longer_moves_the_hand(log):
    api = T.robo_api.RoboAPI(CarryingBackend(), log, task=T.TASK)
    tools = repair.RepairTools(api, SUBTASKS, None, None, 50, None)
    tools._holding = True
    n = len(api.backend.actions)
    out = tools.call("shake_check")
    assert out["passed"] and out["skipped"] and len(api.backend.actions) == n


def test_skill_pick_uses_the_grasp_residual_when_given(log):
    """R3: with a ResidualGrasp the pick goes through it (same skill, same nudged estimate), not run_skills."""
    api = T.robo_api.RoboAPI(CarryingBackend(), log, task=T.TASK)
    calls = []

    class Residual:
        def run(self, api_, skill, mug_pose, pose_offsets=None):
            calls.append((skill, np.asarray(mug_pose["pos"]).copy(), pose_offsets))

    tools = repair.RepairTools(api, SUBTASKS, None, {"pick": "h"}, 50, None, grasp_residual=Residual())
    api.run_skills = lambda flow, **kw: pytest.fail("run_skills must not play the pick")
    est = np.asarray(tools._est["mug"]["pos"]).copy()
    tools.skill_pick(dx=0.01)
    assert calls[0][0] == SUBTASKS["PICK_AND_PLACE_MUG"][0] and calls[0][2] == {"pick": "h"}
    np.testing.assert_allclose(calls[0][1], est + [0.01, 0, 0])


def test_skill_place_compensates_the_residual_in_hand_offset(log):
    """R3: after a residual pick, the place target moves back by the hand-rotated in-hand offset; not otherwise."""
    from scipy.spatial.transform import Rotation

    api = T.robo_api.RoboAPI(CarryingBackend(), log, task=T.TASK)

    class Residual:
        in_hand_offset_m = np.array([-0.0086, 0.0037, 0.0074])

        def run(self, api_, skill, mug_pose, pose_offsets=None):
            pass

    targets = []
    api.run_skills = lambda flow, **kw: targets.append(np.asarray(kw["object_poses"]["mat"]["pos"], float).copy())
    tools = repair.RepairTools(api, SUBTASKS, None, None, 50, None, grasp_residual=Residual())
    mat = np.asarray(tools._est["mat"]["pos"], float).copy()
    tools._holding = True
    tools.skill_place()
    np.testing.assert_allclose(targets[-1], mat)  # no residual pick yet: unchanged
    tools.skill_pick()
    tools._holding = True
    tools.skill_place()
    q = np.asarray(api._obs_data()["left_eef_quat"], float)
    want = mat - Rotation.from_quat(q[[1, 2, 3, 0]]).apply(Residual.in_hand_offset_m)
    np.testing.assert_allclose(targets[-1], want, atol=1e-12)


def test_skill_place_default_preserves_open_calls(log):
    api = T.robo_api.RoboAPI(CarryingBackend(), log, task=T.TASK)
    calls = []
    api.run_skills = lambda flow, **kw: calls.append((flow, kw))
    tools = repair.RepairTools(api, SUBTASKS, None, {"place": "h"}, 50, None,
                               perceive=lambda: pytest.fail("open placement must not perceive"))
    tools._holding = True
    mat = tools._est["mat"]["pos"].copy()
    out = tools.skill_place(dx=0.01, dy=-0.02, dz=0.1)
    assert len(calls) == 1
    flow, kw = calls[0]
    assert flow == [T.LEFT_MUG_FLOW[1]]
    assert kw["continuation"] is True and kw["pose_offsets"] == {"place": "h"}
    np.testing.assert_allclose(kw["object_poses"]["mat"]["pos"], mat + [0.01, -0.02, 0.03])
    assert out == tools.check() and tools.used == ["skill_place"] and tools.place_feedback == []


@pytest.mark.parametrize("error_m", [0.012, 0.005, 0.08])
@pytest.mark.parametrize("residual", [False, True])
def test_measure_place_retries_once_with_compensated_clipped_target(log, error_m, residual):
    api = T.robo_api.RoboAPI(CarryingBackend(), log, task=T.TASK)
    calls, seen = [], []

    def pick():
        calls.append(("pick", None))
        api.backend.state["mug"][2] += 0.03
        api.backend.obs = api.backend._make_obs()

    class Residual:
        in_hand_offset_m = np.array([0.002, -0.003, 0.001])

        def run(self, api_, skill, mug_pose, pose_offsets=None):
            np.testing.assert_allclose(mug_pose["pos"][:2], mat[:2] + [error_m, 0])
            pick()

    def run(flow, **kw):
        if flow == [T.LEFT_MUG_FLOW[0]]:
            pick()
        else:
            calls.append(("place", kw["object_poses"]["mat"]["pos"].copy()))
            api.set_grasp_state("left", None)

    def perceive():
        err = error_m if not seen else 0.002
        seen.append(err)
        return {"mug": {"pos": mat + [err, 0, 0], "quat": [1, 0, 0, 0]},
                "mat": {"pos": mat + [1, 1, 0]}, "_err": err}

    api.run_skills = run
    tools = repair.RepairTools(api, SUBTASKS, None, None, 50, None, perceive=perceive,
                               grasp_residual=Residual() if residual else None, place_mode="measure")
    mat = tools._est["mat"]["pos"].copy()
    tools._holding = True
    tools._residual_held = residual
    # An internal retry must work even after the agent has exhausted its separate pick budget.
    tools.used = ["skill_pick"] * repair.MAX_TOOL_CALLS
    compensation = tools._place_compensation() if residual else np.zeros(3)
    out = tools.skill_place()
    retry = error_m > repair.PLACE_RETRY_M
    assert [c[0] for c in calls] == (["place", "pick", "place"] if retry else ["place"])
    np.testing.assert_allclose(calls[0][1], mat - compensation)
    if retry:
        np.testing.assert_allclose(calls[-1][1], mat - [min(error_m, repair.MAX_NUDGE_M), 0, 0] - compensation)
    np.testing.assert_allclose(tools._est["mat"]["pos"], mat)
    assert tools.perception_err == seen and len(seen) == (2 if retry else 1)
    feedback = tools.place_feedback[0]
    assert feedback["retried"] is retry
    np.testing.assert_allclose(feedback["initial_err_mm"], [error_m * 1000, 0], atol=1e-10)
    np.testing.assert_allclose(feedback["final_err_mm"], [2 if retry else 5, 0], atol=1e-10)
    assert all(out[k] == v for k, v in feedback.items())
    assert tools.used == ["skill_pick"] * repair.MAX_TOOL_CALLS + ["skill_place"]


@pytest.mark.parametrize("skip", ["no_perception", "not_found", "tipped"])
def test_measure_place_skips_unavailable_or_tipped_feedback(log, skip):
    api = T.robo_api.RoboAPI(CarryingBackend(), log, task=T.TASK)
    calls = []
    api.run_skills = lambda flow, **kw: calls.append(flow)

    def perceive():
        assert skip == "not_found", "must not perceive a tipped mug"
        return {"mug": None, "_err": "missing"}

    tools = repair.RepairTools(api, SUBTASKS, None, None, 50, None, place_mode="measure",
                               perceive=None if skip == "no_perception" else perceive)
    if skip == "tipped":
        check = api.check_quiet
        api.check_quiet = lambda: {**check(), "mug_tilt_deg": repair.UPRIGHT_MAX_TILT_DEG + 1}
    tools._holding = True
    out = tools.skill_place()
    assert calls == [[T.LEFT_MUG_FLOW[1]]]
    assert tools.place_feedback == [{"initial_err_mm": None, "retried": False, "final_err_mm": None}]
    assert out["retried"] is False
    assert tools.perception_err == (["missing"] if skip == "not_found" else [])


def test_vla_place_approaches_then_acts_then_opens_without_other_budgets(log):
    api = T.robo_api.RoboAPI(CarryingBackend(), log, task=T.TASK)
    api.vla = object()
    calls = []
    api.run_skills = lambda *a, **kw: pytest.fail("VLA mode must only play the approach")
    api.run_skill_to_approach = lambda skill, **kw: calls.append(("approach", skill, kw))

    def act(steps, until):
        calls.append(("vla", steps))
        assert until(type("Backend", (), {"subtask_terms": lambda b: {"mug_placed": True}})())
        assert not until(type("Backend", (), {"subtask_terms": lambda b: {"mug_placed": False}})())
        return {"steps": 7, "stopped": True}

    api.vla_act = act
    set_grasp, set_fingers = api.set_grasp_state, api.set_fingers
    api.set_grasp_state = lambda *a: (calls.append(("grasp", *a)), set_grasp(*a))[-1]
    api.set_fingers = lambda *a: (calls.append(("fingers", *a)), set_fingers(*a))[-1]
    tools = repair.RepairTools(api, SUBTASKS, None, {"place": "h"}, 900, None, place_mode="vla")
    tools._holding = True
    tools.used = ["vla_place", "to_place_approach"] * repair.MAX_TOOL_CALLS
    used = tools.used.copy()
    mat = tools._est["mat"]["pos"].copy()
    out = tools.skill_place(dx=0.01)
    assert [c[0] for c in calls] == ["approach", "vla", "grasp", "fingers"]
    assert calls[0][1] == T.LEFT_MUG_FLOW[1]
    assert calls[0][2]["continuation"] is True and calls[0][2]["pose_offsets"] == {"place": "h"}
    np.testing.assert_allclose(calls[0][2]["object_poses"]["mat"]["pos"], mat + [0.01, 0, 0])
    assert calls[1:] == [("vla", 600), ("grasp", "left", None), ("fingers", "left", "open")]
    assert out["vla_steps"] == 7 and out["stopped"] and not out["holding_mug"]
    assert not api.poses["left_grasp_active"] and tools.used == used + ["skill_place"]


def test_vla_place_requires_policy_before_moving(log):
    api = T.robo_api.RoboAPI(CarryingBackend(), log, task=T.TASK)
    api.run_skill_to_approach = lambda *a, **kw: pytest.fail("must validate VLA before moving")
    tools = repair.RepairTools(api, SUBTASKS, None, None, 50, None, place_mode="vla")
    tools._holding = True
    with pytest.raises(RuntimeError, match="requires a VLA policy"):
        tools.skill_place()
    assert tools.used == []


@pytest.mark.parametrize("failed_pick", [False, True])
def test_measure_place_stops_after_failed_pick_or_tipped_second_place(log, failed_pick):
    api = T.robo_api.RoboAPI(CarryingBackend(), log, task=T.TASK)
    calls, perceptions = [], []
    check = api.check_quiet

    def run(flow, **kw):
        calls.append(flow)
        if flow == [T.LEFT_MUG_FLOW[0]] and not failed_pick:
            api.backend.state["mug"][2] += 0.03
            api.backend.obs = api.backend._make_obs()
        if len(calls) == 3:
            api.check_quiet = lambda: {**check(), "mug_tilt_deg": 90}

    def perceive():
        perceptions.append(True)
        return {"mug": {"pos": mat + [0.012, 0, 0], "quat": [1, 0, 0, 0]}}

    api.run_skills = run
    tools = repair.RepairTools(api, SUBTASKS, None, None, 50, None, place_mode="measure", perceive=perceive)
    mat = tools._est["mat"]["pos"].copy()
    tools._holding = True
    out = tools.skill_place()
    assert calls == [[T.LEFT_MUG_FLOW[1]], [T.LEFT_MUG_FLOW[0]]] + ([] if failed_pick else [[T.LEFT_MUG_FLOW[1]]])
    assert len(perceptions) == (2 if failed_pick else 1)
    assert out["retried"] and tools.used == ["skill_place"]
    assert (out["final_err_mm"] is None) is (not failed_pick)


def test_recovery_logs_truth_distance_outside_robot_status(log, tmp_path):
    """Extract only the function under test: importing runner would launch Isaac Sim."""
    import ast
    from pathlib import Path
    from types import SimpleNamespace

    source = ast.parse((Path(repair.__file__).resolve().parents[1] / "runtime" / "runner.py").read_text())
    funcs = [n for n in source.body if isinstance(n, ast.FunctionDef) and n.name in ("make_tools", "run_recovery")]
    namespace = {"np": np, "args_cli": SimpleNamespace(vla_segment_steps=50, place_mode="measure", repair=False),
                 "without_approach_offsets": lambda offsets: offsets, "grasp_residual": lambda: None}
    exec(compile(ast.Module(body=funcs, type_ignores=[]), "runtime/runner.py", "exec"), namespace)
    api = T.robo_api.RoboAPI(CarryingBackend(), log, task=T.TASK)
    api.backend.state["mug"][:2] = api.backend.state["mug_mat"][:2] + [0.01234, 0.00567]
    api.backend.obs = api.backend._make_obs()
    data = api._obs_data()  # actual trajectory-player extraction provides these keys
    _, _, _, outcome = namespace["run_recovery"](api, log, SUBTASKS, None, None, "failed", {}, tmp_path)
    expected = round(float(np.linalg.norm(data["mug_pos"][:2] - data["mat_pos"][:2])) * 1000, 1)
    assert outcome["mug_mat_xy_mm"] == expected == 13.6
    assert outcome["place_feedback"] == []
    assert "mug_mat_xy_mm" not in outcome["final"] and "place_feedback" not in outcome["final"]


def test_measure_place_does_not_retry_a_placed_mug(log):
    """12 mm off but already within the env's placed tolerance: keep the success, no re-pick."""
    api = T.robo_api.RoboAPI(CarryingBackend(), log, task=T.TASK)
    calls = []
    api.run_skills = lambda flow, **kw: calls.append(flow)
    quiet = api.check_quiet

    def placed():
        c = quiet()
        return {**c, "subtask": {**c["subtask"], "mug_placed": True}}

    api.check_quiet = placed
    tools = repair.RepairTools(api, SUBTASKS, None, None, 50, None, place_mode="measure",
                               perceive=lambda: {"mug": {"pos": mat + [0.012, 0, 0], "quat": [1, 0, 0, 0]}, "_err": 0})
    mat = tools._est["mat"]["pos"].copy()
    tools._holding = True
    tools.skill_place()
    assert calls == [[T.LEFT_MUG_FLOW[1]]]
    assert tools.place_feedback[0]["retried"] is False


def test_measure_place_uses_position_only_estimate_and_repicks_there(log):
    """Handle turned away after the place: no full pose, but the centre ("_xy") still drives one retry."""
    api = T.robo_api.RoboAPI(CarryingBackend(), log, task=T.TASK)
    calls, picks = [], []

    def run(flow, **kw):
        if flow == [T.LEFT_MUG_FLOW[0]]:
            picks.append(np.asarray(kw["object_poses"]["mug"]["pos"], float).copy())
            api.backend.state["mug"][2] += 0.03
            api.backend.obs = api.backend._make_obs()
        else:
            calls.append(np.asarray(kw["object_poses"]["mat"]["pos"], float).copy())
            api.set_grasp_state("left", None)

    seen = []

    def perceive():
        err = 0.012 if not seen else 0.003
        seen.append(err)
        return {"mug": None, "_xy": {"mug": mat[:2] + [err, 0]}, "_err": {}}

    api.run_skills = run
    tools = repair.RepairTools(api, SUBTASKS, None, None, 50, None, perceive=perceive, place_mode="measure")
    mat = tools._est["mat"]["pos"].copy()
    tools._holding = True
    tools.skill_place()
    fb = tools.place_feedback[0]
    assert fb["retried"] is True and len(calls) == 2 and len(picks) == 1
    np.testing.assert_allclose(picks[0][:2], mat[:2] + [0.012, 0])  # re-picked where the mug was seen
    np.testing.assert_allclose(calls[1], mat - [0.012, 0, 0])
    np.testing.assert_allclose(fb["final_err_mm"], [3, 0], atol=1e-9)
