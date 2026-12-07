# Mainline S2/S3 → ForceHarness F4 handover (2026-11-25, user decision: F4 does the integration)

The HDMI mainline session (S0–S7 skill extraction) hands two items to the ForceHarness session's F4.
Nothing here has been wired into the F-route code; the mainline does not edit F-route files.

## 1. F/T readout models to replace truth decisions

| Target | Meaning | Model | Held-out (S2, 40 eps) | Closed loop (S3, 40 fresh seeds) |
|---|---|---|---|---|
| T3 | seated (replaces truth seated threshold) | GBM on pad F/T features | recall .995–.996, false-seated .001–.002 | readout 40/40 = truth 40/40; boundary jitter 1 step in 22/40, time-to-seat Δ median −0.05 s |
| T4 | tip clear of the face during lift (replaces truth min_tip_depth ≤ −0.5 mm) | GBM on pad F/T | .995 | 0 failures; false-clear in 17/40 eps but tip already 0.22–0.46 mm above face |

- Bundle (F/T GBM, n119): Pegasus `/data/VLA/tingying/s2b_tools_20261121/train_v1/n119_ft_gbm/bundle.joblib`,
  SHA256 `3d2ad01200b152a3b86921b3a7b40f777fc2aeb1550f2bde9428d5da3a35e2a2`; local copy under
  `var/hdmi_gates/skill/s2b/train_v1_pull/`.
- Features: `hdmi_gates/skill_s2_dataset.py` `sensor_features()`; runtime: `hdmi_gates/skill_s3_readout.py`;
  hdmi_lab flags `--skill-readout-bundle`, `--skill-readout-targets T3,T4`, `--skill-truth-targets`.
- Trained on S1M compliant-push data at d_hat 0.5 mm; the F-route chain (tilted 0.5 N touch, slide, pivot) is a different
  load path → re-validate on F-route episodes before relying on it (S3 evidence is for the S1M chain only).
- Not cleared: T2 in-hole-stuck (no support), T5 in-hole tilt (barrier-floor inconclusive), T1 (replaced by F2b vision).
- Results: `var/hdmi_gates/skill/s3_mixed/analysis_report.md`, `var/hdmi_gates/skill/S2_PLAN.md`.

## 2. Remaining truth inputs to audit
- `tip_in_ee` (plug tip in gripper frame) is taken from simulator truth in free air once per episode
  (`hdmi_lab.py` ~l.1778) and reused as the rigid pivot (`compliant_insert.py:382`). The F2b wrist image already sees the
  plug tip → candidate replacement. Also confirm the keyed (trapezoid) orientation is perceived, not assumed.
- Any other `truth_*` read on the decision path (grep `truth_` in the F-route skills).

## 3. In-hand rotation
- Mainline adopts R13 (revised 2026-11-25). S3-CTL matched-control batch closed early; R13 recomputed on its 15 insertion
  runs → `var/hdmi_gates/skill/CODEX_S3CTL_CLOSE_STATUS` / `var/hdmi_gates/skill/s3ctl/`.

### R13 on the S3-CTL insertion runs (S1M chain, 15 runs) — result
- Official R13 NOT computable: the S1M chain logs no first-socket-contact tick. Proxy (monitor r13_from_rotation, push entry →
  skill_unload): median 0.117°, p90 0.367°, 9/15 < 0.2°; entry→unload 25.5 s median (R13 budget ≲11 s) → S1M chain is too
  slow for R13; the F-route is the chain to judge. Details: var/hdmi_gates/skill/s3ctl/REPORT.md, r13_per_run.csv.
