"""GUI-only R1/R2 PPO training. Launch from the IsaacLab scripts directory.

Camera sensors are removed from the runtime cfg; RunLog records the env-0
viewport for one episode every K iterations. No simulation starts on import.
"""

import argparse
import json
import sys
from pathlib import Path


def main():
    from isaaclab.app import AppLauncher

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--num_envs", type=int, default=8)
    parser.add_argument("--run_dir", required=True)
    parser.add_argument("--max_iterations", type=int, default=1000)
    # Episode seeds are seed + episode * num_envs: keep them far from the benchmark seeds (7000-7029, 3000s).
    parser.add_argument("--seed", type=int, default=100_000)
    parser.add_argument("--obs_mode", choices=("gt", "perceived"), default="gt")
    parser.add_argument("--record_every", type=int, default=50)
    parser.add_argument("--decision_every", type=int, default=8, help="Sim steps per policy decision (residual held).")
    # R2 (RESIDUAL_RL_PLAN 3.4-3.5); all off reproduces R1.
    parser.add_argument("--physics_dr", action="store_true", help="Mug friction 0.5-1.2, mass x0.7-1.3 per reset.")
    parser.add_argument("--yaw_err_deg", type=float, default=0.0, help="Perceived handle angle error, uniform +-.")
    parser.add_argument("--tilt_weight", type=float, default=0.0, help="Penalty per 10 deg of mug tilt at pick.")
    parser.add_argument("--in_hand_weight", type=float, default=0.0,
                        help="R2b: penalty for the mug-in-hand pose deviating from the base skill's (per 10 mm / 10 deg).")
    parser.add_argument("--curriculum", action="store_true",
                        help="Perturbation +-1 cm/3 deg until 10-iteration success > 80%% (at the latest half way), "
                             "then +-3 cm/10 deg.")
    AppLauncher.add_app_launcher_args(parser)
    args = parser.parse_args()
    if args.headless:
        raise SystemExit("GUI only: rerun without --headless.")
    if args.num_envs < 1 or args.max_iterations < 1 or args.record_every < 0:
        parser.error("positive num_envs/max_iterations and nonnegative record_every required")
    # The inherited cfg unconditionally sets zed_camera.init_state. Enable
    # definitions first, then strip CameraCfg sensors from the cfg object.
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
        from openarm_agent.rl_grasp.grasp_env import GraspEnv, make_env
        from openarm_agent.rl_grasp.ppo import runner_cfg, zero_actor_output
        from openarm_agent.rl_grasp.residual import alpha_schedule, promote_perturbation
        from openarm_agent.runtime.run_log import RunLog

        root = Path(args.run_dir)
        root.mkdir(parents=True, exist_ok=True)
        torch.manual_seed(args.seed)
        phase = "R2" if args.obs_mode == "perceived" else "R1"
        log = RunLog(root / "recordings", meta={"phase": phase, "args": vars(args)})
        env = GraspEnv(make_env(args.num_envs, args.device, physics_dr=args.physics_dr), seed=args.seed,
                       obs_mode=args.obs_mode, residual_scale=0, log=log, record_every=args.record_every,
                       decision_every=args.decision_every, yaw_err_deg=args.yaw_err_deg,
                       tilt_weight=args.tilt_weight, in_hand_weight=args.in_hand_weight)
        full_amp = (env.amp_m, env.amp_deg)
        if args.curriculum:
            env.amp_m, env.amp_deg = 0.01, 3.0
        cfg = runner_cfg(env.max_episode_length)
        # Final amplitude: benchmarks always test at +-3 cm/10 deg.
        metadata = {"obs_mode": args.obs_mode, "horizon": env.horizon, "decision_every": env.decision_every,
                    "amp_m": full_amp[0], "amp_deg": full_amp[1], "runner_cfg": cfg}
        # Runner consumes class_name entries, so serialize before construction.
        (root / "config.json").write_text(json.dumps({"args": vars(args), **metadata}, indent=2))
        metadata = json.loads(json.dumps(metadata))
        ramp_iters = max(1, int(args.max_iterations * 0.1))
        history, promoted = [], not args.curriculum

        class GraspRunner(OnPolicyRunner):
            def log(self, locs, *pos, **kwargs):
                super().log(locs, *pos, **kwargs)
                nonlocal promoted
                rate = float(locs["ep_infos"][-1]["success_rate"].float().mean())
                history.append(rate)
                with open(root / "iterations.jsonl", "a") as stream:
                    stream.write(json.dumps({"iteration": locs["it"], "success_rate": rate,
                                             "alpha": self.env.residual_scale, "amp_m": self.env.amp_m,
                                             "amp_deg": self.env.amp_deg}) + "\n")
                if not promoted and promote_perturbation(False, history, locs["it"] + 1, self.env.residual_scale,
                                                         args.max_iterations // 2):
                    promoted = True
                    self.env.amp_m, self.env.amp_deg = full_amp
                    print(f"[R2] perturbation promoted to {full_amp} after iteration {locs['it']}", flush=True)
                self.env.residual_scale = alpha_schedule(locs["it"] + 1, ramp_iters)

            def save(self, path, infos=None):
                super().save(path, infos={**metadata, "alpha": self.env.residual_scale, **(infos or {})})

        runner = GraspRunner(env, cfg, log_dir=str(root), device=args.device)
        zero_actor_output(runner.alg.policy)
        runner.learn(args.max_iterations, init_at_random_ep_len=False)
    finally:
        if log is not None:
            log.close()
        if env is not None:
            env.close()
        launcher.app.close()


if __name__ == "__main__":
    main()
