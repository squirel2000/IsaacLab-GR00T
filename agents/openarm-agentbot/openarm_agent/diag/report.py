"""Assemble the diagnosis report from saved evidence, with explicit scope/limits."""
import argparse
import json
from pathlib import Path


def mdtable(headers, rows):
    return '\n'.join(['| '+' | '.join(headers)+' |', '| '+' | '.join(['---']*len(headers))+' |'] +
                     ['| '+' | '.join(str(x).replace('|','/') for x in r)+' |' for r in rows])


def main():
    ap=argparse.ArgumentParser();ap.add_argument('root',type=Path)
    ap.add_argument('--debug_gt',action='store_true')
    args=ap.parse_args()
    if not args.debug_gt:ap.error('--debug_gt is required for the diagnostic report')
    root=args.root
    a=json.loads((root/'A_calls.json').read_text());b=json.loads((root/'B_metrics.json').read_text())
    prompts=json.loads((root/'prompt_matrix.json').read_text())
    original={r['seed']:r for r in map(json.loads,(root/'provenance/r3e_r2_measure/episodes.jsonl').read_text().splitlines())}
    episodes={r['seed']:r for r in map(json.loads,(root/'A_r2_measure/episodes.jsonl').read_text().splitlines())}
    a_table=[]
    for r in a:
        s=r['seed'];orig=original[s]['checks']['repair'];rep=episodes.get(s,{}).get('checks',{}).get('repair',{})
        if not r['found']:cl='SAM3 score gate; partial hand occlusion'
        elif not r['estimate_ok']:cl='point-fit failure'
        elif not r['has_handle']:cl='centre available; handle yaw absent'
        else:cl='centre + handle available'
        a_table.append([s, r['call'], orig['place_feedback'][0]['initial_err_mm'] is None,
                        f'{r["score"]:.4f}',r['found'],f'{r["points_before"]}/{r["points_after"]}',r['gt_origin_inside'],
                        episodes.get(s,{}).get('success'),rep.get('mug_mat_xy_mm'),cl])
    p_table=[]
    for prompt in ['black mug','mug','cup','black cup','coffee mug']:
        for threshold in [.2,.1]:
            rs=[r for r in prompts if r['prompt']==prompt and r['min_score']==threshold]
            blind=[r for r in rs if any(x['seed']==r['seed'] and x['call']==r['call'] and not x['found'] for x in a)]
            errors=[r['raw_center_gt_error_mm'] for r in rs if r['raw_center_gt_error_mm'] is not None]
            p_table.append([prompt,threshold,f'{sum(r["found"] for r in rs)}/{len(rs)}',
                            f'{sum(r["found"] for r in blind)}/{len(blind)}',
                            f'{min(errors):.1f}–{max(errors):.1f}' if errors else '—'])
    prompt_details=[]
    for call in a:
        cells=[]
        for name in ['black mug','mug','cup','black cup','coffee mug']:
            rs=[r for r in prompts if r['seed']==call['seed'] and r['call']==call['call'] and r['prompt']==name]
            parts=[]
            for threshold in [.2,.1]:
                r=next((r for r in rs if r['min_score']==threshold),None)
                if r is None:parts.append('pending');continue
                review=r.get('mask_correctness_review','unreviewed')
                status='miss' if not r['found'] else ('correct-body' if review.startswith('correct') else review)
                parts.append(f'{r["score"]:.3f} {status}')
            cells.append(' / '.join(parts))
        prompt_details.append([call['seed'],call['call'],*cells])
    b_table=[]
    for r in b:
        b_table.append([r['seed'],r['arm'].replace('B_',''),r['success'],
            f'{r["xy_error_mm"]:.2f}/{r["yaw_error_deg"]:.2f}' if r['xy_error_mm'] is not None else '—',
            f'{r["near_closure_z_error_mm"]:.1f}' if r.get('near_closure_z_error_mm') is not None else 'residual target',
            f'{r["mug_yaw_deg"]:.1f}',f'{r["initial_mug_mat_mm"]:.1f}',
            f'{r["nominal_plus_leave_z_mm"]:.1f}',f'{r["peak_rise_mm"]:.1f}/{r["end_rise_mm"]:.1f}',
            f'{r["max_xy_displacement_mm"]:.1f}',f'{r["eef_rise_after_close_mm"]:.1f}',
            f'{r["relative_drift_after_close_mm"]:.1f}'])
    text='''# OpenArm + O6 pour-water diagnosis

Diagnosis only: no grasp, placement, clearance, segmentation prompt, score threshold, or recovery policy fixes applied.

## Scope and reproducibility

`chain_diag.sh` is copied from the supplied `chain_r3e.sh`. The launch environment, DISPLAY=:0, XAUTHORITY, snapshot paths, camera flags, DR, recovery library, residual checkpoint, GUI, and recording are retained. Output root is `r3/diag`; the only added simulator arguments are `--debug_perception DIR --debug_pick_trace DIR`. Seed lists select the requested cases. `chain_diag_final.sh` also runs the offline prompt sweep after the last simulator exits. `continue.sh` serializes A, B-base, B-R2. No VLA arm was run. Each recipe starts SAM3 as supplied and stops its recorded exact PID; no pattern kill was used.

- A: `SEEDS=3411,3415,3422,3424,3439,3449,3405,3406,3409,3414,3417,3400,3402,3412 bash chain_diag.sh arms_A.txt`
- B base: `SEEDS=3425,3441,3412,3445,3400,3401 bash chain_diag.sh arms_B.txt`
- B R2: `SEEDS=3412,3445 bash chain_diag_final.sh arms_C.txt`
- Additional tracking diagnosis: `SEEDS=3445 bash chain_diag.sh arms_D.txt` (same base+open behavior; extra command/arm state fields only).

All paths above are relative to `agents/openarm-agentbot/var/runs/r3/diag/`. See `chain.log`, driver logs, run `.out` files, `run_meta.json`, `episodes.jsonl`, `calls.jsonl`, and `videos/` for execution evidence. The pinned checkpoint hash, calibration, launch recipe, snapshot trajectory code, and original episode logs are in `provenance/`. Snapshot directories were read only.

The source changes are confined to `/home/asus/Gits/IsaacLab-GR00T/agents/openarm-agentbot/openarm_agent/`: `runtime/runner.py` adds two default-off flags and constructs the sinks; `perception/live.py` calls its dump sink only when enabled; `runtime/sim_backend.py` samples only when its default-None trace is installed; `recovery/repair.py` labels existing tool boundaries without changing tool actions. New `diag/diagnostics.py`, `diag/sam3_sweep.py`, `diag/analyze.py`, `diag/report.py`, and `tests/test_diagnostics.py` support collection and offline analysis. All newly added simulator-state reads are inside the opt-in sinks. Offline analysis/report tools also require an explicit `--debug_gt` opt-in before reading saved GT diagnostics. No diagnostic value is returned to the controller. Existing live perception already reads GT z/quaternion and logs GT error; that pre-existing behavior was not expanded into any default path.

## A: post-place centre unavailable

A missing handle estimate alone cannot explain `initial_err_mm=None`: `estimate_object` can produce `xy` without `handle_yaw_deg`, and `LivePerception.estimate` stores `_xy` before requiring the handle yaw. `_place_error` explicitly consumes this position-only fallback. The current missed frames fail at SAM3's score gate, before backprojection or robust filtering, whenever `found=False` below.

The original archives contain **13/46 base-measure** and **16/49 R2-measure** initial blind feedback records (50 episode rows per arm; pre-place failures do not reach feedback). These are artifact counts, rather than the approximate base count in the request.

'''
    text+=mdtable(['Seed','Call','Original blind','black mug score','Found','Points before/after','GT origin in FOV','Rerun task success','Final mat error mm','Classification'],a_table)
    text+='''

Every row is a saved post-place call, including retry calls. Reset and the two pre-pick estimates are also saved, but excluded from the prompt sweep. The GT projection uses the physics-corrected ROS camera pose used by backprojection. `gt_mug_pixel` is the asset origin; the offline analysis also projects a body-centre proxy 4 cm up in the mug frame. The origin is not the optical silhouette centroid. Both are inside the image for the relevant frames. Green dots in the contact sheets are projected left-hand links; cyan crosses mark the projected body-centre proxy. Link projections are geometric context, not a semantic hand mask or a contact measurement.

### Prompt counterfactuals

Each saved post-place RGB was sent to the same SAM3 server with all five requested prompts at both score thresholds. The controller used only the original `black mug`, 0.2 result during simulation. Offline alternatives did not move the robot or affect the recorded episode.

'''
    text+=mdtable(['Prompt','min_score','Found / all post-place calls','Found / reproduced blind calls','Raw fitted centre error mm range'],p_table)
    text+='\n\nEach cell below is **score/result at 0.2 / score/result at 0.1**. `correct-body` means the returned mask was visually reviewed on the visible mug body, including its partial occlusion. It does not imply a visible handle or a complete silhouette.\n\n'
    text+=mdtable(['Seed','Call','black mug','mug','cup','black cup','coffee mug'],prompt_details)
    text+='''

The full per-seed, per-call, per-prompt found/score/mask/point-fit results are [prompt_matrix.csv](prompt_matrix.csv) and [prompt_matrix.json](prompt_matrix.json). Detailed `prompt_sweep/results.json` files contain raw SAM3 boxes, reasons, fit radius and handle results. All found masks and their overlays are stored next to those files. The listed raw centre errors precede the existing camera calibration bias correction; a low centre error is supporting evidence, not a standalone proof of correct segmentation. Mask correctness requires the visual review recorded below.

![Blind frames and alternative masks](A_blind_contact_sheet.png)

[All post-place baseline frames](A_all_postplace.png) · [Five prompts at 0.1, overlays](A_prompt_masks.png)

### Interpretation and limitations

The mug remains in the head-camera FOV. The left hand partially covers the mug/handle in the inspected post-place RGBs even after `_clear_view`. Other prompts can recover the visible cup body in some frames, showing that the obstruction is partial rather than total. The failure is a combination of view-dependent occlusion/appearance and a noun-sensitive confidence gate. Missing handle yaw in the geometric pose estimator is a separate downstream condition and cannot suppress `_xy`. These runs cannot isolate the causal contribution of handle visibility from hand overlap, lighting, background and small physics differences, because no clearance or camera counterfactual was executed.

A seed labelled blind in the original run may be detected now. This is retained explicitly in the table; no seed was selectively retried to force agreement. The 0.2 boundary makes small image differences consequential. These targeted cases are not an unbiased estimate of all-seed detection performance.

## B: failure reported at shake_check

`RepairTools.shake_check` does not move the hand in this version. It raises `not holding the mug` when `_pick_mug` has already left `_holding=False`. The failure therefore predates shake_check; there is no runtime shake that could drop the mug here.

`_pick_mug` requires at least 20 mm of rise relative to its pre-pick mug height and tilt <=30 degrees. Its supplemental lift runs only when the initial rise is **at least 3 mm** and less than 30 mm. The base skill's nominal leave delta is +30 mm, but the DR leave-z offset is added to it. Negative offsets can cancel that lift and prevent the supplemental lift from being attempted. `without_approach_offsets` removes the approach perturbations for recovery; sampled pick action offsets are not applied by the snapshot's `_target_pose` for action=pick. Thus neither the raw sampled approach nor pick-action draw should be mistaken for an applied pick perturbation.

'''
    text+=mdtable(['Seed','Arm','Task success','Pick perception xy mm/yaw deg','Closure EEF z error mm','Mug yaw deg','Initial mat distance mm','Nominal+DR leave z mm','Mug peak/end rise mm','Max mug XY move mm','EEF rise after closing mm','Relative drift after closing mm'],b_table)
    text+='''

Each trace records mug and left EEF pose, finger joint positions and targets, mug-in-EEF transform, mat and bottle poses, lift/tilt status, injected-state geometry, actual idle action, pose DR draws, and accessible physics mass/material values. Handle direction is the mug's local +Y axis expressed in the robot base frame, consistent with the approximately +90-degree handle offset in the supplied calibration; asset yaw is also recorded separately.

Trace sampling is approximately 10 Hz using existing `env.step_dt` (30 Hz control). No extra simulation step, action or render was inserted. Boundary snapshots are also saved. The A batch was already running when wrist snapshots, exact boundary tick accounting, and physics-property metadata were added to the diagnostic sink; those extra fields are available in the B runs. A's elapsed-time fields include one tick for boundary snapshots, so they should not be used as an exact elapsed-time measurement. B uses physical control ticks while tracing tools. Applied commands and full arm joint states/limits were added for C and the extra D tracking run; D also includes hard joint limits, while C records the available soft limits. No timing field is fed back to the controller.

No contact sensors are configured in the current scene. Lift status and relative motion are recorded instead; neither proximity, joint tracking error nor a rendered intersection is reported as a measured contact force. Physics properties are read once per seed when available. Head and existing left wrist frames are saved about every 0.5 s in B, with temporal contact sheets and 10 Hz plots alongside each `trace.jsonl`.

For base picks, commanded target/leave positions are reconstructed from the actual perceived mug pose and pose offsets in `calls.jsonl`, using the exact pinned snapshot constants. The closure z error uses the sample just before the index target reaches its maximum. R2 changes the target, so that column is not reconstructed as a base target. `tracking_metrics.json` instead uses applied action commands and full arm joint traces for the R2 contrasts and the additional D run. Mimic DIP targets in the trace are not independently commanded finger targets.

The after-closing summary uses the first sample reaching within 0.01 rad of the maximum commanded index MCP target in that pick; for the variable R2 target this can occur later than initial closure. It is a descriptive alignment, not a contact-onset detector. End-rise is relative to injected pre-pick height, not reset height. The report does not infer slip merely from total mug translation, because a successful pick also moves the mug laterally.

## Ranked candidate fixes — not implemented

### A

1. **Ensure a clear perception view after release.** Change `_clear_view` to use a validated observation pose/trajectory that clears the mug silhouette over the tested workspace. Expected effect: remove view-dependent partial hand occlusion before segmentation. Test with GT off, recording head RGB and perception outcomes over the same seeds plus held-out seeds; check detection, centre availability, final placement, collisions and extra time. Do not blindly increase a displacement without checking reach and collision clearance.
2. **Use prompt fallback for position-only post-place feedback.** In `LivePerception`/`perception`, try `black cup` or a small prompt set after `black mug` misses, keeping the existing pick-pose contract separate. Expected effect: recover cup-body masks when the handle is hidden. Validate overlays and depth/radius/temporal consistency from observable data; compare GT-off end-to-end placement, false detections and object swaps. A universal prompt replacement is not established by this targeted sample.
3. **Consider a lower score threshold only with validation.** 0.1 recovers some low-confidence masks, but cannot recover all black-mug misses. Expected effect: higher recall, with unmeasured false-positive risk. Test a held-out, multi-object RGB set and GT-off replay. Preserve the centre-only path when yaw is absent; requiring handle yaw again would discard useful detections.

### B

1. **Guarantee a positive recovery lift before evaluating holding.** Bound the effective leave lift or add a separate, observable lift-verification stage even when initial rise is below 3 mm. Expected effect: avoid declaring an untested low-lift grasp failed after DR cancels the leave motion. Test GT off using existing observable height/tilt or a real deployable lift estimator, all four failures, controls and held-out negative leave-z draws. Assess collisions and grasp loss; this is not proof that every low-lift grasp is secure.
2. **Handle the evidenced joint-limit posture before closing.** In the pick/IK integration, check encoder-based EEF reach error and joint-limit margin, then use a validated alternate approach/orientation or the residual grasp for that regime. Expected effect: avoid closing 22 mm above target at the shoulder limit in seed 3445. Test with GT off, using robot proprioception and forward kinematics for the check, then evaluate retention, uprightness and placement across yaw/workspace cases. No slip-specific fix is justified by these traces: none of the failed picks reaches a substantial lift before losing height. A residual that changes mug-in-hand pose can also change placement error.
3. **Make verification failure reasons distinguish no attempted lift, insufficient rise, excessive tilt, and lost retention.** Expected effect: improve diagnosis and recovery selection without treating all cases as missed grasps. Test default behavior and thresholds with CPU tests, then GT-off held-out GUI runs. Do not use diagnostic GT in the runtime decision path.

## Evidence index and validation

- `A_calls.json/csv`: every post-place call and its segmentation/point/FOV evidence.
- `prompt_matrix.json/csv`: all requested prompt/threshold results.
- `A_r2_measure/debug_perception/<seed>/call_*`: left RGB, per-object masks when found, stereo/RGB-D/GT capture NPZ, detailed SAM3 and estimator results, offline alternate masks.
- `tracking_metrics.json`: applied-command errors and joint-limit evidence for C/D; `D_base_3445_tracking/debug_pick_trace/3445/tracking_trace.png` shows the hard-limit plateau.
- `B_metrics.json/csv`: quantitative B summary; each B trace directory includes `pick_trace.png`, `pick_frames.png`, head/wrist PNGs and `trace.jsonl`.
- Each run's `videos/<seed>.mp4`: continuous head-view recording; `calls.jsonl` and `episodes.jsonl` are the outcome record.
- `provenance/`: pinned source/calibration/checkpoint evidence and original six-arm episode logs.

Local CPU validation: `PYTHONDONTWRITEBYTECODE=1 ~/miniforge3/envs/env_isaaclab/bin/python -m pytest agents/openarm-agentbot/openarm_agent/tests -q` — **184 passed**. Added tests cover front/behind/out-of-frame projection, the inactive trace avoiding backend reads, identical raw estimates with diagnostic dumping enabled/disabled, and refusal of offline GT analysis without explicit opt-in. The GUI runs themselves exercise the debug state reads and saved artifacts. This is a targeted diagnosis, not a simulator-determinism claim, an all-seed performance estimate, or validation of any proposed fix.
'''
    if (root/'INTERPRETATION.md').exists():
        text = text.replace('## Ranked candidate fixes', (root/'INTERPRETATION.md').read_text() + '\n\n## Ranked candidate fixes')
    (root/'REPORT.md').write_text(text)


if __name__=='__main__':main()
