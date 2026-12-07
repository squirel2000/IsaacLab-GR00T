# F-route schedule after the mainline → F4 handover (2026-11-25 08:00)

Input: `skills/mainline_to_f4_handover.md` (T3/T4 F/T readout models, truth-input audit, R13 on S1M).
State at 08:00: r8e sim 18/18 seated and withdrawn (no 3 N cap); contact median 15.4 s; R13 median 0.206°,
16/18 < 0.3° (sim gate relaxed to 0.3° by the user, 2026-11-25). Failing R13: o0_t1_d0 0.486° (26.1 s contact),
o0_t1_d180 0.336° (16.6 s). Summary: `var/hdmi_gates/skill/fh_f2_r8e_batch/summary.md`.

## What the handover changes
- **R13 (§3):** the mainline S1M chain is too slow for R13 (entry→unload 25.5 s median); "the F-route is the chain to
  judge". The F-route already uses the 2026-11-25 definition and now the 0.3° sim gate. No extra work.
- **Truth audit (§2), first look:** the F-route vision_entry chain already avoids the two inputs the handover names.
  - `tip_in_ee` is re-registered from the F2b wrist RGB-D plug tip (`hdmi_lab.py:3660`), not from the simulator
    (the S1M chain's truth read at ~l.1778 is not on this path).
  - Seated is decided by `seat_check` (floor stall + height from the vision frame, `vision_entry_skill.py:371–420`);
    the backend's `seated` hook is `lambda: False` (`hdmi_lab.py:3418`). Truth is read only for scoring (`truth_verdict`).
  - To check: `tip_est_mm` falls back to `task.hole_pose` (truth) when `frame_pose` is None
    (`fh_lab_backend.py:152`); keyed (trapezoid) orientation from vision vs assumed; any other `truth_` / `task.*pose`
    read on the decision path.
- **T3/T4 readouts (§1):** the F-route does not need them to replace truth (it never used truth for these). Use them
  as an **independent cross-check** of `seat_check` (T3) and of withdrawal clearance (T4), after re-validating on
  F-route episodes (different load path from S1M).

## Tasks, in order

| # | Task | Why | Gate / output | Cost | When |
|---|---|---|---|---|---|
| 1 ✅ | Decide the F2 R13 pass count — user 11-25: accept ≥ 16/18 → **F2 PASSED with r8e** | 16/18 < 0.3° (both failures are 1° tilt cases with long contact) | User: accept ≥ 16/18 (same as the seated gate) or require 18/18 | decision | today |
| 2 ✅ | Batch runner auto-retry (done 11-25: `fh_f1_run.silent_exit_aware`, tests/test_fh_f1_run_retry.py) | 2 silent startup exits (rc 0, no controller output) in 54 launches | `fh_f1_run.py`: no `[vision_entry]` line + no results → relaunch once; unit test | 1 h, CPU | today |
| 3 ✅ | L0 sequence r7 → r8e (done 11-25: bit-identical to live r8e on 42 archived + 9 calibrated + 6 withdraw replays + 12 fakes; compliant-withdraw exits covered) | `fh_l0_sequence.py` still mirrors the r7 profile; F3 starts from L0 | bit-identical to the live r8e skill on the offline cases; tests | 2 h, CPU | today |
| 4 ✅ | F4.1 truth audit (done 11-25: `var/hdmi_gates/skill/fh_f4_audit/report.md`; `truth_free=True` on vision_entry; tests/test_fh_truth_audit.py) | handover §2 | table of every truth read on the decision path; static test that fails on a new `truth_`/`hole_pose` read; fix the `tip_est_mm` fallback (raise instead) | 2 h, CPU | today |
| 5 ✅ | F4.1 keyed orientation (done 11-25: two-hypothesis fit, ratio ≥ 1.25 else `keyed_orientation_ambiguous`; 18/18 nominal, margins 4.79× / 4.00×; head coarse uses `keyed="prior"`; var/hdmi_gates/skill/fh_f4_keyed/report.md) | handover §2 | offline: does F2b distinguish a 180°-flipped plug (CAD outline residual) on the 18 clean images + flipped renders | 3 h, CPU (+1 render batch) | today/tomorrow |
| 6 | F4.2 T3/T4 offline replay | handover §1: re-validate before use | map `diagnostic.npz` (pad wrench, q, q_cmd, travel) to `sensor_features`; run `n119_ft_gbm` on r7/r8c/r8e (54 episodes, truth labels exist); recall / false-seated vs truth and vs `seat_check`; T4 vs tip height during withdrawal | 3–4 h, CPU | tomorrow |
| 7 | F4.2 sim cross-check | only if #6 passes (recall ≥ .99, false-seated ≤ .01) | readout logged beside `seat_check` (no control change), 6-condition smoke → 18 | 45 min + 2.3 h sim | ❌ dropped 11-27: #6 FAILED on F3d (n119 not applicable to the F-route) |
| 8 | Optional: shorten tilt contact | R13 failures are the 1° tilt cases | offline first (rule 4): reproduce 26.1 s on o0_t1_d0, then a faster in-hole profile for tilt; sim only after it clears | 0.5 day | if #1 = 18/18 |
| 9 | Checkpoint resume fix | 38.5 N at the first resumed tick; halves A/B cost | first resumed tick within 0.005° / 0.001 mm | 0.5 day | before large A/B |
| 10 | F3b–F3d (plan: `skills/f3b_plan.md`) | ASPIRE Stage 1 → 2 on F3a primitives, L2 = Codex GPT-6.2 Sol | unseen conditions, Wilson LB ≥ 90 % (= 40/40), 0 tokens | 6–8 days, ~16 h sim | ✅ F3d PASSED 11-27 (40/40, LB .912) → F3f |
| 11 | F4.3 hand back to mainline | S3/S7 admission | F-route chain + readout cross-check + audit table | — | after #7, #10 |

Rules: every sim of a new design needs the offline reproduce-then-clear check first (CLAUDE.md rule 4); one fresh Codex
thread per task with a detached launcher and a marker file; no Codex babysitting of sims.

Status 11-25 08:15: #2–#4 done, CPU suite 855 passed / 1 skipped. Decided 11-25 (user): the external-plug-contact interlock
(privileged sim contact, abort-only) stays as a labelled SIM-ONLY safety stop; not replaced by a pad-load guard (free-air pad
load is not a contact signal in this sim). Before real hardware: implement a wrist F/T free-air contact guard (2 N class).

#5 follow-ups (decided by Claude, 11-25): (a) a truly flipped socket is NOT yet handled end to end: the coarse (head) yaw
sets the R2 camera side and the observation-transfer target, so a flipped socket is observed from the wrong side before the
wrist can decide; current behaviour is safe-fail at best (rejection), unverified. (b) Before supporting flips: one sim
capture per single-part 180° flip (socket-only, plug-only) to verify wrist selection on real renders; then, if needed,
re-plan the observation from the wrist-decided yaw. Not a gate for F3; queued after #6.

Status 11-25 10:20:
- #6 T3/T4 replay: NOT evaluable on archived F-route logs (model needs measured q + mainline travel; ~half its tree splits are proprio).
- #6 on F3d (fork, 11-27, `var/hdmi_gates/skill/s5/F4_6_RESULT.md`): FAIL. As-is T3 false-seated .632, T4 never clears (travel
  origin differs); aligned to the mainline origin T3 recall 0, T4 false-clear 423 in-hole ticks. n119 learned "seated" under
  S1M > 20 N pushes and splits on absolute q/travel → not portable. F-route seat_check/withdraw are already truth-free (F3d
  40/40), so no readout is needed; a learned readout would be retrained on F-route train cells with relative proprio (S6).
- #6b ✅ logging-only: diagnostic.npz now has measured q, both travel aliases, per-pad tared world F/T (byte-identical commands);
  next sim batch with --fh-diag-log can be scored in shadow with hdmi_gates/fh_f4_readout_replay.py.
- #8 analysis (var/hdmi_gates/skill/fh_f2_r9_offline/report.md): truth-seated → seat_check median 4.03 s = floor→last progress
  1.53 s + fixed 2.24 s (0.75 s stall grace + 1.5 s ramp to 2.5 N). Faster guards admitted a near-floor-bind false seat;
  r9 (2× terminal feed) saves ~1 s modelled, 0.14 s within-seed → NOT applied. First contact → truth-seated already 10.6 s,
  so ≤11 s contact needs faster entry/insert, not only faster confirmation.

Status 11-25 16:05 (F3b): F3b-0 bridge ✅; F3b-1 CPU live dry run ✅ (0/153 invalid; faults were persistent → 0 recoveries,
agent stopped safely; tool gap found: no ease-down for R8); F3b-1b ✅ `ease_down` primitive + recoverable faults (escalate 6/8
non-persistent, withdraw-cap recovered in both modes, 0 caps; 5 codex-exec hangs at exactly 120 s → driver retry needed);
F3b-2 ✅ L0 on 7 stress cells 6/7 (tilt 1.5° d0 in-hole bind fails; tilt R13 ≈ 0.33°), `l0` route matches r8e outcomes.
Summary: var/hdmi_gates/skill/fh_f3b2/summary.md.

Status 11-25 18:00 (F3b-3 round 1): not usable as exploration data. The Codex usage limit hit at about 16:55, and 8/11
episodes ended `agent_invalid` after 1 decision.

Usable results:
- r1 escalate on tilt 1.5° d0: the agent cleared L0's in-hole bind (`unload` → slow `stall_only` insert → `seat_check`
  supported). Truth depth was 0.02 mm short of the seat, and the episode then hit an unload-timeout dead end.
- L0's first insert on this cell has a truth in-hole peak of 4.2–4.3 N, above the 3 N admission limit. This is an F3c
  item.

Round-2 prep: driver usage-limit handling, a pausing launcher, state transitions after a failed unload or a clean
withdraw, and `allowed_next`. Review: var/hdmi_gates/skill/fh_f3b3/round1/review.md.

Status 11-25 21:00 (F3b-3 round 2): 0/9 withdrawn. Full mode truth-seated 4/6, with an in-hole peak of only 1.3–1.7 N, but
every seated episode then failed the same way:
- the agent's `unload` also checks lateral load, so it times out on a tilted seat;
- its `withdraw` is the fixed version, not L0's compliant withdraw, so it ends `extraction`;
- after `unload/tension`, `ease_down` was illegal, which produced an identical-call loop.

Round-3 prep: L0-equivalent unload and compliant withdraw for the agent, a lift origin on unload, a loop guard, and a
seat_check vs truth depth analysis. Review: var/hdmi_gates/skill/fh_f3b3/round2/review.md.

Status 11-26 09:45 (F3b-3 rounds 3–5): round 3 0/8 withdrawn (agent withdraw had a −0.5 N extraction guard); round 4 3/9
(full mode, after the compliant withdraw = L0); Codex weekly limit 11-26 01:45 → reset (user) 11-26 07:57. Prep5: every
agent tool at default args issues L0 r8e's byte-identical commands (42 archived + 9 calibrated cases), CPU suite 969 / 1.
Round 5: 7/7 seated + withdrawn, 0 caps / invalid / loops; episode pass 4/7. All 3 failures are tilt 1.5° d0: L0's first
insert binds (lateral 4.1–4.3 N, timeout at 8.0–8.4 mm), and one false seat at vision 9.009 mm (truth 9.189).
Agent's working recovery 3/3: insert/timeout → unload → insert → floor_evidence. → F3c (distill L1 = L0 + lateral-bind
branch + shallow-seat branch). Reviews: var/hdmi_gates/skill/fh_f3b3/round{3,4,5}/review.md.

Status 11-26 12:45 (F3c → F3d-pre): L1 = L0 + deep 2.55 N envelope + bind latch (stall + lateral ≥ 0.7 N + rate) +
one unload/re-insert + shallow-seat reject (< 9.09 mm); L0 bit-identical, CPU suite 972 / 1 (var/hdmi_gates/skill/fh_f3c/
c1–c3). F3d-pre sim, 0 tokens: 7/7 non-bind cells seated, ≤ 2.77 N (r8e o0_t1_d0 3.21 → 2.54 N); tilt 1.5° d0 0/3: latch holds
2.0 N but the plug stalls at 7.2 mm, and the safe-fail withdraw caps at 3.3–3.5 N, leaving the plug in the hole (must fix).
Open user decision: tilt-bind path. Review: var/hdmi_gates/skill/fh_f3d_pre/review.md.

Status 11-27 17:50 (F3e → F3d): F3e (tilt sub-project, e4–e13, sim rounds 1–9) added to L1: pre-insert tilt alignment
with the e9 fallback (post-turn re-observation rejected → keep the pre-turn registration, FK-predicted tilt), in-hole
relax-turn recovery (e7), and the compliant pull (e10 admittance taper, e12 pause timeout continues, e13 6 N·mm tilt-pause
trigger + drift-robust clearance test). **F3d admission PASSED**: sealed 40 (SHA bbaa8922…), 40/40 seated + withdrawn,
Wilson LB 0.912, cap-3 window peak ≤ 2.78 N, 0 tokens, truth-free; R13 < 0.3° 36/40 = 0.90 (marginal); contact 13–18 s;
align fallback 11/40, in-hole recovery 0/40 (recovery is sim-verified only on train cells: round9 r2 t1.5 extracted →
`unseated`). L1 frozen as `var/hdmi_gates/snapshots/l1_f3d_v1/` (MANIFEST SHA 099ed3c8…, not committed). Hand-back:
`skills/f3d_to_mainline_handover.md`; ASPIRE fork notified 11-27 to start S5 + #6/#7 (S6/S7 held for F3f).

Decided 11-27 (user): **after F3d, open a speed-up phase F3f** (start only when the F3d verdict is in).
- Why: a normal episode is 56–65 s of sim time (contact 13–15 s, withdraw ~10 s); in-hole recovery reaches the 180 s limit.
  The limit is stiffness × latency, not loop rate: a stiff PD arm (1.25e6, `hdmi_lab.py:898`) against a tilted seat
  (196 N/mm) allows ≤ 0.29 mm/s for the 0.8 N margin per tick (e8). Endpoint stiffness ~1–3 N/mm (the 0.5–3 N/mm
  impedance arm that ForceHarness' gains assume, `fh_prims.py:10`) would raise that bound ~100×.
- F3f-1 (CPU): sim-time budget from the F3d traces (free air / vision / contact / withdraw / recovery).
- F3f-2: free-air speed (lower 20 mm/s, transfer 40 mm/s; analysis in `var/hdmi_gates/skill/fh_speedup/report.md`).
- F3f-3: Cartesian impedance arm (Isaac Lab OSC: joint effort + gravity compensation, low axial/lateral stiffness, soft
  wrist rotation about the plug tip = passive "follow the moment"). Rule 4: the offline model reproduces the e8 196 N/mm
  bound and the round8 r2 pause chatter, then shows the speed bound and accuracy (free-air tip error, deflection F/K) of
  the new arm. Retune the e10 taper / pauses against the new stiffness.
- Gate: re-admission on a NEW sealed held-out list (the current one is spent once F3d results are seen), same criteria
  (40/40, all forces ≤ 3 N, 0 tokens), plus a time target (proposal: normal episode ≤ 25 s sim, recovery ≤ 60 s).
- Report (user 11-27): if F3f-3 succeeds, the F3f report must explain in detail "can this arm do compliance control"
  and its principle, above all why the safe speed rises ~100× (safe speed ≈ force margin per tick ÷ (effective
  stiffness × latency); series stiffness of arm and seat; worked numbers before/after), with SVG figures.
- Hand-off (DECIDED by user 11-27 15:21: notify the fork after F3d passes; mainline plan says "S5–S7 target the merged flow, planned after F4";
  ): if F3d passes, freeze that L1 as a versioned snapshot (F4.3 hand back) and let the ASPIRE fork start
  S5 (failure taxonomy, recovery admission, L2 candidate tooling — mostly controller-independent) on it, plus the #7
  shadow T3/T4 cross-check. Hold S6 (gain/threshold/policy search) and the final S7 admission until F3f decides: both
  are plant-specific and F3f also shortens contact time, which the R13 ≲ 11 s budget needs. One 4090 runs every
  vision sim (no RTX camera on H100): share it, at most 2 sims in total; F3f CPU stages run beside the fork's sims.

F3f-1 ✅ 11-27 (`var/hdmi_gates/skill/fh_f3f/f1/report.md`): F3d median episode 60.98 s sim (free air + vision 25.7 s,
contact 16.1 s, withdraw 9.5 s); RTF ≈ 0.06 → ~17 min wall per episode. Free-air speed-up alone → 45.95 s; + 2 N/mm endpoint
(optimistic retune) → 24.59 s (29/40 ≤ 25 s); safe contact speed 0.12 → 12.1 mm/s (99×). Recovery episodes model at ~100 s
even with a soft arm → the 60 s recovery target also needs earlier bind detection. Key finding: PhysX → IPC gel coupling is
one-way (the plug reaction never acts on the arm), so an OSC arm alone will not yield; F3f-3 must first choose how the
compliance and its reaction path are realised (F3f-3a). Real arm asset = Franka Panda (native Cartesian impedance via FCI).
Running 11-27 18:10: F3f-2 (flag `--fh-fast-free-air`, CPU + prepared train-cell smoke, launch after 4090 coordination with
the fork) and F3f-3a (coupling analysis + discrete-time model, CPU).
F3f-3a ✅ 11-27: only an implicit compliance inside the IPC solve (design C, tip-centred carrier) is stable at 1 solve per
tick (≈ 7 mm/s modelled); OSC + reaction (A) and a D6 joint (D) need 32–128 IPC solves per tick, software admittance (B)
gains nothing. F3f-2 rule-4 drift 0.168° p95 > 0.10° but the admitted F3d archive is already 0.139° → Claude accepted a
train-cell smoke (pass: outcomes as flag-off, drift ≤ 0.20°), F3f-2/sim1 launched 11-27 18:20 on the 4090.
DECIDED by user 11-27 18:27: first the cheap probe F3f-3q (scale the gel→finger attachment ratio, measure K_eff, grasp and
outcomes on train cells) before investing in full design C.
F3f-2/sim1 ✅ 11-27 18:56 (`--fh-fast-free-air`, train cells, matched against fh_f3e/round6 = same flags without it): 6/6
seated (truth 9.40–9.42 mm) + withdrawn, cap-3 peak ≤ 2.64 N, 0 tokens, vision accepted 3 / fallback 3 (same classes);
episode sim 45.5–53.2 s vs 59.4–68.1 s; capture→contact in-hand drift max 0.036–0.049° vs 0.066–0.175° (the rule-4 model's
0.168° was pessimistic); R13 0.064–0.149° vs 0.212–0.314° on the 5 matched cells (mechanism not yet explained). Contact
13–15 s unchanged (that is F3f-3's job).

### F3f-3q/sim1 result (11-27 20:27, 4 ep, seed 1, train cells, flag `--fh-attach-ratio-scale`)
| slot (scale) | seated/withdrawn | peak in-hole N | peak withdraw N | floor-push K N/mm (r²) | squeeze/pad N | final in-hand rot ° | FK tip err @contact mm | R13 ° | contact s | sim s |
|---|---|---|---|---|---|---|---|---|---|---|
| control (1.0) | ✓/✓ | 2.52 | 2.07 | 370 (.99) | 212 | 1.16 | 0.23 | 0.191 | 13.6 | 59.5 |
| soft5 (1.789e-3) | ✓/✓ (fallback) | 1.16 | 0.05 | 8.9 (.66) | 2.55 | 0.29 | 0.20 | 0.168 | 8.8 | 56.0 |
| soft2 (7.156e-4) | ✓/✓ | 1.07 | 0.05 | 1.5 (.47) | 1.08 | 0.18 | 0.50 | 0.192 | 9.8 | 54.9 |
| soft2 tilt 1.5° | ✓/✓ (fallback) | 1.08 | 0.05 | 2.3 (.57) | 1.08 | 0.20 | 0.63 | 0.101 | 9.8 | 61.9 |
Reading: softening the gel attachment gives real endpoint compliance (370 → 2–9 N/mm, fits rough: ≤0.4 mm span), halves contact load,
removes withdraw drag (passive self-alignment), grasp holds (squeeze > 0.68 N need; thin margin at soft2). Speeds unchanged so far.
Risks: FK tip ≠ real tip by 0.5–0.6 mm at soft2; one extra vision fallback at soft5 zero tilt. Decision (Claude): full design C
(libuipc carrier) NOT needed now → F3f-4 = raise contact/withdraw speeds on the soft attachment behind a flag (rule-4 first).

### F3f-4 CPU (11-27 20:48, Codex PASS) → sim1 launched 20:50 (1 lane, 6 ep, ETA 22:10–22:55)
Flag `--fh-soft-contact` (hdmi_lab.py:224–238, 3945; requires `--fh-attach-ratio-scale 0.0017890077952723163` = soft5).
Soft5 chosen: squeeze 2.55 N/pad = 3.75× need (soft2 1.08 N < 2×), FK tip err 0.20 mm (soft2 0.5–0.63 vs 0.35 mm floor band).
Rule 4: reproduced e8 0.29 mm/s (1.90 N budget) / 0.122 mm/s (0.8 N); new caps ≈1.5–2× (entry .25→.5, insert ≤2.05,
unload .25→.5, withdraw .2→.4 / 1.0→1.5 / 1.5→1.9 mm/s), all ≥1.53× margin, modeled peak ≤2.985 N (K 5 N/mm, τ 50 ms).
e10/e13 recovery speeds unchanged. Forecast: contact+withdraw 19.88→16.23 s; episode 37.40 s with fast free air (misses 25 s).
KEY: even zero contact time + instant withdraw = 28.13 s → the 25 s target needs the NON-contact budget cut (vision captures,
alignment, setup/tare, settles/holds), not just contact speed. Suite 1060 passed / 1 skipped; flag-off parity 21 CPU cases.

### S5 tilt15_char (fork, 11-27 21:40) + Claude cross-check — R13 lives on the align-tilt FALLBACK path
Fork: frozen l1_f3d_v1, tilt 1.5° train cell, 10 new seeds: 10/10 seated+withdrawn, 0 stuck/relax/safe-fail, peak 2.50–2.81 N;
10/10 align_tilt turn → 3× post-turn wrist fit_failed → fallback; R13 10/10 ≥ 0.3° (0.301–0.356, med 0.316), contact 15.1–17.2 s.
F3d crosstab: fallback 11 ep → 4 with R13 ≥ 0.3 (med 0.283); no-fallback 29 → 0 (max 0.266).
Claude split (F3d, aggregate): fallback contact med 16.4 s vs 14.6 s; creep rate R13/contact 0.0176 vs 0.0141 °/s; residual over the
no-fallback R13-vs-contact fit = +0.059° → ~1/3 longer contact, ~2/3 faster creep (likely larger in-hand moment from inserting on the
stale pre-turn registration). Implications for F3f: (1) soft attachment self-aligns (lower moment) + shorter contact should cut both;
F3f-4/sim1 has 3 tilt cells to check; (2) post-turn wrist fit_failed 100% on 1.5° tilt is a vision defect worth its own fix.

### F3f-4/sim1 result (11-27 21:53; STATUS FAIL = timing > 30 s on all soft + control grasp 0.95°, as forecast)
Soft5 + `--fh-soft-contact` + fast free air, 5 ep: 5/5 seated+withdrawn, pad cap-3 peak 1.13–1.15 N, withdraw drag ≤0.05 N, R13
0.10–0.17° (the 3 FALLBACK tilt eps 0.10–0.14° vs S5 stiff tilt15 0.30–0.36°), final in-hand rot 0.18–0.23°, squeeze 2.48 N/pad,
0 tokens. Sim time 35.4 (zero/offset) / 38.4 (t1) / 40.2 (t1.5) / 42.4 s (recovery cell; seated, no recovery fired; align 7.4 s).
Control (stiff, fast free air): 46.0 s, contact+withdraw 25.3 s, final in-hand rot 0.95° (fails grasp).
Zero-cell phases: setup/tare 4.67, free air+vision 10.55, align 1.45, approach 2.30, entry+insert 7.88, unload 1.15, withdraw 6.88,
hold 0.50. Watch: tilt_15 truth socket resultant 3.28 N (pad cap-3 1.13 N); floor-push K fits inconsistent (0.86 vs ~160 N/mm).
→ F3f-5: use the 1.1 N vs 3 N headroom (calibrate rule-4 on measured per-tick rises) + trim non-contact time toward ≤ 25 s.

### S5-V vision post-turn fit_failed — diagnosed by fork (11-27 22:05), fix owned by Claude (F3f-6)
Cause: after align_tilt the in-hand camera moves ~9.6 mm / 2° with the tip pivot; the plug occludes the two lower-rim chamfers
that key the opening orientation → 0°/180° cost ratio 6.9–7.7 → 1.0–1.27 < 1.25 → `keyed_orientation_ambiguous: opening`
(vision_rel_pose.py:41 `_keyed_choice`; caught hdmi_lab.py:3698–3706 → fit_failed vision_entry_skill.py:203). 29/30 post-turn
images (S5), 30/33 F3d. Fix (truth-free): same attempt, small-turn re-observation: fresh key first; only on opening-ambiguous reuse
the last ACCEPTED visual key (known_flip), refit plane/XY/yaw; reject a decisive contradictory key; continuity ≤ 2 mm / ≤ 5°;
reset on new attempt/regrasp/fixture; keep the 1.25 gate. Offline: post-turn 30/30 fit + R1, 10/10 pairs, pre 20/20, clean 18/18,
3 negative checks reject. Report s5/vision_fit/REPORT.md, proposal.py. Plan: after F3f-5 CPU (shared hdmi_lab.py), Codex
implements behind `--fh-vision-key-track`, replays the 30 post-turn frames through live code, then joins the F3f-5 smoke.

### F3f-5 CPU (11-27 22:06, PASS) → sim1 launched 22:08 (2 lanes, 6 ep); F3f-7a read-only analysis running in parallel
`--fh-soft-contact-fast`: entry .5625/1.125/1.8, insert .90/2.40, cruise 2.80 (<8.5 mm), unload .60, pull ≤3 mm/s (<0.15 N) → 4 mm/s
after dual-FK clear; tare/settle 0.50→0.25 s, unload/clear dwell 0.50→0.25, final hold 0.25. Rule 4: peak repro ≤0.019 N, worst
0.177 N/tick, margin 4.53×, peak 2.963 N. Forecast 35.38 → 31.57 s nominal (tilt 34.81–38.86). Pre-contact phases = 18.47 s
(fixture 3.47 sim-only, tare .70, free air+vision 10.55, align 1.45, approach 2.30) → ≤25 s needs cuts there (F3f-7a).
Suite 1060/1. Order after smoke: F3f-6 (vision key-track, live edit) → F3f-7 (pre-contact cuts) → combined smoke.

### F3f-7a (11-27 22:14, read-only, PASS): 25 s full-episode target NOT reachable on the sim clock
Pre-contact zero/worst tilt 18.47 / 25.06 s. Evidence-supported extra cuts: 0.00 s. Conditional trial cuts (all high/medium risk):
jerk-limited transfer+lower −2.9 s (drift proxy .104° vs .10°), tilt pivot .6→.9°/s −3.55 s, approach upper leg 5→8 mm/s −0.5 s,
key-track −0.2 s per recoverable turn (worst 1.5° tilt: opening residual 4.13–4.19 px > 4 px → still falls back), capture overlap
−0.15 s/pair. Trial totals 28.02 / 31.36 s; excluding the sim-only fixture reset/pick (3.47 s): 24.56 / 27.90 s.
→ Decision for user: converge (F3f-5 + vision fix → admission, timing target restated) vs push F3f-7 high-risk cuts.

### F3f-5/sim1 result (11-27 22:45; STATUS FAIL = timing only)
6/6 seated + withdrawn, all safety/quality criteria pass: pad cap-3 1.13–1.15 N, R13 0.094–0.154°, final in-hand rot 0.19–0.24°,
0 tokens. Sim time (incl. 3.47 s fixture): zero 31.91 / offset 31.73 / zero seed2 31.77 (forecast 31.57 ✓); tilt 1° 35.08,
tilt 1.5° 36.85, recovery cell 38.95 (all 3 tilt still vision fallback). Tilt_15 truth socket resultant 2.06 N (pad 1.14 N).
F3f-6 (vision key-track, Codex) started 22:47 — needed under either timing decision.

### F3f-6 CPU (11-27 22:54; Codex DONE=FAIL on 1 recorder-test failure, fixed; Claude full-suite rerun 23:00: 1060 passed / 1 skipped)
`--fh-vision-key-track` (hdmi_lab.py:152,3737,3787; vision_rel_pose.py:487; fh_l1_sequence.py:115). S5-V replay through live code
reproduced: post 30/30 + 10/10 pairs, pre 20/20, clean 18/18, 3/3 negatives rejected. BUT on soft archives the gain is small:
F3f-5 tilt pairs accepted 1/3 (F3f-4 2/3) — remaining post-turn frames show DECISIVE opposite keys with opening residual
4.13–4.20 px > 4 px → still fallback (safe: residual gate rejects). Saves ≤ 0.2 s/episode. sim1 (4 train tilts, 2 lanes) launched 22:56.
Open question: why the soft grasp yields decisive opposite keys post-turn (plug sits ~0.56 mm lower → occludes differently?).

### F3f-6/sim1 result (11-27 23:21, PASS): 4 train tilts, all flags (soft5 + soft-contact(-fast) + fast free air + key-track)
4/4 seated + withdrawn, cap-3 1.12–1.14 N, R13 0.103–0.149°, final in-hand rot 0.17–0.26°, 0 tokens. Post-turn registration
ACCEPTED (no fallback) on tilt 1° d180 and tilt 1.5° d180; fallback remains on the recovery cell (1.5° d0 s2) and 1° d0.
Sim time 35.08 / 36.70 / 38.27 / 37.49 s. Safe; small time gain (≤ 0.7 s).

### USER DECISION 11-27 23:23: converge — F3f-5 + F3f-6 go to F3f admission; timing gate = normal ≤ 32 s, tilt ≤ 40 s (sim clock)
R13 gate stays raw < 0.3° (F3f runs 0.09–0.15°); a creep-corrected R13 is reported as a diagnostic only (rate not constant:
0.014–0.018 °/s, moment-dependent, F3f-2 anomaly). Follow-up (not in admission): after a small turn a decisive OPPOSITE key is
physically impossible → refit with the known key and accept only if every gate passes (offline check first).

### F3f ADMISSION launched 11-27 23:37 (2 lanes, 40 sealed, ETA ~04:00–05:00)
Snapshot l1_f3f_v1 MANIFEST SHA 296898b1…4f706a (snapshot-only imports; live/snapshot parity on 3 train cells). Sealed plan SHA
1c956911…50ae7: offsets 0.5/1.0/1.5 mm ×8, tilts 1.0/1.5° ×8 (dirs exclude train + F3d pairs). Flags = F3d + fast free air,
attach scale 0.0017890077952723163, soft-contact, soft-contact-fast, vision-key-track. Criteria: 40/40 (Wilson LB ≥ .90), cap-3 ≤ 3 N
no hit, 0 tokens, truth audit, raw R13 < .3° on ≥ 89% (creep-corrected = diagnostic), timing ≥ 36/40 within 32/40/60 s classes,
none > 60 s. Output var/hdmi_gates/skill/fh_f3f/admission/.

### S5-V2 (fork, 11-27 23:39): ROOT CAUSE = estimator bug, not occlusion → F3f-8 (Codex, started 23:41, CPU; smoke after admission)
`_aperture_costs` (vision_rel_pose.py ~l.207–210) uses "all cross products same sign" = convex-only inside test; the CAD opening is
concave → nominal mask drops 497/1200 px (41%) → occupancy cost distorted; post-turn d0 frames decisively pick the wrong 180° key
(truth: key 0 right in 6/6; forced key 0 p90 0.60–0.72 px vs 4.1–4.3 px). Fix B = even/odd ray test, no threshold change:
d0 6/6, d180 4/4, F3f-4 9/9 (was 5/9), F3f-5 9/9 (was 3/9), pre 20/20, post 30/30, F2b 18/18, pairs 30/30, negatives rejected.
Candidate A (force cached key after small turn, user idea) FAILS N2: a wrong cached key + pose is accepted 5/5 → rejected.
Claude confirmed the convex-only test in the snapshot source. Bug also exists in l1_f3d_v1 / l1_f3f_v1 (safe there via fallback).

### F3f-8 CPU (11-27 23:48, PASS): `--fh-vision-concave-mask` (hdmi_lab.py:154,3435,3764; vision_rel_pose.py:198,520)
Off → identical (21/21 route fixtures, 116 saved pairs). On: post-turn d0 6/6, d180 4/4, F3f-4 9/9, F3f-5 9/9, pre 20/20, post 30/30,
F2b 18/18, pairs 30/30, head 116/116 (max wrist–head gap 0.118 mm), 57/57 negatives rejected, 15/15 cache resets. Key margin pre
4.8/7.0/8.3 → 46.6/69.4/228.4, post 1.01/1.13/2.07 → 76.8/413.9/618.6 (min/med/max). Suite 1066 passed / 1 skipped.
Smoke f8/sim1 (6 train ep) prepared; launch after the admission frees the 4090.

### F3f ADMISSION RESULT (11-28 03:25, FAIL — not admitted). Snapshot 296898b1…, sealed 1c956911… (40 ep, 2 lanes, 23:37→03:25)
Passed 33/40 (Wilson LB 0.68). All 7 failures = truth NOT seated while the robot's own seat check said "seated" (truth-free check
false positive). Truth depth of the 7: 9.07–9.25 mm (seated runs 9.27–9.41; truth gate = min tip ≥ floor − d_hat − 0.15 mm).
Split: 6/12 alignment-turn episodes (5 of the 6 vision-fallback episodes, 1 tracked), 1/28 no-turn episode. Train sim runs
(f4/f5/f6 sim1, 16 ep) all 9.38–9.41 → not reproduced on train cells. In-hole peak ≈1.13 N in every episode (cap headroom unused).
OK: R13 40/40 <0.3° (0.08/0.14/0.23), creep-corrected diag med 0.04°, cap-3 peak 1.11–1.15 N, 0 tokens, truth audit, withdraw 40/40,
final in-hand rot ≤0.26°, FK tip err ≤0.22 mm. Timing: 31/40 (gate 36): turn class 12/12 ≤40 s; no-turn 19/28 ≤32 s, the 9 misses
32.03–33.21 s (median all 32.04 s) — the 32 s limit came from 3 train cells (31.9 s) and is at the held-out median. None >60 s.
Leakage note: the fix below is designed while looking at these sealed failures → the next admission MUST use a fresh sealed list.
Next: F3f-9a (Codex, CPU only) root-cause the false seat + offline model reproducing the 7 shortfalls; F3f-8 sim1 launched 03:4x.

### F3f-9a (11-28 03:36, PASS, CPU): false seat = tilted plug touching the floor with one corner
CPU replay matched all 40 + 16 train decisions (all via at_depth, 18 supported ticks, pad axial 1.08–1.12 N). Short runs: deepest
corner 9.43 mm (on the floor), shallow corner short; residual plug–hole tilt 0.71–1.48° (marginal 0.43–0.65°, others 0.09–0.78°,
train 0.09–0.24°). Estimated depth over-reads truth by 0.30–0.40 mm (spring/in-hand ~0.22 mm at 1.1 N) but overlaps the seated group.
Spring-compensated veto catches only 3/7. Moment-ratio proxy (|M_transverse|/F_axial ≥ 6.5 mm) flags 7/7 + 4 seated + 1 train;
relax→re-push effect needs a sim. Cause chain to explain next: why 0.7–1.5° tilt survives the turn (5/7 fallback, 1 tracked, 1 deadband).

### F3f-9b (11-28 03:42, PASS, CPU): root cause = the L1 alignment turn corrects only ONE tilt axis
L1 reads only the short-axis projection (x) of the plug normal and pivots about one axis (fh_l1_sequence.py:56); the other projection
is never corrected. It holds 96–99.7% of the residual on the 7 short runs (0.70–1.48°). Train cells' tilt lay mostly on the
corrected axis → never seen. Fallback just keeps the completed turn (harmless). Deadband 0.40° readings = +0.11–0.13° wrist-plug
bias; 0.4° costs ≤0.05 mm. F3f-8 mask replay: all 12 post-turn pairs accepted, key 0, but requests 0 extra turn → does NOT fix this.
Wrist plug-normal estimate is poor (1.39–1.84° error on the shorts); nominal grasp normal is good (0.17–0.19° error).
Offline frozen-pose model: current turn reproduces 0.71–1.48° at accept; two-axis turn (opening normal from wrist + FK + nominal
grasp normal) → 0.15–0.32° (seated 0.13–0.37, train 0.14–0.24). Decision (Claude): implement A `--fh-align-normal` (source fix) +
B `--fh-cocked-seat-guard` (moment/axial ≥6.5 mm veto → relax → follow moment ≤0.3°/s ≤1.5° → re-push ≤1.8 N; flags 7/7, 4/33, 1/16).
Built in a staging copy while F3f-8 sim1 runs on live code; applied after it ends. Then staged 8-ep TRAIN sim (reproduce first).

### F3f-10 (11-28 03:56, PASS, CPU, staging copy f10/stage — NOT yet applied to live)
A `--fh-align-normal` (needs mask; nominal grasp normal via FK → accepted wrist opening normal; 0.25° deadband, 2° limit, 0.6°/s,
3 mm clearance; withholds descent if wrist/head normals disagree >0.25° or tip registration >1 mm). B `--fh-cocked-seat-guard`
(both seat branches; 6-sample moment/axial ≥6.5 mm veto → unload to 0.15 N → follow moment → ramp to 1.8 N; ≤2 attempts).
Off → identical (30 motion/log comparisons). Rule 4: 0.71–1.48° reproduced, A → 0.15–0.32°; B flags 7/4/1. Suite 1083 passed/1 skip.
Caveat: B also demands a calibrated shallowest-corner depth bound (SEAT_DEPTH_CALIBRATION, 4 values) on EVERY seat; none validated →
B-route reports "unconfirmed" (safe but fails the truth gate). f9a showed the estimate-vs-truth over-read spread (0.16–0.40 mm)
overlaps the 0.15 mm tolerance → a depth bound cannot separate short/seated today. Claude: run stages as prepared; judge B by its
veto/recovery mechanics + truth depth in score.json; then make the bound log-only (follow-up) if B's mechanics work.
Apply after F3f-8 sim1 STATUS.

### F3f-8/sim1 (11-28 03:31→04:06, PASS): mask on, 6 train ep, 2 lanes
6/6 truth seated (9.37–9.41) + withdrawn; all 4 tilt cells post-turn registration ACCEPTED, 0 fallback; head cross-check all pass;
R13 0.105–0.160°; socket peak 1.13–1.20 N; final in-hand 0.18–0.23°; 0 tokens. Time zero 31.92 / offset 31.83 / tilts 35.1–38.7 s.

### F3f-10 applied (04:10, live hashes matched, backups f10/backup/, CPU suite rc 0) → train sim stage 1 (04:12→04:25)
Old route (admission switches + mask) on the 2 NEW train cells: `mixed` reproduced fully (residual 0.79°, truth min tip 9.234 < 9.2615,
robot "seated"); `deadband` residual 0.66°, shallow corner 9.268 (6 µm above the line, deep corner 9.429) = marginal cocked seat →
the strict "both reproduce" gate said FAIL. Claude: substance reproduced (same signature as the admission marginal/short runs) →
running stages 2–4 manually (train_stage.sh 2/3/4, LANES=2).

### F3f-10 train sim stages 2–4 (04:25→05:05)
Stage 2 (A only) PASS: residual 0.66/0.79° → 0.13/0.12°, truth min tip 9.391/9.395 (was 9.268/9.234), cap-3 1.14 N, R13 0.158°,
35.8/37.5 s. Stage 3 (B only): `mixed` vetoed once → relax/follow/re-push: residual 0.79→0.45°, min tip 9.234→9.314 (now seated),
axial peak 1.60 N, cap-3 1.62 N, R13 0.296° (near 0.3), +5.85 s (43.7 s). `deadband` (0.64°, marginal 9.274) not vetoed. Stage 4
(A+B on zero, tilt_15): no veto, min tip 9.364/9.413, 31.5/37.1 s. Every B run labelled "unconfirmed" only because the uncalibrated
depth bound blocks all seats → scorer FAIL by design; physically all 6 B runs ended truth-seated (≥9.274).
Decision (Claude): A = the fix. B kept as safety net, but the depth bound becomes diagnostic when no calibration is given (seat =
existing check + B's moment veto). Next: F3f-11 = that change + re-score stages 3/4 offline + snapshot l1_f3f_v2 + NEW sealed list
(fresh seed, avoids train + both previous lists) + launcher; route = admission + mask + A + B. Timing reported for 32 and 34 s.

### F3f-11 prep (05:18, Codex DONE=FAIL on one expectation only) → ADMISSION 2 launched 05:2x
B without calibration: seat = existing check + 6-sample moment veto (also after re-seat); bound logged only. Offline re-label of
f10 stages 3/4: 3/4 robot-confirmed (stage-3 `mixed` re-seat hit the travel limit with moment still ≥6.5 mm → "unconfirmed", truth
9.314 seated) = conservative, never a false "seated". Snapshot l1_f3f_v2 MANIFEST 2345492827dc…d129; sealed plan 1ef25827976c…4dee
(40: offsets 0.5/1.0/1.5 ×8, tilts 1.0/1.5° ×8; excludes train + both prior lists). Route = F3f admission + mask + A + B.
Scorer validated on f10 traces + prior admission (reproduces 33/40, 7 false seats; timing 31/40 @32 s, 40/40 @34 s). Suite 1085/1 skip.
Claude: launch with B (safety > pass odds); risk = B false veto → unconfirmed → counts as a failure. ETA 4–5 h on 2 lanes.

### ADMISSION 2 RESULT (11-28 05:20→09:11): 40/40 seated — all gates pass EXCEPT the 32 s no-turn limit (passes at 34 s)
Snapshot l1_f3f_v2 2345492827dc…, sealed 1ef25827976c…. Claude verified per run: 40/40 robot "seated" AND truth seated, 40/40
truth withdraw clear, 0 attempt-2 retries, 0 tokens, pad cap-3 max 1.147 N, Wilson LB 0.912, R13 40/40 <0.3° (0.115/0.157/0.202°),
creep-corrected diag med 0.054°, residual tilt at accept 0.04/0.16/0.26° (was up to 1.48°), robot false seats 0 (was 7),
vision 56 accepted / 0 fallback / 0 tracked, B vetoes 0, truth audit pass, final in-hand ≤0.25°, FK tip err ≤0.22 mm.
Timing: turn class 16/16 ≤40 s; no-turn 16/24 ≤32 s (median all 32.06 s, max 37.8) → 32 s gate 32/40 FAIL; 34 s gate 40/40 PASS.
Note: truth socket force had single-tick (8 ms) spikes >3 N in 2 runs (3.06, 3.64 N, fh_insert) while pad cap-3 stayed ≤1.15 N —
an IPC contact transient, not a gated quantity (admission 1 had 3.56 N the same way).
Admission verdict waits for the USER's choice of no-turn limit (32 vs 34 s). Both admissions' 80 held-out runs fit within 34 s.

### F3f ADMISSION 2 → PASS (user decision 11-28 10:43: no-turn limit 32 s → 34 s)
User: 「從 32 s 放寬到 34 s」. With no-turn ≤ 34 s / turn ≤ 40 s / re-seat & recovery ≤ 60 s: 40/40 in class, 0 over 60 s →
every admission gate passes (Wilson LB 0.912, 0 false seats, R13 40/40, cap-3 ≤ 1.15 N, 0 tokens, truth audit pass).
`l1_f3f_v2` (MANIFEST 2345492827dc…d129) is the admitted L1; sealed list 1ef25827976c…4dee is now spent.
Handover: hdmi_gates/skills/f3f_to_mainline_handover.md → fork may start S6/S7 on l1_f3f_v2.
Open (not blocking): B depth-bound calibration; B re-seat R13 cost (0.296° on train `mixed`); B travel-limit "unconfirmed".

### CORRECTION + S5-3 fault smokes + F3f-12 (11-28 11:21→12:10)
CORRECTION (verified in f10/sim/stage3/mixed/r1/f10_mixed/attempt1 logs): B did NOT turn in f10 stage 3 `mixed` —
cocked_seat_attempt turn_deg 0.0, travel 0.8492 mm → travel_limit → "unconfirmed". The 0.76→0.45° drop was passive in-gel
relaxation. The "relax/follow/re-push … now seated" line in the F3f-10 stage 2–4 block above is wrong. No sim has shown B's follow step.
Fork S5-3 (wrapper on l1_f3f_v2, 1 train episode each): F1 rim block PASS; F2 in-hole bind not_manifested (soft gel link
let the plug follow the socket — sim-limit, does not transfer); F3a in-hand 1.0° cock PASS (B veto, corner spread 0.301 mm,
turn 0°, unconfirmed, safe withdraw); F4b early slip 0.6° PASS (seated, R13 0.72° by injection, no slip detection in L1).
Root cause (fork S5-B, s5/b_guard/REPORT.md): at relax (~0.15 N) the moment falls to ~1.6 N·mm < 3 N·mm follow threshold →
follow never starts; relax retreat shares the 0.85 mm budget with the re-push.
F3f-12 (Codex 01a2204a-f016…, brief fh_f3f/f12_brief.md): `--fh-cocked-seat-follow` = lever L=|Mxy|/max(Fz,0.1) with
data-set L_on/L_off, preload admittance during follow, separate retreat (≤0.40 mm) / re-push (0.85 mm) budgets; CPU checks
+ staged 3-episode sim (f10 mixed, F3a injection, nominal), not launched.

## F3f-12 / F3f-12b — B cocked-seat follow (11-28 12:08 → 15:31)
- F3f-12 (lever gate L_on 7.25 mm): CPU rule-4 FAIL — at 0.15 N preload the six-spring lever is 6.59/6.62 mm, so follow never
  starts (0°, spread 0.299/0.189 mm). Not simulated. Codex hit its usage limit mid-run; the full suite hung on an unrelated
  test (tests/test_skill_s3ctl.py preflight waits up to S3CTL_DRAIN_S, default 12 h; run suites with S3CTL_DRAIN_S=0).
- F3f-12b (same switch `--fh-cocked-seat-follow`, requires the guard): latched start on the first unloaded tick after the
  veto, direction = mean of the six veto moments; stop when the EMA moment flips (cos < 0 for 0.10 s), plus 1.5°/8 s/2 N/3 N
  caps; separate budgets 0.40/0.85 mm. CPU: a parity PASS, b model 0.019/0.008 mm, 400/400 robust, c 0 nominal vetoes,
  suite 1093 passed/1 skipped. Files: var/hdmi_gates/skill/fh_f3f/f12b/.
- Sim (3 train episodes, f12b/sim/score.json): mixed seated, turn 0.91°, spread 0.001 mm, min corner 9.416 mm, R13 0.19°,
  48.2 s; F3a injection seated, turn 1.13°, spread 0.003 mm, 9.415 mm, R13 0.24°, 41.7 s; zero unchanged (0 vetoes, 31.8 s).
  1 attempt each, stop = moment flip, peak 1.80 N, 0 tokens. Live hdmi_gates/ carries the patch; l1_f3f_v2 does not.
- Open: second attempt reuses the first veto direction (re-latch would be cleaner; not exercised). Not yet in a snapshot.

## G1–G4 (11-28)

- Fork S7 on v3 passed 40/40, Wilson LB 0.912, zero false seats and R13 40/40. V3 remains the admitted ASPIRE baseline.
- G1 re-latches each follow attempt (net ≤1.5°, absolute ≤2.5°). Rule 4 robustness passed 400/400. TRAIN passed 3/3,
  with raw R13 0.198° and 0.248° in the vetoed cases. Depth bound rejected 87/90 true seats offline and 2/3 in TRAIN. It stays diagnostic-only.
- G2 adds opt-in marker logging. G2b's ≥0.3° since-grasp slip alarm and ≤2° pre-contact correction passed TRAIN 4/4.
  Saved replay detected 3/3 faults (old wrench variants 0/2), and default-off parity matched 3/3 CPU fixtures.
  Both F4b cases alarmed and seated without correction, F3a corrected 1.032° before contact and seated without a B veto,
  and nominal zero had no alarm. Zero false seats, peak pad load ≤1.802 N. Slip after contact only flags the report.
- G3c sustained bind was untestable on this plant (0.148 N measured wall force, 1 mm projected ramp below the 2.45 N limiter).
  Real-arm bind validation and B travel-limit exits with a persistent veto remain open. See the handover for the real-arm measurements.
- G4 froze `l1_f3f_v4` with both slip flags enabled, manifest SHA256 `8098c8382ea50a48f3af531794cee602261f1f0c10137dd1a96e88ac378dd68b`.
  Integrity and 18 truth tests passed. V4 requires admission on a new sealed list before the ASPIRE baseline switches.
- S7v4 (fork, 11-29 03:00, new sealed list): v4 admitted 40/40 clean, Wilson LB 0.912, 0 false seats, raw R13 40/40 (max 0.25°),
  timing 40/40 (34 s class), 0 > 60 s; 1 B re-seat (42.5 s); slip flags/corrections 0 on nominal. v4 is now the ASPIRE baseline.
