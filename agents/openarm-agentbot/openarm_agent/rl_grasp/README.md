# Residual mug grasp: R0 / R1

Implementation only. Isaac Sim, GUI, GPU memory, IK tracking and benchmark
success rates have **not** been tested. Offline tests use CPU kinematic fakes
and installed rsl_rl 3.1.2, including a small real PPO update.

Files:

- `residual.py`: bounded world-frame EEF rotation/translation and two left-hand
  closure synergies. Right arm, right fingers and left thumb yaw stay at base.
- `base_plan.py`: existing skill generator/player, exact settle steps and
  verifier sample boundaries. No Isaac import at module scope.
- `rewards.py`: pure verifier decisions and named shaping weights.
- `grasp_env.py`: synchronized VecEnv, runtime cfg camera removal, stabilization,
  DR/perception draws, observations, terminal logging and reset.
- `ppo.py`: native 3.1.2 asymmetric groups, MLPs, zero actor output initialization.
- `train.py`: GUI PPO, alpha ramp, checkpoints, iteration JSONL and RunLog video.
- `bench_residual.py`: single-env GUI benchmark, optional checkpoint, p45 rows.
- `__init__.py`: package marker.
- `../tests/test_rl_grasp_*.py`: residual, reward, reference replay, native PPO,
  cfg mutation and vector lifecycle tests.

Run from `engines/sim/IsaacLab/scripts` in the existing Isaac Lab environment.
These commands start the GUI. Run them from engines/sim/IsaacLab with agents/openarm-agentbot on PYTHONPATH:

```bash
# R0: no checkpoint, residual_scale=0, same reset as p45 (no right-idle fix).
python -m openarm_agent bench-rrl --no_right_idle_fix \
  --run_dir /path/to/r0 --seeds 7000-7029 --errors_mm 0,3,10

# R1: actor uses GT mug observations; base still targets the noised pose.
python -m openarm_agent train-rrl --num_envs 8 \
  --run_dir /path/to/r1 --max_iterations 1000 --obs_mode gt \
  --record_every 50

python -m openarm_agent bench-rrl --run_dir /path/to/r1_bench \
  --seeds 7000-7029 --errors_mm 0,3,10 --checkpoint /path/to/r1/model_999.pt

# CPU only; suppress cache/bytecode writes to existing files.
PYTHONDONTWRITEBYTECODE=1 ~/miniforge3/envs/env_isaaclab/bin/python \
  -m pytest -p no:cacheprovider openarm_agent/tests -q
```

`iterations.jsonl` reports training success (with exploration), not deterministic
benchmark success. Checkpoints include observation mode, runner cfg, horizon and
alpha. Benchmark restores that alpha, including for early ramp checkpoints.
`RunLog` records the env-0 viewport at 640x480; all N scene cameras are removed.
GUI remains enabled. Videos are under `recordings/videos/` for training and
`err{error}mm/videos/` for benchmarking.

Review points for the first GUI run (line references are in this package):

| Location | Source-backed but unexecuted Isaac contract |
|---|---|
| `grasp_env.py:24` | `CameraCfg` instances appear in `vars(cfg.scene)`; observation groups/terms appear in `vars`; image funcs or `sensor_cfg.name` identify camera terms. Set those instance fields to None. Keep `zed_camera` rigid body for its inherited reset event. |
| `train.py:29`, `bench_residual.py:32` | Enable camera definitions before task cfg import: pour-water post-init accesses `zed_camera.init_state` unconditionally. Remove sensors before gym.make. |
| `grasp_env.py:53` | Registry task, `parse_env_cfg`, `gym.make(...).unwrapped`, ManagerBasedRLEnv reset/step signatures and `terminations=None` follow p45. |
| `grasp_env.py:79` | Pink term is `action_manager._terms['arm_action_cfg']`; `cfg.hand_joint_names` contains 12 O6 joints. `robot.joint_names` maps them to `data.joint_pos`. |
| `grasp_env.py:91` | Nested `robot_obs` has left/right EEF pos/quat; `scene_obs` has mug/bottle/mug_mat poses plus drawer/cabinet table-frame aliases. Existing TrajectoryPlayer extracts each singleton slice. Positions are environment-origin coordinates, quats wxyz. |
| `grasp_env.py:97` | ManagerBasedRLEnv `render_mode='rgb_array'` and `env.render()` return viewport RGB suitable for RunLog.frame; viewer env index 0. No head sensor is retained. |
| `grasp_env.py:101` | Pink accepts independent [N,26] environment-origin absolute actions, reframed once; local source subtracts env_origins from base transforms and loops over N CPU controllers. Actual IK convergence and throughput remain untested. |
| `grasp_env.py:108` | N=1 draw order: DR draws, reseeded reset, 30 idle steps. Batched Isaac reset RNG is not N independent serial resets. |
| `grasp_env.py:156` | `scene['mug'].data.root_vel_w` is [N,6]; robot joint tensors and scene observations update after step. |
| `grasp_env.py:83` | Current pour-water/base scene has no ContactSensor: omit privileged contact forces and contact penalty, add no sensors. |

Design clarifications / open questions:

1. Fully precomputing perturbations at reset cannot reproduce p45: its target
   depends on measured EEF **after** pick. Build the pick at reset, append the
   tail at that measured boundary (`base_plan.py:83`). Subsequent tail commands
   remain open loop. Each move includes 10 settle steps. A dropped/not-held
   environment stops perturbations and holds through the synchronized horizon;
   metrics are frozen at the verifier sampling instants, before padding.
2. p45's `passed` checks perturbations but excludes its separate `lifted` flag.
   Keep its JSON row semantics for comparison. RL success requires in_hand,
   lifted and all five axes, as requested (`rewards.py:49`).
3. Current p45 source does not apply the right-idle fix. This implementation
   always does. Thus matching 25/20/17 within one seed is an empirical R0 gate,
   not something offline replay equality can establish.
4. The actual player uses 30-step shortshift strokes even after perturb_test
   sets movement steps to 20. Full pick plus these motions and settle steps
   exceeds the plan's 4–6 seconds. T=1200 control steps is a conservative fixed
   budget, not a measured duration; longer plans raise instead of truncating.
   Discount 0.999 retains terminal credit across this horizon. N and memory
   (~6 GB requested) must be measured; start small because Pink is serial CPU IK.
5. Bounds apply to each rotation-vector component. At a cube corner the norm
   reaches sqrt(3)*10 degrees; use a norm ball instead if 10 degrees is meant
   as the maximum total angle. Closure is positive for MCPs and thumb pitch;
   actual Pink order is index, middle, pinky, ring, thumb pitch, thumb yaw,
   left then right. The existing test fake orders ring before pinky.
6. R1 adds only collector idle/pose-offset DR and uniform 0–10 mm XY perception
   error. `--obs_mode perceived` supplies biased online mug poses, not a real
   perception estimator. Handle-yaw noise, friction/mass/PD/delay DR, recovery
   starts and perturbation curriculum remain R2 work; fixed full benchmark
   amplitudes are used here. No contact penalty without an actual signal.
7. Zero last layer means zero **mean** residual. PPO still samples Gaussian
   exploration; alpha=0 guarantees initial base execution. Training's last
   automatic reset begins the next recorded episode if it lands on K; closing
   the logger closes that partial video without reporting a completed episode.
