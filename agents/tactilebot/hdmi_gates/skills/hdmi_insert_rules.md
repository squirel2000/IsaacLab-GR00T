# HDMI insert — rule set (seed for skill S0–S7)

Source: literature review + F1 peck diagnosis, 2026-11-23. Report: https://claude.ai/artifact/7gTWmgFoCD8H2Lt3b9ZxMf (sections "文獻", "共識 → 規則", "新流程").
These rules are HARD LIMITS for the skill code and for any agent exploring in Stage 1. Agents may tune the
numbers inside the stated ranges; they may not try anything on the forbidden list.

Plant facts: stiff joint-PD arm, compliance only in the gel (axial 40 N/mm, lateral 24 N/mm), control period
T = 0.05 s. Plug/opening geometry: var/hdmi_gates/skill/s1c_geometry_evidence.json, s1c_asset_geometry.json.
Capture margin (untilted CAD section) 0.21 mm at nominal centre, up to 0.48 mm. Sim contact activates within 0.5 mm.
The CAD capture bias is +0.40 mm along the socket long axis, measured from the fixed body reference
`[0.419, 0.403, 0.096]` mm in plug CAD coordinates. The leading edge is a material point on the tilted
bottom contour selected from that reference. The S1 pose fixes the reference in the end-effector frame.
Use this same calibration for capture bias, touch-down, stroke and entry depth. Derive the stroke axes
from the socket pose even when applying a plug yaw correction. R5 minimum tilt and R3 preload floor
retain their original values.

| Rule | Content | Initial value (range) | Source |
|---|---|---|---|
| R1 vision first | Use head RGB to localize the opening coarsely and reach the observation pose. Use the same pitched wrist image to measure plug-tip-to-opening xy and yaw before descent. Use tactile feedback for contact and insertion sensing and compliance. | Target relative xy error <= 0.3 mm and yaw error <= 1 deg. Wrist RGB stays at 480 × 270. | F2b-1c, 2026-11-23 |
| R2 unoccluded view | Approach from the opposite or lateral side and keep the arm and gripper out of the head-camera sightline. Use the known opening shape to fit the visible wrist outline. | At observation require >= 60% wrist outline, >= 3.5 px/mm at the opening, and >= 4 of 6 tip corners each with >= 10 px border margin, including 2 and 5 and at least one of 3 or 4. Require >= 80% head outline, zero arm or gripper occlusion of the head outline, and >= 3 poses across >= 2 heights that pass the full ±1 mm neighborhood in both lateral axes and height. | F2b-1c geometry gate |
| R3 force-controlled contact | All contact under an admittance loop on gel force: dz = k (F_d - F_n). No position-controlled pressing or tilting | F_d = 0.5 N in S2–S5 (range 0.5–1.5 N). Lower preload reduces in-hand rotation | CCS 2020 (position tilt > 50 N); FH compliant arm; S2C5 |
| R4 no pecking | Keep continuous contact while searching. Start with the tilted leading edge 0.30 mm short of the near rim. Stop XY on a candidate and verify under axial admittance | v <= 0.5 mm/s, <= 0.25 mm/s near the predicted opening, <= 1 mm total XY and <= 5 s after touch-down through verification. Abort if exhausted | F2c smoke: loaded travel dominated rotation |
| R5 tilt toward travel | Tilt the plug toward the travel direction so the leading edge drops first | 5-10 deg (lit. 30 deg) | CCS 2020, Jin 2021 |
| R6 entry needs two signals | Freeze a median leading-edge height from four supported samples as force and height fall. Require two low-force samples and a 0.15 mm drop from that reference. Keep the reference through short reloads, and reacquire support after a failed verify. Vertical entry also permits sustained free descent below the vision rim | R6 uses F < 0.3 F_d, evidence expires after 4 s and stationary verify <= 0.75 s. Free descent requires tip >= 0.30 mm below the rim, axial magnitude < 0.30 N and lateral < 0.50 N for three full periods, with no hard support | F2c A: continuous reference updates erased gradual descent |
| R7 line first, search only after overshoot | Slide along the vision-estimated direction; only if travel exceeds estimate + overshoot without entry, do a local contact search | overshoot 1 mm; local radius <= 1.5 mm | Lozano-Perez 1984; CCS min-z; the measured ±0.90 mm line-capture window and up to 1 mm prior error require a wider sweep chord |
| R8 correction after sliding | When blocked during a slide, estimate correction from lateral reaction minus sliding friction (mu F_n along -v) and contact type. Unload before moving that way. For a vertical V4 block, lift at fixed XY and re-observe once. | step <= 0.2 mm, <= 1 deg. S3/S5 pause at 0.55 N wall reaction. During insertion retry lifts and retreats, lift <= 0.02 mm/period while total load < 2 N. At tension > 0.5 N during those lifts, cancel the lift and ease down toward the last safe height. Slide recovery may reverse travel if total load <= 0.7 N | F2a-r5 slide; F2d-r2 upright entry |
| R9 yaw by small rotation | Leading edge in but no progress: rotate within a small range minimizing gel strain / axial force | +-3 deg, 0.5 deg steps | ESTac, Robotiq Rotational |
| R10 early force = jam | Force limit reached before depth -> jam: back off, re-estimate; never push harder once blocked | Vertical insert starts at 1.5 N and <= 0.5 mm/s. Raise toward 3 N only after 0.75 s without 0.025 mm descent. Check raw wrench at 120 Hz, stop feed above 2.5 N and hard-stop at 3 N | Robotiq, FH insert, F2d-r3 |
| R11 watch in-hand slip | Time-box search; if in-hand slip exceeds limit, retreat, re-measure in-hand pose, restart from S1 | search <= 30 s; slip <= 0.15 mm | IndustReal, Fu 2022; F1 diagnosis |
| R12 pivot upright | After confirmed dip, unload the trailing contact and pivot about the material leading edge under axial admittance. Stop if the dip is lost or extraction load rises | Pivot target 0.5 N, 3 N cap. Limit loaded rotation through pivot | CCS 2020; S2C5 |
| R13 in-hand rotation budget (revised 2026-11-25, user; sim gate relaxed to 0.3° the same day) | Measure the episode's own SO(3) change of plug-in-hand from the tick before first socket contact to the end of unload. No free-air control. Report contact time with it. The 2026-11-24 matched free-air control is retired: the socket blocks the simulated grasp creep, so run minus control measured the control's extra creep, and its 16 mm lift added a 0.30° baseline offset. | Simulation gate: rotation < 0.3° (relaxed 2026-11-25 by the user, because contact <= 11 s was not achieved: r8e 18 conditions, contact median 15.4 s, R13 median 0.206°, 16/18 < 0.3°). The sim grasp creeps ~0.018°/s with or without contact (IPC smoothed friction, eps 1e-3; eps 1e-4 still 0.29° in 36 s); this is an engine artifact, not a real-world limit. Always report contact time with R13. F2 sim pass count: ≥ 16/18 conditions (same as the seated gate; user 2026-11-25). Real-hardware target stays < 0.2°. | fh_f2_diag, fh_f2_creep, fh_f2_r7_smoke, fh_f2_r8e_batch |

Forbidden (proven not to work here or in literature): vertical peck grid search; using peck moment to infer
hole direction; position-controlled hard tilting; single-sample touch/entry decisions; pushing harder when jammed;
changing sim friction / contact distance / safety caps to make the plug go in.

Skill chain: S0 side observation -> S1 vision approach + yaw -> S2 tilt touch-down (0.5 N) -> S3 directed slide ->
S4 entry check -> (S5 local contact search on overshoot) -> S6 pivot upright + insert (S6b yaw search) -> S7 seat check.
Recovery L1: retreat to S1 on timeout / slip / jam. Pace lifts and hold if signed extraction force blocks retreat.

F2b-1c selected 9° wrist pitch toward the fingertips at the stock mount. The observation poses
(short, long, height in mm, relative to the opening rim) are (−12, 0, 6), (−12, 0, 5),
and (−10, 0, 6). The plug self-occludes flat-back corners 0 and 1 at short-axis x = −2.225 mm.
Corners 2 and 5 supply a 13.9 mm baseline for xy and yaw, and corner 3 or 4 supplies a
short-axis constraint on the chamfer side.

R4/R6/R8/R12 were revised for r5. The 1 mm near-rim stroke and fixed-edge pivot failed the
offline seating gate. Treat this rule set as a failed candidate pending a geometry-compatible approach.

F2d-r2 saved-entry calibration used eight F1 entries at 0–1.25° tilt near the rim and
the separate tilted F2c A partial entry. Across the eight full entries, signed tared
pad axial load was −0.010 to 0.044 N at +0.60 mm above the rim, 0.016–1.321 N
at +0.20 mm, 0.018–1.706 N at the first sustained rim crossing, and 0.031–0.423 N
at −1.00 mm. The ≈0.6 N peck trigger is a controller threshold. The 3 N insert
target is a separate feed setting. Pad loads combine the reactions transmitted
through the grasp.

The simulated tip shifted by 0.001–0.088 mm after subtracting commanded XY
translation over +0.60 to −1.00 mm. The major component was along the short
axis and pointed toward available clearance in the loaded cases. This range
describes the observed correction under compliance. The upright contact fit
matched crossing height and lateral displacement on the two held-out entries,
with peak axial force errors above 0.15 N. See
[F2d-r2 saved profiles](../../var/hdmi_gates/skill/fh_f2d_r2/entry_profiles.csv).

V3 retains the 0.5 N R3 preload for rim approach. Either R6 support-to-unload
or three periods of free descent below the vision rim hands off to fixed-XY
axial insertion. S7 normally confirms above 1.0 N axial for three periods at
9.28 mm estimated depth. Within 0.35 mm of that depth, a supported stall
(less than 0.025 mm descent, through the in-hole jam dwell) confirms floor contact. Nominal handover depth
comes from the saved insertion traces and CAD rim reference. A persistent
pre-seat stall or an early force interlock triggers R10. V4 lifts at fixed XY
and re-observes once. Retreat if the retry fails.

V1 outlier-guard thresholds (2026-11-23, F2d-r3c): head/wrist opening agreement <= 2.0 mm (head is coarse only;
F2b-2 head error ~0.96 mm under +-1 px intrinsics; wrist gross outliers are several mm to 28 mm); consecutive-frame
agreement <= 0.2 mm and <= 0.8 deg (0.5 mm depth noise alone moves single-frame yaw up to ~0.67 deg). With these,
the offline vision-entry grid seated 236/240 (clean 119/120, stressed 117/120), peak force 2.58 N, peak net rotation
< 0.2 deg in 239/240 (max 0.267 deg; max final unloaded 0.023 deg), median 28.7 s. Results: var/hdmi_gates/skill/fh_f2d_r3c/mc.csv.

### F3c L1 rules

L1 runs these rules with zero tokens. With `--fh-agent escalate_l1`, the first B or C recovery trigger hands the
current depth, wrench and tool state to the agent at the transition tick. A still latches feed and pivot until B.

| Branch | Rule | Evidence |
|---|---|---|
| A · deep load | Retain the 2.45 N shallow limiter at depths under 7 mm. At depth ≥7 mm, cap the axial target at √(max(0, 2.55² − filtered lateral²)) N on both stall ramps and stop feed at 2.55 N raw resultant. Latch feed and pivot off for the rest of the stroke when raw lateral ≥0.70 N and raw compression ≥1.0 N, with depth advance <0.010 mm and raw lateral rise ≥5 N/s over the preceding eight ticks. Reset the history and latch at each new insert. The hard stop stays at 3 N. | Saved r8e replay changed 0/32 normal strokes before the floor ramp and led all 17 first overloads by 7–18 ticks. [Replay](../../var/hdmi_gates/skill/fh_f3c/c3/archive_replay.csv) · [Rule-4 check](../../var/hdmi_gates/skill/fh_f3c/c3/offline_check.md) |
| B · bind recovery | On in-hole timeout or a limiter stall (no new 0.025 mm depth best for 0.75 s), unload at fixed XY within 0.5 mm and hold raw and filtered axial magnitude below 0.15 N for 0.5 s. After `unloaded`, retry the default insert once. On retry failure or unload tension, use guarded extraction and report `unseated` with the extraction outcome. A hard cap ends motion. | [Round-5 review](../../var/hdmi_gates/skill/fh_f3b3/round5/review.md) · [Rule-4 check](../../var/hdmi_gates/skill/fh_f3c/c2/offline_check.md) |
| C · shallow floor | Reject supported floor evidence below 9.09 mm vision depth. Use the same episode recovery budget as B and retain the 2.5 N floor ramp on retry. A second shallow floor leads to guarded extraction and `unseated`. | [Floor evidence](../../var/hdmi_gates/skill/fh_f3c/c1/floor_evidence.csv) · [Rule-4 check](../../var/hdmi_gates/skill/fh_f3c/c2/offline_check.md) |
| In-hole relief | Use `relieve_in_hole` after confirmed entry. Probe four opening-frame directions at up to 0.02 mm radius. Shift up to 0.10 mm per call and 0.20 mm per entry. Turn about the estimated tip up to 0.8° per call, 0.05° per step and 0.3°/s. Optional rollback reverses a step that increased raw resultant or lateral force. Feed at 0.1–0.5 mm/s with a 0.75–5 s stall window and up to 3 mm commanded travel. Preserve C's floor cutoff. All modes keep the 3 N raw stop and inhibit feed at the 2.55 N envelope. | [F3e-2 CPU check](../../var/hdmi_gates/skill/fh_f3e/e2/offline_check.md) |
| Guarded extraction | Pull along the registered plug axis at 0.05–0.2 mm/s, at most 0.002 mm per tick, with lateral admittance disabled. Before each pull step, pause at 2.2 N raw or if measured-joint FK lift falls below one quarter of the window's commanded lift. Ease toward the last relieved pose and run a short four-direction lateral probe before another pull. Require estimated clearance and a 0.5 s low-load hold to report `extracted`. Otherwise report `stuck` with the cause. | [F3e-2 CPU check](../../var/hdmi_gates/skill/fh_f3e/e2/offline_check.md) |

### F3e additions — admitted in F3d (L1 snapshot `l1_f3d_v1`, flags `--fh-l1-align-tilt --fh-l1-relax-turn`)

Human order: look and straighten first, then insert; only a residual in the hole is fixed by feel — relax, then follow the
moment until it vanishes. All rules are truth-free and 0 tokens; the 3 N hard stop, 2.2 N pull hold and 2.55 N deep
envelope are unchanged. Evidence: `var/hdmi_gates/skill/fh_f3e/e*/report.md`, F3d `skills/f3d_to_mainline_handover.md`.

| Rule | Behaviour | Evidence |
|---|---|---|
| Pre-insert tilt alignment (e4) | Estimate plug-axis tilt from vision + measured-joint FK; outside the 0.50° deadband turn once about the tip in free air. | rigid CPU fixture; round2 truth 1.3–1.8° → ≤ 0.08° |
| Re-observation fallback (e9) | After the turn, re-observe once; if the pair is rejected, keep the pre-turn opening (fixed in world) and carry the plug axis by FK; log `reobserve: fallback`; never loop. | round6 9/9; F3d 11/40 used it, all passed |
| Relax-turn recovery (e7) | In-hole bind: unload, then turn about the tip following the compensated moment (relax below 3 N·mm XY residual), bounded turn/time budget. | rounds 5–9 (train cells) |
| Compliant pull (e10/e12/e13) | Before the pull: unload + moment-following dwell; a dwell that runs out its window continues (abort only on safety terminations). During the pull: tilt pause only when compensated \|M\| ≥ 6 N·mm and raw ≥ 1 N (relax < 3 N·mm, re-arm after clearing); otherwise admittance taper (≤ 0.20 mm/s, slowing with load; e8 bound 196 N/mm). Clear when commanded and FK height ≥ 2.20 mm and, for 0.5 s, max(raw, filtered) ≤ 0.35 N with ≤ 0.06 N peak-to-peak. | e13 CPU replay of round8 r2; round9 t1.5 extracted |
| Speed limit (e8) | Stiff PD arm × 196 N/mm seat → safe pull ≤ 0.29 mm/s; recovery may not finish within 180 s. Speed-up = softer arm (F3f), not a faster loop. | e8 report; F3f plan in `f4_schedule.md` |
