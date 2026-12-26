"""Task episodes through the agentbot runtime, step for step like gr00t_script's data_collect_agent.py (Packing M1.3).

    python -m openarm_agent packing --out DIR [--tasks 0 1 2] [--seeds ... | --seed_start N --episodes K]
                                    [--episode_video] [--save_data --dataset_dir D --dataset_name N] [--no_domain_rand]
                                    [--graph G.json [--faults F.json] [--max_steps N]] [--skill_nodes id,id]

Start it with the python of the Isaac Lab environment (var/venv-isaaclab30 or venv-isaaclab31) and the agent root on
PYTHONPATH; OPENARM_ISAACLAB_ROOT picks another checkout than the engine's. GUI by default (Kit window), like the
collector.

Per episode, as the collector: set /current_env/task_index -> env.reset -> 30 stabilization steps with the idle action
(+ per-episode idle noise) -> per-episode DR draws (pose offsets, obs delay) -> FlowTrajectoryGenerator waypoints from
the measured EEF poses -> open-loop playback -> task_done. Differences, all deliberate:
- env.reset(seed=...) and NumPy/torch seeded per episode, so the reset layout and DR draws are reproducible
  (the collector resets unseeded); Newton physics itself is still not run-to-run reproducible.
- Each episode writes a sidecar (DR draws, waypoints with flow-step labels, skill phase poses, the target object,
  result) and a per-step trace (actual EEF, object poses, joints, action): runtime/trace.py.
- The collector's one idle step after the task_done check is not taken (it does not affect the result).

--graph (Packing M3a): the flow is played through an execution graph (runtime/packing_graph.py: pick, hold check,
carry with a drop monitor, place, tray gate, home; regrasp / re-pick recovery). The nominal path plays the same
actions as without it. --faults injects a pick miss, a carry drop or a place miss on chosen seeds.
--skill_nodes: registry skill nodes whose constants (pinch t, target rel_pose) override gr00t_script's in-process
(runtime/skill_overrides.py); the IsaacLab tree is not modified.

--num_envs N > 1 (graph mode): N worlds in one process (runtime/multiworld.py: replicate_physics=True, the pad filter
added to the Newton builder, background colour DR through a replication-safe term, VBD kinematic pose history kept
across the per-step world resets). Each env plays whole episodes of the same
task through its own RoboAPI and graph, in lockstep with the others; a finished env takes the next seed. Every slot
keeps its own random streams, so a seed's reset layout and DR draws are those of a one-env run. multiworld.json holds
the set-up and the per-world pad-pair check; each slot's RunLog is in slots/env_<i>/.

Outputs in --out: results.jsonl (one line per episode), episodes/<task>_<seed>.json + .npz, videos/<task>_<seed>.mp4,
calls.jsonl / episodes.jsonl / run_meta.json (RunLog).
"""

import argparse
import json
import os
import sys
import time
from dataclasses import replace
from pathlib import Path

from openarm_agent.runtime.sim_layout import open_layout, prepare_paths

prepare_paths()
from isaaclab.app import AppLauncher

from openarm_agent.runtime.task_spec import SPECS
from openarm_agent.workspace import ws_path

parser = argparse.ArgumentParser(prog="openarm_agent packing", description=__doc__.split("\n\n")[0])
parser.add_argument("--spec", default="packing_scene_0", choices=sorted(SPECS))
parser.add_argument("--tasks", type=int, nargs="+", default=None, help="task indices (default: every task of the spec)")
parser.add_argument("--seeds", type=int, nargs="+", default=None, help="episode seeds, run for every task")
parser.add_argument("--seed_start", type=int, default=0, help="first seed when --seeds is not given")
parser.add_argument("--episodes", type=int, default=1, help="episodes per task when --seeds is not given")
parser.add_argument("--out", required=True, help="run directory")
parser.add_argument("--episode_video", action="store_true", help="head | wrist_R mp4 per episode (not --video: AppLauncher owns it)")
parser.add_argument("--save_data", action="store_true", help="also record LeRobot episodes (collector format)")
parser.add_argument("--dataset_dir", default=None)
parser.add_argument("--dataset_name", default=None)
parser.add_argument("--no_domain_rand", action="store_true", help="disable the collector's domain randomization")
parser.add_argument("--skip_done", action="store_true", help="skip (task, seed) pairs whose sidecar already exists in --out")
parser.add_argument("--approach_path", default="collector", choices=("collector", "translate_first"),
                    help="pick approach: the collector's, or move over the pouch first and then turn the wrist")
parser.add_argument("--yaw_coupling", type=float, default=1.0, help="grasp follows k * the pouch yaw (1 = collector)")
parser.add_argument("--yaw_offset", type=float, default=0.0, help="grasp yaw offset about the pouch's vertical axis, deg")
parser.add_argument("--pinch_dwell", action="store_true", help="reach the pick target with the hand open, then pinch")
parser.add_argument("--paced", action="store_true",
                    help="lengthen long movement segments so the arm's IK can follow (motion_variants.MOVEMENT_PACE)")
parser.add_argument("--place_clearance", action="store_true",
                    help="keep the place approach >= PLACE_APPROACH_MIN_DZ above the place target (floors the DR offset)")
parser.add_argument("--place_carry", action="store_true",
                    help="carry over the tray at carry height, hold, then lower vertically to the place approach")
parser.add_argument("--pick_hover", action="store_true",
                    help="hover + hold 3 cm above the pick target before the descent (SATA S3: arm lag swept the pads onto the pouch)")
parser.add_argument("--motion_select", action="store_true",
                    help="preview grasp-yaw / approach candidates offline (Pink IK replay) and play the first feasible one")
parser.add_argument("--pick_sweep", default=None,
                    help="JSON {seed: PickDelta fields}: perturb the pick pose / pinch closure of those seeds (M2.3 sweep)")
parser.add_argument("--graph", default=None, help="execution graph JSON (Packing M3a: registry/graph_collect_packing_v1.json)")
parser.add_argument("--faults", default=None,
                    help="graph mode: JSON {seed: fault} (packing_graph.PackingGraph: pick_delta / drop / place_shift)")
parser.add_argument("--max_steps", type=int, default=2400, help="graph mode: env steps per episode")
parser.add_argument("--perception", default=None, choices=("sam3",),
                    help="graph mode (M3b): plan and check from the head camera (perception.pouch.PouchPerception, SAM3 "
                         "server at --sam3_url) instead of the simulator's poses")
parser.add_argument("--sam3_url", default="http://127.0.0.1:8114")
parser.add_argument("--depth_noise", default=None, metavar="HEAD[,WRIST]",
                    help="graph mode with --perception: give the head (and wrist) depth the noise of these cameras "
                         "(perception.pose.DEPTH_CAMERAS: zed2i, d435i, d405), e.g. d435i,d405; default: ideal depth")
parser.add_argument("--look_clear", action="store_true",
                    help="graph mode: retreat to the rest pose before re-planning a pick (always on with --perception)")
parser.add_argument("--perception_dump", action="store_true",
                    help="graph mode: save the head and wrist RGB-D + head camera pose + joints + simulator poses at every check point "
                         "(plan, hold check, carry, tray gate; episodes/<task>_<seed>_cam/*.npz; M3b perception data)")
parser.add_argument("--skill_nodes", default=None,
                    help="comma-separated registry node ids whose skill constants override gr00t_script's (skill_overrides)")
parser.add_argument("--registry", default=None, help="registry JSON for --skill_nodes (default: the agent's registry/registry.json)")
parser.add_argument("--num_envs", type=int, default=1,
                    help="worlds in one process; > 1 needs --graph and no --save_data (runtime/multiworld.py)")
parser.add_argument("--multiworld", action="store_true",
                    help="use the multi-world path (replicated physics, lockstep slots) even with --num_envs 1")
parser.add_argument("--env_spacing", type=float, default=10.0,
                    help="--num_envs > 1: distance between worlds, m (keeps other worlds out of the head cameras)")
parser.add_argument("--disable_fabric", action="store_true", help="disable fabric and use USD I/O operations")
AppLauncher.add_app_launcher_args(parser)
args_cli = parser.parse_args()
args_cli.enable_cameras = True  # after parsing (Isaac Lab 3.0), as the collector
args_cli.device = args_cli.device or "cuda:0"  # Isaac Lab 3.1 parses None; the backends need the name
if getattr(args_cli, "headless", False) or (getattr(args_cli, "visualizer_explicit", False) and not args_cli.visualizer):
    raise SystemExit("GUI only: rerun without --headless / --viz none.")
if (
    not getattr(args_cli, "visualizer_explicit", False)
    and getattr(args_cli, "livestream", -1) < 0
    and not getattr(args_cli, "xr", False)
):
    args_cli.visualizer = ["kit"]  # enable_cameras alone resolves to a windowless renderer; same default as the collector
    args_cli.visualizer_explicit = True
if args_cli.num_envs < 1:
    raise SystemExit("--num_envs must be >= 1")
MULTIWORLD = args_cli.num_envs > 1 or args_cli.multiworld
if MULTIWORLD and (not args_cli.graph or args_cli.save_data):
    raise SystemExit("--num_envs > 1 / --multiworld needs --graph and no --save_data")
if args_cli.save_data and not (args_cli.dataset_dir and args_cli.dataset_name):
    raise SystemExit("--save_data needs --dataset_dir and --dataset_name")
if args_cli.graph and args_cli.pick_sweep:
    raise SystemExit("--graph takes --faults, not --pick_sweep")
if args_cli.faults and not args_cli.graph:
    raise SystemExit("--faults needs --graph")
SPEC = SPECS[args_cli.spec]
os.environ.setdefault("ISAACLAB_LOCAL_MODELS", str(ws_path("isaaclab") / "local_models"))

import pinocchio  # noqa: E402,F401  (before AppLauncher, as the collector: use Isaac Lab's pinocchio)

app_launcher = AppLauncher(args_cli)
simulation_app = app_launcher.app

SIM = open_layout(SPEC)

import warnings  # noqa: E402

import gymnasium as gym  # noqa: E402
import numpy as np  # noqa: E402
import torch  # noqa: E402
from isaaclab.envs import ManagerBasedRLEnv  # noqa: E402
from qpsolvers.warnings import SparseConversionWarning  # noqa: E402

warnings.filterwarnings("ignore", category=SparseConversionWarning, module="qpsolvers.conversions.ensure_sparse_matrices")

from openarm_agent import GR00T_SCRIPT_ROOT  # noqa: E402
from openarm_agent.runtime import quat  # noqa: E402
from openarm_agent.runtime.action_coord import adjust_action_coord  # noqa: E402
from openarm_agent.runtime.motion_variants import MotionChoice, effective_offsets, plan_motion, player_config  # noqa: E402
from openarm_agent.runtime.pick_perturb import OBJECT_OF_SKILL, PINCH, PickDelta, applied as pick_applied  # noqa: E402
from openarm_agent.runtime import skill_overrides  # noqa: E402
from openarm_agent.runtime.robo_api import TRAJECTORY_PLAYER_CONFIG, RoboAPI  # noqa: E402
from openarm_agent.runtime.run_log import RunLog, to_jsonable  # noqa: E402
from openarm_agent.runtime.sim_backend import STABILIZATION_STEPS, IsaacSimBackend  # noqa: E402
from openarm_agent.runtime.trace import (  # noqa: E402
    EpisodeTrace, HandBodies, collector_initial_poses, dr_record, skill_phase_poses, write_sidecar)
from utils import domain_randomization as dr  # noqa: E402
from utils.trajectory_player import TrajectoryPlayer  # noqa: E402


def episode_plan(tasks: dict) -> list[tuple[int, int]]:
    indices = args_cli.tasks if args_cli.tasks is not None else sorted(tasks)
    unknown = [i for i in indices if i not in tasks]
    if unknown:
        raise SystemExit(f"unknown task indices {unknown}; {SPEC.env_id} has {sorted(tasks)}")
    seeds = args_cli.seeds if args_cli.seeds is not None else list(range(args_cli.seed_start, args_cli.seed_start + args_cli.episodes))
    return [(task_index, seed) for task_index in indices for seed in seeds]


def make_env(out: Path):
    n = args_cli.num_envs
    env_cfg = SIM.build_env_cfg(args_cli.device, n, not args_cli.disable_fabric)
    SIM.apply_launcher_args(env_cfg, args_cli)
    env_cfg.terminations = None  # as the collector: episodes end on the flow, not on env terminations
    from openarm_agent.runtime import multiworld

    hook = None
    if multiworld.one_world_per_env():  # Isaac Lab 3.1: one env is a world of its own too, the task sets them up
        setup = multiworld.per_env_worlds_cfg(env_cfg, n)
    elif MULTIWORLD:
        setup = multiworld.replicated_cfg(env_cfg, n, visual_color=multiworld.replicated_visual_color(),
                                          light=multiworld.shared_light)
        hook = multiworld.PadFilterHook(n, setup["pad_prim_names"]).register()
        multiworld.keep_kinematic_pose_history()
        setup["vbd_kinematic_history_patch"] = True
    else:
        return gym.make(SIM.env_id, cfg=env_cfg).unwrapped
    if MULTIWORLD:
        env_cfg.scene.env_spacing = setup["env_spacing"] = args_cli.env_spacing
    env = gym.make(SIM.env_id, cfg=env_cfg).unwrapped
    if hook is not None:
        hook.check_fired()
    model = multiworld.newton_model(env)
    setup.update(pad_pairs_added=hook.added if hook is not None else env.finger_pad_filter_pairs,
                 world_count=int(model.world_count),
                 pad_check=multiworld.pad_check(model, n, setup["pad_prim_names"]))
    (out / "multiworld.json").write_text(json.dumps(setup, indent=1))
    if setup["world_count"] != n or not setup["pad_check"]["ok"]:
        raise SystemExit(f"multi-world set-up failed: {setup['world_count']} worlds, pad check {setup['pad_check']}")
    return env


BASE_MOTION = MotionChoice(args_cli.approach_path, args_cli.yaw_coupling, args_cli.yaw_offset, args_cli.pinch_dwell,
                           args_cli.paced, args_cli.place_clearance, args_cli.place_carry, args_cli.pick_hover)
PICK_SWEEP = ({int(s): PickDelta(**d) for s, d in json.loads(Path(args_cli.pick_sweep).read_text()).items()}
              if args_cli.pick_sweep else {})
REGISTRY = Path(args_cli.registry) if args_cli.registry else Path(__file__).resolve().parents[2] / "registry" / "registry.json"
OVERRIDES = (skill_overrides.from_registry(REGISTRY, [i.strip() for i in args_cli.skill_nodes.split(",") if i.strip()])
             if args_cli.skill_nodes else [])
def pick_t0(obj: str) -> float | None:
    """The pinch t a closure delta adds to: the registry override of the pouch's grasp, else None (collector's t)."""
    return skill_overrides.pinch_t(OVERRIDES, PINCH[obj][0])
GRAPH = json.loads(Path(args_cli.graph).read_text()) if args_cli.graph else None
DEPTH_NOISE = ((args_cli.depth_noise or "").split(",") + [None, None])[:2]
DEPTH_NOISE = tuple(d or None for d in DEPTH_NOISE)
if args_cli.depth_noise and not args_cli.perception:
    parser.error("--depth_noise: needs --perception")
FAULTS = {int(s): f for s, f in json.loads(Path(args_cli.faults).read_text()).items()} if args_cli.faults else {}


def start_joints(obs, ik) -> np.ndarray:
    """Arm joints (ARM_JOINTS order) from the obs, checked against the observed EEF positions by FK."""
    q = np.asarray(getattr(obs["robot_obs"]["robot_joint_pos"], "torch", obs["robot_obs"]["robot_joint_pos"])[0].cpu().numpy(),
                   float)[:14]
    fk = ik.fk(q)
    for side in ("left", "right"):
        seen = np.asarray(getattr(obs["robot_obs"][f"{side}_eef_pos"], "torch", obs["robot_obs"][f"{side}_eef_pos"])[0].cpu().numpy(), float)
        if np.linalg.norm(fk[f"{side}_eef_pos"] - seen) > 0.005:
            raise RuntimeError(f"robot_joint_pos[:14] is not ARM_JOINTS order: {side} FK {fk[f'{side}_eef_pos']} vs obs {seen}")
    return q


def choose_motion(obs, flow, pose_offsets, ik, lean: float = 0.0) -> tuple[MotionChoice, list | None]:
    base = replace(BASE_MOTION, lean=lean)
    if not args_cli.motion_select:
        return base, None
    from openarm_agent.verify.packing_reach import select_motion

    return select_motion(ik, start_joints(obs, ik), obs, flow, pose_offsets, base,
                         object_key=SPEC.objects["pouch"], side=SPEC.hand, pouch=OBJECT_OF_SKILL.get(flow[0]),
                         plate_key=SPEC.objects["plate"])


def capture_head(backend) -> dict:
    """Head stereo RGB, left depth, intrinsics and the cameras' reported (nominal) poses: what a robot's own head
    camera gives. The Pour-Water capture's head-rig correction reads the zed_camera prim from the USD stage, which the
    Newton scene of Isaac Lab 3.0 does not expose ("invalid prim"); the rig's reset randomization (+-5 mm, +-1 deg)
    then acts as an extrinsic calibration error, which perception.pouch re-fits against the table plane."""
    from openarm_agent.runtime.sim_backend import HEAD_CAMERAS, _np as bnp

    i = getattr(backend, "env_index", 0)  # multiworld.EnvSlot; 0 for the one-env backend
    cap = {"env_origin": bnp(backend.env.scene.env_origins)[i]}
    for cam_name in HEAD_CAMERAS:
        cam = backend.env.scene[cam_name]
        pre = "left" if "left" in cam_name else "right"
        cap[f"{pre}_rgb"] = bnp(cam.data.output["rgb"])[i][..., :3].astype(np.uint8)
        if pre == "left":
            cap["left_depth"] = bnp(cam.data.output["distance_to_image_plane"])[i].squeeze(-1).astype(np.float32)
        cap[f"{pre}_K"] = bnp(cam.data.intrinsic_matrices)[i]
        cap[f"{pre}_pos_w"] = bnp(cam.data.pos_w)[i].astype(float)
        cap[f"{pre}_quat_w_ros"] = bnp(cam.data.quat_w_ros)[i].astype(float)
    return cap


def capture_wrist(backend, side: str = "right") -> dict:
    """Wrist RGB-D of the picking hand and its intrinsics. The depth is the ideal render depth; perception.in_hand adds
    the sensor's noise. No pose: cam.data.pos_w of a camera on a robot link is stale on Newton (30 cm off the link's
    kinematics, 2026-12-23), use the arm joints and the mount instead."""
    from openarm_agent.runtime.sim_backend import _np as bnp

    i = getattr(backend, "env_index", 0)
    cam = backend.env.scene[f"{side}_wrist_cam"]
    return {"wrist_rgb": bnp(cam.data.output["rgb"])[i][..., :3].astype(np.uint8),
            "wrist_depth": bnp(cam.data.output["distance_to_image_plane"])[i].squeeze(-1).astype(np.float32),
            "wrist_K": bnp(cam.data.intrinsic_matrices)[i]}


def obs_pose(obs, key: str) -> np.ndarray:
    row = obs["scene_obs"][key]
    return np.asarray(getattr(row, "torch", row)[0].cpu().numpy(), float)


def believed_pouch(pose, err: dict) -> np.ndarray:
    """Pouch pose off by a planar pouch-frame error {"dx", "dy" [m], "dyaw" [deg]}: P * E (the PickDelta frame="pouch"
    model of a camera error, expressed on the pose the planner reads instead of on the skill constants)."""
    from openarm_agent.runtime import quat
    from scipy.spatial.transform import Rotation

    p = np.asarray(pose, float).copy()
    r = quat.to_rotation(p[3:7])
    p[:3] = p[:3] + r.apply([float(err.get("dx", 0.0)), float(err.get("dy", 0.0)), 0.0])
    p[3:7] = quat.from_rotation(r * Rotation.from_euler("z", float(err.get("dyaw", 0.0)), degrees=True))
    return p


def run_graph(api, backend, flow, pose_offsets, ik, seed, task_index=0) -> tuple[int, dict]:
    """Play the flow through the execution graph (Packing M3a); returns (env steps, sidecar record)."""
    from utils import constants as C

    from openarm_agent.graph import exec_graph
    from openarm_agent.runtime.packing_graph import (PackingGraph, Plan, StepCap, closed_prefix, segment_lengths,
                                                     starts_from_lengths)

    side = SPEC.hand
    obj = OBJECT_OF_SKILL[flow[0]]  # the task's pouch (m2_qlatch / sata_cable / tie_bag)
    names = list(api.player.pink_hand_joint_names)
    cols = [14 + i for i, n in enumerate(names) if n.startswith("R_" if side == "right" else "L_")]
    if cols != list(range(cols[0], cols[0] + len(cols))):
        raise RuntimeError(f"{side} hand columns are not contiguous: {cols}")
    hand_cols = slice(cols[0], cols[-1] + 1)
    release = C.SKILLS[flow[0]][side]["release"]  # injected drops open to the pick's release pattern, like a release
    open_hand = api.player.create_hand_joint_positions(False, False, None, None, release, release)[[c - 14 for c in cols]]
    grasp_pattern = C.SKILLS[flow[0]][side]["grasp"]

    def planner(obs, plan_flow, offsets, faults, prefix_pattern, restart=False, poses=None):
        if poses is None and faults.get("pouch_error"):  # S4: a believed pouch pose = simulator pose * pouch-frame error
            poses = {"pouch": believed_pouch(obs_pose(obs, SPEC.objects["pouch"]), faults["pouch_error"]),
                     "plate": obs_pose(obs, SPEC.objects["plate"])}
        if poses is not None:  # M3b: plan on the perceived pouch / tray poses (the simulator's are not read)
            from openarm_agent.runtime.motion_variants import _PoseRow

            obs = {**obs, "scene_obs": {**obs["scene_obs"], SPEC.objects["pouch"]: _PoseRow(poses["pouch"]),
                                        SPEC.objects["plate"]: _PoseRow(poses["plate"])}}
        delta = PickDelta(**faults["pick_delta"]) if faults.get("pick_delta") else None
        with pick_applied(delta, obj=obj, t0=pick_t0(obj)):
            if plan_flow[0] == flow[0]:
                choice, previews = choose_motion(obs, plan_flow, offsets, ik, (poses or {}).get("lean", 0.0))
            else:  # home only (the pouch was dropped into the tray)
                choice, previews = MotionChoice(paced=BASE_MOTION.paced), None
            waypoints, labels, plan_obs = plan_motion(obs, plan_flow, collector_initial_poses(obs), SPEC.env_id, offsets,
                                                      choice, SPEC.objects.get("pouch"), side=side)
            phases = skill_phase_poses(plan_obs, plan_flow, SPEC.env_id, effective_offsets(offsets, choice))
            if restart:  # recoveries leave the hand at the release pattern: start from it, no snap to fully open
                waypoints[0] = {**waypoints[0], f"{side}_release_pattern": release}
            if prefix_pattern:
                waypoints = [closed_prefix(waypoints[0], prefix_pattern, side)] + waypoints
                labels = [{"step": "open_in_place", "index": 0}] + labels
            actions = api.plan_actions(waypoints)
            lengths = segment_lengths(api.player, waypoints)
        if sum(lengths) != len(actions):
            raise RuntimeError(f"segment lengths {sum(lengths)} != {len(actions)} actions")
        return Plan(plan_flow, waypoints, labels, actions, starts_from_lengths(lengths),
                    info={"motion": choice.as_dict(), "previews": previews, "skill_phase_poses": phases,
                          "pick_delta": delta.as_dict() if delta else None})

    snapshot = None
    if args_cli.perception_dump:
        cam_dir = Path(args_cli.out).resolve() / "episodes" / f"{task_index}_{seed}_cam"

        def snapshot(tag):
            from openarm_agent.runtime.sim_backend import _np as bnp

            cap = {**capture_head(backend), **capture_wrist(backend, SPEC.hand)}
            rig = backend.env.scene["zed_camera"]
            i = getattr(backend, "env_index", 0)
            cap["rig_root_pos_w"] = bnp(rig.data.root_pos_w)[i].astype(float)
            cap["rig_root_quat_w"] = bnp(rig.data.root_quat_w)[i].astype(float)
            obs = backend.obs
            gt = {f"gt_{n}_pose": np.asarray(getattr(obs["scene_obs"][k], "torch", obs["scene_obs"][k])[0].cpu().numpy(), float)
                  for n, k in SPEC.objects.items()}
            eef = {k: np.asarray(getattr(obs["robot_obs"][k], "torch", obs["robot_obs"][k])[0].cpu().numpy(), float)
                   for k in ("right_eef_pos", "right_eef_quat", "left_eef_pos", "left_eef_quat")}
            joints = obs["robot_obs"]["robot_joint_pos"]
            eef["joint_pos"] = np.asarray(getattr(joints, "torch", joints)[0].cpu().numpy(), float)
            cam_dir.mkdir(parents=True, exist_ok=True)
            np.savez_compressed(cam_dir / f"{tag}.npz", quat_order=np.array(quat.SIM_QUAT_ORDER), **cap, **gt, **eef)

    perception = capture = None
    if args_cli.perception:
        from openarm_agent.perception.pose import Sam3Http
        from openarm_agent.perception.in_hand import HeadWristPerception
        from openarm_agent.perception.pose import camera_depth_noise
        from openarm_agent.perception.pouch import PouchPerception
        from openarm_agent.runtime.packing_graph import uses_wrist

        wrist = uses_wrist(GRAPH)
        head_noise, wrist_noise = DEPTH_NOISE
        perception = (HeadWristPerception if wrist else PouchPerception)(
            Sam3Http(args_cli.sam3_url, timeout_s=60), pouch=obj, depth_noisy=head_noise is not None,
            **({"pinch_t": pick_t0(obj) or PINCH[obj][1]} if wrist else {}))
        noise_rng = np.random.default_rng([seed, task_index])

        def capture():
            cap = capture_head(backend)
            if wrist:
                cap.update(capture_wrist(backend, SPEC.hand))
                joints = backend.obs["robot_obs"]["robot_joint_pos"]
                cap["hand_joints"] = np.asarray(getattr(joints, "torch", joints)[0].cpu().numpy(), float)[-12:]
                if wrist_noise:
                    cap["wrist_depth"] = camera_depth_noise(cap["wrist_depth"], cap["wrist_K"][0, 0], noise_rng, wrist_noise)
            if head_noise:
                cap["left_depth"] = camera_depth_noise(cap["left_depth"], cap["left_K"][0, 0], noise_rng, head_noise)
            return cap

    ex = PackingGraph(backend, planner, flow, pose_offsets, open_hand=open_hand, grasp_pattern=grasp_pattern,
                      faults=FAULTS.get(seed), max_steps=args_cli.max_steps, pouch_key=SPEC.objects["pouch"],
                      plate_key=SPEC.objects["plate"], side=side, hand_cols=hand_cols, snapshot=snapshot,
                      perception=perception, capture=capture, look_clear=args_cli.look_clear or None)
    try:
        out = exec_graph.run(GRAPH, ex.handlers(), {})
    except StepCap as exc:
        out = {"end": None, "result": "harness", "reason": f"step cap: {exc}", "trace": []}
    except (RuntimeError, ValueError) as exc:  # e.g. the pouch FEM diverged and the env's observation failed
        if isinstance(exc, KeyError) or "outcome" in str(exc):
            raise
        out = {"end": None, "result": "harness", "reason": f"simulator error: {type(exc).__name__}: {str(exc)[:160]}",
               "trace": []}
        print(f"[task_runner] seed {seed}: {out['reason']}", flush=True)
    record = {"graph": GRAPH["id"], "end": out["end"], "result": out["result"], "reason": out["reason"],
              "path": out["trace"], "events": ex.events, "plans": ex.plans, "faults": FAULTS.get(seed),
              "pick_attempts": ex.pick_attempts, "place_attempts": ex.place_attempts}
    return ex.steps, record


def run_episode(env, backend, api, recorder, tasks, task_index, seed, idle_np, out: Path, ik=None) -> dict:
    t0 = time.monotonic()
    name = f"{task_index}_{seed}"
    SIM.start_episode(env, task_index, seed)
    api.reset(seed=seed, task_index=task_index)  # seeds NumPy/torch, env.reset(seed), opens the RunLog episode
    idle = torch.tensor(idle_np[None], dtype=torch.float, device=args_cli.device)
    episode_idle = idle if args_cli.no_domain_rand else dr.add_idle_action_noise(idle)
    episode_idle_np = episode_idle[0].detach().cpu().numpy().astype(float)
    for _ in range(STABILIZATION_STEPS):
        backend.step(episode_idle_np)
    api.sync()
    params = None if args_cli.no_domain_rand else dr.sample_episode_params()
    pose_offsets = None if params is None else params["pose_offsets"]

    obs = backend.obs
    flow = tasks[task_index]["flow"]
    if GRAPH is None:
        choice, previews = choose_motion(obs, flow, pose_offsets, ik)
        waypoints, labels, plan_obs = plan_motion(obs, flow, collector_initial_poses(obs), SPEC.env_id, pose_offsets,
                                                  choice, SPEC.objects.get("pouch"), side=SPEC.hand)
        phases = skill_phase_poses(plan_obs, flow, SPEC.env_id, effective_offsets(pose_offsets, choice))
    target = SIM.target(env)
    objects_at_start = {n: np.asarray(getattr(obs["scene_obs"][k], "torch", obs["scene_obs"][k])[0].cpu().numpy(), float)
                        for n, k in SPEC.objects.items()}

    trace = EpisodeTrace(SPEC.objects, video_path=out / "videos" / f"{name}.mp4" if args_cli.episode_video else None,
                         hand_bodies=HandBodies.of(env, SPEC.hand, getattr(backend, "env_index", 0)))
    backend.observers.append(trace)
    if recorder is not None:
        recorder.start(seed, task_index=task_index)
        backend.recorder = recorder
    graph_record = None
    try:
        if GRAPH is None:
            steps = api.play_waypoints(waypoints, continuation=False, settle_steps=0)
        else:
            steps, graph_record = run_graph(api, backend, flow, pose_offsets, ik, seed, task_index)
        if graph_record is not None and graph_record["reason"].startswith("simulator error"):
            success, subtask = False, {}
        else:
            success = bool(backend.task_done())
            subtask = backend.subtask_terms()
    finally:
        backend.observers.remove(trace)
        backend.recorder = None
    saved = None
    if recorder is not None:
        from openarm_agent.runtime.recorder import packing_recovered

        saved = recorder.finish(success, [], recovered=None if graph_record is None else packing_recovered(graph_record))
    trace_path = trace.save(out / "episodes" / f"{name}.npz")

    result = {
        "task_index": task_index, "seed": seed, "success": success, "target": target,
        "subtask_terms": subtask, "steps": steps, "trace_steps": len(trace), "wall_s": round(time.monotonic() - t0, 2),
        "dataset": saved,
    }
    if MULTIWORLD:
        result["env_index"] = backend.env_index
    if graph_record is not None:
        result["graph"] = {k: graph_record[k] for k in ("end", "result", "reason", "pick_attempts", "place_attempts")}
        result["graph"]["outcomes"] = [f"{e['node']}:{e['outcome']}" for e in graph_record["events"]]
    record = {
        **result,
        "env_id": SPEC.env_id, "task": tasks[task_index]["description"], "flow": flow,
        "dr": dr_record(params), "skill_overrides": [o.as_dict() for o in OVERRIDES],
        "idle_action": episode_idle_np, "objects_at_start": objects_at_start, "trace": Path(trace_path).name,
    }
    if graph_record is None:
        record.update({
            "motion": {**choice.as_dict(), "selected": args_cli.motion_select, "previews": previews},
            "pose_offsets_applied": effective_offsets(pose_offsets, choice),
            "pick_delta": PICK_SWEEP[seed].as_dict() if seed in PICK_SWEEP else None,
            "waypoints": [{**label, **wp} for label, wp in zip(labels, waypoints)],
            "skill_phase_poses": phases,
        })
    else:
        record["graph_run"] = graph_record
    write_sidecar(out / "episodes" / f"{name}.json", record)
    api.log.end_episode(success, reason="task_done" if success else "task_not_done", task_index=task_index, target=target)
    with open(out / "results.jsonl", "a", encoding="utf-8") as fh:
        fh.write(json.dumps(to_jsonable(result)) + "\n")
    print(f"[task_runner] task {task_index} seed {seed} target={target} success={success} "
          f"steps={steps} wall={result['wall_s']} s", flush=True)
    return result


def main():
    out = Path(args_cli.out).resolve()
    out.mkdir(parents=True, exist_ok=True)
    tasks = SPEC.tasks()
    plan = episode_plan(tasks)
    meta = {
        "spec": SPEC.name, "env_id": SPEC.env_id, "plan": plan, "quat_order": quat.SIM_QUAT_ORDER,
        "gr00t_script": str(GR00T_SCRIPT_ROOT), "isaaclab": str(ws_path("isaaclab")), "sim_layout": SIM.name, "sim_env_id": SIM.env_id, "domain_rand": not args_cli.no_domain_rand,
        "motion": {**BASE_MOTION.as_dict(), "motion_select": args_cli.motion_select},
        "graph": GRAPH["id"] if GRAPH else None, "faults": args_cli.faults,
        "skill_overrides": [o.as_dict() for o in OVERRIDES],
        "argv": sys.argv, "tasks": {i: tasks[i]["description"] for i in sorted(tasks)},
    }
    meta["num_envs"] = args_cli.num_envs
    log = RunLog(out, meta=meta, record_video=False)
    env = make_env(out)
    SIM.start_episode(env, plan[0][0])
    ik = None
    if args_cli.motion_select:
        from openarm_agent.verify.ik_replay import ArmIK

        ik = ArmIK()
    if MULTIWORLD:
        results = run_multiworld(env, log, tasks, plan, meta, out, ik)
        finish(results, out, log, env)
        return
    backend = IsaacSimBackend(env, args_cli.device, idle_action=None, task_done_fn=SIM.task_done_fn(),
                              perception_objects=())
    backend.obs, _ = env.reset()  # the collector takes its idle action from this first reset pose
    idle_np = adjust_action_coord(TrajectoryPlayer(env, initial_obs=backend.obs, **TRAJECTORY_PLAYER_CONFIG).get_idle_action_np())
    api = RoboAPI(backend, log, task=SPEC.env_id, player_config=player_config(BASE_MOTION))
    recorder = None
    if args_cli.save_data:
        from openarm_agent.runtime.recorder import EpisodeRecorder

        # every task of the spec: one dataset is filled by one process per task (Packing M4), and tasks.jsonl is
        # written once, by the first episode of each split
        entries = [{"task_index": i, "task": tasks[i]["description"]} for i in sorted(tasks)]
        recorder = EpisodeRecorder(args_cli.dataset_dir, args_cli.dataset_name, plan[0][0], entries[0]["task"],
                                   domain_rand=not args_cli.no_domain_rand, tasks=entries)
    if not args_cli.no_domain_rand:
        dr.DR_CONFIG.print_config()
    results = []
    with skill_overrides.applied(OVERRIDES):
        for task_index, seed in plan:
            if not simulation_app.is_running():
                break
            if args_cli.skip_done and (out / "episodes" / f"{task_index}_{seed}.json").exists():
                continue
            obj = OBJECT_OF_SKILL[tasks[task_index]["flow"][0]]
            with torch.inference_mode(), pick_applied(PICK_SWEEP.get(seed), obj=obj, t0=pick_t0(obj)):
                results.append(run_episode(env, backend, api, recorder, tasks, task_index, seed, idle_np, out, ik=ik))
    finish(results, out, log, env)


def finish(results, out: Path, log, env, extra: dict | None = None):
    by_task = {}
    for r in results:
        by_task.setdefault(r["task_index"], []).append(r["success"])
    summary = {str(t): f"{sum(v)}/{len(v)}" for t, v in sorted(by_task.items())}
    (out / "summary.json").write_text(json.dumps({"success": summary, "episodes": len(results), **(extra or {})}, indent=1))
    print(f"[task_runner] done: {summary}", flush=True)
    log.close()
    env.close()


def run_multiworld(env, log, tasks, plan, meta, out: Path, ik) -> list[dict]:
    """--num_envs > 1: every env runs whole episodes (run_episode on its own EnvSlot / RoboAPI), task by task (the
    target pouch is a process-wide setting, so all envs play the same task at a time)."""
    from collections import deque

    from openarm_agent.runtime.multiworld import Lockstep, slice_obs

    n = env.num_envs
    with torch.inference_mode():
        obs, _ = env.reset()
    idle_np = adjust_action_coord(TrajectoryPlayer(env, initial_obs=slice_obs(obs, 0, n),
                                                   **TRAJECTORY_PLAYER_CONFIG).get_idle_action_np())
    lock = Lockstep(env, args_cli.device, hold_action=idle_np, task_done_fn=SIM.task_done_fn())
    lock.obs = obs
    lock.refresh_obs()
    slot_logs = [RunLog(out / "slots" / f"env_{i}", meta={**meta, "env_index": i}, record_video=False) for i in range(n)]
    apis = [RoboAPI(slot, slot_logs[slot.env_index], task=SPEC.env_id, player_config=player_config(BASE_MOTION))
            for slot in lock.slots]
    results, t0 = [], time.monotonic()
    order = list(dict.fromkeys(t for t, _ in plan))
    with skill_overrides.applied(OVERRIDES), torch.inference_mode():
        for task_index in order:
            seeds = deque(s for t, s in plan if t == task_index
                          and not (args_cli.skip_done and (out / "episodes" / f"{task_index}_{s}.json").exists()))
            if not seeds:
                continue
            SIM.start_episode(env, task_index)

            def worker(slot, seeds=seeds, task_index=task_index):
                while seeds and simulation_app.is_running():
                    seed = seeds.popleft()
                    results.append(run_episode(env, slot, apis[slot.env_index], None, tasks, task_index, seed, idle_np,
                                               out, ik=ik))

            lock.run([worker] * min(n, len(seeds)))
    wall = time.monotonic() - t0
    for slot_log in slot_logs:
        slot_log.close()
    timing = {"num_envs": n, "env_steps": lock.env_steps, "wall_s": round(wall, 1),
              "env_steps_per_s": round(lock.env_steps / wall, 2) if wall > 0 else None,
              "episode_steps": int(sum(r["steps"] for r in results)),
              "episodes_per_h": round(len(results) / wall * 3600, 1) if wall > 0 else None}
    with open(out / "summary_timing.json", "w", encoding="utf-8") as fh:
        json.dump(timing, fh, indent=1)
    print(f"[task_runner] multiworld timing: {timing}", flush=True)
    return results


if __name__ == "__main__":
    try:
        main()
    except BaseException:
        # simulation_app.close() ends the process at once: print the error first or it is lost (exit code 0).
        import traceback

        traceback.print_exc()
        sys.stdout.flush()
        sys.stderr.flush()
        raise
    finally:
        simulation_app.close()
