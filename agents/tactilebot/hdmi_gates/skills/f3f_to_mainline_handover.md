# F3f → mainline handover (F4.3 hand-back, 2026-11-28)

User decision 11-27 15:21: S6 and S7 wait for F3f (speed-up phase). User decision 11-28 10:43: the no-turn time limit is
34 s (was 32 s). With that limit, F3f admission 2 passes. **This hand-back is active: the fork may start S6/S7 on
`l1_f3f_v2`.** It replaces `l1_f3d_v1` (see `f3d_to_mainline_handover.md` §4).

## 0. Update 11-29 03:05 — `l1_f3f_v4` admitted, replaces `l1_f3f_v3` (v4 built 11-28 21:59)

- The fork's S7 on v3 passed 40/40, with Wilson LB 0.912, zero false seats and R13 40/40.
- G1 re-latches the mean of the latest six transverse moments on every follow attempt, with episode caps of ≤1.5° net and ≤2.5° absolute turn.
  Rule 4 reproduced the v3 unconfirmed exit. The fresh latch reversed (cosine −0.99983) and cleared the veto at 0.00033 mm corner spread. Robustness passed 400/400.
  G1 TRAIN passed 3/3. The two vetoed cases turned 0.896° and 1.138° and seated, with raw R13 0.198° and 0.248°. Peak pad load was 1.802 N. Nominal zero had no veto. [G1 report](../../var/hdmi_gates/skill/fh_f3f/g1/report.md) · [Score](../../var/hdmi_gates/skill/fh_f3f/g1/sim/score.json)
- The v4 route enables `--fh-slip-detect` and `--fh-slip-correct`. Detect flags estimated in-hand rotation ≥0.3° since grasp.
  Correct aligns using that estimate before contact with a ≤2° turn. After contact, slip is report-only. Marker logging is opt-in via `--fh-slip-diag-log`.
- G2b TRAIN passed 4/4 with zero false seats and peak pad load ≤1.802 N. Both F4b cases flagged and seated without correction. F3a applied 1.032° pre-contact correction and seated without a B veto. Nominal zero had no alarm.
  Saved replay detected 3/3 marker faults versus 0/2 with the old wrench variants. The held-out TRAIN replay alarm led the ramp-relative 0.3° truth crossing by 0.250 s. Default-off parity was byte-identical in 3/3 CPU fixtures. [G2b report](../../var/hdmi_gates/skill/fh_f3f/g2b/report.md) · [Score](../../var/hdmi_gates/skill/fh_f3f/g2b/sim/score.json) · [Checks](../../var/hdmi_gates/skill/fh_f3f/g2b/check.md)
- G1 depth-bound calibration was infeasible. It rejected 87/90 true seats offline and 2/3 in TRAIN, with 0/9 short seats accepted offline. Depth remains diagnostic-only.
- G3c bind was untestable on this plant. Late-hold wall force reached 0.148 N, and the projected 1 mm ramp stayed under the 2.45 N limiter. [G3c report](../../var/hdmi_gates/skill/fh_f3f/g3c/report.md)
  On the real arm, measure task-frame lateral stiffness and damping, pad and socket wrench, displacement and axial progress under the grasp.
  For a 1 mm stroke, sweep 0.515–0.647 N/mm effective stiffness (0.800–1.004 N/mm over the loaded segment with 0.356 mm free travel).
  Measure axial and rotational impedance and verify the calibrated force envelope at feed speed. Require sustained force rise, stalled feed and the recovery branch.
- Snapshot `var/hdmi_gates/snapshots/l1_f3f_v4/` has 7,924 manifest entries. SHA256 `8098c8382ea50a48f3af531794cee602261f1f0c10137dd1a96e88ac378dd68b`. [Pin](../../var/hdmi_gates/skill/fh_f3f/v4/snapshot.sha256) · [G4 checks](../../var/hdmi_gates/skill/fh_f3f/g4/check.md)
- **Admission (fork S7v4, new sealed list, verified 11-29 03:05): 40/40 clean, Wilson LB 0.912, 0 false seats, raw R13 40/40 < 0.3° (max 0.25°), timing 40/40 in class (34 s), 0 > 60 s; truth audit pass; snapshot SHA matches.** B veto/re-seat in 1 episode (42.5 s, seated); slip flags 0 and pre-contact corrections 0 on the 40 nominal episodes (no false alarms). Fault smoke: F3a pass; F4b post-contact slip flagged and reported, seated, no false seat (report-only by design). Scorer `var/hdmi_gates/skill/s7_v4/` (`result.json`); do not print held-out conditions. **v4 is now the ASPIRE baseline.**

## 0. Update 11-28 16:10 — `l1_f3f_v3` replaces `l1_f3f_v2` (user decision 11-28 16:03)

- What changed: B now really turns. Switch `--fh-cocked-seat-follow` (requires `--fh-cocked-seat-guard`). After a veto it
  latches the mean moment direction of the six veto samples, relaxes to a 0.15 N preload, turns toward it about the
  commanded tip, and stops when the moment flips (or 1.5° / 8 s / 2 N axial / 3 N resultant). Retreat ≤ 0.40 mm and re-push
  0.85 mm have separate budgets; ≤ 2 attempts, then "unconfirmed". Only 3 files differ from v2: `fh_in_hole_relief.py`,
  `fh_l1_sequence.py`, `hdmi_lab.py`.
- Evidence (`var/hdmi_gates/skill/fh_f3f/f12b/`): CPU rule-4 check reproduced the old 0° turn and cleared the new design
  (400/400 robustness trials); follow-off parity byte-identical; suite 1093 passed / 1 skipped (run with `S3CTL_DRAIN_S=0`,
  otherwise `tests/test_skill_s3ctl.py` waits up to 12 h). Sim, 3 train episodes: `mixed` and F3a 1° injection both vetoed,
  turned 0.91° / 1.13°, seated with truth (spread 0.001 / 0.003 mm, R13 0.19 / 0.24°, 48 / 42 s); nominal `zero` unchanged.
- Snapshot: `var/hdmi_gates/snapshots/l1_f3f_v3/`, `MANIFEST.sha256` 7923 entries, own SHA256
  `347d1da6905b0d584f4a7288b738af8feeab36619aee8b5e3b80e83b3b953ad5` (pin: `var/hdmi_gates/skill/fh_f3f/v3/snapshot.sha256`;
  `admission_route.verify_snapshot()` passes; truth audit 18 passed). Route = §2 route + `--fh-cocked-seat-follow`
  (already in `admission_route.ADMISSION2_FLAGS`). No sealed list is bundled; S7 brings its own.
- Nominal runs are unaffected (0 vetoes in 47 nominal traces, so the new path never runs there). S6 results on v2 nominal
  cells stay valid; anything that exercises B (fault injection F3a, cocked cells) must be re-run on v3.
- Open: a second attempt reuses the first veto direction (not exercised). The 2 N / 3 N caps bound any overshoot.

## 1. F3f result (admission 2, new sealed held-out list)

Admission 1 (snapshot `l1_f3f_v1`) failed 33/40. Seven episodes were false seats: the plug was cocked 0.7–1.5°, one corner
touched the floor, and the robot reported seated. The root cause is that the L1 alignment turn corrected one tilt axis
only. The fix was designed from those failures, so admission 2 used a fresh sealed list.

| Item | Result |
|---|---|
| Sealed list | 40 episodes (offset 0.5/1.0/1.5 mm × 8, tilt 1.0/1.5° × 8), SHA256 `1ef25827976c44eb…`, full: `admission2/heldout.sha256` (verified at launch; list now spent) |
| Pass | **40/40**, Wilson 95 % LB **0.912** (gate ≥ 0.90) |
| Seated + withdrawn | 40/40 (`seat_check` seated + truth seated; truth withdraw clear) |
| Robot said seated, truth not | **0** (admission 1: 7) |
| Residual tilt at accept | 0.04 / 0.16 / 0.26° (min / median / max). Admission 1 max was 1.48° |
| Force | pad cap-3 peak 1.12–1.15 N, no 3 N cap. Truth socket force had single-tick (8 ms) IPC spikes of 3.06 and 3.64 N in 2 runs; pad stayed 1.15 N. Not a gated quantity |
| Tokens / truth | 0 tokens; snapshot truth audit pass |
| R13 (< 0.3°) | 40/40 (0.115 / 0.157 / 0.202°). The creep-corrected value (diagnostic only, not used to relax the gate) has median 0.054° |
| Time | contact 6.6–7.3 s (median 6.9 s; F3d was 13–18 s); episode 31.6–37.8 s sim (median 32.1 s) |
| Timing gate | no-turn ≤ 34 s 24/24, turn ≤ 40 s 16/16, B re-seat / in-hole recovery ≤ 60 s 0 episodes. 40/40 in class, 0 > 60 s. The 32 s limit would have given 32/40 |
| Paths used | vision accepted 56 events / 0 fallback / 0 tracked; B vetoes 0, attempts 0, unconfirmed 0; in-hole recovery 0 |

Scorer: `var/hdmi_gates/skill/fh_f3f/admission2/` (score in `runs/score.json`; report `report.md`). Do not print
held-out conditions anywhere (count + hash only).

## 2. Frozen L1 snapshot `l1_f3f_v2`

- Copy: `var/hdmi_gates/snapshots/l1_f3f_v2/`. `MANIFEST.sha256` (7923 entries: `hdmi_gates/` + imported live modules +
  packages) has its own SHA256 `2345492827dc44eb5a13e26543d3fc24e478fcf9097bee2c25ca808a5560d129`. The launcher imports
  only the snapshot and verifies the manifest before each episode.
- Not committed (live `hdmi_gates/` is untracked). Anything that must reproduce F3f imports from the snapshot or checks
  the manifest first.
- Route (fixed part, from `l1_f3f_v2/admission_route.py`): the F3d route (`--fh-program vision_entry --fh-agent l1
  --fh-l1-align-tilt --fh-l1-relax-turn --skill-oracle none --skill-insert-mode fh --wrist-cam-pitch-deg 9
  --fh-slide-approach-sign -1 --fh-slide-record-motion --fh-diag-log --skill-withdraw-residual`, grasp flags as before)
  plus `--fh-fast-free-air --fh-attach-ratio-scale 0.0017890077952723163 --fh-soft-contact --fh-soft-contact-fast
  --fh-vision-key-track --fh-vision-concave-mask --fh-align-normal --fh-cocked-seat-guard`. No seat-depth calibration.
  Escalation off.
- New behaviour vs F3d:
  - Compliant contact: the gel–finger link is softened (attach-ratio scale), not arm impedance. See §4.
  - Vision: the concave-aperture mask uses an even/odd ray test (`vision_rel_pose.py:198`); the old "all edges same
    side" test was wrong for the keyed (concave) HDMI opening.
  - `--fh-align-normal` (A): two-axis minimum rotation from the nominal grasp normal to the measured opening normal.
    0.25° deadband, 2° limit.
  - `--fh-cocked-seat-guard` (B): vetoes a seat when |transverse moment| / axial ≥ 6.5 mm on six samples. It then relaxes,
    follows the moment until it fades, and re-pushes. At most 2 attempts, then "unconfirmed".

## 3. What the fork may start now

- **S6** (gain / threshold / policy search) on `l1_f3f_v2`, train cells only. The plant is now the soft-contact plant
  above. Contact is ~7 s, inside the R13 budget (≲ 11 s).
- **S7** final admission: needs its own new sealed list (all three earlier lists are spent: fh_f3d, admission,
  admission2). Same statistics: 40/40 for Wilson LB ≥ 0.90. Timing classes as above (no-turn 34 s).
- Re-check S5 artifacts that depend on the controller (recovery thresholds, force signatures) on `l1_f3f_v2`. Forces are
  now ~1.15 N instead of 2.5–2.8 N.

## 4. Known limits (keep in every report)

- One-way PhysX → IPC coupling: the reaction force does not reach the arm. Compliance is emulated by softening the
  gel–finger link. On the real arm this must become the arm's own impedance control.
- Grasp creep ≈ 0.018°/s in the sim inflates R13 with contact time. Report the raw R13 for gating; creep correction is
  diagnostic only.
- Truth socket force shows single-tick IPC spikes > 3 N. Gate on the pad cap-3 force, not on the single-tick truth socket peak.
- B re-latch is implemented and passed TRAIN. G1 measured raw R13 of 0.198° and 0.248° on the two vetoed cases.
  B open items are depth-bound calibration (diagnostic-only), travel-limit exits with an active moment veto (unconfirmed),
  and real-arm bind validation. V4 still requires its own sealed admission.

## 5. Shared resources

- One 4090 runs every vision sim: at most 2 sims in total across both sessions. F3f is finished; the 4090 is free for
  the fork.
- Never put the lab script name in long-running command lines; kill only your own processes. Never touch
  `var/hdmi_gates/snapshots/` while in use.
