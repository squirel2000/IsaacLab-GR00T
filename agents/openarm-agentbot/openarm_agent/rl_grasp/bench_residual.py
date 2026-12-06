"""P45-compatible GUI benchmark through the new env; no checkpoint means R0.

Each episode is recorded through RunLog. Seeds and error directions match
p45. p45 ran without the P4b right-idle fix: pass --no_right_idle_fix for the R0 parity check.
"""

import argparse
import json
import sys
from pathlib import Path


def parse_seeds(text):
    """'a-b' (inclusive) or a comma list."""
    if "," in text:
        return [int(v) for v in text.split(",")]
    a, b = text.split("-")
    return list(range(int(a), int(b) + 1))


def main():
    from isaaclab.app import AppLauncher

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run_dir", required=True)
    parser.add_argument("--seeds", default="7000-7029")
    parser.add_argument("--errors_mm", default="0,3,10")
    parser.add_argument("--amp_deg", type=float, default=10.0)
    parser.add_argument("--amp_m", type=float, default=0.03)
    parser.add_argument("--checkpoint")
    parser.add_argument("--mug_delta", default=None,
                        help="Diagnosis: 'dx_m,dy_m,dyaw_deg' moves the mug right after reset (default: none).")
    parser.add_argument("--no_right_idle_fix", action="store_true",
                        help="Same reset as grasp_bench (R0 parity); default applies the P4b right-idle fix.")
    AppLauncher.add_app_launcher_args(parser)
    args = parser.parse_args()
    if args.headless:
        raise SystemExit("GUI only: rerun without --headless.")
    args.enable_cameras = True
    import pinocchio  # noqa: F401

    launcher = AppLauncher(args)
    env = log = None
    try:
        import carb
        import torch
        from rsl_rl.runners import OnPolicyRunner

        carb.settings.get_settings().set_string("/current_env/robot_type", "openarm_linkerhand_o6")
        carb.settings.get_settings().set_int("/current_env/task_index", 0)
        sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
        from openarm_agent.rl_grasp.base_plan import error_direction
        from openarm_agent.rl_grasp.grasp_env import GraspEnv, make_env
        from openarm_agent.rl_grasp.ppo import runner_cfg
        from openarm_agent.runtime.run_log import RunLog

        root = Path(args.run_dir)
        root.mkdir(parents=True, exist_ok=True)
        raw_env = make_env(1, args.device)
        info = {}
        if args.checkpoint:
            info = torch.load(args.checkpoint, map_location="cpu", weights_only=False)["infos"]
        env = GraspEnv(raw_env, obs_mode=info.get("obs_mode", "gt"),
                       residual_scale=info.get("alpha", 1.0) if args.checkpoint else 0,
                       horizon=info.get("horizon", 1200), amp_m=args.amp_m, amp_deg=args.amp_deg,
                       auto_reset=False, right_idle_fix=not args.no_right_idle_fix,
                       decision_every=info.get("decision_every", 1))
        if args.mug_delta:
            env.mug_delta = tuple(float(v) for v in args.mug_delta.split(","))
        policy = None
        if args.checkpoint:
            cfg = info.get("runner_cfg", runner_cfg(env.max_episode_length))
            runner = OnPolicyRunner(env, cfg, device=args.device)
            runner.load(args.checkpoint, load_optimizer=False)
            policy = runner.get_inference_policy(device=args.device)
        with open(root / "bench.jsonl", "a") as rows, torch.inference_mode():
            for error_mm in [float(v) for v in args.errors_mm.split(",")]:
                log = RunLog(root / f"err{error_mm:g}mm", meta={"phase": "R0/R1-grasp-bench", "args": vars(args)})
                env.log, env.record_every = log, 1
                for seed in parse_seeds(args.seeds):
                    if not launcher.app.is_running():
                        return
                    env.fixed_errors = [(error_mm, error_direction(seed))]
                    obs = env.reset(seed)
                    for _ in range(env.max_episode_length):
                        if not launcher.app.is_running():
                            return
                        action = policy(obs) if policy else torch.zeros((1, 8), device=env.device)
                        obs, _, done, extras = env.step(action)
                    assert bool(done.all())
                    rows.write(json.dumps(extras["rows"][0]) + "\n")
                    rows.flush()
                log.close()
                log = None
                env.log = None
    finally:
        if log is not None:
            log.close()
        if env is not None:
            env.close()
        launcher.app.close()


if __name__ == "__main__":
    main()
