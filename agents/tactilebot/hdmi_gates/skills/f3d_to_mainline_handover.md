# F3d → mainline handover (F4.3 partial hand-back, 2026-11-27)

User decision 11-27 15:21: if F3d passes, the ASPIRE fork starts S5 on the frozen F3d L1 now; S6 and S7 wait for F3f
(speed-up phase). F3d passed (below), so this hand-back is active.

## 1. F3d result (sealed held-out admission)

| Item | Result |
|---|---|
| Sealed list | 40 episodes, SHA256 `bbaa8922ddeaa3b1e23b1db0f30eaa40f1a96d92fd07493970db9cc747688496` (verified at launch; list now spent) |
| Pass | **40/40**, Wilson 95 % LB **0.912** (gate ≥ 0.90) |
| Seated + withdrawn | 40/40 (`seat_check` seated + truth seated, depth 9.38–9.41 mm; `withdraw` clear) |
| Force | no 3 N cap; peak in the cap-3 window 2.50–2.78 N (insert max 2.78, unload 2.57, withdraw 2.27) |
| Tokens / truth | 0 tokens; route `l1`, oracle `none`, audited backend |
| R13 (< 0.3°) | 36/40 = 0.90 (gate ≥ 0.89, **marginal**; max 0.35°) |
| Time | contact 13.3–17.9 s (median 15.1 s); episode 58.8–68.2 s sim |
| Paths used | `align_tilt` deadband 29, fallback (post-turn re-observation rejected → pre-turn registration, e9) 11; in-hole recovery (`relax_turn`) fired 0 times |

Scorer: `var/hdmi_gates/skill/fh_f3e/e11/score_f3d.py --root var/hdmi_gates/skill/fh_f3d`. Do not print held-out
conditions anywhere (count + hash only).

## 2. Frozen L1 snapshot `l1_f3d_v1`

- Copy: `var/hdmi_gates/snapshots/l1_f3d_v1/` (+ `.tar.gz`), 165 files of `hdmi_gates/` (code + skills, no `var/`),
  `MANIFEST.sha256` (its own SHA256 `099ed3c8ccab3fe9a6c9633877fae15176d885a0beb546c81ced5a542d1fc64d`), plus the
  admission launcher and scorer. Live code was byte-identical to the archived run sources and unchanged since F3d start.
- Not committed (`hdmi_gates/` is untracked in git; repo HEAD 29583c6). Live code will change in F3f: anything that must
  reproduce F3d imports from the snapshot or checks the manifest first.
- Route flags (fixed part of the F3d command): `--fh-program vision_entry --fh-agent l1 --fh-l1-align-tilt
  --fh-l1-relax-turn --skill-oracle none --skill-insert-mode fh --arm-stiffness 1.25e6 --arm-damping 2500
  --wrist-cam-pitch-deg 9 --fh-slide-approach-sign -1 --fh-slide-record-motion --fh-diag-log --skill-withdraw-residual`
  (+ g2b/g2c grasp flags as in `fh_f3d_admission.sh`). Escalation off.

## 3. What the fork may start now

- **S5** failure taxonomy, recovery admission, L2 candidate tooling — on `l1_f3d_v1`. Mostly controller-independent.
  Note the in-hole recovery has sim evidence only from F3e rounds 5–9 (train cells), none from F3d.
- **F4 #6 T3/T4 offline replay is now evaluable**: F3d `diagnostic.npz` carries measured `q`, `joint_target_rad`,
  `sensor_proprio_travel_mm`, `sensor_commanded_travel_mm`, per-pad tared F/T (#6b logging). Run the n119 bundle
  (SHA `3d2ad012…`) on the 40 F3d episodes; gates recall ≥ .99, false-seated ≤ .01. Then **#7** shadow cross-check
  (readout logged beside `seat_check`, no control change) on train cells only.

## 4. On hold until F3f decides

- **S6** (gain / threshold / policy search) and the final **S7** admission: both are plant-specific, and F3f changes the
  plant (Cartesian impedance arm) and the contact time. R13 budget ≲ 11 s vs F3d contact 13–18 s → needs F3f.
- If F3f passes its own new sealed admission, swap `l1_f3d_v1` for the F3f snapshot; S5 artifacts that depend on the
  controller (recovery thresholds, force signatures) are re-checked then.

## 5. Shared resources

- One 4090 runs every vision sim (H100 has no RTX camera rendering): at most 2 sims in total across both sessions.
  F3f CPU stages run beside the fork's sims; F3f sim stages are coordinated with the fork before launch.
- Never put the lab script name in long-running command lines; kill only your own processes.
