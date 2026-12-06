"""P4b grasp-skill robustness benchmark (plan a.1 / a.3): the mug pick skill, then the 6-DoF perturbation test.

This is the acceptance test of a grasp skill before it is used for data collection or reused by recovery skills,
and the evaluation a residual RL grasp policy must beat. Per seed (DR on) and pose-error level, the pick skill
aims at a mug pose that is error_mm off in a per-seed direction (0 = simulator truth, 3 ~ SAM3 p95 mid-episode,
10 = P4.3 stress), lifts, and grasp_verify.perturb_test perturbs the hand in y, x, roll, pitch, yaw. Logged: lifted,
passed, first failing axis, per-axis drift, and the mug pose in the hand frame right after the grasp.

GUI only (no --headless); every episode is recorded.

    python -m openarm_agent bench-grasp --run_dir <dir> --seeds 7000-7029 --errors_mm 0,3,10
"""

import argparse
import json
import sys
from pathlib import Path

from isaaclab.app import AppLauncher

TASK = "Isaac-Pour-Water-OpenArm-DexHand-v0"
parser = argparse.ArgumentParser(description="P4b grasp-skill robustness benchmark (pick + 6-DoF perturbation).")
parser.add_argument("--run_dir", required=True)
parser.add_argument("--seeds", default="7000-7029")
parser.add_argument("--errors_mm", default="0,3,10")
parser.add_argument("--amp_deg", type=float, default=10.0)
parser.add_argument("--amp_m", type=float, default=0.03)
AppLauncher.add_app_launcher_args(parser)
args_cli = parser.parse_args()
if getattr(args_cli, "headless", False):
    raise SystemExit("GUI only: rerun without --headless.")
args_cli.enable_cameras = True

import pinocchio  # noqa: E402,F401

app_launcher = AppLauncher(args_cli)
simulation_app = app_launcher.app

import carb  # noqa: E402

carb.settings.get_settings().set_string("/current_env/robot_type", "openarm_linkerhand_o6")
carb.settings.get_settings().set_int("/current_env/task_index", 0)
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from typing import cast  # noqa: E402

import gymnasium as gym  # noqa: E402
import numpy as np  # noqa: E402
import torch  # noqa: E402
from isaaclab.envs import ManagerBasedRLEnv  # noqa: E402
from isaaclab_tasks.utils import parse_env_cfg  # noqa: E402

from openarm_agent.runtime.action_coord import adjust_action_coord  # noqa: E402
from openarm_agent.verify.grasp_verify import perturb_test, relative_pose  # noqa: E402
from openarm_agent.runtime.robo_api import TRAJECTORY_PLAYER_CONFIG, UPRIGHT_MAX_TILT_DEG, RoboAPI  # noqa: E402
from openarm_agent.runtime.run_log import RunLog  # noqa: E402
from openarm_agent.runtime.sim_backend import IsaacSimBackend  # noqa: E402
import utils.domain_randomization as dr  # noqa: E402
from utils.trajectory_player import TrajectoryPlayer  # noqa: E402

THUMB_REST = {"L_thumb_cmc_yaw": 1.05, "R_thumb_cmc_yaw": 1.05}
PICK = "left_mug_pick"
IN_HAND_M = 0.003  # mug off the table (it rests at ~0 on the table)
LIFTED_M = 0.03  # after the test's 5 cm lift (perturb_test), the mug must be >= 3 cm up


def parse_seeds(text):
    a, b = text.split("-")
    return list(range(int(a), int(b) + 1))


def error_direction(seed: int) -> float:
    return float(np.random.default_rng(10_000 + seed).uniform(0.0, 2.0 * np.pi))  # as runner / p43 (mug first)


def main():
    env_cfg = parse_env_cfg(TASK, device=args_cli.device, num_envs=1)
    env_cfg.terminations = None
    env_cfg.scene.robot.init_state.joint_pos.update({k: v for k, v in THUMB_REST.items()
                                                    if k not in env_cfg.scene.robot.init_state.joint_pos})
    env = cast(ManagerBasedRLEnv, gym.make(TASK, cfg=env_cfg).unwrapped)
    backend = IsaacSimBackend(env, args_cli.device)
    backend.obs, _ = env.reset()
    idle = adjust_action_coord(TrajectoryPlayer(env, initial_obs=backend.obs, **TRAJECTORY_PLAYER_CONFIG).get_idle_action_np())
    errors = [float(v) for v in args_cli.errors_mm.split(",")]
    root = Path(args_cli.run_dir)
    root.mkdir(parents=True, exist_ok=True)
    rows = open(root / "bench.jsonl", "a")
    for error_mm in errors:
        if not simulation_app.is_running():
            break
        run_dir = root / f"err{error_mm:g}mm"
        log = RunLog(run_dir, meta={"phase": "P4b-grasp-bench", "task": TASK, "args": vars(args_cli), "error_mm": error_mm})
        api = RoboAPI(backend, log, task=TASK)
        with torch.inference_mode():
            for seed in parse_seeds(args_cli.seeds):
                if not simulation_app.is_running():
                    break
                torch.manual_seed(seed)
                np.random.seed(seed)
                backend.idle_action = dr.add_idle_action_noise(torch.tensor(idle, dtype=torch.float64)[None])[0].numpy()
                offsets = dr.sample_episode_params()["pose_offsets"]
                api.reset(seed)
                data = api._obs_data()
                angle = error_direction(seed)
                mug = {"pos": np.asarray(data["mug_pos"], float).copy(), "quat": np.asarray(data["mug_quat"], float)}
                mug["pos"][:2] += error_mm / 1000.0 * np.array([np.cos(angle), np.sin(angle)])
                api.run_skills([PICK], pose_offsets=offsets, object_poses={"mug": mug})
                c = api.check_quiet()
                # The skill's leave move is DR-randomized: a held mug may have risen only a few mm (first P4b run
                # counted 11/17 held mugs as "not lifted"). Off the table and upright = in the hand; the test then
                # lifts it PERTURB_LIFT_M more, and "lifted" is judged after that.
                in_hand = c["mug_dz_m"] >= IN_HAND_M and c["mug_tilt_deg"] <= UPRIGHT_MAX_TILT_DEG
                data = api._obs_data()
                rel_pos, rel_rot = relative_pose(data["left_eef_pos"], data["left_eef_quat"], data["mug_pos"], data["mug_quat"])
                test = perturb_test(api, amp_m=args_cli.amp_m, amp_deg=args_cli.amp_deg) if in_hand else None
                lifted = bool(test) and test["lift_rise_m"] >= LIFTED_M
                row = {"seed": seed, "error_mm": error_mm, "error_dir_deg": float(np.degrees(angle)), "lifted": lifted, "in_hand": bool(in_hand),
                       "mug_dz_m": float(c["mug_dz_m"]), "mug_tilt_deg": float(c["mug_tilt_deg"]),
                       "grasp_rel_pos_mm": (1000 * rel_pos).round(2).tolist(),
                       "grasp_rel_rotvec_deg": np.degrees(rel_rot.as_rotvec()).round(2).tolist(),
                       "passed": bool(test and test["passed"]), "failed_axis": (test["failed_axis"] if lifted else "lift") if test else "lift",
                       "per_axis": test["per_axis"] if test else {}}
                log.end_episode(row["passed"], reason="" if row["passed"] else f"fail_{row['failed_axis']}", **row)
                rows.write(json.dumps(row) + "\n")
                rows.flush()
        log.close()
    rows.close()
    env.close()


if __name__ == "__main__":
    try:
        main()
    finally:
        simulation_app.close()
