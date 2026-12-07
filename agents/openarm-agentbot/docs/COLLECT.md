# Skill-based data collection (`python -m openarm_agent collect`)

Status (2026-12-04, paused): offline implementation complete; acceptance step 0 PASSED (bottle capture, 20 seeds:
xy error ≤ 4.4 mm, z error 1.5–1.7 mm; pour-skill waypoints within 4.6 mm of the ground-truth ones). Steps 1–2 in the
simulator (2-seed smoke, 20-vs-20 equivalence) not run yet. Deploy v4 admission waits for a retrained VLA checkpoint
(the 150k checkpoint was lost).

Goal: record GR00T training episodes of Pour-Water with this skill system instead of the trajectory
generator + `TrajectoryPlayer` path of `engines/sim/IsaacLab/scripts/gr00t_script/data_collect_agent.py`, in the
same dataset format, so the existing training pipeline reads them unchanged.

## Decisions (user, 2026-12-04)

| Topic | Decision |
|---|---|
| VLA segments | replaced by skill nodes (scripted pick with the R2 residual, measured place). Recording the VLA's own output would be self-distillation, and the VLA segments swap the action term (`JointActionSwap`), so their `processed_actions` differ in meaning from the skill segments |
| Object poses | **live perception** (ZED 2i stereo + SAM3, `--live_perception`), never simulator truth, so the data carries real perception error |
| Recovered episodes | poured after visiting a recover node → `<dataset>_recovered`, never the main dataset by default; not poured → `<dataset>_failed` either way |
| Failed episodes | `<dataset>_failed`, as in the original collector |
| Scope | Pour-Water only (the only task with admitted skills) |
| Instruction | the 0519 training set's wording, "take the mug on the mug mat, and pour water from the bottle into the mug." |

## Collection graph `graph.collect.pour_water.v1`

`registry/graph_collect_pour_water_v1.json`; same exec-graph rules as v3 (`check_graph`, no GT edge, every node's
components in the BOM).

| Node | Op | Outcomes → next |
|---|---|---|
| `skill_pick` | `skill_pick` (scripted pick subtask, R2 residual, proprio lift; G1 holding by proprioception) | `held` → `grasp_carry`; `not_held` → `recover_pick` |
| `grasp_carry` | `set_grasp` `mug_grasp` | `done` → `skill_place` |
| `skill_place` | `skill_place` (measured place at the perceived mat) | `done` → `open_hand` |
| `open_hand` | `open_hand` | `done` → `retract` |
| `retract` | `run_skills` `rest` | `done` → `pour_gate` |
| `pour_gate` | `pour_gate` (G5 + G3, perception) | `poured` → `end`; `refused` → `recover_place` |
| `recover_pick` / `recover_place` | `recover` (`run_recovery`, library skills, 0 tokens) | `done` → `end` |
| `end` | `end` (simulator score, log only) | — |

Pipeline for `check_run`: `pipeline.collect_pour_water.v1`, status `candidate` = v4 BOM minus
`policy.vla_n17_150k.v1`, `stop.vla_proprio.v1`, `motion.approach_clear.v2`. It becomes `admitted` after the
equivalence run below.

## Recording

- One hook in `runtime/sim_backend.SimBackend.step()` (the single action chokepoint), off by default.
- Per step, the same conversion as `data_collect_agent.py` (`JOINT_STATE_ID` state with the DR observation noise and
  delay, `processed_actions[TARGET_ACTION_IDX]` action, `CAMERA_OBS` images), saved with the snapshot's
  `utils/data_collector_util.DataCollector` and the same `tasks.jsonl` instruction.
- Recording starts when the graph starts (after reset, DR, look-away and the pose estimate) and stops at `end`.

## Object poses in the pour

The collection graph and the v4 deployment candidate set `pour_targets: perception`.
The bottle pose comes from SAM3 "cylinder" and a depth circle fit.
Its root is 75 mm below the measured top, with fixed yaw and zero XY bias.
The pour uses the calibrated mat pose. Placement uses the fixed tabletop frame.
Recovery uses the same episode targets.

The deployed v3 graph still reads these three targets from simulator observations.
The v4 candidate replaces those reads and awaits admission runs.
Use `tools/pour_target_check.py RUN_DIR` with the snapshot Python to compare
the approach, action and leave poses from capture-only perception rows.
The bottle is a cylinder, so its yaw carries no grasp information: perception uses a fixed upright orientation and
the check compares positions only (both sides with that orientation; the simulator's bottle yaw is printed, not gated).

## Acceptance

0. Before any motion: a capture-only pass (`--capture_only`, 20 seeds) measures the bottle estimate error against
   the simulator (offline analysis only). Gate: bottle xy error ≤ 10 mm and z error ≤ 10 mm on every seed;
   otherwise calibrate or fix the bottle estimate first.
1. Offline (CPU, fake backend): schema and shapes equal to a reference dataset; recorder off changes nothing
   (existing tests); collect-graph handlers issue the same robot-API calls as the existing skill-only run mode.
2. Simulator: 2-seed smoke, then 20 seeds through the original collector and 20 through `collect` on the same seeds:
   success rate, episode length, action distribution, videos.
3. Training on the collected data is a separate project.
