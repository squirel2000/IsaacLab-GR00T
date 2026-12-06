"""Episode runner: the Pour-Water flow through RoboAPI in the GUI (skills, VLA segments, execution graph).

The Pour-Water task-0 subtask flow, played subtask by subtask
the way data_collect_agent.py does, checked with the same signals (mug_placed, then task_done).
Each episode also saves the head stereo RGB-D + ground-truth poses (perception/<seed>_<stage>.npz)
for the offline SAM3 + depth pose check.

GUI only: --headless is refused.

    python -m openarm_agent run --seeds 0-49 --run_dir <repo>/agents/openarm-agentbot/var/runs/<name>

Deployed runs go through tools/chain_local.sh, which adds the common flags.
"""

import argparse
import faulthandler
import json
import signal
import sys
from pathlib import Path

TASK = "Isaac-Pour-Water-OpenArm-DexHand-v0"
TASK_INDEX = 0
COLLECT = globals().get("COLLECT", False)
AGENT_ROOT = Path(__file__).resolve().parents[2]
COLLECT_GRAPH = AGENT_ROOT / "registry/graph_collect_pour_water_v1.json"
COLLECT_PIPELINE = "pipeline.collect_pour_water.v1"

parser = argparse.ArgumentParser(description="Pour-Water episodes through the robo API (skills, VLA, execution graph).")
parser.add_argument("--seeds", default="0-49", help="Range a-b (inclusive) or comma list.")
parser.add_argument("--run_dir", required=True)
parser.add_argument("--no_capture", action="store_true", help="Skip saving head RGB-D + GT poses.")
parser.add_argument("--head_camera", choices=["sim640", "hd720"], default="sim640",
                    help="sim640: scene default (640x480, USD aperture). hd720: ZED 2i HD720 raw capture (Phase 2).")
parser.add_argument("--hd720_fx", type=float, default=None, help="HD720 fx/fy in px (real SN.conf); default placeholder.")
parser.add_argument("--fixed_head_camera", action="store_true",
                    help="Disable the env-level head-camera pose randomizer (+-5 mm, +-1 deg) so the rendered pose is known.")
parser.add_argument("--skills_override", default=None,
                    help="Python file defining SKILLS_OVERRIDE; applied in memory only.")
parser.add_argument("--pick_check", action="store_true",
                    help="Play the first skill of the first subtask alone and record whether the mug was lifted.")
parser.add_argument("--domain_rand", action="store_true",
                    help="Collector DR per episode (seeded by the seed): idle-pose noise before stabilization and pick/place "
                         "pose offsets, as data_collect_agent.py does with DR on.")
parser.add_argument("--per_skill_check", action="store_true",
                    help="Play every skill of every subtask alone and check() after each (where a failure starts).")
parser.add_argument("--capture_only", action="store_true",
                    help="Reset, save the head capture, play nothing (offline pose evaluation).")
parser.add_argument("--perception_objects", default="mug,mug_mat",
                    help="Objects in a calibration capture (no --perception_cal): perception_rows.jsonl rows, "
                         "e.g. mug,mug_mat,bottle to measure the bottle estimate offline.")
parser.add_argument("--pose_estimates", default=None,
                    help="JSON {seed: {objects: {mug|mat: {pos, quat}}, gt: {...}}}; PICK_AND_PLACE_MUG "
                         "targets these poses instead of the simulator's. The reset GT must match the file.")
parser.add_argument("--look_away", default=None,
                    help="dx,dy,dz (m): move the left hand by this before the reset capture so it does not hide the mug, "
                         "then (unless --capture_only) back to its idle pose before the skills (Phase 2 'look pose').")
parser.add_argument("--vla", default=None,
                    help="host:port of a FluxVLA GR00T N1.7 policy server (Phase 3); use with --head_camera sim640.")
parser.add_argument("--vla_full", action="store_true",
                    help="P3.1: the VLA drives the whole episode (no skills), up to --vla_max_steps or task_done.")
parser.add_argument("--vla_max_steps", type=int, default=1495, help="Eval-harness timeout (1495 steps).")
parser.add_argument("--vla_hybrid", action="store_true",
                    help="P3.2: skill to the mug-pick approach, VLA picks (until lifted), skill to the place approach, VLA "
                         "places (until mug_placed), skills for the rest (retract, pour).")
parser.add_argument("--pose_error_mm", type=float, default=None,
                    help="P3.3: the skills target mug/mat poses shifted by this many mm in xy, in a per-seed random "
                         "direction (same draw for every arm); the simulator keeps the true poses.")
parser.add_argument("--vla_segment_steps", type=int, default=400, help="Step budget of each hybrid VLA segment.")
parser.add_argument("--repair", action="store_true",
                    help="P3.4: when the hybrid fails, a Codex agent (recovery/repair.py) gets coarse tools to save the episode.")
parser.add_argument("--repair_model", default="gpt-6.1-sol")
parser.add_argument("--repair_effort", default="medium")
parser.add_argument("--codex_cli", default="codex")
parser.add_argument("--repair_max_cells", type=int, default=8)
parser.add_argument("--repair_max_tokens", type=int, default=150_000)
parser.add_argument("--vla_hold", choices=["left", "right"], default=None,
                    help="Phase 4: keep this arm and hand at their segment-start joint pose during VLA segments.")
parser.add_argument("--shake", action="store_true",
                    help="Phase 4: lift-and-shake grasp verifier after the VLA pick; a failed shake is a failure.")
parser.add_argument("--live_perception", action="store_true",
                    help="Phase 4: skill targets and estimate() come from ZED 2i noisy depth + SAM3 in the episode.")
for flag in ('mug_prompt_fallback', 'clear_view_v2', 'proprio_lift', 'reach_guard'):
    parser.add_argument('--' + flag, action='store_true', help='R3-F opt-in ' + flag.replace('_', ' '))
parser.add_argument("--sam3_url", default="http://127.0.0.1:8114")
parser.add_argument("--perception_cal", default=None, help="Calibration JSON (live_perception.calibrate) for --live_perception.")
parser.add_argument("--recovery_lib", default=None,
                    help="Phase 4: recovery-skill library JSON (recovery/library.py), or an M2 registry JSON (registry/skill_registry.py).")
parser.add_argument("--registry", default=None, help="M2: skill registry JSON to check this run against.")
parser.add_argument("--registry_pipeline", default=None,
                    help="M2: pipeline node id; the run's settings must match its verified BOM, and recovery lookup "
                         "skips skills whose couplings with that BOM have no passed evidence.")
parser.add_argument("--exec_graph", default=None,
                    help="M3: execution graph JSON (graph/exec_graph.py) run instead of run_hybrid_deploy + recovery; needs "
                         "--vla_hybrid --vla_stops; with --registry, the graph is checked against the registry first.")
parser.add_argument("--g5_mm", default=None,
                    help="M3: 'placed,retry' (mm) overriding deploy_verifiers PLACED_DIST_MM / RETRY_DIST_MM "
                         "(candidate verifier.placed_g5.v2 = 12,10.5).")
parser.add_argument("--registry_strict", action="store_true", help="M2: refuse to run when the registry check fails.")
parser.add_argument("--learn", action="store_true",
                    help="Phase 4: after a successful LLM repair the agent writes a candidate recovery skill.")
parser.add_argument("--inject", default=None, choices=["mug_near_mat", "mug_on_table"],
                    help="Phase 4: no hybrid; put the mug in a failure state after reset, then recover.")
parser.add_argument("--verify_skill", default=None, help="Phase 4: run this library skill id (candidate) on every episode.")
parser.add_argument("--repair_prompt", default=None, help="Repair system prompt file (default: composed repair modules).")
parser.add_argument("--repair_cards", action="store_true", help="Include BOM skill cards in the repair prompt.")
parser.add_argument("--result_format", choices=("dict", "summary"), default="dict",
                    help="Format printed API results and errors in repair cells.")
parser.add_argument("--raise_on_failure", action="store_true", help="Raise on motions more than 25 mm short.")
parser.add_argument("--reset_check", action="store_true",
                    help="Phase 4: if the bottle is not upright after the reset (DR idle noise put the right hand into it), "
                         "redraw the idle noise (objects unchanged) up to RESET_RETRIES times.")
parser.add_argument("--right_idle_shift", default=None,
                    help="P4b: dx,dy,dz (m) added to the right hand's idle position after the DR noise, with the noise "
                         "toward the bottle capped (reset_pose.RIGHT_IDLE_MAX), to keep its fingers off the bottle.")
parser.add_argument("--grasp_residual", default=None,
                    help="R3: rl_grasp checkpoint; recovery skill_pick plays the pick skill plus this residual.")
parser.add_argument("--place_mode", choices=["open", "measure", "vla"], default="open",
                    help="Recovery skill_place: open loop, perception with one retry, or VLA placement.")
parser.add_argument("--residual_in_hand_mm", default=None,
                    help="R3: 'x,y,z' mug-in-EEF offset of residual grasps vs the base skill (mm); skill_place "
                         "compensates it. R2 ckpt 99: -8.6,3.7,7.4 (median R2 - R0 over passed grasp-bench seeds).")
parser.add_argument("--debug_perception", default=None, help="Opt-in diagnostic RGB/masks/depth and GT projections directory.")
parser.add_argument("--debug_pick_trace", default=None, help="Opt-in diagnostic simulator pick trace directory.")
parser.add_argument("--deploy_verifiers", action="store_true", help="Use perception/proprioception recovery verifiers.")
parser.add_argument("--vla_signal_log", default=None,
                    help="M1-5: JSONL of per-step thumb gap / hand height (+ diagnostic truth) in hybrid VLA segments.")
parser.add_argument("--vla_stops", default=None,
                    help='M1-5 deployable hybrid (needs --deploy_verifiers): JSON {"pick": PickStop kwargs, "place": ReleaseStop kwargs}.')
parser.add_argument("--verifier_log", default=None, help="Phase A candidate/GT calibration log directory.")
parser.add_argument("--calib_pick_offset", default=None, help="Calibration-only pick dx,dy in metres.")
parser.add_argument("--calib_tip", action="store_true", help="Calibration-only side-lying mug after injection.")
parser.add_argument("--phase", default="P0b")
parser.add_argument("--arm", default="B_robo_api_replay")
if COLLECT:
    parser.prog = "python -m openarm_agent collect"
    parser.add_argument("--dataset_dir", type=Path, required=True)
    parser.add_argument("--dataset_name", required=True)
    parser.add_argument("--num_success", type=int, required=True,
                        help="Target total number of clean successes, including existing episodes.")
    parser.set_defaults(
        exec_graph=str(COLLECT_GRAPH), registry_pipeline=COLLECT_PIPELINE,
        registry=str(AGENT_ROOT / "registry/registry.json"), recovery_lib=str(AGENT_ROOT / "registry/registry.json"),
        perception_cal=str(AGENT_ROOT / "assets/cal_sim640.json"),
        grasp_residual=str(AGENT_ROOT / "assets/rrl_r2_perceived_model_99.pt"),
        place_mode="measure", deploy_verifiers=True, proprio_lift=True, reach_guard=True,
        mug_prompt_fallback=True, clear_view_v2=True, domain_rand=True, reset_check=True,
        fixed_head_camera=True, look_away="0,0.15,0.10", right_idle_shift="-0.015,-0.03,0.015",
    )
    collect_args, _ = parser.parse_known_args()
    if collect_args.vla is not None or collect_args.vla_full or collect_args.vla_hybrid or collect_args.vla_stops:
        parser.error("collect does not support --vla or VLA modes")
    if not collect_args.live_perception:
        parser.error("collect requires --live_perception")
    if (collect_args.place_mode != "measure" or not collect_args.grasp_residual
            or not collect_args.perception_cal or not collect_args.recovery_lib):
        parser.error("collect requires calibrated perception, a residual checkpoint, measured place and a recovery library")
    if (collect_args.capture_only or collect_args.pose_estimates is not None or collect_args.pose_error_mm is not None
            or collect_args.inject or collect_args.verify_skill or collect_args.repair or collect_args.learn):
        parser.error("collect requires live pose estimates and the zero-token recovery path")
    name = collect_args.dataset_name
    if not name.strip() or name != name.strip() or name == "." or any(part in name for part in ("/", "\\", "..")):
        parser.error("--dataset_name must be a folder name")
    if collect_args.num_success < 1:
        parser.error("--num_success must be positive")
    if collect_args.head_camera != "sim640":
        parser.error("collect requires --head_camera sim640 for the reference video dimensions")
    if collect_args.registry_pipeline != COLLECT_PIPELINE:
        parser.error(f"collect requires {COLLECT_PIPELINE}")

from isaaclab.app import AppLauncher

faulthandler.register(signal.SIGUSR1, all_threads=True)  # `kill -USR1 <pid>` prints every thread's stack (hang diagnosis)
AppLauncher.add_app_launcher_args(parser)
args_cli = parser.parse_args()
if args_cli.verifier_log or args_cli.calib_pick_offset is not None or args_cli.calib_tip:
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
    from openarm_agent.verify.calibration import calibration_args
    try:
        args_cli.calib_pick_offset = calibration_args(args_cli.verifier_log, args_cli.calib_pick_offset,
                                                     args_cli.calib_tip, args_cli.inject)
    except ValueError as exc:
        parser.error(str(exc))
if getattr(args_cli, "headless", False):
    raise SystemExit("GUI only: rerun without --headless.")
args_cli.enable_cameras = True


def parse_seeds(text: str) -> list[int]:
    if "-" in text:
        start, end = text.split("-")
        return list(range(int(start), int(end) + 1))
    return [int(s) for s in text.split(",") if s]


import pinocchio  # noqa: E402,F401  (import before the app starts, as in data_collect_agent.py)

app_launcher = AppLauncher(args_cli)
simulation_app = app_launcher.app

import carb  # noqa: E402

carb_settings = carb.settings.get_settings()
carb_settings.set_string("/current_env/robot_type", "openarm_linkerhand_o6")
carb_settings.set_int("/current_env/task_index", TASK_INDEX)

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from typing import cast  # noqa: E402

import gymnasium as gym  # noqa: E402
import numpy as np  # noqa: E402
import torch  # noqa: E402
from isaaclab.envs import ManagerBasedRLEnv  # noqa: E402
from isaaclab_tasks.manager_based.manipulation.playground_openarm.dexhand_bimanual.task_scenes.pour_water.mdp.terminations import task_done  # noqa: E402
from isaaclab_tasks.utils import parse_env_cfg  # noqa: E402

from openarm_agent import GR00T_SCRIPT_ROOT  # noqa: E402
from openarm_agent.runtime.action_coord import adjust_action_coord  # noqa: E402
from openarm_agent.runtime.robo_api import TRAJECTORY_PLAYER_CONFIG, UPRIGHT_MAX_TILT_DEG, RoboAPI  # noqa: E402
from openarm_agent.runtime.reset_pose import right_idle  # noqa: E402
from openarm_agent.runtime.run_log import Caps, RunLog  # noqa: E402
from openarm_agent.runtime.sim_backend import IsaacSimBackend  # noqa: E402
from openarm_agent.perception import zed2i as zed2i  # noqa: E402

# LinkerHand O6 thumb rest pose (pour_water_env_cfg.py a9d39203). Set here too, so a checkout without
# that commit does not reset the thumbs to ~0.3 rad and knock the bottle over.
THUMB_REST = {"L_thumb_cmc_yaw": 1.05, "R_thumb_cmc_yaw": 1.05}
import utils.domain_randomization as dr  # noqa: E402
from utils.trajectory_generators import TaskFlowCatalog  # noqa: E402
from utils.trajectory_player import TrajectoryPlayer  # noqa: E402

PICK_LIFT_M = 0.02  # left_mug_pick ends with a 3 cm leave move; 2 cm of mug rise counts as picked


def apply_skills_override(path: str) -> dict:
    """Load SKILLS_OVERRIDE from a file and put it in front of SKILLS for this task (memory only)."""
    import importlib.util

    from utils import constants as C

    spec = importlib.util.spec_from_file_location("skills_override", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    C.TASK_SKILL_OVERRIDES.setdefault(TASK, {}).update(module.SKILLS_OVERRIDE)
    return module.SKILLS_OVERRIDE


def sample_dr(seed: int, idle: np.ndarray, right_shift=None) -> tuple[np.ndarray, dict]:
    """The collector's per-episode DR draws, reproducible per seed: noisy idle action and pick/place pose offsets.
    right_shift (m) moves the right hand's noisy idle position and caps its noise toward the bottle (reset_pose)."""
    torch.manual_seed(int(seed))
    np.random.seed(int(seed))
    noisy_idle = dr.add_idle_action_noise(torch.tensor(idle, dtype=torch.float64)[None])[0].numpy()
    if right_shift is not None:
        noisy_idle = right_idle(noisy_idle, idle, shift=right_shift)  # and caps the noise toward the bottle
    return noisy_idle, dr.sample_episode_params()["pose_offsets"]


def check_estimate(entry: dict, data: dict, tol_m: float = 1e-3) -> dict:
    """Estimated poses of one seed, after checking this reset reproduces the capture they came from."""
    for name, gt in entry["gt"].items():
        err = float(np.abs(np.asarray(data[f"{name}_pos"]) - np.asarray(gt["pos"])).max())
        if err > tol_m:
            raise RuntimeError(f"{name} reset pose differs from the estimate's capture by {err * 1000:.1f} mm")
    return entry["objects"]


HANDOFF_LIFT_M = 0.02
RESET_RETRIES = 3
BOTTLE_DOWN_DEG = 3.0  # an upright bottle rests at <1 deg; P3.4 seed 6 started leaning 12 deg on the hand and fell later


def reset_valid(api) -> dict:
    """Initial-state verifier: the bottle stands after the reset (P4.1 seeds 15, 21: knocked by the right hand's DR idle
    pose during stabilization, before any skill or VLA step; ~5% of DR-on seeds, 0 with DR off)."""
    from openarm_agent.runtime.robo_api import tilt_deg

    tilt = tilt_deg(api._obs_data()["bottle_quat"])
    return {"ok": tilt <= BOTTLE_DOWN_DEG, "bottle_tilt_deg": tilt}


def handoff_lifted(check: dict) -> bool:
    return check["mug_dz_m"] >= HANDOFF_LIFT_M and check["mug_tilt_deg"] <= UPRIGHT_MAX_TILT_DEG


def shifted_object_poses(data: dict, seed: int, error_mm: float) -> dict:
    """mug/mat poses moved by error_mm in xy, each in its own direction drawn from the seed (P3.3)."""
    rng = np.random.default_rng(10_000 + seed)
    poses = {}
    for name in ("mug", "mat"):
        angle = rng.uniform(0.0, 2.0 * np.pi)
        pos = np.asarray(data[f"{name}_pos"], float).copy()
        pos[:2] += error_mm / 1000.0 * np.array([np.cos(angle), np.sin(angle)])
        poses[name] = {"pos": pos, "quat": np.asarray(data[f"{name}_quat"], float)}
    return poses


def without_approach_offsets(pose_offsets: dict | None) -> dict | None:
    """DR pose offsets with the approach terms zeroed: the hybrid hands over to the VLA at the approach point.

    P3.2 with DR on (2026-11-12): the VLA does not undo a shifted handoff point (place failures had a mean
    approach dz of -10 mm vs +5 mm in successes), so the handoff uses the nominal approach; idle-pose noise and
    the offsets of the skills played to the end (retract, pour) stay randomized.
    """
    if pose_offsets is None:
        return None
    out = {}
    for action, terms in pose_offsets.items():
        out[action] = dict(terms)
        for key in ("approach_xyz", "approach_rot"):
            if key in terms:
                out[action][key] = np.zeros_like(np.asarray(terms[key], dtype=float))
    return out


def run_hybrid(api, subtasks: dict, pose_offsets, segment_steps: int,
               object_poses: dict | None = None, shake: bool = False, signal_log=None) -> tuple[bool, str, dict]:
    """P3.2 hybrid PICK_AND_PLACE_MUG (skill moves, VLA grasps and releases), then the POUR subtask by skill.

    signal_log (M1-5, vla_stops.SignalLog) records per-step proprio and diagnostic truth around each stop rule.
    """
    pick, place, *rest = subtasks["PICK_AND_PLACE_MUG"]
    grasp = "mug_grasp"  # left_mug_pick / left_mat_mug_place grasp pattern (default constants)
    results = {"segments": []}
    seg = results["segments"]
    placed = lambda b: bool(b.subtask_terms()["mug_placed"])  # noqa: E731
    handoff_offsets = without_approach_offsets(pose_offsets)
    seg.append({"skill_approach": pick,
                **api.run_skill_to_approach(pick, pose_offsets=handoff_offsets, object_poses=object_poses)})
    # Smoke seed 0: the policy can carry the mug to the mat at <3 cm lift, so the handoff is 2 cm (the mat
    # top is ~0.8 cm) and a placement inside the pick segment skips the place segment.
    pick_stop = lambda b: placed(b) or handoff_lifted(api.check_quiet())  # noqa: E731
    if signal_log is not None:
        signal_log.start("pick")
    vla = api.vla_act(segment_steps, until=pick_stop if signal_log is None else lambda b: signal_log(b, pick_stop))
    seg.append({"vla": "pick", **vla, **api.check_quiet()})
    if not seg[-1]["subtask"]["mug_placed"]:
        if not handoff_lifted(seg[-1]):
            results["PICK_AND_PLACE_MUG"] = api.check()
            return False, "vla_pick_failed", results
        api.set_grasp_state("left", grasp)
        if shake:
            from openarm_agent.verify.grasp_verify import lift_and_shake

            seg.append({"shake": lift_and_shake(api)})
            if not seg[-1]["shake"]["passed"]:
                results["PICK_AND_PLACE_MUG"] = api.check()
                return False, "grasp_unstable", results
        seg.append({"skill_approach": place,
                    **api.run_skill_to_approach(place, continuation=True, pose_offsets=handoff_offsets,
                                               object_poses=object_poses)})
        if signal_log is not None:
            signal_log.start("place")
        vla = api.vla_act(segment_steps, until=placed if signal_log is None else lambda b: signal_log(b, placed))
        seg.append({"vla": "place", **vla, **api.check_quiet()})
    api.set_grasp_state("left", None)
    api.set_fingers("left", "open")
    api.run_skills(rest, continuation=True, pose_offsets=pose_offsets)
    check = api.check()
    results["PICK_AND_PLACE_MUG"] = check
    if not check["subtask"]["mug_placed"]:
        return False, "PICK_AND_PLACE_MUG_failed", results
    api.run_skills(subtasks["POUR_BOTTLE"], continuation=True, pose_offsets=pose_offsets)
    check = api.check()
    results["POUR_BOTTLE"] = check
    return bool(check["task_done"]), "" if check["task_done"] else "POUR_BOTTLE_failed", results


def run_hybrid_deploy(api, subtasks: dict, pose_offsets, segment_steps: int, object_poses: dict, make_tools,
                      stops: dict, signal_log=None) -> tuple[bool, str, dict]:
    """M1-5: run_hybrid with every decision from perception/proprio.

    The VLA segments stop on vla_stops.PickStop / ReleaseStop (thumb gap + FK hand rise), and the pour runs only
    through RepairTools.pour(), which gates on the perceived placement (G5). Simulator checks are logged as
    diag_gt for the report and never read here.
    """
    from openarm_agent.vla.stops import PickStop, ReleaseStop

    pick, place, *rest = subtasks["PICK_AND_PLACE_MUG"]
    results = {"segments": []}
    seg = results["segments"]
    handoff_offsets = without_approach_offsets(pose_offsets)
    seg.append({"skill_approach": pick,
                **api.run_skill_to_approach(pick, pose_offsets=handoff_offsets, object_poses=object_poses)})
    stop = PickStop(**stops["pick"])
    if signal_log is not None:
        signal_log.start("pick")
    vla = api.vla_act(segment_steps, until=stop if signal_log is None else lambda b: signal_log(b, stop))
    seg.append({"vla": "pick", **vla, "event": stop.event, "z_close": stop.z_close, "diag_gt": api.check_quiet()})
    if stop.event is None:
        return False, "vla_pick_failed", results
    if stop.event == "lifted":
        api.set_grasp_state("left", "mug_grasp")
        seg.append({"skill_approach": place,
                    **api.run_skill_to_approach(place, continuation=True, pose_offsets=handoff_offsets,
                                               object_poses=object_poses)})
        stop = ReleaseStop(**stops["place"])
        if signal_log is not None:
            signal_log.start("place")
        vla = api.vla_act(segment_steps, until=stop if signal_log is None else lambda b: signal_log(b, stop))
        seg.append({"vla": "place", **vla, "event": stop.event, "diag_gt": api.check_quiet()})
    api.set_grasp_state("left", None)
    api.set_fingers("left", "open")
    api.run_skills(rest, continuation=True, pose_offsets=pose_offsets)
    tools = make_tools()
    try:
        tools.pour()
    except RuntimeError as exc:
        results["pour_gate"] = {"refused": str(exc), "state": tools.check()}
        return False, "vla_place_unconfirmed", results
    results["pour_gate"] = {"state": tools.check()}
    check = api.check()  # harness outcome only
    results["POUR_BOTTLE"] = check
    return bool(check["task_done"]), "" if check["task_done"] else "POUR_BOTTLE_failed", results


def left_hand_bodies(api) -> dict:
    """M4 diagnostic only: world positions of the left hand/arm bodies and the arm joint positions (approach geometry)."""
    robot = getattr(getattr(api.backend, "env", None), "scene", {})
    try:
        robot = robot["robot"]
    except (KeyError, TypeError):
        return {}
    names = list(robot.data.body_names)
    pos = robot.data.body_pos_w[0].cpu().numpy()
    joints = list(robot.data.joint_names)
    q = robot.data.joint_pos[0].cpu().numpy()
    return {"bodies": {n: [round(float(v), 4) for v in pos[i]] for i, n in enumerate(names)
                       if n.startswith("L_") or "left" in n.lower()},
            "left_joints": {n: round(float(q[i]), 4) for i, n in enumerate(joints)
                            if "left" in n.lower() and "joint" in n.lower()}}


def graph_handlers(api, subtasks: dict, pose_offsets, segment_steps: int, object_poses: dict, make_tools, stops: dict,
                   recover, signal_log=None, collect=False) -> tuple[dict, dict]:
    """M3: exec_graph handlers making the same calls as run_hybrid_deploy (+ main's recovery call), and their ctx.

    recover(reason, results) -> (passed, reason, mug_placed, outcome) is run_recovery bound to this episode.
    """
    from openarm_agent.vla.stops import PickStop, ReleaseStop

    pick, place, *rest = subtasks["PICK_AND_PLACE_MUG"]
    handoff_offsets = without_approach_offsets(pose_offsets)
    results = {"segments": []}
    ctx = {"results": results, "recovered": None, "first_failure": ""}
    seg = results["segments"]
    skill_tools = None

    def skill_pick(node, ctx):
        from openarm_agent.recovery.r3_fixes import LiftIncomplete, ReachBlocked

        nonlocal skill_tools
        skill_tools = make_tools()
        try:
            state = skill_tools.skill_pick()
        except (LiftIncomplete, ReachBlocked) as exc:
            seg.append({"skill_pick": pick, "refused": str(exc)})
            return "not_held"
        seg.append({"skill_pick": pick, **state})
        return "held" if state["holding_est"] else "not_held"

    def skill_place(node, ctx):
        from openarm_agent.recovery.r3_fixes import LiftIncomplete, ReachBlocked

        try:
            seg.append({"skill_place": place, **skill_tools.skill_place()})
        except (LiftIncomplete, ReachBlocked) as exc:
            # A measured-place retry can fail during its re-pick. The next
            # pour gate still decides from the perceived placement.
            seg.append({"skill_place": place, "refused": str(exc)})
        return "done"

    def skill_approach(node, ctx):
        name = {"pick": pick, "place": place}[node["args"]["skill"]]
        more = {"continuation": True} if node["args"]["continuation"] else {}  # pick: the call run_hybrid_deploy makes
        if node["args"].get("clear_m") is not None:  # M4 motion.approach_clear: approach from above
            more["clear_m"] = float(node["args"]["clear_m"])
        back = None
        if node["args"].get("from_idle"):  # M4 fallback: back to the episode's idle pose, then the v1 straight line
            idle = getattr(api, "look_idle_pose", None)
            if not isinstance(idle, dict):
                raise RuntimeError(f"{node['id']}: from_idle needs --look_away (the idle pose)")
            back = api.move_hand("left", idle)
        seg.append({"skill_approach": name, **({"back_to_idle": back} if back is not None else {}),
                    **api.run_skill_to_approach(name, **more, pose_offsets=handoff_offsets, object_poses=object_poses)})
        if "clear_m" in node["args"]:  # M4 runs: mug state at the handoff, diagnostic only (no edge reads it)
            seg[-1]["diag_gt"] = {**api.check_quiet(), "mug_pos": [float(v) for v in api._obs_data()["mug_pos"]],
                                  **left_hand_bodies(api)}
        if "missed" in node["outcomes"] and not seg[-1].get("reached", True):  # proprio: FK vs commanded pose
            return "missed"
        return "done"

    def vla_segment(node, ctx):
        which = node["args"]["segment"]
        stop = PickStop(**stops["pick"]) if which == "pick" else ReleaseStop(**stops["place"])
        if signal_log is not None:
            signal_log.start(which)
        vla = api.vla_act(segment_steps, until=stop if signal_log is None else lambda b: signal_log(b, stop))
        seg.append({"vla": which, **vla, "event": stop.event,
                    **({"z_close": stop.z_close} if which == "pick" else {}), "diag_gt": api.check_quiet()})
        return stop.event or "none"

    def set_grasp(node, ctx):
        api.set_grasp_state("left", node["args"]["pattern"])
        return "done"

    def open_hand(node, ctx):
        api.set_grasp_state("left", None)
        api.set_fingers("left", "open")
        return "done"

    def run_skills(node, ctx):
        api.run_skills(rest, continuation=True, pose_offsets=pose_offsets)
        if collect:
            # Collector's first subtask score. It only labels the recording.
            results["collector_mug_placed"] = api.backend.subtask_terms()["mug_placed"]
        return "done"

    def pour_gate(node, ctx):
        tools = skill_tools if collect else make_tools()
        try:
            if collect:
                tools.pour(retracted=True)
            else:
                tools.pour()
        except RuntimeError as exc:
            results["pour_gate"] = {"refused": str(exc), "state": tools.check()}
            return "refused"
        results["pour_gate"] = {"state": tools.check()}
        return "poured"

    def harness_task_done(node, ctx):  # simulator truth: only graphs with deployable=false have this node
        results["POUR_BOTTLE"] = api.check()
        return "done" if results["POUR_BOTTLE"]["task_done"] else "not_done"

    def do_recover(node, ctx):
        ctx["first_failure"] = ctx["first_failure"] or node["args"]["reason"]
        ctx["recovered"] = recover(node["args"]["reason"], results)
        return "done"

    return {"skill_approach": skill_approach, "vla_segment": vla_segment, "set_grasp": set_grasp,
            "open_hand": open_hand, "run_skills": run_skills, "pour_gate": pour_gate,
            "harness_task_done": harness_task_done, "recover": do_recover,
            "skill_pick": skill_pick, "skill_place": skill_place}, ctx


def run_graph_episode(graph, handlers, ctx, api) -> tuple[bool, str, bool, dict, dict]:
    """Run one episode through the graph; score it from the harness (as main does for the hybrid)."""
    from openarm_agent.graph import exec_graph as exec_graph

    out = exec_graph.run(graph, handlers, ctx)
    results = ctx["results"]
    results["graph"] = {"id": graph["id"], "end": out["end"], "trace": out["trace"]}
    if ctx["recovered"] is not None:
        passed, reason, mug_placed, results["repair"] = ctx["recovered"]
        hybrid = {"passed": False, "reason": ctx["first_failure"], "mug_placed": None}
        return passed, reason, mug_placed, results, hybrid
    check = results.get("POUR_BOTTLE") or api.check()  # harness outcome only
    results["POUR_BOTTLE"] = check
    passed = bool(check["task_done"])
    reason = "" if passed else "POUR_BOTTLE_failed"
    mug_placed = bool(check["subtask"]["mug_placed"])
    return passed, reason, mug_placed, results, {"passed": passed, "reason": reason, "mug_placed": mug_placed}


def inject_failure(api, backend, kind: str, rng) -> dict:
    """Recova-style failure state (Phase 4): put the mug where failed hybrids left it, let it settle.

    mug_near_mat: upright on/at the mat, 2-4 cm off its centre (P3.4 seeds 2, 37: mug_placed needs <= 1.6 cm).
    mug_on_table: upright near its start, pushed 1-2.5 cm and turned +-15 deg (VLA picks that did not lift).
    """
    from scipy.spatial.transform import Rotation

    data = api._obs_data()
    mug = np.asarray(data["mug_pos"], float)
    angle = rng.uniform(0.0, 2.0 * np.pi)
    if kind == "mug_near_mat":
        xy = np.asarray(data["mat_pos"][:2], float) + rng.uniform(0.02, 0.04) * np.array([np.cos(angle), np.sin(angle)])
        yaw = 0.0
    else:
        xy = mug[:2] + rng.uniform(0.01, 0.025) * np.array([np.cos(angle), np.sin(angle)])
        yaw = rng.uniform(-15.0, 15.0)
    obj = backend.env.scene["mug"]
    pose = obj.data.root_state_w[:, :7].clone()
    pose[0, 0] += float(xy[0] - mug[0])
    pose[0, 1] += float(xy[1] - mug[1])
    pose[0, 2] += 0.015
    q = pose[0, 3:7].cpu().numpy()
    q = (Rotation.from_euler("z", yaw, degrees=True) * Rotation.from_quat(q[[1, 2, 3, 0]])).as_quat()
    pose[0, 3:7] = torch.tensor([q[3], q[0], q[1], q[2]], dtype=pose.dtype, device=pose.device)
    obj.write_root_pose_to_sim(pose)
    obj.write_root_velocity_to_sim(torch.zeros((1, 6), dtype=pose.dtype, device=pose.device))
    for _ in range(45):
        backend.step(backend.idle_action)
        api.log.frame(backend.image("rgb_image"))
    data = api._obs_data()
    return {"kind": kind, "mug_xy": data["mug_pos"][:2], "mug_mat_m": float(np.linalg.norm(data["mug_pos"][:2] - data["mat_pos"][:2])),
            "yaw_deg": yaw}


_GRASP_RESIDUAL = []


def grasp_residual():
    """--grasp_residual loaded once per process (after the app launched), else None."""
    if args_cli.grasp_residual and not _GRASP_RESIDUAL:
        from openarm_agent.rl_grasp.deploy import ResidualGrasp

        offset = (None if not args_cli.residual_in_hand_mm else
                  [float(v) / 1000 for v in args_cli.residual_in_hand_mm.split(",")])
        _GRASP_RESIDUAL.append(ResidualGrasp(args_cli.grasp_residual, args_cli.device, in_hand_offset_m=offset))
        print(f"[R3] grasp residual {args_cli.grasp_residual} (alpha {_GRASP_RESIDUAL[0].alpha}, "
              f"place compensation {offset})", flush=True)
    return _GRASP_RESIDUAL[0] if _GRASP_RESIDUAL else None

def needs_perceived_pour_targets(graph):
    return graph is not None and any(
        node["op"] == "pour_gate" and node.get("args", {}).get("pour_targets") == "perception"
        for node in graph["nodes"]
    )


def pose_estimate_failure(poses, perceived_pour_targets):
    required = ("mug", "mat", "bottle") if perceived_pour_targets else ("mug", "mat")
    if any(poses.get(name) is None for name in required):
        return "pose_estimate_failed"
    return None


def make_tools(api, subtasks, pose_offsets, object_poses, live, verifier=None, *, perceived_pour_targets=False):
    """RepairTools with this run's flags (recovery, and the M1-5 hybrid pour gate)."""
    from openarm_agent.recovery.repair import RepairTools
    from openarm_agent.runtime.robo_api import POUR_TABLE_POSE

    pour_poses = None
    if perceived_pour_targets:
        pour_poses = {"mat": object_poses["mat"], "bottle": object_poses["bottle"], "cabinet": POUR_TABLE_POSE}

    return RepairTools(api, subtasks, pose_offsets, without_approach_offsets(pose_offsets),
                       args_cli.vla_segment_steps, object_poses, perceive=live.estimate if live else None,
                       grasp_residual=grasp_residual(), place_mode=args_cli.place_mode,
                       **{flag: getattr(args_cli, flag, False) for flag in
                          ('mug_prompt_fallback', 'clear_view_v2', 'proprio_lift', 'reach_guard')},
                       clearance_geometry=live.clearance_geometry if live else None,
                       pour_poses=pour_poses,
                       **({"deploy_verifiers": True} if getattr(args_cli, "deploy_verifiers", False) else {}),
                       **({"verifier_log": verifier, "calib_pick_offset": args_cli.calib_pick_offset}
                          if verifier is not None else {}))


def run_recovery(api, log, subtasks, pose_offsets, object_poses, reason, results, workdir, lib=None, live=None,
                 forced_skill=None, *, perceived_pour_targets=False):
    """Phase 4 recovery: classify the failure, run an admitted library skill (0 tokens), else the LLM repair.

    forced_skill (verification) runs that skill and never calls the LLM. With --learn a successful LLM repair is
    distilled into a candidate skill and a give-up on an unrecoverable type counts toward an abort skill.
    P3.4 (no library, no live perception) is the special case lib=None.
    """
    from openarm_agent.recovery import library as RL
    from openarm_agent.llm.agent_runner import CodexCli
    from openarm_agent.recovery.repair import repair, system_prompt

    verifier = None
    if getattr(args_cli, "verifier_log", None):
        from openarm_agent.verify.calibration import VerifierLog
        verifier = getattr(api, "_verifier_calibration", None)
        if verifier is None:
            verifier = VerifierLog(args_cli.verifier_log, api, live, log.episode["seed"], args_cli.arm)
        if live is not None:
            live.verifier_observer = verifier.observe_capture
        verifier.capture("injected")
    deploy = getattr(args_cli, "deploy_verifiers", False)
    tools = make_tools(api, subtasks, pose_offsets, object_poses, live, verifier,
                       perceived_pour_targets=perceived_pour_targets)
    if verifier is not None:
        for gate in ("G1", "G2", "G3", "G4", "G5", "G6"):
            verifier.gate(tools, gate, "injected_snapshot", reached=False)
    outcome = {"stop": None}
    failure = None
    if lib is not None or forced_skill is not None:
        status = tools.check()
        est = None
        needs_estimate = (not status['holding_est'] and not status['mug_placed_est'] and status['upright_est'] is not False
                          if deploy else not status["holding_mug"] and not status["mug_placed"] and status["mug_tilt_deg"] <= RL.TIPPED_DEG)
        if needs_estimate:
            # Clear the head camera's view of the mug: open, 3 cm up, 8 cm back (P4: 8 cm straight up, then the
            # agent's own release lifted 5 cm more before the pick skill's approach; P4b review).
            tools.call("release", lift_m=0.03, back_m=0.08)
            est = tools.call("estimate")
            if deploy:
                status = tools.check()
        failure = RL.classify(status, est)
        outcome["failure"] = failure
        skill = forced_skill or lib.lookup(failure)
        if skill is not None:
            outcome.update(RL.execute(skill, tools))
            outcome["skill_kind"] = skill["kind"]
    if outcome["stop"] in (None, "skill_error") and outcome["stop"] != "skill_abort" and args_cli.repair and forced_skill is None:
        workdir.mkdir(parents=True, exist_ok=True)
        extra = ()
        if getattr(args_cli, "repair_cards", False):
            from openarm_agent.graph.exec_graph import bom_of, load
            from openarm_agent.registry.cards import REGISTRY, bom_slots, repair_cards
            from openarm_agent.registry.skill_registry import Registry

            # Cards of the run's BOM: --registry_pipeline, else the graph's pipeline (or the graph's own BOM),
            # else the deployed pipeline named in registry/DEPLOYED.json.
            registry = Registry(args_cli.registry or REGISTRY)
            pipeline = args_cli.registry_pipeline
            graph = load(args_cli.exec_graph) if args_cli.exec_graph else None
            if not pipeline and graph is not None:
                guess = graph.get("pipeline_id") or graph["id"].replace("graph.", "pipeline.", 1)
                pipeline = guess if guess in registry.nodes else None
            if not pipeline and graph is None:
                pipeline = json.loads((REGISTRY.parent / "DEPLOYED.json").read_text())["pour_water"]["pipeline"]
            bom = [pipeline, *registry.nodes[pipeline]["components"]] if pipeline else bom_of(graph)
            extra = repair_cards(bom_slots(registry, bom))
        prompt = system_prompt(args_cli.repair_prompt, extra=extra)
        llm = CodexCli(args_cli.codex_cli, args_cli.repair_model, args_cli.repair_effort, prompt,
                       workdir=str(workdir), lean=True)
        n_trace = len(tools.trace)
        llm_out = repair(llm, api, log, tools, reason, results, failure,
                         result_format=getattr(args_cli, "result_format", "dict"))
        outcome["llm"] = {"stop": llm_out["stop"], "used": llm_out["used"]}
        outcome["stop"] = llm_out["stop"]
        status = tools.check()
        if outcome["stop"] == "agent_done" and (status["mug_placed_est"] if deploy else status["mug_placed"]) and (not tools._poured if deploy else not status["task_done"]) and "pour" not in tools.used:
            tools.pour()
            outcome["harness_poured"] = True
        if args_cli.learn and lib is not None and failure:
            if outcome["stop"] == "give_up" and failure in RL.UNRECOVERABLE:
                outcome["learned"] = lib.record_abort(failure, f"{log.run_dir.name}:{log.episode['seed']}")["id"]
            elif (tools._poured if deploy else tools.check()["task_done"]) and not lib.candidates(failure) and not lib.lookup(failure):
                trace = [t for t in tools.trace[n_trace:] if t[0] not in ("show", "check")]
                reply = llm(RL.DISTILL_MESSAGE.format(failure=failure, tools=", ".join(RL.STEP_TOOLS), trace=trace))
                log.llm(llm.model_label, reply.input_tokens + reply.cache_read_tokens + reply.cache_creation_tokens,
                        reply.output_tokens, cache_read_tokens=reply.cache_read_tokens, wall_s=reply.wall_s, note="distill")
                try:
                    outcome["learned"] = lib.add(RL.parse_record(reply.text), f"{log.run_dir.name}:{log.episode['seed']}")["id"]
                except (ValueError, KeyError) as exc:
                    outcome["learn_error"] = str(exc)
    elif outcome["stop"] == "skill_done":
        status = tools.check()
        if (status["mug_placed_est"] if deploy else status["mug_placed"]) and (not tools._poured if deploy else not status["task_done"]) and "pour" not in tools.used:
            tools.pour()
            outcome["harness_poured"] = True
    status = tools.check()
    data = api._obs_data()
    outcome.update({"final": status, "trace": tools.trace, "perception_err": tools.perception_err,
                    "place_feedback": tools.place_feedback,
                    "fix_events": tools.fix_events, "perception_events": live.events if live else [],
                    "mug_mat_xy_mm": round(1000 * float(np.linalg.norm(
                        np.asarray(data["mug_pos"])[:2] - np.asarray(data["mat_pos"])[:2])), 1)})
    if verifier is not None:
        verifier.finish(tools)
        if live is not None:
            live.verifier_observer = None
    metric = api.check_quiet() if deploy else None  # harness outcome only, never a tool decision
    passed = bool(metric['task_done'] if deploy else status["task_done"])
    return passed, "" if passed else f"{reason}+{failure or 'repair'}_{outcome['stop']}", bool(metric['subtask']['mug_placed'] if deploy else status["mug_placed"]), outcome


def main():
    seeds = parse_seeds(args_cli.seeds)
    right_shift = [float(v) for v in args_cli.right_idle_shift.split(",")] if args_cli.right_idle_shift else None
    override = apply_skills_override(args_cli.skills_override) if args_cli.skills_override else None
    catalog = TaskFlowCatalog(TASK)
    subtasks = catalog.flow(TASK_INDEX)  # {"PICK_AND_PLACE_MUG": [...], "POUR_BOTTLE": [...]}
    recorder = None
    if COLLECT:
        from openarm_agent.runtime.recorder import INSTRUCTION_0519, EpisodeRecorder

        recorder = EpisodeRecorder(args_cli.dataset_dir, args_cli.dataset_name, TASK_INDEX,
                                   INSTRUCTION_0519, domain_rand=args_cli.domain_rand)
    env_cfg = parse_env_cfg(TASK, device=args_cli.device, num_envs=1)
    env_cfg.terminations = None
    if args_cli.fixed_head_camera:
        # The randomized pose is not what Isaac Lab reports for the camera; model
        # calibration error explicitly in the estimator instead.
        env_cfg.events.cam_pose_randomizer = None
    joint_pos = env_cfg.scene.robot.init_state.joint_pos
    thumb_added = {k: v for k, v in THUMB_REST.items() if k not in joint_pos}
    joint_pos.update(thumb_added)
    if args_cli.head_camera == "hd720":
        zed2i.configure_env_cfg(env_cfg)
    env = cast(ManagerBasedRLEnv, gym.make(TASK, cfg=env_cfg).unwrapped)
    head_K = None
    if args_cli.head_camera == "hd720":
        head_K = zed2i.hd720_intrinsics(args_cli.hd720_fx or zed2i.HD720_FX_PLACEHOLDER)
        zed2i.apply_intrinsics(env, head_K)

    backend = IsaacSimBackend(env, args_cli.device, task_done_fn=lambda e: task_done(e))
    backend.obs, _ = env.reset()
    idle = TrajectoryPlayer(env, initial_obs=backend.obs, **TRAJECTORY_PLAYER_CONFIG).get_idle_action_np()
    idle_adjusted = adjust_action_coord(idle)
    backend.idle_action = idle_adjusted

    run_dir = Path(args_cli.run_dir)
    (run_dir / "perception").mkdir(parents=True, exist_ok=True)
    caps = Caps(max_cells=args_cli.repair_max_cells, max_llm_calls=2 * args_cli.repair_max_cells,
                max_tokens=args_cli.repair_max_tokens)
    if args_cli.g5_mm:
        from openarm_agent.verify import deploy_verifiers as deploy_verifiers

        deploy_verifiers.PLACED_DIST_MM, deploy_verifiers.RETRY_DIST_MM = (float(v) for v in args_cli.g5_mm.split(","))
        print(f"[M3] G5 placed <= {deploy_verifiers.PLACED_DIST_MM} mm, re-place > {deploy_verifiers.RETRY_DIST_MM} mm",
              flush=True)
    registry_check, bom = None, None
    graph, graph_check = None, None
    if args_cli.exec_graph:
        from openarm_agent.graph import exec_graph

        graph = exec_graph.load(args_cli.exec_graph)
    perceived_pour_targets = needs_perceived_pour_targets(graph)
    if args_cli.registry_pipeline:
        from openarm_agent.verify import deploy_verifiers as deploy_verifiers
        from openarm_agent.registry.skill_registry import Registry, run_config

        config = run_config(args_cli, deploy_verifiers, GR00T_SCRIPT_ROOT)
        if perceived_pour_targets:
            from openarm_agent.perception.live import BOTTLE_CYL

            config["bottle_cyl"] = BOTTLE_CYL
        registry_check = Registry(args_cli.registry).check_run(config, args_cli.registry_pipeline)
        bom = registry_check["bom"]
        print(f"[M2] registry check {args_cli.registry_pipeline}: {'ok' if registry_check['ok'] else 'FAILED'}", flush=True)
        for issue in registry_check["issues"]:
            print(f"[M2]   {issue}", flush=True)
        if args_cli.registry_strict and not registry_check["ok"]:
            raise SystemExit("registry check failed (--registry_strict)")
    if graph is not None:
        from openarm_agent.registry.skill_registry import Registry

        if not COLLECT and not (args_cli.vla_hybrid and args_cli.vla_stops and args_cli.recovery_lib):
            raise ValueError("--exec_graph requires --vla_hybrid --vla_stops --recovery_lib")
        if COLLECT and graph != exec_graph.load(COLLECT_GRAPH):
            raise ValueError("collect requires graph.collect.pour_water.v1")
        issues = exec_graph.check_graph(graph, Registry(args_cli.registry) if args_cli.registry else None)
        if bom is not None and set(exec_graph.bom_of(graph)) != set(bom[1:]):
            issues.append(f"graph components differ from {args_cli.registry_pipeline}: "
                          f"{sorted(set(exec_graph.bom_of(graph)) ^ set(bom[1:]))}")
        graph_check = {"file": args_cli.exec_graph, "id": graph["id"], "ok": not issues, "issues": issues}
        print(f"[M3] graph {graph['id']}: {'ok' if not issues else 'FAILED'}", flush=True)
        for issue in issues:
            print(f"[M3]   {issue}", flush=True)
        # Collection also runs the candidate bottle estimator before admission.
        collect_errors = [issue for issue in issues if issue != "perception.bottle_cyl.v1: status candidate"]
        if (args_cli.registry_strict and issues) or (COLLECT and collect_errors):
            raise SystemExit("graph check failed")
    log = RunLog(run_dir, caps=caps, meta={
        "phase": args_cli.phase, "arm": args_cli.arm, "task": TASK, "task_index": TASK_INDEX,
        "skills_override_file": args_cli.skills_override, "skills_override": override, "pick_check": args_cli.pick_check,
        "subtasks": subtasks, "seeds": seeds, "domain_randomization": args_cli.domain_rand,
        "per_skill_check": args_cli.per_skill_check,
        "head_camera": args_cli.head_camera, "head_K": head_K, "thumb_rest_added_by_launcher": thumb_added,
        "gr00t_script_root": str(GR00T_SCRIPT_ROOT), "fixed_head_camera": args_cli.fixed_head_camera,
        "capture_only": args_cli.capture_only, "pose_estimates": args_cli.pose_estimates, "look_away": args_cli.look_away,
        "vla": args_cli.vla, "vla_full": args_cli.vla_full, "vla_max_steps": args_cli.vla_max_steps,
        "vla_hybrid": args_cli.vla_hybrid, "vla_segment_steps": args_cli.vla_segment_steps,
        "pose_error_mm": args_cli.pose_error_mm,
        "hybrid_handoff_approach_offsets": False,  # without_approach_offsets (since 2026-11-12 22:15)
        "repair": args_cli.repair, "repair_model": args_cli.repair_model if args_cli.repair else None,
        "repair_effort": args_cli.repair_effort if args_cli.repair else None,
        "vla_hold": args_cli.vla_hold, "shake": args_cli.shake, "live_perception": args_cli.live_perception,
        "perception_cal": args_cli.perception_cal, "recovery_lib": args_cli.recovery_lib, "learn": args_cli.learn,
        "inject": args_cli.inject, "verify_skill": args_cli.verify_skill, "repair_prompt": args_cli.repair_prompt,
        "place_mode": args_cli.place_mode, "grasp_residual": args_cli.grasp_residual,
        "registry": args_cli.registry, "registry_check": registry_check, "exec_graph": graph_check, "g5_mm": args_cli.g5_mm,
        **({"verifier_log": args_cli.verifier_log, "calib_pick_offset": args_cli.calib_pick_offset,
            "calib_tip": args_cli.calib_tip} if args_cli.verifier_log else {}),
        "r3f_flags": {flag: getattr(args_cli, flag) for flag in
                       ('mug_prompt_fallback', 'clear_view_v2', 'proprio_lift', 'reach_guard')},
    })
    estimates = json.loads(Path(args_cli.pose_estimates).read_text()) if args_cli.pose_estimates else None
    policy = None
    if args_cli.vla:
        from openarm_agent.vla.client import VlaPolicy

        host, port = args_cli.vla.rsplit(":", 1)
        policy = VlaPolicy(env, host=host, port=int(port))
    api = RoboAPI(backend, log, task=TASK, vla=policy, raise_on_failure=args_cli.raise_on_failure)
    api.vla_hold_side = args_cli.vla_hold
    if args_cli.debug_pick_trace:
        from openarm_agent.diag.diagnostics import PickTrace
        backend.debug_pick_trace = PickTrace(args_cli.debug_pick_trace, backend, api)
    live = None
    if args_cli.live_perception:
        from openarm_agent.perception.live import LivePerception
        from openarm_agent.perception.pose import Sam3Http

        cal = json.loads(Path(args_cli.perception_cal).read_text()) if args_cli.perception_cal else None
        live = LivePerception(backend, Sam3Http(args_cli.sam3_url), cal, debug_perception=args_cli.debug_perception,
                              mug_prompt_fallback=args_cli.mug_prompt_fallback,
                              deploy_verifiers=args_cli.deploy_verifiers)
    if args_cli.vla_stops and not (args_cli.deploy_verifiers and args_cli.vla_hybrid):
        raise ValueError("--vla_stops requires --deploy_verifiers and --vla_hybrid")
    if args_cli.deploy_verifiers and (live is None or live.cal is None):
        raise ValueError("--deploy_verifiers requires calibrated --live_perception")
    if live is not None and args_cli.mug_prompt_fallback:
        live.audit_dir = run_dir / "perception_audit"
    lib = None
    forced_skill = None
    if args_cli.recovery_lib:
        from openarm_agent.registry.skill_registry import open_library

        lib = open_library(args_cli.recovery_lib, bom)
        if args_cli.verify_skill:
            forced_skill = next((sk for sk in lib.skills if sk["id"] == args_cli.verify_skill), None)
            if forced_skill is None:  # print before the app closes (close() can hang and swallow the traceback)
                print(f"ERROR: --verify_skill {args_cli.verify_skill} not in {args_cli.recovery_lib}", flush=True)
                raise SystemExit(2)
    verify_results = []

    def capture(seed, stage):
        if not args_cli.no_capture:
            np.savez_compressed(run_dir / "perception" / f"{seed:03d}_{stage}.npz", **backend.capture_perception())

    with torch.inference_mode():
        for seed in seeds:
            if recorder is not None and recorder.success_count >= args_cli.num_success:
                break
            if not simulation_app.is_running():
                break
            dr_draw, pose_offsets = None, None
            if args_cli.domain_rand:
                backend.idle_action, pose_offsets = sample_dr(seed, idle_adjusted, right_shift)
                dr_draw = {"idle_delta": backend.idle_action - idle_adjusted, "pose_offsets": pose_offsets}
            if live is not None:
                live.debug_context = {"seed": seed}
            if backend.debug_pick_trace is not None:
                backend.debug_pick_trace.begin(seed, dr_draw)
            if live is not None:
                live.reset_references()
            api.reset(seed)  # reseeds with the same seed, so object poses match the DR-off replay of this seed
            reset_log = None
            if args_cli.reset_check and args_cli.domain_rand:
                reset_log = [reset_valid(api)]
                while not reset_log[-1]["ok"] and len(reset_log) <= RESET_RETRIES:
                    # Same objects (env reset seed), new right/left idle-noise draw; the pose offsets stay.
                    backend.idle_action, _ = sample_dr(1_000_000 + 10 * seed + len(reset_log), idle_adjusted, right_shift)
                    backend.reset(seed)
                    api._sync_from_obs()
                    reset_log.append(reset_valid(api))
                log.episode["reset_check"] = reset_log
            if args_cli.verifier_log:
                from openarm_agent.verify.calibration import VerifierLog
                api._verifier_calibration = VerifierLog(args_cli.verifier_log, api, live, seed, args_cli.arm)
                api._verifier_calibration.stage = "reset_estimate"
                if live is not None:
                    live.verifier_observer = api._verifier_calibration.observe_capture
            look = None
            if args_cli.look_away:
                idle_pose = {"pos": api.poses["left_eef_pos"].copy(), "quat": api.poses["left_eef_quat"].copy()}
                offset = np.array([float(v) for v in args_cli.look_away.split(",")])
                look = {"away": api.move_hand("left", {"pos": idle_pose["pos"] + offset, "quat": idle_pose["quat"]})}
                api.look_idle_pose = idle_pose  # M4 graph v2: approach_pick_direct goes back here
            capture(seed, "reset")
            live_poses = None
            if live is not None:
                rng_state = np.random.get_state()
                live.rng = np.random.default_rng(20_000 + seed)
                if live.cal is None:  # calibration capture: raw estimate rows only
                    rows, _ = live.raw(tuple(args_cli.perception_objects.split(",")))
                    with open(run_dir / "perception_rows.jsonl", "a") as f:
                        for row in rows:
                            f.write(json.dumps({"seed": seed, **row}) + "\n")
                else:
                    live_poses = (live.estimate(("mug", "mug_mat", "bottle"))
                                  if perceived_pour_targets else live.estimate())
                np.random.set_state(rng_state)
            if look is not None and not args_cli.capture_only:
                look["back"] = api.move_hand("left", idle_pose)
            if args_cli.capture_only:
                log.end_episode(False, reason="capture_only", dr=dr_draw, look=look)
                continue
            if args_cli.vla_full:
                vla_result = api.vla_act(args_cli.vla_max_steps, until=lambda b: b.task_done())
                check = api.check()
                log.end_episode(bool(check["task_done"]), reason="" if check["task_done"] else vla_result["stopped"],
                                checks={"vla": vla_result, "final": check}, dr=dr_draw,
                                mug_placed=bool(check["subtask"]["mug_placed"]))
                continue
            shifted = None
            if args_cli.pose_error_mm is not None:
                shifted = shifted_object_poses(api._obs_data(), seed, args_cli.pose_error_mm)
            perception_err = None
            if live_poses is not None:
                perception_err = live_poses.pop("_err")
                if args_cli.deploy_verifiers:
                    perception_err = live_poses.get("_diag")
                estimate_failure = pose_estimate_failure(live_poses, perceived_pour_targets)
                if estimate_failure:
                    log.end_episode(False, reason=estimate_failure, dr=dr_draw, mug_placed=False,
                                    perception_err=perception_err)
                    continue
                shifted = live_poses
            if args_cli.inject:
                results = {"segments": [], "injected": inject_failure(api, backend, args_cli.inject,
                                                                      np.random.default_rng(30_000 + seed))}
                if args_cli.calib_tip:
                    from openarm_agent.verify.calibration import tip_mug
                    results["injected"]["calib_tip"] = tip_mug(api, backend, seed)
                passed, reason, mug_placed, results["repair"] = run_recovery(
                    api, log, subtasks, pose_offsets, shifted, f"injected_{args_cli.inject}", results,
                    run_dir / "codex", lib, live, forced_skill, perceived_pour_targets=perceived_pour_targets)
                verify_results.append(passed)
                log.end_episode(passed, reason=reason, checks=results, dr=dr_draw, object_poses=shifted,
                                mug_placed=mug_placed, perception_err=perception_err)
                continue
            if graph is not None or args_cli.vla_hybrid:
                signal_log = None
                if args_cli.vla_signal_log:
                    from openarm_agent.vla.stops import SignalLog
                    signal_log = SignalLog(args_cli.vla_signal_log, api, seed)
                if graph is not None:
                    handlers, ctx = graph_handlers(
                        api, subtasks, pose_offsets, args_cli.vla_segment_steps, shifted,
                        lambda: make_tools(api, subtasks, pose_offsets, shifted, live,
                                           perceived_pour_targets=perceived_pour_targets),
                        json.loads(args_cli.vla_stops) if args_cli.vla_stops else {},
                        lambda reason, results: run_recovery(api, log, subtasks, pose_offsets, shifted, reason, results,
                                                             run_dir / "codex", lib, live, forced_skill,
                                                             perceived_pour_targets=perceived_pour_targets),
                        signal_log=signal_log, collect=COLLECT)
                    if recorder is not None:
                        recorder.start(seed)
                        backend.recorder = recorder
                    try:
                        passed, reason, mug_placed, results, hybrid = run_graph_episode(graph, handlers, ctx, api)
                    finally:
                        if recorder is not None:
                            backend.recorder = None
                    if recorder is not None:
                        if ctx["recovered"] is None and not results.get("collector_mug_placed"):
                            passed, reason = False, "PICK_AND_PLACE_MUG_failed"
                            hybrid.update(passed=passed, reason=reason)
                        results["collection"] = recorder.finish(passed, results["graph"]["trace"])
                    if signal_log is not None:
                        signal_log.flush()
                    capture(seed, "end")
                    log.end_episode(passed, reason=reason, checks=results, dr=dr_draw, object_poses=shifted,
                                    mug_placed=mug_placed, hybrid=hybrid, perception_err=perception_err)
                    continue
                if args_cli.vla_stops:
                    passed, reason, results = run_hybrid_deploy(
                        api, subtasks, pose_offsets, args_cli.vla_segment_steps, shifted,
                        lambda: make_tools(api, subtasks, pose_offsets, shifted, live), json.loads(args_cli.vla_stops),
                        signal_log=signal_log)
                else:
                    passed, reason, results = run_hybrid(api, subtasks, pose_offsets, args_cli.vla_segment_steps,
                                                         shifted, shake=args_cli.shake, signal_log=signal_log)
                if signal_log is not None:
                    signal_log.flush()
                mug_placed = bool(results.get("PICK_AND_PLACE_MUG", {}).get("subtask", {}).get("mug_placed"))
                hybrid = {"passed": passed, "reason": reason, "mug_placed": mug_placed}
                if not passed and (args_cli.repair or lib is not None):
                    passed, reason, mug_placed, results["repair"] = run_recovery(
                        api, log, subtasks, pose_offsets, shifted, reason, results, run_dir / "codex", lib, live,
                        forced_skill)
                capture(seed, "end")
                log.end_episode(passed, reason=reason, checks=results, dr=dr_draw, object_poses=shifted,
                                mug_placed=mug_placed, hybrid=hybrid, perception_err=perception_err)
                continue
            object_poses = shifted
            if estimates is not None:
                object_poses = check_estimate(estimates[str(seed)], api._obs_data())
                if object_poses is None:  # SAM3 missed an object: the skill has no target, count it as a failure
                    log.end_episode(False, reason="pose_estimate_failed", dr=dr_draw, mug_placed=False)
                    continue
            passed, reason, results = True, "", {}
            for index, (state, flow) in enumerate(subtasks.items()):
                if args_cli.per_skill_check:
                    results[f"{state}_skills"] = []
                    for k, skill in enumerate(flow):
                        api.run_skills([skill], continuation=index > 0 or k > 0, pose_offsets=pose_offsets,
                                       object_poses=object_poses if index == 0 else None)
                        data = api._obs_data()
                        results[f"{state}_skills"].append({
                            "skill": skill, **api.check(),
                            # where the mug is: off the mat centre (mug_placed needs <=1.6 cm) and relative to the left hand
                            "mug_mat_xy_m": float(np.linalg.norm(data["mug_pos"][:2] - data["mat_pos"][:2])),
                            "mug_pos": data["mug_pos"], "mug_quat": data["mug_quat"],
                            "left_eef_pos": data["left_eef_pos"], "left_eef_quat": data["left_eef_quat"],
                        })
                elif args_cli.pick_check and index == 0:
                    api.run_skills(flow[:1], pose_offsets=pose_offsets, object_poses=object_poses)
                    pick = api.check()
                    results["after_pick"] = pick
                    # Upright check as in RoboAPI.check (a tipped mug also rises ~3.5 cm).
                    results["pick_ok"] = bool(pick["mug_dz_m"] >= PICK_LIFT_M and pick["mug_tilt_deg"] <= UPRIGHT_MAX_TILT_DEG)
                    api.run_skills(flow[1:], continuation=True, pose_offsets=pose_offsets, object_poses=object_poses)
                else:
                    api.run_skills(flow, continuation=index > 0, pose_offsets=pose_offsets,
                                   object_poses=object_poses if index == 0 else None)
                check = api.check()
                results[state] = check
                ok = check["subtask"]["mug_placed"] if state == "PICK_AND_PLACE_MUG" else check["task_done"]
                if state == "PICK_AND_PLACE_MUG":
                    capture(seed, "mug_placed")
                if not ok:
                    passed, reason = False, f"{state}_failed"
                    break
            log.end_episode(passed, reason=reason, checks=results, pick_ok=results.get("pick_ok"), dr=dr_draw,
                            object_poses=object_poses, look=look,
                            mug_placed=bool(results.get("PICK_AND_PLACE_MUG", {}).get("subtask", {}).get("mug_placed")))
    if forced_skill is not None and verify_results:
        lib.judge(forced_skill["id"], verify_results, seeds[:len(verify_results)])
    if recorder is not None:
        print(f"[collect] clean successes: {recorder.success_count}/{args_cli.num_success}", flush=True)
        (run_dir / "collection.json").write_text(json.dumps({
            "success_count": recorder.success_count, "num_success": args_cli.num_success,
        }) + "\n")
    log.close()
    env.close()


if __name__ == "__main__":
    try:
        main()
    except BaseException:
        # close() hangs after an exception and the traceback was never printed (M1-5 smoke hung 15 min): print it,
        # then exit without close() so an unattended chain sees a failure instead of waiting forever.
        import os
        import traceback

        traceback.print_exc()
        sys.stdout.flush()
        sys.stderr.flush()
        os._exit(1)
    finally:
        # Close the app even when main() raises, or the GUI process hangs on.
        simulation_app.close()
