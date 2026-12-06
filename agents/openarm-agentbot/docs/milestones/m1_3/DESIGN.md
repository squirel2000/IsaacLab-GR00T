# M1-3: replace GT verifiers with perception and proprioception

Status: design (Claude, 2026-11-20 20:30).

## Goal
Every **runtime decision** in the mug_near_mat recovery path must be computable on the real robot. GT is used only for:
- calibration labels;
- the outcome metric (task success, mug_mat_xy_mm);
- diagnostics (`--debug_pick_trace`).

GT stays off in every evaluation arm. Kinematic-limit seeds are labeled, not chased.

## Inventory → replacement (line numbers: `runs/r3/fix/provenance/r3g_source/repair.py`)
| # | GT gate today | Decision | Replacement signal | Source |
|---|---|---|---|---|
| G1 | `_holding` = GT mug rise ≥20 mm and tilt ≤30° (L267-268), plus `_dz0` (L218) | holding after the pick; gates shake_check, place, extra capture, post-retry place | **finger stall**: with grasp active and settled, the left finger joints stop short of their targets (holding 3527: index_mcp +0.15, thumb_cmc_pitch +0.18, pinky_dip −0.79 rad). Needs the FK lift to have completed (PickMonitor). | proprio |
| G2 | measure retry: GT `mug_placed` false and GT tilt ≤30° (L295-297) | re-pick/re-place | **perceived placed**, from the same measurement that gives the error: perceived mug–mat xy (already computed) and **perceived upright** (G3) | head cam (SAM3 + depth) |
| G3 | `_place_error` GT tilt >30° → no feedback (L311) | skip feedback on a tipped mug | **perceived upright**: mug `z_top` (98th percentile of mask points) within a band around the nominal upright top height above the table. A tipped mug's top falls to about its radius. Mask/point-count sanity as a second cue. | head cam |
| G4 | `_holding` before clearance and extra capture (L313-318) | clear view only when the hand is empty | G1 finger stall, or grasp-state bookkeeping after `set_fingers(open)` with stall ≈0 | proprio |
| G5 | final GT `mug_placed` before pour (L393) | refuse pour | **perceived placed**: perceived xy to mat < 30 mm − margin, upright (G3), hand open (stall ≈0) | head cam + proprio |
| G6 | `check()` → `check_quiet()` (L120) and `recovery_lib.classify` on it | agent tool / failure classification | Same perceived and proprio fields (mug_placed_est, upright_est, holding_est). GT kept only under a `diag` key, behind a flag, never read by decisions. | both |
| G7 | LivePerception pose: GT z and GT quaternion; perceived xy and yaw only | skill targets | z = table-height prior + asset origin offset (constants); quat = upright with the perceived handle yaw; an upright flag from G3 | prior + head cam |
| — | VLA `handoff_lifted` / VLA place stop (L185-186, L208) | VLA segments only | **out of M1-3**: not used in the mug_near_mat eval. Handled in M1-5 (full pipeline), using the same G1/G5 signals. | — |

## Sim truth these replace (definitions to match)
- `mug_placed` (cabinet_pour `object_placed`): mug–mat xy <30 mm, \|Δz\| <5 mm, and the left hand open.
- holding (`recovery/repair.py`): mug rise ≥20 mm and tilt ≤30°.
- upright: tilt ≤30° (UPRIGHT_MAX_TILT_DEG).

## Calibration (GT is the label only)
A new opt-in flag `--verifier_log DIR` logs the candidate signals at each decision point together with the GT label. It feeds no decision. Required case mix:
1. **Holding positives:** normal picks (dev seeds 3400–3419, base and R2).
2. **Holding negatives:**
   - grasp on air: calibration-only `--calib_pick_offset dx,dy` moves the pick target 5–6 cm, so the fingers close on nothing;
   - a slipped or partial grasp, if it happens.
3. **Upright negatives:** calibration-only `--calib_tip` sets the injected mug lying on its side (several yaws).
4. **Placed positives and negatives:**
   - the injected near-mat state (not placed, 30–60 mm);
   - after the first place;
   - after the re-place.

Thresholds are chosen with margin from the separation between classes, and reported with the full distributions. If a class does not separate, say so and stop; do not tune on the eval seeds.

## Evaluation
- **Arms:** `GTV` (current GT verifiers, all R3-F/G fixes on) vs `DEP` (deployable verifiers, same fixes). Base and R2 grasp, **fresh seeds 3550–3599**. GUI, recording, DR on, debug flags off.
- **Report:**
  - success per arm;
  - paired McNemar DEP vs GTV;
  - per-gate agreement between the deployable verdict and GT, as a confusion matrix logged at each decision (the GT label is logged only).
- **Gate:** DEP ≥90% (M1 admission) and not significantly worse than GTV. Every disagreement is classified as either a verifier error or a GT-definition edge case.

## Not in scope
VLA segments (M1-5), mug_on_table (M1-4), and bottle/cabinet poses in `pour()` (fixed scene objects; a later perception item).
