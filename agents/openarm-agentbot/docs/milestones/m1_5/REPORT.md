# M1-5: full pipeline with deployable VLA stops

Claude, 2026-11-22.

## Result
| Arm | Seeds | VLA stops | Success /50 | Direct | Saved by a library skill | Failures |
|---|---|---|---:|---:|---:|---|
| A `m15_gt` | 0–49 | GT (`handoff_lifted`, `mug_placed`), GT pour gate | **50** | 49 | 1 (13) | none |
| B `m15_dep` | 0–49 | deployable (proprio), perceived pour gate | **50** | 48 | 2 (7, 35) | none |
| C `m15_fresh` | 4100–4149 | deployable, thresholds frozen from A | **48** | 42 | 6 | 4111 VLA dropped the mug (tipped, safe abort); 4127 kinematic limit |

- **Gate:** no worse than P4.1 (46/48 = 95.8 %, with GT decisions everywhere). C is 48/50 = 96 %: **PASS**.
- **Settings:**
  - GUI and recording, DR on, `--reset_check`.
  - FluxVLA N1.7 150k on .185 over the LAN.
  - Recovery grasp R2. Library `lib_base_m15.json` (near_mat.v1 + on_table.v4 + aborts).
  - No LLM and no learning.
- **Decisions in B and C:**
  - The two VLA stops read only the thumb gap and FK hand height (`vla/stops.py`).
  - The pour gate and every recovery gate are deploy verifiers. All 508 logged recovery decisions are `perception_proprio_only`.
  - Simulator truth appears only as `diag_gt` in the logs and as the harness outcome.

## Deployable VLA stops (from A's per-step logs, `--vla_signal_log`)
- **Pick → handoff (`PickStop`).**
  - Closed: thumb gap (target − position of `L_thumb_cmc_pitch`) ≥ 0.0445 rad, the M1-3 G1 cutoff, for 3 steps in a row. The hand height then becomes `z_close`.
  - Handoff: the hand rises 20 mm above `z_close` while still closed.
  - On A, holding gaps were 0.09–0.13 rad. At the GT stop, the hand had risen 15.8–27.2 mm (median 24.3).
  - The 20 mm rule fires at or before the GT stop in 48/50 seeds, with the mug at least 12.4 mm off the table (median 16.8).
  - An empty close never blocks the thumb, so it never counts as closed.
- **Place → release (`ReleaseStop`).**
  - During the skill carry the thumb follows the skill grasp pattern, with a gap of only 0.03–0.045. A plain "hand open" rule would stop at step 0.
  - So the rule first waits for the VLA's own grip (≥ cutoff for 3 steps), then its release (< cutoff for 3 steps).
  - A seed 31 dropped the mug during the carry. The VLA re-picked it, which this rule also covers.
- **Pour gate.** After release, retract, then `RepairTools.pour()` with deploy verifiers. This is the same perceived G5 as the recovery: dist ≤ 13.5 mm, upright, hand open.

## Every non-direct episode in B and C
| Arm/seed | What the VLA did | Deploy decision | Outcome |
|---|---|---|---|
| B 7 | lifted, released | G5 refused: perceived 15.7 mm (GT counted it placed; GT limit 16 mm) | near_mat.v1 re-placed to 6.9 mm, success. Conservative band, as in M1-3. |
| B 35 | lifted, released | G5 refused: perceived 16.5 mm (GT not placed) | near_mat.v1 re-placed to 2.0 mm, success |
| C 4106 | placed the mug inside the pick segment (`released`) | G5 accepted, 3.2 mm | direct success |
| C 4109 | lifted, released | **G5 accepted at 13.498 mm, but GT was not placed** | pour ran; task not done; recovery near_mat.v1 re-placed (retry 17.7 → 10.9 mm) and poured again, success. **One G5 false accept at the 13.5 mm edge.** |
| C 4111 | lifted the mug to 37 mm, then released it about 44 mm up | G5: not upright, so mug_tipped | abort skill (admitted), safe. **VLA place failure.** |
| C 4120, 4142 | `released` in the pick segment, mug pushed 107–182 mm away | G5 refused | on_table.v4, success |
| C 4125 | lifted; place segment took 265 steps, released 88 mm off | G5 refused | on_table.v4, success |
| C 4126 | `released` in pick, 13.8 mm off | G5 refused | near_mat.v1, success |
| C 4135 | no grasp in 400 steps | `vla_pick_failed` | on_table.v4, success |
| C 4127 | no grasp in 400 steps, mug pushed 94 mm | on_table.v4 picked and placed (perceived 16.9 mm); the retry re-pick was blocked by reach_guard on both approaches (joints 3/7 at their hard limits, 89–96 mm off) | **kinematic limit**, labeled, not chased |

## Correction (M3, 2026-11-22)
C 4109's recovery was started by `main` after the harness `task_done` came back false, after the pour. That is simulator truth. A real robot has no such signal.
- Under a strictly deployable rule (the episode ends after the pour), 4109 is a failure, and C is **47/50 (94 %)**.
- B is unchanged: no episode took that path.
- P4.1 (46/48) had the same GT edge, so the comparison was like-for-like. The deployable figure is still 47/50.
- M3 makes this edge explicit (`graph_pour_water_v0`, `gt: true`). The deployable graph v1 ends after the pour.

## M1-4 carry-over: 3659
- In both grasps the mug recovery succeeded (3.6 mm and 5.1 mm) and the pour ran.
- The bottle then slipped out of the right hand on the way to the cabinet (video frames at 80–97 %).
- This is the open-loop right-hand pour skill, not the recovery.
- No bottle drop like 3659 occurred in A, B or C (150 episodes). The only `POUR_BOTTLE_failed` was C 4109, where the mug was not actually placed (see above).

## Fixes made during M1-5
- `robo_api.with_object_poses` skips the `_`-prefixed perception diagnostics (`_diag`, `_deploy`, `_err`, `_xy`). Before the fix, the first hybrid with `--deploy_verifiers` raised `KeyError: 'pos'`. M1-3 and M1-4 never ran the hybrid.
- `runtime/runner.py __main__` prints the traceback and `os._exit(1)` on an exception. Before, `simulation_app.close()` hung and swallowed the traceback, and the smoke run stalled for 15 min. This was found with the user-approved SIGUSR1 faulthandler dump.
- `make_tools()` factors out the RepairTools construction, shared by recovery and the hybrid pour gate.
- Tests: `tests/test_vla_stops.py` (signal log never passes truth to a rule; PickStop/ReleaseStop timing; diagnostic keys skipped). 281 tests pass locally.

## Still GT after M1
- `pour()` bottle and cabinet poses: fixed scene objects, a later perception item.
- Harness outcome metrics, reset check and failure injection.

## Open risk
- The 13.5 mm G5 edge: one false accept in 100 deployable episodes (C 4109). The recovery still saved it, but the pour ran once on an unplaced mug.
- A tighter G5, e.g. 12 mm, would trade this for more conservative re-places. Re-places happened in B 7, and in M1-3 3553/3589/3590/3575.
- Left as a decision for M2/M3 admission.

## Provenance
- Runs: `var/runs/m1_5/`: `m15smoke_gt` (4/4), `m15_gt`, `m15_dep`, `m15_fresh`, plus `*.signals.jsonl`.
- Local copies of episodes and signals: `data/`.
- Chain: `chain_m15.sh`, arms `arms_smoke.txt`, `arms_a.txt`, `arms_bc.txt`. Stop JSON:
  - pick: `{gap_rad .0445, lift_m .02, close_steps 3, open_steps 3}`
  - place: `{gap_rad .0445, close_steps 3, open_steps 3}`
