"""Offline tests for the robo API (no Isaac Sim). Run from engines/sim/IsaacLab:

    conda run -n env_isaaclab python -m pytest -q /home/asus/Gits/IsaacLab-GR00T/agents/openarm-agentbot/openarm_agent/tests
"""

import importlib
import json
import sys
import types
from pathlib import Path

import numpy as np
import pytest
from scipy.spatial.transform import Rotation

SCRIPTS_ROOT = Path(__file__).resolve().parents[2]
TASK = "Isaac-Pour-Water-OpenArm-DexHand-v0"
LEFT_MUG_FLOW = ["left_mug_pick", "left_mat_mug_place", "left_mug_retract"]
O6_KEYS = ["index_mcp_pitch", "middle_mcp_pitch", "ring_mcp_pitch", "pinky_mcp_pitch", "thumb_cmc_pitch", "thumb_cmc_yaw"]
HAND_JOINT_NAMES = [f"L_{k}" for k in O6_KEYS] + [f"R_{k}" for k in O6_KEYS]


def install_stubs():
    class Settings:
        def get(self, key):
            return "openarm_linkerhand_o6" if key == "/current_env/robot_type" else None

    sys.modules["carb"] = types.SimpleNamespace(settings=types.SimpleNamespace(get_settings=lambda: Settings()))
    sys.modules["termcolor"] = types.SimpleNamespace(colored=lambda text, *args, **kwargs: text)
    if str(SCRIPTS_ROOT) not in sys.path:
        sys.path.insert(0, str(SCRIPTS_ROOT))
    for name in list(sys.modules):
        if name in ("utils", "openarm_agent") or name.startswith(("utils.", "openarm_agent.")):
            del sys.modules[name]


install_stubs()
robo_api = importlib.import_module("openarm_agent.runtime.robo_api")
action_coord = importlib.import_module("openarm_agent.runtime.action_coord")
run_log = importlib.import_module("openarm_agent.runtime.run_log")
C = importlib.import_module("utils.constants")
skills = importlib.import_module("utils.skills")
tp = importlib.import_module("utils.trajectory_player")
generators = importlib.import_module("utils.trajectory_generators")


class ArrayLike:
    def __init__(self, array):
        self.array = np.asarray(array)

    def __getitem__(self, item):
        return ArrayLike(self.array[item])

    def cpu(self):
        return self

    def numpy(self):
        return self.array


def quat_conj(q):
    return np.array([q[0], -q[1], -q[2], -q[3]])


class FakeBackend:
    """Kinematic stand-in: the EEF lands exactly on the command unless z_floor clips it."""

    def __init__(self, z_floor=None):
        self.env = types.SimpleNamespace(
            action_manager=types.SimpleNamespace(
                _terms={"arm_action_cfg": types.SimpleNamespace(cfg=types.SimpleNamespace(hand_joint_names=HAND_JOINT_NAMES))}
            )
        )
        self.z_floor = z_floor
        self.actions = []
        self.terms = {"mug_grasped": False, "mug_placed": False, "bottle_grasped": False, "pouring": False}
        self.state = {
            "left_eef": np.array([0.05, 0.25, 0.75, 1.0, 0.0, 0.0, 0.0]),
            "right_eef": np.array([0.05, -0.25, 0.75, 1.0, 0.0, 0.0, 0.0]),
            "mug": np.array([0.3, 0.20, 0.61, 0.92388, 0.0, 0.0, -0.38268]),
            "mug_mat": np.array([0.3, 0.0, 0.6, 1.0, 0.0, 0.0, 0.0]),
            "bottle": np.array([0.3, -0.18, 0.68, 1.0, 0.0, 0.0, 0.0]),
            "table": np.array([0.0, 0.0, 0.6, 1.0, 0.0, 0.0, 0.0]),
        }
        self.obs = self._make_obs()

    def _make_obs(self):
        s = self.state
        robot = {
            "left_eef_pos": ArrayLike([s["left_eef"][:3]]), "left_eef_quat": ArrayLike([s["left_eef"][3:]]),
            "right_eef_pos": ArrayLike([s["right_eef"][:3]]), "right_eef_quat": ArrayLike([s["right_eef"][3:]]),
            "rgb_image": ArrayLike(np.full((1, 48, 64, 3), 120, dtype=np.uint8)),
            "depth_image": ArrayLike(np.linspace(0.4, 1.2, 48 * 64).reshape(1, 48, 64, 1)),
            "wrist_L_image": ArrayLike(np.zeros((1, 48, 64, 3), dtype=np.uint8)),
            "wrist_R_image": ArrayLike(np.zeros((1, 48, 64, 3), dtype=np.uint8)),
        }
        scene = {
            "drawer_pose": ArrayLike([s["table"]]), "cabinet_pose": ArrayLike([s["table"]]),
            "bottle_pose": ArrayLike([s["bottle"]]), "mug_pose": ArrayLike([s["mug"]]),
            "mug_mat_pose": ArrayLike([s["mug_mat"]]),
        }
        return {"robot_obs": robot, "scene_obs": scene}

    def reset(self, seed=None):
        rng = np.random.default_rng(seed)
        self.state["mug"][:2] = np.array([0.3, 0.20]) + rng.uniform(-0.05, 0.05, 2)
        self.obs = self._make_obs()
        return self.obs

    def step(self, action):
        action = np.asarray(action, dtype=float)
        self.actions.append(action.copy())
        for side, sl, offset in (("left", slice(0, 7), action_coord.LEFT_Q_IN_WORLD), ("right", slice(7, 14), action_coord.RIGHT_Q_IN_WORLD)):
            pos = action[sl][:3].copy()
            if self.z_floor is not None:
                pos[2] = max(pos[2], self.z_floor)
            offset = np.asarray(offset) / np.linalg.norm(offset)
            quat = action_coord.quaternion_multiply(action[sl][3:7], quat_conj(offset))
            self.state[f"{side}_eef"] = np.concatenate([pos, quat / np.linalg.norm(quat)])
        self.obs = self._make_obs()
        return self.obs

    def subtask_terms(self):
        return dict(self.terms)

    def image(self, key):
        return self.obs["robot_obs"][key].numpy()[0]


@pytest.fixture
def api(tmp_path):
    backend = FakeBackend()
    log = run_log.RunLog(tmp_path / "run", meta={"phase": "test"})
    yield robo_api.RoboAPI(backend, log, task=TASK)
    log.close()


def reference_actions(backend, waypoints):
    player = tp.TrajectoryPlayer(backend.env, initial_obs=backend.obs, **robo_api.TRAJECTORY_PLAYER_CONFIG)
    player.set_waypoints(waypoints)
    player.prepare_playback_trajectory(is_continuation=False)
    return [action_coord.adjust_action_coord(a) for a in player.playback_trajectory_actions]


def test_rel_pose_matches_unified_pick_place_skill(api):
    cfg = C.SKILLS["left_mug_pick"]["left"]
    skill = skills.UnifiedPickPlaceSkill(api.backend.obs, "left_mug_pick", C.SKILLS["left_mug_pick"], initial_poses=dict(api.poses))
    expected_pos, expected_quat = skill.poses["left"]["target"]
    target = api.rel_pose("mug", cfg["target"]["pos"], cfg["target"]["euler"])
    np.testing.assert_allclose(target["pos"], expected_pos, atol=1e-9)
    np.testing.assert_allclose(target["quat"], expected_quat, atol=1e-9)


def test_adjust_action_coord_is_quaternion_composition():
    rng = np.random.default_rng(0)
    action = np.concatenate([rng.normal(size=3), Rotation.random(random_state=1).as_quat()[[3, 0, 1, 2]],
                             rng.normal(size=3), Rotation.random(random_state=2).as_quat()[[3, 0, 1, 2]], np.zeros(12)])
    adjusted = action_coord.adjust_action_coord(action)
    for sl, offset in ((slice(3, 7), action_coord.LEFT_Q_IN_WORLD), (slice(10, 14), action_coord.RIGHT_Q_IN_WORLD)):
        expected = Rotation.from_quat(action[sl][[1, 2, 3, 0]]) * Rotation.from_quat(np.asarray(offset)[[1, 2, 3, 0]])
        got = Rotation.from_quat(adjusted[sl][[1, 2, 3, 0]])
        assert (got * expected.inv()).magnitude() < 1e-9
    np.testing.assert_array_equal(adjusted[:3], action[:3])
    np.testing.assert_array_equal(adjusted[14:], action[14:])


def test_move_hand_plays_trajectory_player_actions(api):
    backend = api.backend
    start = dict(api.poses)
    target = api.rel_pose("mug", [-0.10527, 0.04290, 0.18600], [91.74676, 22.33250, -20.60231])
    goal = dict(start, left_eef_pos=target["pos"], left_eef_quat=target["quat"])
    expected = reference_actions(backend, [api._waypoint(start), api._waypoint(goal)])
    result = api.move_hand("left", target)
    assert result["steps"] == len(expected) + api.settle_steps
    for got, want in zip(backend.actions, expected):
        np.testing.assert_allclose(got, want, atol=1e-12)
    for got in backend.actions[len(expected):]:
        np.testing.assert_allclose(got, expected[-1], atol=1e-12)
    assert result["reached"] and result["pos_err_m"] < 1e-6 and result["rot_err_deg"] < 1e-3
    # Right hand held its commanded pose for the whole move.
    for action in backend.actions:
        np.testing.assert_allclose(action[7:10], start["right_eef_pos"], atol=1e-12)


def test_unreachable_target_is_reported(tmp_path):
    backend = FakeBackend(z_floor=0.70)
    log = run_log.RunLog(tmp_path / "run")
    api = robo_api.RoboAPI(backend, log, task=TASK)
    result = api.move_hand("left", {"pos": [0.3, 0.2, 0.62], "quat": [1.0, 0.0, 0.0, 0.0]})
    assert not result["reached"]
    assert result["pos_err_m"] == pytest.approx(0.08, abs=1e-6)
    log.close()


def test_set_fingers_values_match_build_hand_joint_positions(api):
    api.set_fingers("left", [0.89, 0.89, 0.89, 0.89, 0.26, 1.13])
    expected = tp.build_hand_joint_positions(HAND_JOINT_NAMES, True, False, left_grasp="mug_grasp")
    np.testing.assert_allclose(api.backend.actions[-1][14:], expected, atol=1e-12)

    api.set_fingers("right", "can_grasp")
    expected = tp.build_hand_joint_positions(HAND_JOINT_NAMES, True, True, left_grasp="mug_grasp", right_grasp="can_grasp")
    np.testing.assert_allclose(api.backend.actions[-1][14:], expected, atol=1e-12)


def test_set_fingers_five_values_default_thumb_yaw_and_bad_length():
    values = robo_api.finger_values([0.1, 0.2, 0.3, 0.4, 0.5])
    assert values["thumb_cmc_yaw"] == robo_api.DEFAULT_THUMB_YAW
    assert list(values) == O6_KEYS
    with pytest.raises(ValueError):
        robo_api.finger_values([0.1, 0.2])


def test_unknown_pattern_and_side_raise(api):
    with pytest.raises(KeyError):
        api.set_fingers("left", "no_such_pattern")
    with pytest.raises(ValueError):
        api.move_hand("middle", "home")


def test_run_skills_matches_collector_sequence(api):
    backend = api.backend
    waypoints, _ = generators.run_skill_sequence(backend.obs, LEFT_MUG_FLOW, dict(api.poses), TASK)
    expected = reference_actions(backend, waypoints)
    result = api.run_skills(LEFT_MUG_FLOW)
    assert result["waypoints"] == len(waypoints)
    for got, want in zip(backend.actions, expected):
        np.testing.assert_allclose(got, want, atol=1e-12)
    # left_mug_retract is a Pour-Water override: the hand ends at (0.15, 0.25, 0.70).
    np.testing.assert_allclose(api.poses["left_eef_pos"], [0.15, 0.25, 0.70], atol=1e-12)


def test_run_skills_passes_dr_pose_offsets(api):
    zero = {k: np.zeros(3) for k in ("approach_xyz", "approach_rot", "action_xyz", "action_rot", "leave_xyz", "leave_rot")}
    shifted = {**zero, "approach_xyz": np.array([0.01, 0.0, 0.0])}  # pick uses approach/leave offsets only
    offsets = {"pick": shifted, "place": dict(zero)}
    waypoints, _ = generators.run_skill_sequence(api.backend.obs, ["left_mug_pick"], dict(api.poses), TASK, offsets)
    plain, _ = generators.run_skill_sequence(api.backend.obs, ["left_mug_pick"], dict(api.poses), TASK)
    expected = reference_actions(api.backend, waypoints)
    assert not np.allclose(np.array(expected), np.array(reference_actions(api.backend, plain)))
    result = api.run_skills(["left_mug_pick"], pose_offsets=offsets)
    assert result["waypoints"] == len(waypoints)
    for got, want in zip(api.backend.actions, expected):
        np.testing.assert_allclose(got, want, atol=1e-12)


def test_run_skills_targets_estimated_object_poses(api):
    true_mug = api.backend.state["mug"].copy()
    est = {"mug": {"pos": true_mug[:3] + [0.01, -0.005, 0.0], "quat": true_mug[3:]}}
    shifted_obs = {**api.backend.obs, "scene_obs": {**api.backend.obs["scene_obs"],
                                                    "mug_pose": ArrayLike([np.concatenate([est["mug"]["pos"], est["mug"]["quat"]])])}}
    waypoints, _ = generators.run_skill_sequence(shifted_obs, ["left_mug_pick"], dict(api.poses), TASK)
    expected = reference_actions(api.backend, waypoints)
    api.run_skills(["left_mug_pick"], object_poses=est)
    for got, want in zip(api.backend.actions, expected):
        np.testing.assert_allclose(got, want, atol=1e-12)
    np.testing.assert_allclose(api.backend.state["mug"], true_mug)  # the sim object is not moved


def test_run_skill_to_approach_stops_at_the_skill_approach_point(api):
    start = api._waypoint(api.poses)
    skill_wps, _ = generators.run_skill_sequence(api.backend.obs, ["left_mug_pick"], dict(api.poses), TASK,
                                                 include_initial_waypoint=False)
    expected = reference_actions(api.backend, [start, skill_wps[0]])
    api.run_skill_to_approach("left_mug_pick")
    assert len(api.backend.actions) == len(expected)
    for got, want in zip(api.backend.actions, expected):
        np.testing.assert_allclose(got, want, atol=1e-12)
    np.testing.assert_allclose(api.poses["left_eef_pos"], skill_wps[0]["left_eef"][:3])
    assert api.poses["left_grasp_active"] is False  # a pick approaches with the hand open


def test_set_grasp_state_records_hold_and_release(api):
    api.set_grasp_state("left", "mug_grasp")
    assert api.poses["left_grasp_active"] and api.poses["left_grasp_pattern"] == "mug_grasp"
    api.set_grasp_state("left", None)
    assert not api.poses["left_grasp_active"] and api.poses["left_release_pattern"] == "open"


def test_home_target_uses_task_home_pose(api):
    api.move_hand("right", "home")
    np.testing.assert_allclose(api.poses["right_eef_pos"], C.TASK_HOME_POSES[TASK]["right_eef_pos"])


def test_check_reports_subtasks_lift_and_distances(api):
    api.backend.terms["mug_grasped"] = True
    api.backend.state["mug"][2] += 0.05
    api.backend.obs = api.backend._make_obs()
    result = api.check()
    assert result["subtask"]["mug_grasped"] is True
    assert result["mug_lifted"] and result["mug_dz_m"] == pytest.approx(0.05)
    assert not result["bottle_lifted"]
    assert set(result["left_hand_dist_m"]) == {"bottle", "cabinet", "drawer", "mat", "mug"}


def test_pose_source_overrides_ground_truth(api):
    api.pose_source = lambda name: {"pos": [1.0, 2.0, 3.0], "quat": [1.0, 0.0, 0.0, 0.0]}
    pose = api.obj_pose("mug")
    assert pose["source"] == "estimate"
    np.testing.assert_allclose(pose["pos"], [1.0, 2.0, 3.0])


def test_show_saves_rgb_and_depth(api):
    rgb = api.show("head")
    depth = api.show("head_depth")
    assert Path(rgb["path"]).is_file() and Path(depth["path"]).is_file()
    assert depth["shape"] == [48, 64, 3]
    with pytest.raises(ValueError):
        api.show("tail")


def test_episode_logging_calls_tokens_and_video(api):
    log = api.log
    api.reset(seed=3)
    log.cell(1, "api.move_hand('left', api.rel_pose('mug', [-0.1, 0.04, 0.19], [91, 22, -20]))")
    api.move_hand("left", api.rel_pose("mug", [-0.10527, 0.04290, 0.18600], [91.7, 22.3, -20.6]))
    log.llm("model-x", input_tokens=1200, output_tokens=300, cache_read_tokens=800, wall_s=2.5, cell=1)
    api.check()
    record = log.end_episode(False, reason="test")
    log.close()

    run_dir = log.run_dir
    calls = [json.loads(line) for line in (run_dir / "calls.jsonl").read_text().splitlines()]
    api_calls = [c for c in calls if c["kind"] == "api"]
    assert {c["fn"] for c in api_calls} >= {"obj_pose", "move_hand", "check"}
    for c in api_calls:
        assert {"t", "seed", "fn", "args", "result", "wall_s", "sim_steps"} <= set(c)
        assert c["seed"] == 3
    assert any(c["kind"] == "llm" and c["input_tokens"] == 1200 for c in calls)
    assert record["tokens"] == 1500 and record["llm_calls"] == 1 and record["cells"] == 1
    assert record["sim_steps"] > 0 and record["seed"] == 3
    assert "mug" in record["objects"]
    episodes = [json.loads(line) for line in (run_dir / "episodes.jsonl").read_text().splitlines()]
    assert episodes[-1]["reason"] == "test"
    video = run_dir / "videos" / "3.mp4"
    assert video.is_file() and video.stat().st_size > 0
    assert json.loads((run_dir / "run_meta.json").read_text())["caps"]["max_cells"] == 30


def test_budget_exceeded(tmp_path):
    log = run_log.RunLog(tmp_path / "run", caps=run_log.Caps(max_cells=1, max_llm_calls=5, max_tokens=1000))
    log.begin_episode(0)
    assert log.budget_exceeded() is None
    log.llm("m", 900, 200)
    assert log.budget_exceeded() == "max_tokens"
    log.end_episode(False, reason="max_tokens")
    log.close()


def test_hand_pose_returns_commanded_and_measured(api):
    target = {"pos": [0.2, 0.3, 0.8], "quat": [1.0, 0.0, 0.0, 0.0]}
    api.move_hand("left", target)
    api.set_fingers("left", "mug_grasp")
    pose = api.hand_pose("left")
    np.testing.assert_allclose(pose["pos"], target["pos"])
    np.testing.assert_allclose(pose["measured_pos"], target["pos"], atol=1e-6)
    assert pose["fingers"] == "mug_grasp"




def test_tipped_mug_is_not_lifted(api):
    # Mug knocked onto its side: origin rises by about its radius, but it is not held up.
    api.backend.state["mug"][2] += 0.036
    api.backend.state["mug"][3:] = Rotation.from_euler("x", 90, degrees=True).as_quat()[[3, 0, 1, 2]]
    api.backend.obs = api.backend._make_obs()
    result = api.check()
    assert result["mug_dz_m"] > 0.03 and result["mug_tilt_deg"] > 80
    assert not result["mug_lifted"]


# --- M4: approach from above ------------------------------------------------------------------------------------
def test_clear_path_goes_to_z_clear_moves_over_then_leaves_the_descent_to_the_caller():
    start = {"left_eef_pos": np.array([0.1, 0.3, 0.78]), "left_eef_quat": np.array([1.0, 0, 0, 0]), "x": 1}
    final = {"left_eef_pos": np.array([0.15, 0.14, 0.777]), "left_eef_quat": np.array([0.9, 0.1, 0, 0]), "x": 2}
    rise, over = robo_api.clear_path(start, final, "left", 0.05)
    np.testing.assert_allclose(rise["left_eef_pos"], [0.1, 0.3, 0.827])
    np.testing.assert_allclose(rise["left_eef_quat"], start["left_eef_quat"])
    np.testing.assert_allclose(over["left_eef_pos"], [0.15, 0.14, 0.827])
    np.testing.assert_allclose(over["left_eef_quat"], final["left_eef_quat"])
    assert rise["x"] == over["x"] == 1  # hand state stays the start's until the final waypoint
    high = {**start, "left_eef_pos": np.array([0.1, 0.45, 0.92])}  # from the look-away pose: down first, not over at 0.92
    down, over = robo_api.clear_path(high, final, "left", 0.05)
    np.testing.assert_allclose(down["left_eef_pos"], [0.1, 0.45, 0.827])
    np.testing.assert_allclose(over["left_eef_pos"], [0.15, 0.14, 0.827])
    level = {**start, "left_eef_pos": np.array([0.1, 0.45, 0.8275])}
    assert len(robo_api.clear_path(level, final, "left", 0.05)) == 1


def test_run_skill_to_approach_from_above_reaches_the_same_pose_without_a_low_sweep(tmp_path):
    ends, lows = [], []
    for clear in (None, 0.05):
        backend = FakeBackend()
        log = run_log.RunLog(tmp_path / f"run{clear}", meta={"phase": "test"})
        api = robo_api.RoboAPI(backend, log, task=TASK)
        start = np.array(api.poses["left_eef_pos"], float)
        api.run_skill_to_approach("left_mug_pick", clear_m=clear)
        final = api.poses["left_eef_pos"]
        ends.append(np.array(final, float))
        z_clear = final[2] + 0.05
        # commanded positions below z_clear that are on neither the initial rise nor the final descent
        lows.append(max((min(np.linalg.norm(a[:2] - final[:2]), np.linalg.norm(a[:2] - start[:2]))
                         for a in backend.actions if a[2] < z_clear - 1e-3), default=0.0))
        log.close()
    np.testing.assert_allclose(ends[0], ends[1])
    assert lows[0] > 0.05      # the straight line travels at approach height
    assert lows[1] < 1e-3      # from above: below z_clear only straight over the approach pose
