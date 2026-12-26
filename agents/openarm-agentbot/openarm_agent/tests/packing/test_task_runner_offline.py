"""Packing M1.3, offline: the task runner's motion equals data_collect_agent.py's, and its sidecar is complete.

- same obs + same DR pose offsets -> flow_waypoints == FlowTrajectoryGenerator(...).generate(), for every Packing task;
- RoboAPI.play_waypoints sends exactly adjust_action_coord(TrajectoryPlayer actions) to the backend;
- the commanded pick target equals the object-relative target in SKILLS (rel_pose in the pouch frame);
- trace / sidecar round trip.
"""

import json
import types
from pathlib import Path

import numpy as np
import pytest

from openarm_agent.runtime import quat

if quat.SIM_QUAT_ORDER != "xyzw":
    pytest.skip("Isaac Lab 3.0 gr00t_script not loaded (legacy snapshot run)", allow_module_level=True)

from openarm_agent.runtime import action_coord, robo_api, run_log  # noqa: E402
from openarm_agent.runtime.sim_layout import layout  # noqa: E402
from openarm_agent.runtime.task_spec import PACKING_SCENE_0, SPECS  # noqa: E402
from openarm_agent.runtime.trace import (  # noqa: E402
    EpisodeTrace, HandBodies, collector_initial_poses, dr_record, flow_waypoints, skill_phase_poses, write_sidecar)
from openarm_agent.workspace import ws_path  # noqa: E402
from utils import constants as C  # noqa: E402
from utils import domain_randomization as dr  # noqa: E402
from utils.trajectory_generators import FlowTrajectoryGenerator  # noqa: E402
from utils.trajectory_player import TrajectoryPlayer  # noqa: E402

ENV_ID = PACKING_SCENE_0.env_id
O6_KEYS = ["index_mcp_pitch", "middle_mcp_pitch", "ring_mcp_pitch", "pinky_mcp_pitch", "thumb_cmc_pitch", "thumb_cmc_yaw"]
HAND_JOINT_NAMES = [f"L_{k}" for k in O6_KEYS] + [f"R_{k}" for k in O6_KEYS]
REAL_TASK_TEXT = {0: "pick the m.2 screw to the plate", 1: "pick the sata cable to the plate", 2: "pick the straps to the plate"}


class Row:
    def __init__(self, array):
        self.array = np.asarray(array, dtype=float)

    def __getitem__(self, item):
        return Row(self.array[item])

    def cpu(self):
        return self

    def numpy(self):
        return self.array.copy()


def packing_obs(pouch_yaw_deg=25.0, pouch_xy=(0.21, -0.26)):
    pouch_q = quat.from_rotation(quat.to_rotation(quat.identity()) * __import__("scipy").spatial.transform.Rotation.from_euler(
        "z", pouch_yaw_deg, degrees=True))
    home = C.TASK_HOME_POSES[ENV_ID]
    return {
        "robot_obs": {
            "left_eef_pos": Row([home["left_eef_pos"]]), "left_eef_quat": Row([home["left_eef_quat"]]),
            "right_eef_pos": Row([home["right_eef_pos"] + [0.004, -0.003, 0.002]]),
            "right_eef_quat": Row([home["right_eef_quat"]]),
            "robot_joint_pos": Row([np.linspace(-0.5, 0.5, 26)]),
            "rgb_image": Row(np.zeros((1, 4, 6, 3))), "wrist_R_image": Row(np.full((1, 4, 6, 3), 200.0)),
        },
        "scene_obs": {
            "target_pouch_pose": Row([[*pouch_xy, 0.615, *pouch_q]]),
            "plate_pose": Row([[0.33, -0.05, 0.605, *quat.identity()]]),
        },
    }


def fake_env():
    term = types.SimpleNamespace(cfg=types.SimpleNamespace(hand_joint_names=HAND_JOINT_NAMES))
    return types.SimpleNamespace(action_manager=types.SimpleNamespace(_terms={"arm_action_cfg": term}))


class FakeBackend:
    def __init__(self, obs):
        self.env = fake_env()
        self.obs = obs
        self.actions = []
        self.observers = []

    def step(self, action):
        self.actions.append(np.asarray(action, float))
        for observer in self.observers:
            observer.on_step(self.obs, action)
        return self.obs

    def image(self, key):
        return np.zeros((4, 6, 3), np.uint8)

    def subtask_terms(self):
        return {}


def offsets(seed):
    np.random.seed(seed)
    return dr.sample_pose_offsets()


def same_waypoints(a, b):
    assert len(a) == len(b)
    for wa, wb in zip(a, b):
        assert set(wa) == set(wb)
        for key in wa:
            if isinstance(wa[key], np.ndarray):
                np.testing.assert_array_equal(wa[key], wb[key])
            else:
                assert wa[key] == wb[key], key


def test_spec_tasks_match_gr00t_script_and_real_text():
    tasks = PACKING_SCENE_0.tasks()
    assert sorted(tasks) == [0, 1, 2]
    for index, text in REAL_TASK_TEXT.items():
        assert tasks[index]["description"] == text
        assert tasks[index]["flow"][-1] == "home"
    module, func = PACKING_SCENE_0.task_done.split(":")
    if layout() == "legacy":  # the asus_isaac names are checked in test_sim_layout.py
        path = ws_path("isaaclab") / "source/isaaclab_tasks" / (module.replace(".", "/") + ".py")
        assert path.exists() and f"def {func}(" in path.read_text()
    assert SPECS["packing_scene_0"] is PACKING_SCENE_0


@pytest.mark.parametrize("task_index", [0, 1, 2])
@pytest.mark.parametrize("seed", [0, 3])
def test_flow_waypoints_equal_the_collector(task_index, seed):
    obs = packing_obs(pouch_yaw_deg=-30 + 20 * seed)
    flow = PACKING_SCENE_0.tasks()[task_index]["flow"]
    pose_offsets = offsets(seed)
    ours, labels = flow_waypoints(obs, flow, collector_initial_poses(obs), ENV_ID, pose_offsets)
    theirs = FlowTrajectoryGenerator(obs=obs, initial_poses=collector_initial_poses(obs), pose_offsets=pose_offsets,
                                     env_task=ENV_ID, task_index=task_index).generate()
    same_waypoints(ours, theirs)
    assert [label["step"] for label in labels][0] == "start"
    assert {label["step"] for label in labels} == {"start", *flow}


def test_play_waypoints_sends_the_collector_actions():
    obs = packing_obs()
    backend = FakeBackend(obs)
    api = robo_api.RoboAPI(backend, run_log.RunLog(Path(pytest.importorskip("tempfile").mkdtemp()), record_video=False),
                           task=ENV_ID)
    flow = PACKING_SCENE_0.tasks()[1]["flow"]
    waypoints, _ = flow_waypoints(obs, flow, collector_initial_poses(obs), ENV_ID, offsets(5))
    steps = api.play_waypoints(waypoints)
    player = TrajectoryPlayer(fake_env(), initial_obs=obs, **robo_api.TRAJECTORY_PLAYER_CONFIG)
    player.set_waypoints(waypoints)
    player.prepare_playback_trajectory(is_continuation=False)
    expected = [action_coord.adjust_action_coord(a) for a in player.playback_trajectory_actions]
    assert steps == len(expected) == len(backend.actions) > 100
    np.testing.assert_array_equal(np.asarray(backend.actions), np.asarray(expected))


@pytest.mark.parametrize("task_index", [0, 1, 2])
def test_pick_target_is_the_object_relative_constant(task_index):
    """Commanded EEF at the pick target, read back in the pouch frame, equals SKILLS' rel_pose (≤ 1e-9 m / deg)."""
    obs = packing_obs(pouch_yaw_deg=40.0)
    flow = PACKING_SCENE_0.tasks()[task_index]["flow"]
    phases = skill_phase_poses(obs, flow, ENV_ID, offsets(1))
    pick_step = flow[0]
    target = phases[pick_step]["right"]["poses"]["target"]
    pouch = obs["scene_obs"]["target_pouch_pose"].array[0]
    xyz, rpy = quat.relative_pose(pouch[:3], pouch[3:7], target[:3], target[3:7])
    rel = C.SKILLS[pick_step]["right"]["target"]
    np.testing.assert_allclose(xyz, rel["pos"], atol=1e-9)
    np.testing.assert_allclose(rpy, rel["euler"], atol=1e-6)
    waypoints, labels = flow_waypoints(obs, flow, collector_initial_poses(obs), ENV_ID, offsets(1))
    hits = [i for i, wp in enumerate(waypoints) if np.allclose(wp["right_eef"], target, atol=1e-12)]
    assert hits and all(labels[i]["step"] == pick_step for i in hits)


def test_trace_and_sidecar_round_trip(tmp_path):
    obs = packing_obs()
    trace = EpisodeTrace(PACKING_SCENE_0.objects, video_path=tmp_path / "v.mp4")
    backend = FakeBackend(obs)
    backend.observers.append(trace)
    for k in range(5):
        backend.step(np.full(26, float(k)))
    path = trace.save(tmp_path / "t.npz")
    data = np.load(path)
    assert str(data["quat_order"]) == "xyzw"
    assert data["action"].shape == (5, 26) and data["right_eef_quat"].shape == (5, 4)
    assert data["pouch_pose"].shape == (5, 7) and data["plate_pose"].shape == (5, 7)
    assert (tmp_path / "v.mp4").stat().st_size > 0
    side = write_sidecar(tmp_path / "s.json", {"waypoints": [{"right_eef": np.zeros(7)}], "phases": {"x": np.ones(3)}})
    loaded = json.loads(Path(side).read_text())
    assert loaded["quat_order"] == "xyzw" and loaded["waypoints"][0]["right_eef"] == [0.0] * 7


def test_trace_records_hand_bodies(tmp_path):
    """Packing M2.3: the trace keeps the task hand's body poses (fingertips at the pinch) next to the obs rows."""
    from types import SimpleNamespace

    names = ["openarm_right_link7", "R_hand_base", "R_thumb_distal", "L_index_distal", "R_index_distal"]
    pos = np.arange(len(names) * 3, dtype=float).reshape(1, -1, 3)
    rot = np.tile([0.0, 0.0, 0.0, 1.0], (1, len(names), 1))
    robot = SimpleNamespace(body_names=names, data=SimpleNamespace(body_pos_w=pos, body_quat_w=rot))

    class Scene(dict):
        env_origins = np.zeros((1, 3))

    env = SimpleNamespace(scene=Scene(robot=robot))
    bodies = HandBodies.of(env, "right")
    assert bodies.names == ("R_hand_base", "R_thumb_distal", "R_index_distal")
    with pytest.raises(ValueError):
        HandBodies(robot, "X_", np.zeros(3))
    trace = EpisodeTrace(PACKING_SCENE_0.objects, hand_bodies=bodies)
    backend = FakeBackend(packing_obs())
    backend.observers.append(trace)
    for k in range(3):
        backend.step(np.full(26, float(k)))
    data = np.load(trace.save(tmp_path / "t.npz"))
    assert data["hand_body_pos"].shape == (3, 3, 3) and data["hand_body_quat"].shape == (3, 3, 4)
    np.testing.assert_allclose(data["hand_body_pos"][0], pos[0, [1, 2, 4]])
    assert list(data["hand_body_names"]) == ["R_hand_base", "R_thumb_distal", "R_index_distal"]
    assert data["env_origin"].shape == (3,) and data["action"].shape == (3, 26)


def test_dr_record_is_json_safe_with_an_obs_delay(tmp_path):
    """Reproduces the M1.4 crash: obs_delay_info holds a deque when the drawn delay is > 0."""
    from collections import deque

    params = {"pose_offsets": offsets(2), "obs_delay_info": {"delay": 1, "buffer": deque(maxlen=2)}}
    with pytest.raises(TypeError):
        json.dumps(run_log.to_jsonable(params))
    record = dr_record(params)
    assert record["obs_delay_steps"] == 1
    write_sidecar(tmp_path / "dr.json", {"dr": record})
    assert dr_record(None) is None


def test_motion_variants_translate_first_and_yaw_coupling():
    from openarm_agent.runtime.motion_variants import apply_approach_path, planning_obs, virtual_yaw_quat

    obs = packing_obs(pouch_yaw_deg=20.0)
    flow = PACKING_SCENE_0.tasks()[0]["flow"]
    wps, labels = flow_waypoints(obs, flow, collector_initial_poses(obs), ENV_ID, offsets(4))
    same, same_labels = apply_approach_path(wps, labels, flow[0], "collector")
    assert same is wps and same_labels is labels
    new, new_labels = apply_approach_path(wps, labels, flow[0], "translate_first")
    i = next(j for j, l in enumerate(new_labels) if l["index"] == -1)
    assert len(new) == len(wps) + 1 and new_labels[i + 1] == {"step": flow[0], "index": 0}
    np.testing.assert_array_equal(new[i]["right_eef"][:3], new[i + 1]["right_eef"][:3])   # approach position
    np.testing.assert_array_equal(new[i]["right_eef"][3:7], new[i - 1]["right_eef"][3:7])  # start orientation
    np.testing.assert_array_equal(new[i]["left_eef"], new[i + 1]["left_eef"])
    assert planning_obs(obs, "target_pouch_pose", 1.0) is obs
    half = planning_obs(obs, "target_pouch_pose", 0.5)["scene_obs"]["target_pouch_pose"][0].numpy()
    assert np.isclose(quat.yaw_deg(half[3:7]), 10.0, atol=1e-9)
    np.testing.assert_array_equal(half[:3], obs["scene_obs"]["target_pouch_pose"].array[0][:3])
    assert np.isclose(quat.yaw_deg(virtual_yaw_quat(quat.identity(), 0.0)), 0.0)


def test_yaw_offset_rotates_the_virtual_pouch():
    from openarm_agent.runtime.motion_variants import planning_obs

    obs = packing_obs(pouch_yaw_deg=20.0)
    assert planning_obs(obs, "target_pouch_pose", 1.0, 0.0) is obs
    turned = planning_obs(obs, "target_pouch_pose", 1.0, -30.0)["scene_obs"]["target_pouch_pose"][0].numpy()
    assert np.isclose(quat.yaw_deg(turned[3:7]), -10.0, atol=1e-9)
    both = planning_obs(obs, "target_pouch_pose", 0.5, 5.0)["scene_obs"]["target_pouch_pose"][0].numpy()
    assert np.isclose(quat.yaw_deg(both[3:7]), 15.0, atol=1e-9)


def test_along_shift_moves_the_grasp_and_lands_the_pouch_in_the_same_place():
    from openarm_agent.runtime.motion_variants import MotionChoice, plan_motion

    obs = packing_obs(pouch_yaw_deg=20.0)
    flow = PACKING_SCENE_0.tasks()[0]["flow"]
    pouch = quat.to_rotation(obs["scene_obs"]["target_pouch_pose"].array[0][3:7])
    for yaw in (0.0, 30.0):
        plans = [plan_motion(obs, flow, collector_initial_poses(obs), ENV_ID, None,
                             MotionChoice(pinch_dwell=True, yaw_offset_deg=yaw, along_m=s), "target_pouch_pose")
                 for s in (0.0, 0.012)]
        hand = [{lab["step"]: np.asarray(wp["right_eef"], float) for wp, lab in zip(w, l) if lab["index"] == 2}
                for w, l, _ in plans]
        pick, place = ([h[step] for h in hand] for step in flow[:2])
        np.testing.assert_allclose(pick[1][:3] - pick[0][:3], pouch.apply([0.0, 0.012, 0.0]), atol=1e-9)
        # the pouch held at the pick, carried to the place by either hand pose, ends at the same position
        landed = [pl[:3] - (quat.to_rotation(pl[3:7]) * quat.to_rotation(pi[3:7]).inv()).apply(pi[:3])
                  for pi, pl in zip(pick, place)]
        np.testing.assert_allclose(landed[0], landed[1], atol=1e-9)


def test_along_shift_follows_the_slope_of_a_leaning_pouch():
    from openarm_agent.runtime.motion_variants import MotionChoice, plan_motion

    obs = packing_obs(pouch_yaw_deg=20.0)
    flow = PACKING_SCENE_0.tasks()[0]["flow"]
    pouch = quat.to_rotation(obs["scene_obs"]["target_pouch_pose"].array[0][3:7])
    hand = []
    for along, lean in ((0.0, 0.25), (-0.028, 0.0), (-0.028, 0.25)):
        w, l, _ = plan_motion(obs, flow, collector_initial_poses(obs), ENV_ID, None,
                              MotionChoice(pinch_dwell=True, along_m=along, lean=lean), "target_pouch_pose")
        hand.append({lab["step"]: np.asarray(wp["right_eef"], float) for wp, lab in zip(w, l) if lab["index"] == 2})
    pick = [h[flow[0]][:3] for h in hand]
    np.testing.assert_allclose(pick[2] - pick[0], pouch.apply([0.0, -0.028, 0.0]) + [0.0, 0.0, -0.007], atol=1e-9)
    np.testing.assert_allclose(hand[2][flow[1]], hand[1][flow[1]], atol=1e-9)  # the place stays as for a flat pouch


def test_select_motion_moves_the_grasp_off_the_tray_wall():
    from openarm_agent.runtime.motion_variants import MotionChoice
    from openarm_agent.verify import packing_reach as PR
    from openarm_agent.verify.ik_replay import ArmIK, POSTURE
    from openarm_agent.verify.pad_clearance import TRAY_GAP_MIN_MM

    ik = ArmIK()
    q0 = np.asarray(POSTURE, float)
    fk = ik.fk(q0)
    eef = {k: fk[k] for k in ("left_eef_pos", "left_eef_quat", "right_eef_pos", "right_eef_quat")}
    flow = PACKING_SCENE_0.tasks()[0]["flow"]
    base = MotionChoice(pinch_dwell=True)
    pouch = [0.23, -0.20, 0.598, *quat.identity()]
    # slide the tray along the pouch until its wall is under the nominal fingertips
    for dy in np.arange(0.06, 0.12, 0.004):
        obs = PR.make_obs(pouch, [0.23, -0.20 + dy, 0.5974, *quat.identity()], eef)
        nominal = PR.preview(ik, q0, obs, flow, None, base, plate_key="plate_pose")
        if nominal["tray_gap_mm"] == 0.0:
            break
    assert nominal["tray_gap_mm"] == 0.0 and not nominal["feasible"]
    assert "tray_gap_mm" not in PR.preview(ik, q0, obs, flow, None, base)  # only with the tray pose
    choice, previews = PR.select_motion(ik, q0, obs, flow, None, base, plate_key="plate_pose")
    assert choice != base and previews[-1]["choice"] == choice.as_dict()
    assert previews[-1]["feasible"] and previews[-1]["tray_gap_mm"] >= TRAY_GAP_MIN_MM


def test_pinch_dwell_arrives_open_then_closes_in_place():
    from openarm_agent.runtime.motion_variants import DWELL_INDEX, MotionChoice, apply_pinch_dwell, plan_motion

    obs = packing_obs()
    flow = PACKING_SCENE_0.tasks()[0]["flow"]
    wps, labels = flow_waypoints(obs, flow, collector_initial_poses(obs), ENV_ID, offsets(5))
    new, new_labels = apply_pinch_dwell(wps, labels, flow[0])
    i = new_labels.index({"step": flow[0], "index": DWELL_INDEX})
    arrival, target, before = new[i], new[i + 1], new[i - 1]
    assert len(new) == len(wps) + 1 and new_labels[i + 1] == {"step": flow[0], "index": 2}
    np.testing.assert_array_equal(arrival["right_eef"], target["right_eef"])
    np.testing.assert_array_equal(arrival["left_eef"], target["left_eef"])
    assert arrival["right_hand_bool"] == before["right_hand_bool"] == 0 and target["right_hand_bool"] == 1
    assert "right_grasp_pattern" not in arrival and arrival.get("right_release_pattern") == before.get("right_release_pattern")
    # a target that does not change the grasp gets no arrival waypoint
    plain = [dict(wp, right_hand_bool=0) for wp in wps]
    same, same_labels = apply_pinch_dwell(plain, labels, flow[0])
    assert same is plain and same_labels is labels

    # the trajectory: the hand starts closing only once the arm commands the target pose and holds it while closing
    player = TrajectoryPlayer(fake_env(), initial_obs=obs, **robo_api.TRAJECTORY_PLAYER_CONFIG)
    w, l, _ = plan_motion(obs, flow, collector_initial_poses(obs), ENV_ID, offsets(5), MotionChoice(pinch_dwell=True),
                          "target_pouch_pose")
    player.set_waypoints(w)
    player.prepare_playback_trajectory(is_continuation=False)
    acts = np.asarray(player.playback_trajectory_actions)
    hand = acts[:, 14:]
    target_pos = w[l.index({"step": flow[0], "index": 2})]["right_eef"][:3]
    hits = np.flatnonzero(np.linalg.norm(acts[:, 7:10] - target_pos, axis=1) < 1e-12)
    assert np.all(np.diff(hits) == 1)  # one stretch holding the target
    assert len(hits) >= robo_api.TRAJECTORY_PLAYER_CONFIG["steps_per_grasp_segment"]
    descent = slice(hits[0] - 20, hits[0] + 1)
    assert np.abs(np.diff(hand[descent], axis=0)).max() < 1e-12  # open while descending and on arrival
    assert np.abs(hand[hits[-1]] - hand[hits[0]]).max() > 0.1   # closed while holding the target


def test_select_motion_keeps_a_feasible_nominal_grasp_and_rotates_an_infeasible_one():
    from openarm_agent.runtime.motion_variants import MotionChoice
    from openarm_agent.verify import packing_reach as PR
    from openarm_agent.verify.ik_replay import ArmIK, POSTURE

    ik = ArmIK()
    q0 = np.asarray(POSTURE, float)
    fk = ik.fk(q0)
    eef = {k: fk[k] for k in ("left_eef_pos", "left_eef_quat", "right_eef_pos", "right_eef_quat")}
    flow = PACKING_SCENE_0.tasks()[0]["flow"]
    plate = [0.30, -0.005, 0.597, *quat.identity()]
    base = MotionChoice(pinch_dwell=True)

    def pouch(x, y, yaw):
        q = quat.from_rotation(__import__("scipy").spatial.transform.Rotation.from_euler("z", yaw, degrees=True))
        return [x, y, 0.598, *q]

    easy = PR.make_obs(pouch(0.23, -0.20, 5.0), plate, eef)
    choice, previews = PR.select_motion(ik, q0, easy, flow, None, base)
    assert choice == base and len(previews) == 1 and previews[0]["feasible"]
    # the M2.1 seed-1024 layout: the nominal grasp leaves right joint1 on its lower limit, 25 mm short
    hard = PR.make_obs(pouch(0.273, -0.339, 23.9), plate, eef)
    nominal = PR.preview(ik, q0, hard, flow, None, base)
    assert not nominal["feasible"] and nominal["pick_mm"] > 10
    choice, previews = PR.select_motion(ik, q0, hard, flow, None, base)
    assert previews[-1]["feasible"] and choice != base and choice.pinch_dwell
    assert previews[0]["choice"] == base.as_dict()


def test_paced_player_slows_only_long_moves():
    """M2.3c: movement segments stretch so the smoothstep peak step stays within the cap; grasp segments do not."""
    from openarm_agent.runtime.motion_variants import MOVEMENT_PACE, MotionChoice, plan_motion, player_config

    obs = packing_obs(pouch_xy=(0.14, -0.30))  # far from the tray: a long transport
    flow = PACKING_SCENE_0.tasks()[0]["flow"]
    choice = MotionChoice(pinch_dwell=True, paced=True)
    w, _, _ = plan_motion(obs, flow, collector_initial_poses(obs), ENV_ID, offsets(5), choice, "target_pouch_pose")

    def play(config):
        player = robo_api.PacedTrajectoryPlayer(fake_env(), initial_obs=obs, **config)
        player.set_waypoints(w)
        player.prepare_playback_trajectory(is_continuation=False)
        return np.asarray(player.playback_trajectory_actions)

    plain, paced = play(robo_api.TRAJECTORY_PLAYER_CONFIG), play(player_config(choice))
    step = lambda a: np.linalg.norm(np.diff(a[:, 7:10], axis=0), axis=1).max()  # noqa: E731
    assert step(plain) > MOVEMENT_PACE["max_step_m"] * 1.05 and step(paced) <= MOVEMENT_PACE["max_step_m"] * 1.01
    assert len(paced) > len(plain)
    np.testing.assert_array_equal(plain[0], paced[0]) and np.testing.assert_array_equal(plain[-1], paced[-1])
    # the hand closes over the same 30-step grasp segment in both (opening on the way home may stretch)
    closing = lambda a: int(np.sum(np.diff(a[:, 20]) > 1e-9))  # noqa: E731
    assert closing(plain) == closing(paced)
    assert robo_api.paced_segment_steps(75, 0.36, 0.0, 0.005, None) == 108
    assert robo_api.paced_segment_steps(75, 0.10, 0.0, 0.005, None) == 75


def test_place_clearance_floors_only_a_low_place_approach():
    """M2.3c: the place approach stays >= PLACE_APPROACH_MIN_DZ above the place target; other DR terms untouched."""
    from openarm_agent.runtime.motion_variants import (PLACE_APPROACH_MIN_DZ, MotionChoice, effective_offsets,
                                                       plan_motion)
    from openarm_agent.verify.packing_reach import candidates

    po = offsets(7)
    low = {a: {k: np.array(v, float) for k, v in d.items()} for a, d in po.items()}
    low["place"]["approach_xyz"][2] = -0.035
    on = MotionChoice(pinch_dwell=True, place_clearance=True)
    out = effective_offsets(low, on)
    assert out is not low and low["place"]["approach_xyz"][2] == -0.035  # input untouched
    assert np.isclose(out["place"]["approach_xyz"][2], PLACE_APPROACH_MIN_DZ - 0.05)
    np.testing.assert_array_equal(out["place"]["approach_xyz"][:2], low["place"]["approach_xyz"][:2])
    np.testing.assert_array_equal(out["pick"]["approach_xyz"], low["pick"]["approach_xyz"])
    high = {a: dict(d) for a, d in low.items()}
    high["place"] = dict(low["place"], approach_xyz=np.array([0.0, 0.0, 0.02]))
    assert effective_offsets(high, on) is high and effective_offsets(low, MotionChoice()) is low
    assert effective_offsets(None, on) is None

    obs = packing_obs()
    flow = PACKING_SCENE_0.tasks()[0]["flow"]
    for choice, ok in ((MotionChoice(), False), (on, True)):
        w, l, _ = plan_motion(obs, flow, collector_initial_poses(obs), ENV_ID, low, choice, "target_pouch_pose")
        dz = (w[l.index({"step": flow[1], "index": 0})]["right_eef"][2] - w[l.index({"step": flow[1], "index": 2})]["right_eef"][2])
        assert (dz >= PLACE_APPROACH_MIN_DZ - 1e-9) == ok
    # the offline preview's candidates keep the base's pacing and clearance
    assert all(c.paced and c.place_clearance for c in candidates(MotionChoice(paced=True, place_clearance=True)))


def test_place_carry_crosses_high_holds_then_lowers_vertically():
    """M2.3c: carry point above the place approach at >= CARRY_MIN_DZ over the place target, a hold, then straight down."""
    from openarm_agent.runtime.motion_variants import (CARRY_HOLD_INDEX, CARRY_INDEX, CARRY_MIN_DZ, MotionChoice,
                                                       plan_motion)

    obs = packing_obs()
    flow = PACKING_SCENE_0.tasks()[0]["flow"]
    base, _, _ = plan_motion(obs, flow, collector_initial_poses(obs), ENV_ID, offsets(5), MotionChoice(pinch_dwell=True),
                             "target_pouch_pose")
    w, l, _ = plan_motion(obs, flow, collector_initial_poses(obs), ENV_ID, offsets(5),
                          MotionChoice(pinch_dwell=True, place_carry=True), "target_pouch_pose")
    assert len(w) == len(base) + 2
    i = l.index({"step": flow[1], "index": CARRY_INDEX})
    carry, hold, approach = w[i], w[i + 1], w[i + 2]
    target = w[l.index({"step": flow[1], "index": 2})]
    assert l[i + 1] == {"step": flow[1], "index": CARRY_HOLD_INDEX} and l[i + 2] == {"step": flow[1], "index": 0}
    np.testing.assert_array_equal(carry["right_eef"], hold["right_eef"])
    np.testing.assert_array_equal(carry["right_eef"][:2], approach["right_eef"][:2])        # straight down after
    np.testing.assert_array_equal(carry["right_eef"][3:7], approach["right_eef"][3:7])
    assert carry["right_eef"][2] >= max(w[i - 1]["right_eef"][2], target["right_eef"][2] + CARRY_MIN_DZ) - 1e-12
    assert carry["right_hand_bool"] == approach["right_hand_bool"] == 1                    # still holding


def test_pick_hover_holds_above_the_target_then_descends_vertically():
    """SATA S3: hover + hold HOVER_DZ above the pick (pre-)target, target orientation, hand open, before the descent."""
    from openarm_agent.runtime.motion_variants import HOVER_DZ, HOVER_HOLD_INDEX, HOVER_INDEX, MotionChoice, plan_motion

    obs = packing_obs()
    flow = PACKING_SCENE_0.tasks()[0]["flow"]
    base, _, _ = plan_motion(obs, flow, collector_initial_poses(obs), ENV_ID, offsets(5), MotionChoice(pinch_dwell=True),
                             "target_pouch_pose")
    w, l, _ = plan_motion(obs, flow, collector_initial_poses(obs), ENV_ID, offsets(5),
                          MotionChoice(pinch_dwell=True, pick_hover=True), "target_pouch_pose")
    assert len(w) == len(base) + 2
    i = l.index({"step": flow[0], "index": HOVER_INDEX})
    assert l[i - 1] == {"step": flow[0], "index": 0} and l[i + 1] == {"step": flow[0], "index": HOVER_HOLD_INDEX}
    hover, hold, approach = w[i], w[i + 1], w[i - 1]
    target = w[l.index({"step": flow[0], "index": 2})]
    pre = w[l.index({"step": flow[0], "index": 1})]
    np.testing.assert_array_equal(hover["right_eef"], hold["right_eef"])
    np.testing.assert_array_equal(hover["right_eef"][:2], target["right_eef"][:2])
    np.testing.assert_array_equal(hover["right_eef"][3:7], target["right_eef"][3:7])
    assert np.isclose(hover["right_eef"][2], max(pre["right_eef"][2], target["right_eef"][2]) + HOVER_DZ)
    assert hover["right_hand_bool"] == approach["right_hand_bool"] == 0
    assert hover.get("right_release_pattern") == approach.get("right_release_pattern")


def test_open_t_override_patches_the_release_pattern_and_restores_it():
    from openarm_agent.runtime import skill_overrides as SO
    from utils import constants as C
    from utils.constants import openarm_linkerhand_o6 as O6

    node = {"id": "pick.pouch.sata_cable.v1", "slot": "pick.pouch.sata_cable", "config": {"pinch_t": 0.565, "open_t": 0.30}}
    o = SO.from_node(node)
    assert o.open_t == 0.30 and o.as_dict()["open_t"] == 0.30
    release = C.SKILLS["right_sata_cable_tripod"]["right"]["release"]
    before = dict(C.FINGER_PATTERNS[release])
    with SO.applied([o]):
        assert C.FINGER_PATTERNS[release] == O6.pouch_tripod(0.30)
        assert C.FINGER_PATTERNS["sata_cable_tripod"] == O6.pouch_tripod(0.565)
    assert C.FINGER_PATTERNS[release] == before


def test_a_turned_grasp_is_shifted_only_when_nothing_else_clears_the_wall(monkeypatch):
    from openarm_agent.runtime.motion_variants import MotionChoice
    from openarm_agent.verify import packing_reach as PR

    def run(gap):
        def preview(ik, q, obs, flow, off, c, *args, **kwargs):
            p = {"pick_mm": 0.0, "pick_deg": 0.0, "place_mm": 0.0, "j1_margin_rad": 0.5, "choice": c.as_dict(),
                 "tray_gap_mm": gap(c.yaw_offset_deg, round(c.along_m * 1000))}
            return {**p, "feasible": PR.is_feasible(p)}

        monkeypatch.setattr(PR, "preview", preview)
        c, previews = PR.select_motion(None, None, None, None, None, MotionChoice(), pouch="sata_cable", plate_key="plate_pose")
        assert previews[-1]["choice"] == c.as_dict()
        return c.yaw_offset_deg, round(c.along_m * 1000)

    assert run(lambda yaw, mm: 9.0) == (0.0, 0)
    assert run(lambda yaw, mm: 6.0 if mm <= -20 else 0.0) == (0.0, -20)
    assert run(lambda yaw, mm: 6.0 if yaw == -10 and mm == -28 or yaw == -20 and mm else 0.0) == (-10.0, -28)
    assert run(lambda yaw, mm: 6.0 if yaw == -20 and mm else 3.0 if yaw == -10 and mm == -28 else 0.0) == (-10.0, -28)
    assert run(lambda yaw, mm: 6.0 if yaw == -20 and mm == -16 else 1.0 if yaw == -10 else 0.0) == (-20.0, -16)
