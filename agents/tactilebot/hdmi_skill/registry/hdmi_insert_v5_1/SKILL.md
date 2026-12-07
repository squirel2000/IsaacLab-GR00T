---
name: hdmi_insert
version: v5.1
snapshot: l1_f3f_v51
---

# HDMI insertion skill v5.1

Insert a grasped HDMI plug using wrist vision, tactile alignment, guarded seating and compliant withdrawal. Sealed-admission v5.1 supersedes v4 by user decision on 2026-12-04. The v4 deployment record, including its v3 predecessor, is archived in `agents/tactilebot/var/hdmi_gates/skill/registry/hdmi_insert_l1/DEPLOYED_v4.json`.

## Invocation

Paths in `skill.json` are relative to the repo root, which contains `workspace.yaml`.
Snapshot `agents/tactilebot/var/hdmi_gates/snapshots/l1_f3f_v51`.

The registry entry accepts one slot (1–40). It checks the v5.1 manifest and pin, verifies frozen imports, and builds the command with `admission_route.command(row, attempt, legacy=False)`. The adapter reuses the frozen source relocation and binds the simulator working directory to the run output.

```sh
cd <repo root>
DISPLAY=:0 OMP_NUM_THREADS=4 OMNI_KIT_ACCEPT_EULA=YES ACCEPT_EULA=Y PRIVACY_CONSENT=Y \
  XDG_SESSION_TYPE=x11 XAUTHORITY="$XDG_RUNTIME_DIR/gdm/Xauthority" \
  conda run --no-capture-output -n UniVTAC-isaac51 python -I -B \
  agents/tactilebot/hdmi_skill/registry/hdmi_insert_v5_1/run_snapshot.py <slot> [--plan-dir DIR] [--out DIR]
```

The simulator runs in the `UniVTAC-isaac51` environment (it provides `isaaclab`), with the Kit environment variables
above, exactly as the S7 admission queue launched every episode (`skill/s7_v51/queue_s7.py`). The frozen SKILL.md
named `env_gr00t` here; that environment only runs the queue and the CPU checks and has no `isaaclab`
(corrected 2026-12-07).

Invocation requires an authorized 40-row `heldout.json` and matching `heldout.sha256` in `--plan-dir`, which defaults to the v5.1 pin directory. The adapter refuses an existing output directory. `--out` defaults to `<plan-dir>/runs/<slot>/attempt1`, with a two-digit slot. Relative CLI paths are interpreted from the calling directory. The pinned source includes the inherited v4 launcher and its integrity logic. Use the registered v5.1 entry above.

Require a windowed `DISPLAY=:0`, `OMP_NUM_THREADS=4`, eps velocity `1e-3`, contact distance (`contact_distance_mm`) `0.5 mm`, kinematic fixtures and no tuning/headless flags.
Preserve the frozen `COMMON[1:]`, `EXTRA`, oracle `none`, grasp setup and command-builder parameters exactly (machine-readable lists in skill.json).
Fixed EXTRA:

```text
--skill-withdraw-residual --skill-insert-mode fh --fh-program vision_entry --wrist-cam-pitch-deg 9 --fh-slide-approach-sign -1 --fh-slide-record-motion --fh-diag-log --fh-agent l1 --fh-l1-relax-turn --fh-l1-align-tilt --fh-fast-free-air --fh-attach-ratio-scale 0.0017890077952723163 --fh-soft-contact --fh-soft-contact-fast --fh-vision-key-track
```

Exact ordered `ADMISSION2_FLAGS`:

```text
--fh-vision-concave-mask --fh-align-normal --fh-cocked-seat-guard --fh-cocked-seat-follow --fh-slip-detect --fh-slip-correct
```

Manifest SHA256: `2d48e0fa0efde3e5fa5df7c7ff9610be3fcd63c2d7d2c4f74ba5c71de5cddfad`.
Pin: `agents/tactilebot/var/hdmi_gates/skill/fh_f3f/v51/snapshot.sha256`.

## Preconditions

- Stable, settled grasped plug, retained grasp reference and tare; wrist opening/tip observation available. The full harness performs the grasp first. The skill retains the original grasp.
- Admitted S7, S7v4 and S7v5.1 aggregate magnitudes: offsets **0–1.5 mm**, sampled at **0, 0.5, 1.0, 1.5 mm**; tilts **0–1.5°**, sampled at **0, 1.0, 1.5°**. These are discrete sampled bounds, not exhaustive continuous or Cartesian-product coverage. Directions/rows remain sealed.
- **S6 characterized, not admitted:** offset **2 mm**, tilt **1.75°**, plug mass **±20%**; 50/50 on v2. Nominal B-unused behavior carried to v3; the S6 envelope remains v2 characterization.

Sealed admissions (reference only by count and SHA256):
- s7: count 40, SHA256 `3710821c4d17ce08d6185e0922c20858a78e4b07caf7c37b491b18b9ac553bcf`.
- s7_v4: count 40, SHA256 `765c9f7dd6d2b6a93fb645aeceb9e3ac2b34c8b9dbc12a7bb1b0b8632903f073`.

- s7_v51: count 40, SHA256 `9bd35d7d0e41b91c374e98807fa273ea51a39ef70d306ff5e6753fd9a2b3b74b`.

## Postconditions and verification

- A successful run reports `seated` after accepting seat evidence and ends unload and withdrawal with `clear`. An alarm is still an alarm when seating succeeds; upper layers must inspect it.
- Truth-free robot seating: `seat_check` report `seated` records `height_mm`, `axial_n`, `floor_stall`; the primitive returns `supported`/`unconfirmed`, with quantities `depth`, `depth_band_low`, `axial_support`, `support_time`, `floor_stall`, `seated`.
- Fixed seat-check defaults: `stall_s=1.5`, `force_n=1.0`; nominal estimated depth 9.28 mm, stall band 0.35 mm. B also requires minimum estimated depth 9.09 mm, rejects persistent transverse-moment/axial ratios ≥6.5 mm across six raw samples. Depth-bound calibration is diagnostic-only. Do not substitute an independent truth depth for robot acceptance.
- Before reporting a seat, D2 requires at least three finite readings over the recent 0.15 s window and a maximum absolute command/joint FK axial travel gap of **0.005 mm**.
- Pad **cap-3 ≤3 N**, zero cap events; raw in-hand rotation **< 0.3°** (`inhand_rot_deg`) (SO(3) plug-in-hand change from tick before first socket contact through end of unload).
- Timing: **no-turn ≤34 s**, **turn ≤40 s**, **B re-seat / in-hole recovery ≤60 s**, full simulated episode clock. Precedence: in-hole recovery > B > turn > no-turn.
- Admission additionally checks truth seat + truth-clear withdrawal offline. Its exact gate requires 40/40 clean, Wilson LB ≥0.90, in-hand rotation below 0.3° on ≥36/40 and timing ≥36/40, none >60 s, zero false seats and passing truth audit. The v5.1 sealed admission achieved 40/40 for raw in-hand rotation and timing. The gate also requires zero tokens.
- Raw in-hand rotation is evaluation telemetry, not a runtime control input. Creep correction and truth socket single-tick force peaks are diagnostic only.

## Output signals for upper layers

Read `vision.json`: `calls[]` has `name`, `termination`, `params`, `quantities`; top-level `slip_event`, `slip_peak_deg`.
- The skill’s terminal outcomes include `seated`, `unconfirmed`, `unseated`, `vision_rejected`, `verification_failed`, `cap`, `retry_lift_failed`, `return_failed`, `rim_block`, `jam`; primitive stops include `sim_time_limit`, `grasp_guard`. Preserve `unload_<termination>`, `withdraw_<termination>`, `<termination>_in_hole` results.
- `seat_check.params`: `height_mm`, `axial_n`, `floor_stall`; after a slip event, `inhand_rotation_est_deg`, `inhand_rotation_suspect` (message string, not boolean). Decision diagnostics: `decision_tick`, `realized_tip_depth_mm`, `raw_axial_n`. Slip fields can be absent before an event; `slip_event` is top-level, not a seat parameter.
- `cocked_seat_guard.termination`: `veto`, `supported`, `unconfirmed`, `recheck_shallow`. Params include `branch`, `reason`, `ratios_mm`, `axial_n`, `resultant_n`, `depth_lower_bound_mm`, `depth_bound_diagnostic_only`, `nominal_shallowest_corner_mm` and decision diagnostics.
- `cocked_seat_attempt.params`: `attempt`, `ratios_mm`, `turn_deg`, `total_turn_deg`, `axial_travel_mm`, `peak_axial_n`, `peak_resultant_n`, `axial_n`, `resultant_n`, `lever_start_mm`, `d0_opening`, `d0_cosine_to_previous`, `total_net_turn_deg`, `follow_stop_reason`, `lever_at_stop_mm`, `commanded_turn_opening_deg`, `retreat_mm`, `repush_travel_mm`. Diagnostic measurement fields: `measured_hand_turn_deg`, `measured_hand_turn_toward_command_deg`, `plug_in_hand_change_deg` (may be null).
- `slip_correction.termination`: `applied` / `insufficient_clearance`; params `estimate_deg`, `target_adjustment_opening_deg`, `decision_tick`.
- `cocked_seat_exit.params.withdrawal`; `safe_fail.params`: `cause`, `unload`, `withdrawal`, `withdrawal_flags`, `extraction`, optionally `recovery_stop`.
The exact machine-readable key groups are in skill.json; optional fields depend on the branch.

## Node graph and recovery evidence

Observe → align → pre-descent hold → single pre-contact correction → entry → push → seat check (+B re-seat) → unload → withdraw.

| Recovery | Evidence level |
|---|---|
| Rim block/jam → lift → reobserve → one retry | F1 **one v2 episode**, seated; **zero v4 reruns** |
| Pre-contact slip correction, once, ≤2° | F3a v4 **one smoke episode**, 1.032° correction, seated; **zero nominal S7v4 corrections** |
| B veto → relax → follow → repush → recheck | **One S7v4 episode**, one attempt, seated at 42.5 s; G1 TRAIN two vetoed cases per latest handover |
| B re-latch on each attempt; maximum two attempts | Six fresh moments; ≤1.5° net / ≤2.5° absolute turn. Second-attempt direction reversal has CPU/model evidence; **zero isolated second-attempt simulation evidence established here** |
| In-hole slip → report only | F4b v4 **one smoke episode**, flagged and truth-seated; **FAIL** under pre-registered corrected-seat/safe-abort criterion; reviewer calls detect+report design-consistent |
| Timeout/limiter_stall/shallow_floor → relief / relax_turn / safe extraction | F2 bind untestable; **zero manifested v4 relax_turn validation episodes** |
| Persistent veto / attempt cap / stale wrench / safety stop | Unconfirmed or cap, unload/withdraw where allowed; v2 F3a **one safe unconfirmed episode**; **zero v4 demonstrations established for individual abort variants** |

## Not validated in simulation

D2-veto recovery routes an in-hole veto to the existing B unload and re-insert branch. At high axial load, fixed-XY axial admittance relieves the jam before retry lift. Both paths had zero triggers in v5.1 Stage B (37 episodes including v4 comparators) and S7v5.1 (40 episodes). Their evidence is CPU/offline only. The D2 guard itself recorded three correct vetoes and zero false seats in the v5 bias cohort. The supplied true-seat aggregate was zero false rejects across 144 episodes.

## Evidence

Paths are relative to the repo root. Hashes authenticate source files; no episode rows are reproduced. Earlier admission and characterization records are retained for provenance.

| Evidence | Verdict / count / metric | Source | SHA256 |
|---|---|---|---|
| S7v5.1 | PASS 40/40, Wilson LB 0.912378, zero false seats | `agents/tactilebot/var/hdmi_gates/skill/s7_v51/RESULT.md` | `a39aeecd98957a5f709815e8b284199e9a5875082dae1e8384d65bebb2cf4344` |
| S7v5.1 gate | Pre-registered gate, n=40 | `agents/tactilebot/var/hdmi_gates/skill/s7_v51/GATE.md` | `abf4443b4e615f918b34d77d9aa7ac1f2715fc2c8782e43b5349cbe40bd5dbbe` |
| S7v5.1 verifier | Source integrity and frozen imports | `agents/tactilebot/var/hdmi_gates/skill/s7_v51/bootstrap.py` | `deee8b71e737badeec5e766f5f499243263bb9f7e4d47880157b0ec85738153b` |
| v5.1 Stage B | 37 completed across four cohorts, including v4 comparators | `agents/tactilebot/var/hdmi_gates/skill/v51_dev/stage_b/SIM_RESULT.json` | `226867496867545c14a45655b72e4469321db4e2eee786782b865bb3d6fc2e5a` |
| v5.1 recovery | CPU/offline recovery evidence | `agents/tactilebot/var/hdmi_gates/snapshots/l1_f3f_v51/OFFLINE_V51.md` | `74ff99488ff3f67eeee5840b252503ddf3969bd19eebf41e7b44643c1ec69cec` |
| v5 bias cohort | Bias cohort simulation summary | `agents/tactilebot/var/hdmi_gates/skill/v5_dev/stage_b/SIM_RESULT.json` | `2c8a6dc042c5eb095e660c048a7034c64a042476a3e742cbc2fa19d2a452966d` |
| S7v4 | PASS 40/40; Wilson LB 0.912; no false seats | `agents/tactilebot/var/hdmi_gates/skill/s7_v4/RESULT.md` | `97fe8adb46833e1c8fbdca2656ed13b14a4b0a52b52d6713923c82488cd376f6` |
| S7v4 aggregate source | PASS; n=40 | `agents/tactilebot/var/hdmi_gates/skill/s7_v4/result.json` | `074f6fab90b2ebc0bfcf028bd84a05b47566093ead66d1f8c6f8cccf1b488cbe` |
| S7v4 gate | PRE_REGISTERED; n=40 | `agents/tactilebot/var/hdmi_gates/skill/s7_v4/GATE.md` | `def37b264ff29804357f854f40589acf098e3491bb5b087c68deb6f7e6aff3dd` |
| S7 v3 superseded | PASS 40/40, superseded; Wilson LB 0.912 | `agents/tactilebot/var/hdmi_gates/skill/s7/RESULT.md` | `a50e2cd324f92d0701b64ec8a6d2b10db3bc4d921628e251dc38868c34a5b5eb` |
| S7 v3 aggregate source | PASS_SUPERSEDED; n=40 | `agents/tactilebot/var/hdmi_gates/skill/s7/result.json` | `fffcf643e59f6cecbc220e1f22a97e9b62548361dd39fe7ac3df375a26148482` |
| S6 v2 characterization | 50/50; characterized only | `agents/tactilebot/var/hdmi_gates/skill/s6/S6_RESULT.md` | `83455d1e2ca0136579c583b36d000ad6edab5d085310f949901ece8e4bc5228a` |
| S6 summary | CHARACTERIZED_NOT_ADMITTED; n=50 | `agents/tactilebot/var/hdmi_gates/skill/s6/track1/SUMMARY.md` | `10ee4c8e1cad2bb403707d57c5a4b0123607dc4f561fbb5ff195c0332f574cda` |
| v2 fault smokes | F1 PASS; F3a safe unconfirmed; F4b unnoticed; F2 not manifested (1 each) | `agents/tactilebot/var/hdmi_gates/skill/s5/faultinj/SMOKE_RESULTS.md` | `68e1323f553b2962b198b4c4aed73a9f295f716137e48d0798d95ab298554da6` |
| v4 fault smoke registration | PRE_REGISTERED; n=2 | `agents/tactilebot/var/hdmi_gates/skill/s5/faultinj_v4/CHECK_V4.md` | `0bd8bc767c14be96a92231b2ea1ab1226674aba14ce0373fe8a7eb96c19b9b95` |
| v4 fault smokes and reviewer addendum | F3a PASS (1); F4b pre-reg FAIL, design detect+report (1); F1/F2 no v4 rerun | `agents/tactilebot/var/hdmi_gates/skill/s5/faultinj_v4/SMOKE_RESULTS_V4.md` | `de67dafd5efca06f3e61f441cff6f3c4b3c5c7b852a741ffd3b2e6478141deb0` |
| latest ForceHarness handover section 0 | V4_ADMITTED; n=40 | `agents/tactilebot/hdmi_gates/skills/f3f_to_mainline_handover.md` | `3dc3c5a295c6deb8f6d2edfaa03d10672e9f07d022e53a5e1cb90aa51c83dcc2` |
| G4 freeze report historical | SNAPSHOT_FROZEN | `agents/tactilebot/var/hdmi_gates/skill/fh_f3f/g4/report.md` | `fb3240bde13a46584ba158e7db96ec4ce7a7d45a3edbf3ed3cbc89f9017cd9d8` |
| G4 brief | SPECIFICATION | `agents/tactilebot/var/hdmi_gates/skill/fh_f3f/g4_brief.md` | `7843a91ebb0bbd2ccdf2dc506cbaeb3640976085074285b0420e908395691059` |
| S5 plan final sections | V4_ADMITTED; n=40 | `agents/tactilebot/var/hdmi_gates/skill/S5_PLAN.md` | `6ea1c640a80adce88779fadc6552102d5ad68288e1c4dd040ae4d4387f8b6c28` |
| HDMI rule set | RULES_WITH_HISTORY | `agents/tactilebot/hdmi_gates/skills/hdmi_insert_rules.md` | `f2927a2238d4942d00310fa3ae86e122217c3f05149f62b62459478898558bbe` |
| Readout limits | T2_T5_NOT_CLEARED | `agents/tactilebot/hdmi_gates/skills/mainline_to_f4_handover.md` | `528abd35573682d229e02551df46f098d9551f355a64b1bc9bec66737243e3a9` |
| G1 depth calibration | DEPTH_CALIBRATION_FAILED | `agents/tactilebot/var/hdmi_gates/skill/fh_f3f/g1/report.md` | `5b9cfd25a63d8b6f547004e88082cda107dfbf93f91367af354ff45036c83aaf` |
| G2b marker estimator report | CPU_REPLAY_PASS_HISTORICAL | `agents/tactilebot/var/hdmi_gates/skill/fh_f3f/g2b/report.md` | `89855774fd9341970e199e799d7f3b79c3e5e3993bcedf7c6b16cfff8dc10034` |
| G3c bind limit | UNTESTABLE | `agents/tactilebot/var/hdmi_gates/skill/fh_f3f/g3c/report.md` | `75344250a3b738fa56e68793e3558399b9f4e7d3205cdb8f14a19c527386934e` |

## Known limits

- The skill detects and reports in-hole slip. The current upper layer has no handler for the report, and the skill does not regrasp.
- F4b v4 remains FAIL under the pre-registered smoke outcome criterion; reviewer classifies its detected, truth-seated result as by design, not a v4 safety failure.
- F2/relax_turn is untestable on the one-way PhysX→IPC softened-gel plant; real-arm impedance and bind require validation.
- T2 in-hole-stuck and T5 in-hole-tilt readouts are not cleared/unverifiable in this evidence.
- B depth-bound calibration failed; depth bound remains diagnostic-only. Travel-limit exits with active veto are unconfirmed; in-hand rotation during recovery remains an open risk.
- Thinnest S6 characterization margins: turn-class time about 1.4 s, no-turn about 1.9 s; not v4 lower-bound guarantees.
- Raw in-hand rotation includes simulated grasp creep about 0.018 deg/s; creep correction and truth socket single-tick force peaks are diagnostic only.
- F1 has one v2 episode and zero v4 reruns. F3a v4 correction and F4b v4 report-only each have one smoke episode.
- B re-seat has one v4 sealed episode; second-attempt re-latch has CPU model evidence, zero isolated second-attempt simulation evidence established here.
- Nominal S7v4: zero slip alarms and zero correction episodes; relax_turn and safety abort variants have zero manifested v4 validation episodes established here.

## CPU registry verification

```sh
CUDA_VISIBLE_DEVICES='' <CPU python> -I -B agents/tactilebot/hdmi_skill/registry/hdmi_insert_v5_1/verify_registry.py
CUDA_VISIBLE_DEVICES='' <CPU python> -I -B agents/tactilebot/hdmi_skill/registry/hdmi_insert_v5_1/test_verify_registry.py
```

These checks authenticate the manifest/pins, route, evidence, deployment, envelope aggregates and sealed-condition non-disclosure. Registration verification runs on CPU. The archived registration records its original checks in `verify.log` and `DONE`.
