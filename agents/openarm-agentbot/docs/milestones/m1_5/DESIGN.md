# M1-5: full pipeline, seeds 0–49

Claude, 2026-11-21.

## Goal
Run the whole Pour-Water pipeline with every M1 piece, and remove the last GT decisions on the mug path. The pipeline is: skill approach → VLA grasp → skill carry → VLA place → retract → pour. On failure, the recovery library runs.

The pass gate is not lower than P4.1 (46/48 valid resets, with GT decisions everywhere).

## What still reads simulator truth (before M1-5)
| Decision | Where | Replaced by |
|---|---|---|
| VLA pick segment stop (`handoff_lifted`: mug rise ≥2 cm, tilt ≤30°) | `runner.run_hybrid` | Thumb gap (M1-3 G1 signal, target − position of `L_thumb_cmc_pitch`) plus FK hand rise after closing. The thresholds are set from the A-arm logs. |
| VLA place segment stop (`mug_placed`) | `run_hybrid` | The hand opens (thumb gap falls below the threshold after holding). |
| Pour gate after the hybrid (`check()["subtask"]["mug_placed"]`) | `run_hybrid` | The same G5 perceived placement as recovery: `RepairTools.pour()` with deploy verifiers. |
| Recovery decisions | `recovery/repair.py` | Already perception/proprio only (M1-3, M1-4). |

Out of scope, and kept as GT:
- `pour()` bottle/cabinet poses. These are fixed scene objects and a later perception item.
- Harness success metrics.
- Failure injection (none here).

## Arms (GUI + recording, DR on, `--reset_check`)
FluxVLA N1.7 150k is served on .185:3333 over the LAN. SAM3 runs on the simulator host.

The recovery library is `lib_base_m15.json`, which is M1-4's library plus `recover.mug_near_mat.v1` admitted with its M1-3 evidence. Learning is off and there is no LLM fallback: types without an admitted skill count as failures and are reported.

The recovery grasp is R2, the deploy grasp from M1-4.

1. **A, `m15_gt`, seeds 0–49.** The hybrid with the old GT stops, deploy recovery, and per-step signal logging (`--vla_signal_log`). This is the baseline and the calibration data for the stop rules.
2. **B, `m15_dep`, seeds 0–49.** The hybrid with deployable stops and the perceived pour gate. Paired with A.
3. **C, fresh seeds.** The B configuration on unused seeds, to confirm.

## Rule for setting the thresholds
- From A's logs, at every step that GT `handoff_lifted` first becomes true, check how thumb gap and hand rise behave.
- Pick the rule that never fires before GT lift on A. Allow a delay of at most a few steps.
- Check it on B (paired) and C (fresh). Thresholds are not tuned on C.

## M1-4 carry-over: 3659
In both grasps the recovery succeeded, with the mug 3.6 mm and 5.1 mm from the mat. The pour then ran, but the bottle slipped out of the right hand on the way to the cabinet (video frames at 80–97 %). This is the open-loop right-hand pour skill, not the recovery. It is classified as a pour-skill failure; any further occurrences in A/B/C are counted under the same label.
