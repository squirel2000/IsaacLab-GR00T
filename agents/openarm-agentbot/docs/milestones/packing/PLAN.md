# Packing: agentic skills → data → policy (Isaac Lab 3.0; since 2026-12-25 also 3.1)

Status 2026-12-10: Packing M1 done; M2.1–M2.3c done (Q-Latch 60/60); M2.3 pick tolerance: R6 23/40 → R7 (closure 0.56) 34/40; R8 nominal 0.56 40/40 (M2.3d) + half-range 40/40; R9 planar pouch-frame perception error (±15 mm, ±10°) 40/40 → M2.3 done; Q-Latch skill card in the registry → M2 (Q-Latch) done; M3a (execution graph + hold / carry / tray checks + recovery, simulator poses) done: nominal 20/20, injected faults 15/15 recovered (R10); M3b (head-camera perception) admitted 2026-12-09: 50/50 on fresh seeds 9000–9049, every decision right (R12); fault round 2 9/10, its failure fixed and confirmed → Q-Latch M3 done. SATA cable bag / cable-tie bag (same recipe): M2 done (S1–S5); M3 S7 done (round 2 after two perception fixes); S8 round 1 49 + 49 / 50 with two wrong decisions → two
perception fixes (offline 5 FIX / 0 BREAK, confirm every decision right) → S8 round 2: SATA 49/50, every decision right (gate met); tie bag 50/50 with two wrong decisions → tray-memory fix (offline 4 FIX / 0 BREAK) + an under-the-arm carry drop (known limit) → tie-bag round 3 (fresh 9400–9449): 50/50, every decision right → SATA cable bag / cable-tie bag M3 admitted 2026-12-10; cards reviewed 2026-12-10 → graph v2 ×3 with every component admitted (perception v1 / v2, the three checks, the three picks and places; graph BOM check clean); M4 bulk collection done 2026-12-12 (900 clean, R17). Simulation only; the real robot comes after the simulated
skills are done (M6). 2026-12-24 / 25: graph v3 (head + wrist camera) admitted on Isaac Lab 3.0 (149/150) and, with the tray gap in the pick, on
3.1 (150/150): open items 4 to 6.

## Naming

- Packing is a new task with its own milestones **Packing M1 … M6**. The Pour-Water milestones keep their names
  (written "Pour-Water M1–M5"; their folders `docs/milestones/m1_3 … m5_asl` stay as they are).
- Milestone = `m<N>_<what>`; step = `M<N>.<k> <what>`. Docs: `docs/milestones/packing/`; runs:
  `var/runs/packing/m<N>_<what>/<step_name>/`.
- `m2_qlatch` is the env's object id (an M.2 Q-Latch pouch), not a milestone; milestones are always written
  "Packing M2" or `m2_sim_prior`.

## Scope and ground rules

- Task `Isaac-Packing-Scene-0-OpenArm-DexHand-v0`: the **right hand** picks one soft pouch (task 0 M.2 Q-Latch,
  1 SATA cable, 2 cable-tie bag) and places it on the tray ("plate"). Newton: MJWarp robot + VBD pouches.
  Packing Scene 1 (both hands, 8 objects; the source of `OpenArm_O6_Packing1_Base_Sim_dataset_1127`) is on no
  branch and is paused until it is pushed.
- IsaacLab stays unmodified (worktree = detached HEAD at 1c38b4d). All changes live in `agents/openarm-agentbot/`;
  skill constants that differ from `gr00t_script` are agentbot overrides.
- `gr00t_script` of 1c38b4d (XYZW) is the base library. The Pour-Water system supplies the method (registry, skill
  cards, execution graph, gates, recovery, LLM edit loop, leak check, seed splits), not its skills. Pour-Water is
  out of scope.
- Cameras and calibration: the simulator's own. Every skill evaluation runs with domain randomization on.
- Every new design passes an offline CPU check that first reproduces the previous failure, then clears the new one,
  before any simulator run.

## Packing M1 — runtime on Isaac Lab 3.0 (`m1_runtime`)

Question: does the agentbot runtime drive Packing exactly like `data_collect_agent.py`?

| Step | Content | Gate |
|---|---|---|
| M1.1 env check | Isaac Lab 3.0 worktree + `.venv` | done 2026-12-07: task ids PASS; Packing smoke 3/4 |
| M1.2 quaternion convention (done) | one XYZW module; `action_coord` mirrors the 3.0 collector (XYZW product, `LEFT_Q_IN_WORLD` = `RIGHT_Q_IN_WORLD` = [0.707, 0, 0.707, 0]); hard-coded `[1,2,3,0]` / `[3,0,1,2]` reorders on the Packing path removed | unit test reproduces the 2.3.2→3.0 error first (identity WXYZ read as XYZW = 180° about X; old left offset), then passes |
| M1.3 task runner (done) | task spec (env id, objects `pouch`/`plate`, `task_done`, task text, `/current_env/task_index`); lean entry `python -m openarm_agent packing`; collector DR (pose offsets, idle noise, obs delay); per-episode sidecar (seed, DR draws, object poses, commanded and actual EEF at each waypoint, success, failing sub-task); optional LeRobot recording | offline: same obs → same waypoints as `FlowTrajectoryGenerator` |
| M1.4 equivalence (done) | 4 seeds × 3 pouches through the runner, Kit window | 2026-12-08: 9/12 (Q-Latch 3/4, SATA 4/4, tie bag 2/4); pick offsets exact; reached targets tracked ≤ 1.9 mm / 1.5°. Failures: 2× right joint1 at its limit, hand stops 23–38 mm above the target (IK, not grasp); 1× tie bag dropped in the carry |

Tests: `tests/packing/` (20, Isaac Lab 3.0 venv) and the legacy suite (444 + packing skipped, 2.3.2 snapshot).

Pour-Water-only code (`runner.py`, `rl_grasp/`, `vla/`, `recovery/`, `diag/`) is not ported; its tests keep running
on the 2.3.2 snapshot.

## Seeds

| Range | Use |
|---|---|
| 0–999 | development and smoke runs (M1.4: 0–3) |
| 1000–1999 | M2.1 baseline collection (1000–1029) |
| 2000–2999 | M2.3 fresh checks and tolerance sweep (M2.3b: 2000–2029; M2.3c: 2000–2059; sweep: 2060–2099) |
| 3000–8999 | M3 development rounds |
| 9000–9999 | admission only, never used for tuning |

## Packing M2 — simulated demonstrations → object-centric prior (`m2_sim_prior`)

Question: how good is the scripted object-centric pose, why does it fail, and which axes matter?

**Order (user 2026-12-08):** M.2 Q-Latch first through M2–M3 to validate the whole method; SATA and the tie bag
after that. Episode counts are adjusted to what each step needs.

- The base is already object-centric: SKILLS' `rel_pose` (EEF in the pouch frame), approach / leave deltas and the
  pinch closure are the starting skill. M2 does not re-derive it; it measures it.
- M2.1 baseline: the scripted flow, DR on, through the M1 runner (sidecar per episode). Q-Latch: 30 episodes
  (seeds 1000–1029), also saved as a LeRobot dataset. Gives the base success rate and the failure modes.
- M2.2 failure analysis: EEF in the pouch frame at pre-target / grasp / lift, in the plate frame at place / release;
  closure at grasp; where each failure starts (reach limit, missed pinch, drop in carry, place miss).
- M2.3 tolerance sweep: the collector's DR never perturbs the pick pose (its action offsets apply to the place only),
  so a sweep around the base (pouch-frame xyz ± 1–2 cm, wrist rpy ± 5–10°, closure ± 0.05) maps the success region
  and the sensitive axes. Size set from M2.2 (start ~40 episodes, Latin hypercube, seeds 2000+).
- Output: the Q-Latch skill card's prior (base, success region, sensitive axes, failure modes) — the agent's input in M3.
  Done 2026-12-08 (Q-Latch): registry slots `pick.pouch.m2_qlatch` (v1 retired = pinch t 0.53; v2 candidate = t 0.56)
  and `place.tray` (v1 candidate), COUPLED_WITH via the in-hand pouch pose; `tools/build_registry.py` PACKING_NODES
  (evidence runs packing_m2_3c/3d, packing_r6–r9, dev split); cards `registry/cards/pick.pouch.m2_qlatch.md`,
  `place.tray.md` (hand sections written, Review: draft); skill-lint 0 errors. Pre-existing test failures on the 3.0
  stack (test_collect recorder parquet, 2 × test_graph_edit_kinematics) fail identically without the change.

Q-Latch results (2026-12-08):
- M2.1: 28/30 (seeds 1000–1029; dataset `packing0_scripted_m2_1`, 28 + 2 failed). Failures: 1024 right joint1 at its lower
  limit before the pick target (hand 25 mm short); 1017 pinched while the arm still lagged the target (see M2.3a),
  dropped in the carry. Near-limit runs cluster at far right (y < −0.25) with positive pouch yaw.
- M2.2 offline check (`verify/ik_replay.py`, `verify/packing_reach.py`): FK equals the simulator (0.00 mm / 0.00°);
  replaying the recorded actions reproduces the simulator joints (mean |Δq| 0.007 rad) and 33/34 outcomes (1024 yes,
  M1.4 seed 2 not). Over 300 sampled layouts the collector path fails 19 (6.3 %); every failing target is reachable
  from the start posture, so the failure is the path: turning the wrist ~107° while translating pushes joint1 into
  its limit. Translate first, then turn (`--approach_path translate_first`): 6/300; with yaw coupling 0.75: 4/300;
  per-episode choice among candidates covers 293/300 (strict: target ≤ 3 mm, joint1 margin > 0.05 rad).
- M2.3a translate-first, same 30 seeds: 28/30, the same two failures (no gain, no regression). Offline replay of the
  recorded actions again matches the simulator (mean |Δq| 0.010 rad, 1024 identical to the step). Corrected diagnosis:
  - 1024: the pick target is reachable within the limits (global IK: exact solution with joint1 ≈ 0), but the local Pink
    IK + null-space posture slides joint1 into its lower limit during the descent from the approach, whatever path
    leads to the approach. Rotating the grasp about the pouch's vertical axis (+20° with translate-first) puts the IK
    on another branch: 0.3 mm at the pick, joint1 0.82 rad off the limit. The branch is sensitive (±10° fails), so it
    is chosen per episode by preview, not fixed.
  - 1017: no joint at a limit; the collector closes the hand over the pre-target → target segment, so the pinch closes
    while the arm lags 5.4 mm (4.2 mm high, 3.3 mm short) → shallow pinch. Arriving open and pinching while holding
    the target (pinch dwell, +30 steps): 0.6 mm.
- M2.3b design (offline, `motion_variants.MotionChoice`, `packing_reach.select_motion`): pinch dwell always; per episode,
  preview candidates (grasp yaw offset 0, ±10, ±20, ±30° × collector / translate-first, nearest first) with the Pink
  replay and take the first feasible (pick ≤ 3 mm / 3°, place ≤ 5 mm, joint1 ≥ 0.05 rad off its limit); ~0.1 s per
  episode. Offline: real layouts 30/30 feasible (nominal 27/30); 300 sampled layouts over the full placement range
  (x 0.12–0.34) 298/300 (nominal 266, reach failures 12 → 0; 19 episodes rotate the grasp, all by ≤ 30°); the other
  2 track both targets with joint1 within 0.05 rad of its limit.
- M2.3b (`dwell_select`, `--pinch_dwell --motion_select`): **59/60** — paired 1000–1029 30/30 (1017 and 1024 fixed;
  1024 took translate-first + 20° grasp yaw), fresh 2000–2029 29/30. Tracking at the targets 0.41 mm median (max 1.38).
  Failure 2017 and the two worst placements (2025: 43.7 mm, 2005: 22.4 mm from the tray centre, Chebyshev; limit
  60.5 mm): the pouch slipped in the pinch (15.7 / 23.5 / 6.5 mm vs ≤ 3 mm elsewhere) exactly in the three episodes whose
  hanging pouch crossed into the tray zone ≤ 9 mm above the 20 mm wall (others ≥ 13.6 mm); it clipped the wall,
  turned and slid in the pinch, and flopped on release (2017: 81 mm, out of the tray). Two causes:
  - 2025 / 2005: the DR place-approach z offset (std 20 mm, unbounded; nominal approach +50 mm) put the approach
    5–12 mm below the place target, so the transport ended dragging the pouch over the wall.
  - 2017: the 0.36 m transport (75 steps) drove right joint4 (elbow) and joint6 (wrist) into their limits; the wrist
    stalled ~40 steps (lag up to 182 mm), then caught up in a fast sweep that ended at the approach, low over the wall.
  Without slip, release drops the pouch from ~18 mm (lateral jump median 16 mm, p90 31 mm); placement stays within
  34 mm of the centre.
- M2.3c design (offline, `place_design_check.py`; Pink replay of each episode = IK-tracked wrist, pouch centre at the
  median in-wrist offset of the non-slip carries; model vs simulator crossing height +4.8 mm mean): carry like a person
  — `place_carry` (carry point above the place approach at ≥ 8 cm over the place target and at least the pick-leave
  height, 30-step hold, then a vertical descent), `place_clearance` (place approach ≥ 4 cm over the target: DR
  approach z offset floored at −1 cm), `paced` (movement segments stretched so the smoothstep peak step ≤ 5 mm / 3°;
  `robo_api.PacedTrajectoryPlayer`). Reproduces first: as run, 2025 / 2005 cross at 7 / 14 mm and 2017 enters the tray
  zone with the wrist 152 mm behind. Pacing alone halves the lag (173 → 98 mm) but leaves the crossing as is; the floor
  alone lifts the minimum to 31.5 mm. All three: minimum crossing 43 mm on the 60 episodes (2017 61, 2025 54, 2005 53),
  0/300 sampled layouts below 12 mm (min 24 mm, a pouch starting next to the tray); place error unchanged; +92 steps
  per episode (max 786 + 30 stabilisation < the env's 900-step / 30 s time-out). Right joint6 reaches its limit during
  the carry in nearly every episode (as before, incl. successes) — noted, not acted on.
- M2.3c (`place_carry`, M2.3b flags + `--paced --place_clearance --place_carry`): **60/60** — paired 2000–2029 30/30
  (2017 fixed), fresh 2030–2059 30/30. Simulator per episode (`failure_analysis/place_sim_stats.py`): wall crossing min
  2.9 → 41.5 mm (offline prediction 43), episodes below 12 mm 3 → 0; pinch slip > 5 mm 3 → 1 (2039, 6.5 mm, crossing
  64 mm, landed 5.7 mm from the centre — not wall-related); distance to the tray centre median 15.2 → 16.0 mm, max
  69.5 → 32.8 mm (limit 60.5); 2017: crossing 5.7 → 46.9 mm, the wrist still lags up to 150 mm in the carry but
  catches up during the hold. Steps mean 611 (+88), max 700 (< 900 time-out); ~159 s per episode. Placement spread is
  now set by the ~18 mm release drop, not by the transport.
- M2.3 pick tolerance sweep (R6, `pick_tolerance/`, seeds 2060–2099): the M2.3c skill plus one Latin-hypercube
  perturbation per seed (`runtime/pick_perturb.py`, `--pick_sweep sweep.json`): pick target in the pouch frame
  dx, dy ±15 mm, dz −6…+12 mm; hand rotation about its own axes ±10° each; pinch closure t 0.53 ± 0.05. Offline
  (`pick_tolerance/offline_check.py`): perturbation applied exactly and restored; motion selection feasible on 298/300
  sampled layouts with and without it (2 marginal swaps, joint1 margin 0.02–0.05 rad); max 792 steps.
  Result 23/40 (`pick_tolerance/analyze.py` → `analysis.json`): only two failure classes, no carry/place failure —
  no lift 11 (closure ends with the pouch edge outside the thumb–index gap, seen in the wrist camera), pinch drop 6.
  Tracking is fine (wrist to the perturbed target median 1.35 mm, max 4.1 mm). All 6 drops have t ≤ 0.508; t ≤ 0.51:
  2/12 succeed; t ≥ 0.53 (20 episodes): 0 drops. No single axis separates "no lift" (each p ≥ 0.10): translation and rotation
  combine at the fingertips (~15 cm from the wrist frame; 10° ≈ 26 mm), so the boundary needs fingertip positions.
- M2.3 R7 pinch closure 0.53 → 0.56 (`pick_close056/`, 11:07–12:56): the same 40 pose perturbations, closure fixed
  at 0.56 (paired). Offline (`pick_close056/offline_check.py`): closure applied exactly, arm target untouched,
  restored; 0.56 inside the R6-tested range (≤ 0.578). Result 34/40, paired with R6: ok→ok 23, drop→ok 6,
  no_lift→ok 5, no_lift→no_lift 6, 0 regressions. The 5 recovered "no lift" were early slips (lift 7–19 mm then out,
  t 0.48–0.53), so R6's 11 "no lift" = 5 closure slips + 6 pose misses. The 6 left fail identically in R6 and R7
  (same lift): 5 clean misses (lift ≤ 2 mm; wrist camera: thumb on the pouch, index outside the edge, closing pushes
  the pouch instead of buckling the edge) + 2085 corner pinch (lift 13 mm, slips). 5/6 have dyaw ≤ −5.9°
  (dyaw ≤ −5°: 5/10 fail, else 1/30; only dyaw significant, p 0.02), but 5 episodes with dyaw ≤ −5° succeed →
  the combined index-tip landing point decides. (Corrected by R8's fingertip data: the 5 misses are the 5 highest
  fingertip starts, see R8; the index outside the edge is a side effect of the same rotation.)
- M2.3 R8 (`chain_r8.sh`, 13:05–16:43, sequential): (a) `pick_half056/` R6 pose deltas × 0.5
  (dx, dy ≤ 7.5 mm, dz −3…+6 mm, rotations ≤ 5°), closure 0.56, seeds 2060–2099 (perception error budget for M3b);
  (b) `close056_nominal/` no pose delta, closure 0.56, fresh seeds 2100–2139 (ladder step M2.3d). Offline
  (`pick_half056/offline_check.py`): deltas exactly 0.5 × R6, closure exact, restored; reach 298/300 = unperturbed
  (s126 flips, j1 margin 0.02 rad, as in R6). From R8 the trace also stores the right hand's 12 link poses
  (`runtime/trace.py` HandBodies: `hand_body_pos/quat/names`, `env_origin`; same frame as `right_eef_pos`; checked on
  episode 1: hand base 46.4 mm from the EEF frame, index distal 176 mm, thumb distal 123 mm).
  Results: (b) 40/40 (track 0.41 mm median; crossing min 46.2 mm; final distance median 10.6 mm vs M2.3c 41.5 / 16.0);
  (a) 40/40, all 6 R7 failures succeed. Observation: at 0.56 the pouch centroid moves more relative to the wrist during
  lift + carry (median 6.3 mm vs 2.7 mm at 0.53); the pouch is an FEM deformable (pose = node centroid + planar-PCA
  yaw, no roll/pitch), so this mixes deformation and slip; success / crossing / placement not worse, logged only.
- M2.3 pinch window (`pinch_window/pinch_window.py` → `pinch_window.json`): index / thumb tip-cap points (distal-link
  collision mesh, from openarm_linkerhand_o6.usd: index (14.8, 0, 33.6) mm, thumb (−4.2, 0, 44.7) mm in the link
  frame) at the close onset (last step at the open level), in the pouch frame (Q-Latch tet mesh 54 × 89 × 7.5 mm).
  R8 from the logged link poses; earlier runs = logged EEF pose + R8's mean tip offset (z error sd 2.5 mm, contact
  deflection; +2 mm bias for free fingers). Finding: R7's 5 misses = the 5 highest starts (tip 16–27 mm above the
  table), every success ≤ 14 mm, nominal ≈ 3 mm (tips press on the pouch). Horizontal position is not the cause (R8a
  2077: index 13 mm past the far edge, low start, success). Source of height: R6–R8's droll/dpitch/dyaw rotate about
  the hand's own (tilted) axes; per −1° dyaw the index tip rises 1.85 mm (and moves 2.6 mm outward), dz 1:1, roll
  0.17, pitch 0.37 mm/°. Misses: dyaw +12…+19 mm, dz +7…+10 mm (4 of 5). 2085 = low start (tips on the table),
  partial pinch, lifts 13 mm and slips; 2083 with a similar start succeeds → boundary case.
- M2.3 R9 (`pick_planar056/`, 16:58–18:42): perceived-pouch-pose error, planar only.
  `runtime/pick_perturb.py` gained `PickDelta.frame` ("hand" default = R6–R8; "pouch" = the target moves rigidly with
  the erroneous pouch frame, E * T, so a planar error keeps every hand point's height; 2 new unit tests, 32 pass).
  R6's dx, dy, dyaw values as the planar error (±15 mm, ±10°), dz = droll = dpitch = 0, closure 0.56, seeds
  2060–2099. Offline (`pick_planar056/offline_check.py`): applied exactly (8e-14); the fingertip model (perturbed
  pre-target + R8 tip offset; model vs traces z residual −6.1 ± 3.1 mm because the onset comes mid-descent) separates
  R7's 5 misses from all its successes; R9 tips all at the nominal height, x/y inside the success range; reach
  299/300 vs 298/300.
  Results: 40/40; R7's 6 failures (same dx, dy, dyaw) all succeed. Index-tip start height 0.1–5.5 mm (median 3.0;
  R8 nominal 1.2–3.7, M2.3c −3.3–7.4) vs −15.6…26.6 mm for the same planar values plus R7's hand-axis rotations and dz:
  the model prediction holds. Index tip x 8.9–29.2 mm (5 episodes 0.3–2.2 mm past the far edge, all succeed), y −21…19.
  Place: crossing min 27.2 mm (nominal 46.2), final distance median 12.1 / max 40.1 mm (nominal 10.6 / 41.7).
  Observation: carry centroid motion max 26.6 mm (nominal 17.1); grows with the pinch point's distance from the centre
  along the long axis (Spearman 0.54) and lowers the crossing (−0.44): longer hanging side; outcome not worse, logged.
  Geometry (corrects "tilted axis" wording): the hand z axis is nearly horizontal (pouch frame (0.00, 0.98, −0.20),
  along the long axis, 12° down); the index tip is 110 mm to the side and 153 mm below it (186 mm from the axis), so a
  hand-frame yaw swings the tip like a pendulum (−1° → +1.87 mm up, +2.6 mm out).
  M3b perception budget (M2.3 output): planar x, y ±15 mm, yaw ±10° (R9); z −3…+6 mm, rotations ±5° (R8, hand axes,
  stricter than a camera error); binding limit = fingertip start ≤ 14 mm above the table (nominal ~3 mm). Combination
  not simulated jointly; fingertip model over 729 pouch-frame corners (planar full + z −3…+6 + tilt ±5°): tip height
  −4.8…+7.9 mm → max ~11 mm, inside the window. Guarded "touch then pinch" (index joint deflection, proprioceptive)
  only if M3b measures height / hand-eye errors that can exceed the window.
  Report clips: `r9_2070_pair`, `r9_2098_pair` (R7 hand-axis miss vs R9 planar success, same seed).
- Report (living, one change notice per round): `docs/milestones/packing/report/index.html` →
  https://claude.ai/artifact/E5daNVbZhKwu3QPhh1ow4F (data blocks refreshed by `report/sim_data.py`). Each round has
  simulator clips (failure before the analysis, the same seed after the fix): `report/make_clips.py` (callouts timed by
  `report/episode_events.py` from the trace), output `report/clips/`. Publish from a scratchpad copy of `report/`.

### SATA cable bag (task 1) and cable-tie bag (task 2): M2 (`m2_sim_prior/`), recipe `SKILL_RECIPE.md`

- S1 `transfer_baseline/` (Q-Latch M2.3c motion + each pouch's collector grasp, seeds 1100– / 1200–): SATA 18/20,
  tie bag 20/20. Hold / carry / tray signals inside the Q-Latch thresholds; both SATA failures flagged by the carry
  check (growth 75 / 140 mm). Tie bag carry growth up to 23.8 mm (threshold 30).
- S2 `sata_descent/`: 1112 / 1115 = far-right +22° layouts; motion select rotated the grasp near the right joint1
  limit, the arm lagged up to 35 mm on the descent and swept the index pad onto (−11.8 mm) / against (+0.8 mm) the
  13.5 mm bag; successes ≥ 4.8 mm. Pad clearance from the env pad boxes (URDF hand FK = simulator to 0.0 mm). Offline
  gate (`offline_gate.py`): the S1 design flags exactly 1112 / 1115; the S3 design clears the 20 S1 layouts (min
  8.6 mm) and 299 / 300 sampled ones (1 joint1 margin).
- S3 `sata_fix/` (hover + 30-step hold 3 cm above the pick, open tripod t 0.30, pad gate ≥ 3 mm in the motion select;
  dev node `pick.pouch.sata_cable.dev`): 22/22 (1112, 1115 + fresh 2220–2239); simulator pad clearance ≥ 7.6 mm.
  Clip `s3_sata_1112_pair`.
- S4 `planar_sweep/` (believed-pose fault `pouch_error`, pouch frame ±15 mm / ±10°, graph v1, 20 per pouch): SATA
  20/20 and tie bag 20/20, all first pick, no check fired. True pad clearance SATA ≥ −1.7 mm, tie bag ≥ −12.8 mm
  (vertical descent: a pad landing on the edge or film still pinches).
- S5 registry: `pick.pouch.sata_cable` v1 (collector, retired) / v2 (hover, open 0.30, pad gate), `pick.pouch.tie_bag.v1`,
  `place.tray.sata_cable.v1`, `place.tray.tie_bag.v1`, `graph.collect.packing.{sata_cable,tie_bag}.v1/v2`
  (`packing_graph.graph_for`), cards drafted.
- S7 perception, offline on the S4 head views (`m3b_perception/obs_cache/s4sata|s4tie`): far-right bags are partly
  covered by the rest-pose fingers or cut by the image border, and bags in the tray lean / bunch. New-pouch-only rules
  (`perception/pouch.py`: `CENTRE = extent`, `PARTIAL_FIRST_M`, `IN_TRAY_*`, SATA loose long 155 mm): first plan
  20/20 found per pouch, pose error SATA dx ≤ 9.9 / dy ≤ 16.6 mm / yaw ≤ 5.5°, tie bag dx ≤ 13.7 / dy ≤ 9.2 mm /
  yaw ≤ 11.6°; home tray gate 40/40; 0 carry false drops; `decisions_dump.py --diff`: 6 FIX, 0 changes on the 1,450
  Q-Latch views (the Q-Latch admission holds).
- S6 = graph v1 in S4 + the GT signals offline (graph and checks unchanged). S7 round 1 `m3_skills/pouch_rounds/`
  (graph v2, 16 per pouch: 8 nominal + pick miss / drop over the table / drop over the tray / place 15 cm off × 2;
  pick miss = target +4 cm, `miss_check.py`): SATA 14/16 (nominal 8/8), tie bag 14/16 (nominal 7/8). Failures:
  place 15 cm off 3650 / 3651 / 3750 — the bag landed beside / onto the Q-Latch, whose visible part shrank, so the
  full-size bag was discarded as the Q-Latch → repick lost; 3701 (nominal) — the reset left the right hand 9 cm
  inward over a near-right tie bag → first look lost. Recovered by the tray gate: drops / a miss under the moving arm
  (3631, 3731, 3720), as on Q-Latch R12.
- S7 fixes (offline first): perception v2 `larger_than_other` (outside the carry check, an instance with a side
  > 15 mm longer than a first-look bag's is never that bag): 9 of 2,339 cached views change, all fixes, Q-Latch 0;
  graph v2 `relook` for the new pouches (first look lost → home pose → look again): `relook_check.py`, covered first
  looks at wrist-to-view-ray clearance ≤ 13.4 cm, all 178 above found, home ≥ 16.6 cm for every recorded bag.
  Registry `perception.pouch_sam3.v2`. Round 2 `pouch_rounds/round2/` (same seeds): 4/5 — 3650 / 3651 / 3750
  re-picked and placed, 3701 relook → success; 3751 (recovered in round 1) this time landed on the Q-Latch and SAM3
  merged the two bags into one instance (95.4 × 107.8 mm) → lost (known limit of the injected place miss, as R11 3431).
- S8 admission round 1 `m3_skills/pouch_admission/` (nominal, fresh 9100–9149 / 9200–9249, code frozen): SATA
  49/50, tie bag 49/50 (success gate met), plan xy error median 9.4 / max 18.0 mm; decision clause NOT met, one wrong
  decision in each failure. SATA 9109: the bag lay 108 mm in front of the tray inside its y span, the index / middle
  fingers came down on the tray's near wall (finger links −7.6 mm past the wall line; every other one of 238 picks
  ≥ +7.8 mm, all lifted) → missed twice; the hand covered most of the bag at the hold look → "held" (tray gate caught
  both, budget exhausted). Tie bag 9211: the bag turned ~70° in the pinch over the 316 mm carry and came down on the
  tray wall (61.1 mm from the centre; other 103 tie placements ≤ 50.3, p95 30.4) → centroid 18.7 mm up outside the
  opening → repick lost.
- S8 fixes (perception v2, offline first, `decisions_dump.py --diff`): hold — a confident lying instance within 50 mm
  of where the bag lay that is the target cut short (one side matches, neither longer, long ≥ 40 mm), not another
  bag = missed; home / re-plan — a target-size instance within 35 mm outside the tray opening has the 40 mm height
  cap. 5 of 3,603 cached views change, all fixes, Q-Latch 0; held hold views' nearest such instance 115 mm away.
  Confirm `pouch_admission/confirm/` (same seeds, split rerun): 9109 hold missed × 3 → exhausted, every decision
  right; 9211 placed in the tray first time this run (rerun differs; the wall rule is covered offline only).
- S8 admission round 2 `m3_skills/pouch_admission_r2/` (fresh 9150–9199 / 9250–9299, code frozen): SATA 49/50,
  every decision right → gate met. 9154 is 9109's geometry (bag 104.5 mm in front of the tray, inside its y span):
  three misses, the hold check read each one missed (the cut-short rule), budget exhausted. Tie bag 50/50, two wrong
  decisions → decision clause not met. 9294: no "orange tray" mask at the tray gate (bag in the tray 25.7 mm off
  centre) → outside → repick lost (task done anyway). 9277: the bag slipped out of the pinch ~65 steps into the carry
  on the fast move to the tray and landed under the forearm; one carry look saw a 40.9 × 66.4 mm piece, the next three
  nothing → "carried"; the tray gate saw it outside → repick → in the tray. Plan xy error median 7.2, max 24.1 mm.
- S8 round-2 fixes: tray memory — SATA / tie bag use the plan look's tray when a view has no tray mask (the tray is
  a fixed fixture, 0.0 mm drift in all 100 episodes); 4 of 4,790 cached views change, all fixes (9294 × 3, S4 2208),
  SATA round 2 0 changes, Q-Latch 0. 9277 has no rule on the present cameras (1,867 carry views: the held bag shows
  near the wrist in 67 % of the last carry looks; head depth under the fingertips does not separate held from
  dropped; a one-look cut-piece rule fires on 34 held views; SAM3 on the wrist camera scores dropped frames higher)
  → an under-the-arm drop stays with the tray gate (recipe, as S7 3631 / 3731).
- Confirm `pouch_admission_r2/confirm/` (same seeds, split rerun): 9277 and 9294 both placed first time, every
  decision right; neither failure recurred (9294 had its tray mask; 9277's bag slid 33 mm in the pinch on the same
  fast lateral move and held). S8 tie carries with an in-pinch slide > 20 mm: 5 of 100 (one drop), SATA 0.
- S8 tie-bag round 3 `m3_skills/pouch_admission_r3/` (fresh 9400–9449, code frozen, tray memory in): 50/50, every
  decision right → gate met; SATA keeps its round-2 admission (0 changes on its replay) → SATA / tie bag M3 admitted
  2026-12-10. 49 placed first time (in-tray distance median 10.4, max 33.0 mm); 9442 landed on the tray wall (61.9 mm,
  inner half 60.5) → tray gate outside (right) → repick → in the tray (31.3 mm). Tray memory never fired (every tray
  gate had its mask), so its evidence stays offline. Carry slide > 20 mm: 1 of 51 (9401, 26.3 mm, held); S8 tie total
  6 of 152, one drop. Plan xy error median 7.6, max 14.2 mm (n 51).

## Packing M3 — agentic Packing skills (`m3_skills`)

Question: can the agent turn the prior into skills with **≥ 95 % success per pouch**, DR on?

- Registry slots `pick.pouch.m2_qlatch`, `pick.pouch.sata_cable`, `pick.pouch.tie_bag`, `place.tray`, finger
  patterns; graph `graph.collect.packing.v1` (runtime/packing_graph.py, registry/graph_collect_packing_v1.json):
  plan → pick (approach, pre-target, open arrival, pinch, lift to +5 cm) → hold check → carry (carry point, hold;
  drop monitor) → place (descent, release, leave) → tray gate → home → end; recoveries: regrasp (hold missed: open in
  place, look again, re-plan the pick from the wrist's pose), recover_drop (dropped: open; in the tray → home, else
  re-plan), repick (outside: re-plan from where the pouch lies and place again); budget 3 picks / 2 places. The
  nominal path plays the M2.3 runner's actions unchanged (one plan cut at action indices; offline test).
- Checks (thresholds from the 260 M2.3c–R9 traces, `m3_skills/m3a_graph/offline/check_signals.py`):
  hold = pouch-centroid rise when the wrist is 5 cm above its height at the close plateau ≥ 10 mm (successes ≥ 18.5,
  no-lifts −7.4…0; finger joints carry no hold signal in simulation: they track the command within ~1e-3 rad held or
  not); carry = growth of the wrist–pouch height difference since the hold check, until the end of the carry hold
  (the descent is excluded: the pouch meets the tray floor there) > 30 mm for 3 steps (successes ≤ 11.6, R6's 6 carry
  drops > 30 within 6–95 steps); tray = pouch centroid inside the opening (< 60.5 mm) and 0–50 mm above the floor once
  settled (successes ≤ 41.9, failures ≥ 77). Touch detection for a guarded descent must be against the table.
- Closure 0.56 comes from the registry node (`--skill_nodes pick.pouch.m2_qlatch.v2`, runtime/skill_overrides.py
  patches gr00t_script's constants in-process; IsaacLab unchanged); `--faults` injects a pick miss (pose delta on the
  first pick), a drop (hand opens N steps after the hold check or at the carry point) or a place miss (place target
  moved) on chosen seeds.
- M3a object poses from the simulator (geometry iteration); M3b the same skills on perceived poses (SAM3 + the
  simulated ZED) — admission only on M3b, enforced by the leak check.
- M3a result (R10, done 2026-12-08, `var/runs/packing/m3_skills/m3a_graph/`, report R10): nominal 3020–3039 20/20 with
  no check firing (hold rise ≥ 42.9 mm, carry growth ≤ 3.3 mm, tray distance ≤ 27.2 mm; steps median 610 = M2.3);
  fault injection R10b (`m3_skills/m3b_perception/data1/`, 3200–3233) 15/15 detected by the intended check and
  recovered: pick miss with R7's pose deltas 4/4 (second pinch held), drop over the table 4/4 (detected 17–18 steps
  after the slip starts, re-picked), drop over the tray 3/3 (landed in the tray → home), place 15 cm off 4/4 (re-picked,
  placed); recovery costs +136…+420 steps. R10a (first injection, 3100–3135, 12 episodes): an instant full open threw
  the pouch off the table in 3112 / 3113 (3 futile re-picks each) and made the FEM diverge in 3121 (the env's
  observation raised, the run stopped) → injected drops now open at the release speed (30 steps, the nominal
  release), a pouch off the table ends the episode (`end_lost`), a simulator error fails only that episode. Offline
  before the sim: thresholds on the 260 M2 traces (0 false alarms, all 23 failures flagged), re-plan reach from the
  real failure states by Pink IK replay (regrasp 17/17, re-pick after drop 6/6, after place miss 10/10), 49 tests.
  Registry: `graph.collect.packing.v1` + `verifier.pouch_{lift,carry,in_tray}_gt.v0` + `perception.pouch_sim_gt.v0`
  (not deployable), evidence packing_r10_nominal / r10a / r10b.
- M3b (done 2026-12-09, `m3_skills/m3b_perception/`, report R11–R12): graph v2
  (`registry/graph_collect_packing_v2.json`, deployable) with `perception/pouch.py` PouchPerception: every decision
  asks where the target bag LIES (a bag in the hand is hidden by the fingers; a lying bag is fully visible). Three
  similar bags → SAM3 `segment_all` "smallest plastic bag" + visible-size test (Q-Latch 50 × 81 mm vs the flat
  cable-tie bag 73 × 109, the SATA cable bag 41 × 119 (cable coil ~10 mm high); "small plastic bag" alone took another
  bag once). Head-rig reset randomization (±5 mm, ±1°, an extrinsic error of up to ~15 mm on the table) → camera
  tilt / height re-fitted to the table plane each look (thin SVD: the full one built a 25k × 25k U, 6 s per look →
  14 ms, same estimate). Checks: hold = the bag still lies within 5 cm of where it was planned → missed; carry = the
  bag lies on the table outside the tray in 2 looks 15 steps apart (strict size; tray region ignored); tray gate from
  the home pose. Re-plans retreat to the rest pose first. Other bags: an instance within 6 cm of where a bag lay at the
  first look is that bag unless the bag itself is seen elsewhere in the view (non-target size, footprint ±15 mm,
  score ≥ 0.2; the carry check always excludes); lying bags must be on the table top; loose size 25–70 × 45–110 mm
  when no strict match (not in the carry check).
  - R11 round 1 (3400–3432): task 18/19, nominal 12/12, plan error median 8.7 / max 16.7 mm. 3420: squeezed bag in the
    tray read as not found (→ loose fallback); 3421: missed pinch hidden under the hand read as held, carry check
    caught it; 3431: the misplaced bag slid fully under the SATA cable bag, no instance in any view (known limit).
  - R12 admission (9000–9049, code frozen after R11): **50/50**, 0 wrong decisions, plan error median 6.4 / max
    13.2 mm, 647 steps median. Fault round 2 (3450–3481) 9/10: pick miss 3/3; drop over the table 3/3 but the carry
    check caught 1/3 (3461 crumpled 49 × 60 mm, 3462 under the arm; the tray gate caught both, +~300 steps); drop over
    the tray 2/2; place 15 cm off 1/2 — 3480: the bag slid half under the tie bag, its visible part (46 × 77 mm) lay
    56 mm from the tie bag's first-look place and was discarded as that bag although the tie bag was segmented on its
    own → seen-elsewhere rule + table extent (two off-table bag-sized instances in round 2).
  - Offline check (`eval_rules.py` on `cache_obs.py`'s 1,470 cached views): only 3480's 3 decisions change; the 580
    admission views keep every decision and plan pose → the admission holds for the changed code. Loose size in the
    carry check rejected (2 false drops on admission views). Confirm sim: 3480 re-picked from a 22.8 mm estimate of
    the half-covered bag and placed (27.0 mm); 3420 ok. 57 packing tests.
  - Registry: graph.collect.packing.v2, perception.pouch_sam3.v1, verifier.pouch_{lift,carry,in_tray}.v1 carry the
    admission evidence (packing_m3b_admission, packing_m3b_admission_replay); `skill_lint --admit
    graph.collect.packing.v2` only lacks the cards' review line (user). Reviewed 2026-12-10: admitted (lint --admit clean).
  - Head-rig offset is drawn from a run-level RNG, not the episode seed: re-running a seed changes the camera offset
    and thus the plan / landing (3480 confirm landed elsewhere).
- Loop: prior centre → offline check (reach, joint limits, pad gap vs pouch thickness, tray clearance) → ≥ 6 seeds per
  pouch per round, stop as soon as a failure is diagnosable → LLM edit through the graph-edit gate.
- Fine tuning, in this order: (1) the agent edits the object-centric constants (override, not the IsaacLab tree);
  (2) CEM / Bayesian optimisation over the sensitive axes from M2.3; (3) residual RL for the last per-episode
  correction (needs a multi-env, camera-free variant: one env runs ~120 s per episode and `replicate_physics` is
  blocked by the USD-level DR).
- Admission: 50 fresh seeds per pouch, ≥ 95 % each (≥ 48/50); videos reviewed.

## Packing M4 — bulk collection (`m4_collect`)

`python -m openarm_agent packing --collect`; main / `_recovered` / `_failed` splits; sidecar kept; LeRobot v2.0 with
the real dataset's task text. 300 clean episodes per pouch ≈ 30 h at ~29 episodes/h per process on the 4090.
QC: action and EEF-at-grasp distributions vs M2, video spot checks.

- As built (2026-12-10): `m4_collect/collect.sh OUT` runs each pouch's M3-admitted graph v2 (head camera only, SAM3,
  DR on, the admission flags) through the task runner with `--save_data` into one dataset `packing0_agentic_m4`
  (tasks 0 Q-Latch, 1 SATA cable bag, 2 cable-tie bag; one process per chunk of <= 50 seeds, until 300 main episodes
  per task, at most 500 seeds). Split by the graph path (`recorder.packing_recovered`): main = the clean path (plan →
  pick → hold held → carry carried → place → home → tray gate in_tray, normal end); `_recovered` = any other path with
  the task done; `_failed` = task not done. Seeds: task t uses 30000 + 1000 t + k (smoke 30900 / 31900 / 32900).
  `--perception_dump` kept (every look's views, for offline diagnosis). Meta: `m4_collect/make_meta.py` (gr00t_script's
  generate_dataset_meta.py with ffprobe; modality.json = the collector's 26-joint layout, as the Packing1 sim
  dataset 1127; task text = the real dataset's).
- Smoke `m4_collect/smoke/` (2 per pouch): 6/6 main, frames = env steps, three cameras each, global index contiguous
  across processes; meta matches dataset 1127 feature for feature. Fix found: the runner wrote only its own task into
  tasks.jsonl (one process per task) → now every task of the spec. ~165 s per episode (SATA ~176 s).
- Collection `m4_collect/collect/` started 2026-12-10 11:32 (Q-Latch → SATA → tie bag).
- 2026-12-10 18:07, during the Q-Latch part: `registry.json` rebuilt after the card review, status only (8 nodes
  candidate → admitted). The three `--skill_nodes` configs and the graph v2 files are byte-identical (md5 as in
  `frozen.md5`), and the runner reads only those configs from the registry → the collection is unaffected; only
  `registry.json`'s md5 differs from `frozen.md5`. 2026-12-11 00:05 (Q-Latch 248 / 250 main): the six pick / place
  cards reviewed → those nodes admitted the same way (status only, configs byte-identical); the three graph v2
  BOMs are now all admitted (bom_check clean, as Pour-Water's admitted graphs), lint --admit 0 errors on all 14
  nodes, 104 packing tests.
- Paused 2026-12-11 00:12 for the TouchWAM evaluation (user priority, GPU ~8–12 h) at an episode boundary: task 0
  main 270 / 300, seeds 30000–30271 used, `_recovered` 2, `_failed` 0; resume at seed 30272 (SAM3 server stopped too;
  steps in `collect/PAUSED.md`). Resumed 2026-12-11 09:01 after the TouchWAM session reported done (chunk
  30272–30301 from 09:04; seed 30272 success). Task 0 done 10:36 (main 300 / 303 seeds, `_recovered` 3, `_failed` 0).
- Paused again 2026-12-11 12:08 for TouchWAM HDMI runs (user priority, ≈ 12:10–13:30) at task 1 (SATA) main 30 / 30
  seeds. Seed 31030 ended in a SAM3 CUDA out-of-memory error when the TouchWAM sims started: a harness error, not a
  skill failure → moved to `collect/quarantine/` and re-run on resume (resume point task 1 seed 31030). Resumed
  15:25 after TouchWAM reported done; the re-run of 31030 succeeded (clean, main).
- Done 2026-12-12 20:12. Dataset `m4_collect/collect/dataset/packing0_agentic_m4` (+ `_recovered`, `_failed`), meta by
  `make_meta.py`: main 900 episodes (300 per pouch), 593,086 frames (5.5 h at 30 Hz); `_recovered` 17, `_failed` 6;
  seeds used 303 / 307 / 313 (clean 99.0 / 97.7 / 95.8 %, task done 100 / 98.7 / 99.4 %). Meta features = the smoke
  run = dataset 1127; all 2,769 videos have frames = parquet rows; index contiguous; task_index 0/1/2 × 300.
- QC (`m4_collect/qc.py` → `collect/qc.json`, `audit.py` → `collect/decisions.json`; report R17):
  - actions: dataset action = processed joint targets (= joint_pos[t+1] within 0.02 rad); right arm 7 + right hand 6
    dims vs the M2 sim prior (Q-Latch M2.1 baseline, SATA / tie M2 S4 planar_sweep): 1-Wasserstein <= 0.22 M2 std.
  - grasp (wrist at the bottom of the pick descent, simulator pouch frame): Q-Latch M2 one point (std < 1 mm) → M4
    ±8 mm (5–95 %), median +5 mm across the pouch; SATA / tie inside the M2 spread (M2 plans on the bag extent).
    5 tie-bag episodes use the skill's second grasp point (target vs the perceived bag (-73, 50) mm, not perception).
    Execution error (wrist vs planned target) median 0.3–0.8 mm, max 2.9 mm.
  - perception at the plan (head camera vs simulator centre): median 7.1 / 9.3 / 6.5 mm, p95 13.7 / 17.2 / 12.8 mm.
  - decisions vs the logged `_diag` truth: 3,744 decisions, 28 differ (0.75 %): bag resting on the tray wall 11
    (6 judged outside with the centre inside; repick `lost` when the bag sits on the wall: 30235 / 30286 / 32102 done,
    31077 / 31270 failed), tie-bag finger slide in the carry 9 + SATA 31085 under-arm drop, first look missed at
    y < -300 mm 3 (relook found them), hold check 2 (32066, 32117), carry false drop 1 (30129).
  - not clean (23): tray wall 8, carry drop / slide 7, far-right first look 3, pick 3 failed (31144 tray front wall,
    31292 / 32311 far right: perceived 11–14 mm off the same way on every relook), hold-check errors 2.
  - next skill round candidates (do not affect M4 data): tray gate / repick treat a bag on the tray edge as a re-place
    target; tie-bag carry slower transverse move or deeper pinch; far-right perception offset.

## Packing M5 — policy (`m5_policy`)

FluxVLA GR00T N1.7 trained on Pegasus H100: (A) scripted M2.1-style data vs (B) agentic M4 data; closed-loop eval in
the 3.0 simulator, 50 episodes per pouch, windowed.

- Data: (B) = M4 main 900. (A) = 300 scripted episodes per pouch — open decision (asked 2026-12-12): the original
  collector as in M2.1, or the same admitted skills with simulator poses and no camera checks (isolates the agentic
  layer). (B) holds still ~1 s at each camera look: keep or trim before training (decide on a small run).

## Packing M6 — real robot (`m6_real`)

Only after M3–M5 pass in simulation: human prior from the real teleop data (SL21_EEF, SL6_HRA_EEF, SL1_HR), real
head-camera calibration, policy and skill fallback on the OpenArm + O6 (Gallop stack).

## Open items

1. Packing Scene 1 code (needed only when Scene 1 becomes a target).
2. Real-session head-camera calibration and the `hr_align` tool (another machine) — M6.
3. The colleague's 900-episode Scene 0 dataset — optional reference for M5.
4. Graph v3 (head + wrist camera in the hold and carry checks): admitted 12-24 on Isaac Lab 3.0, cards
   `verifier.pouch_in_hand` and `perception.pouch_sam3` reviewed the same day. Round 3 (seeds 9800-9949): Q-Latch 50/50, SATA
   50/50, tie bag 49/50, no decision against the simulator. v2 stays admitted (head camera only). The lost tie bag (9933) lay far
   right at +28 deg: right joint1 at its limit, the hand stops 16 mm too high three times, while the offline preview calls
   the re-picks reachable. History: round 1 (seeds 9500-9649) had 50/50
   per pouch but one wrong tray-gate decision each, so it did not meet the gate. The tray fix passes the offline replay: 6,554 views,
   and the three failed tray-gate views with 8 noise draws each (old rule 0 of 24 right, new rule 24 of 24). The three seeds
   run again passed too, but the bags landed elsewhere, so that run does not test the fix. A second fix came from the new
   layout: a pick 6 cm off held the bag beside the target and the wrist read "in the hand"; a clear head sighting of the
   target on the table now wins (`in_hand.py`; fired once in simulation, 8012 on Isaac Lab 3.1). Round 2 (9650-9670) was
   stopped after 21 episodes: that rule went by the score alone and read a held Q-Latch as dropped (9667, a dragged SATA bag
   cut to Q-Latch size by the arm). It now also needs the sighting within 25 mm of the planned place: 0 of 606 held targets
   misread, both real cases still caught. Round 3 ran with that rule, code frozen
   (`var/runs/packing/m3_skills/pouch_admission_v3r3`). Before the robot: measured depth noise of
   the wrist camera and its own hand templates.
5. Isaac Lab layouts. `runtime/sim_layout.py` runs Packing on our checkout `engines/sim/IsaacLab` (3.1.0, `abcca013`, tasks in
   `asus_isaac`; the default) and on `legacy` (3.0, up to `7026190e`: `OPENARM_ISAACLAB_ROOT` points to the copy
   `IsaacLab_7026190e`, venv `var/venv-isaaclab30`). The skill library (`gr00t_script` of `7026190e`) is a frozen copy for both,
   `tests/packing/test_sim_layout.py` checks that `asus_isaac` kept its numbers. A seed gives another scene on each layout, so results
   are compared by rate, not per seed. Pour-Water still runs on its own older stack.
6. Isaac Lab 3.1.0 (Isaac Sim 6.3.0, Newton 1.9.0, warp 1.20.1, driver 595.58.03, venv `var/venv-isaaclab31`): ported and
   admitted 12-25. Graph v3, fresh seeds 6300-6449: 50/50 per pouch, all with the first pick, every decision right
   (`var/runs/packing/m3_skills/pouch_admission_lab31/SUMMARY.md`); fault seeds 12/12; the same code on 3.0: SATA fault seeds 4/4. Report:
   `docs/milestones/packing/report/isaaclab31.html` (numbers from `isaaclab31_data.py`), runs `var/runs/packing/lab31_official/README.md`.

   | Topic | Isaac Lab 3.1 | Who handles it |
   |---|---|---|
   | Finger pads missing the bag (kinematic pose history of the VBD solver) | still there: 0 of 8 nominal episodes without it | task `keep_solver_history`, agent `keep_kinematic_pose_history` |
   | Finger-pad collision filter | the Newton model is built with the scene, a later filter has no effect | task (Newton builder hook); the agent counts the pairs at start-up |
   | Pouch USDs | not imported without a deformable-body schema | task `volume_deformable_props` |
   | Arm gravity compensation | applied to a fixed base (3.0 zeroes it) | task, switched off: the skills were measured without it |
   | Lights of one world reaching the others | fixed (each world has its own light) | `shared_light` only on 3.0 |

   A missing setting stops the agent at start-up and names the field.

   Second pick beside the tray. Cause: a fingertip comes down on the 20 mm tray wall or sweeps into it while closing, the hand is
   pushed 2-4 mm and the pinch closes off its place; the same happened on 3.0, where the bag held. The planner checked the pads
   against the bag, not the fingertips against the tray. Fix (`verify/pad_clearance.py`, `verify/packing_reach.py`,
   `runtime/motion_variants.py`): the five fingertips keep >= 5 mm from the perceived wall over descent and pinch; else the grasp
   moves along the bag and the place moves back by the same shift. Order: move, then turn 10 deg and move, larger turns last,
   because a grasp turned >= 20 deg and moved pivots the bag loose (sweep, 24 picks). 88 re-planned picks: on the wall 21 before, 0
   after. Same round: the band around the tray in which a raised bag still counts is now half its length + 20 mm
   (`perception/pouch.py`; 8114 leaned on the outside of the wall and was not found).

   Bags that slide out of the closed hand (graph v4). 9 of 150 slid more than 25 mm before the hand opened, 8 of them while it was
   lowered over the tray; all landed in it and no check saw it. Cause: where the film is pinched, not the motion. SATA: closed too far, the
   film between the pads becomes an arch that creeps up the tilted thumb pad; closure 0.565 -> 0.53 (`pick.pouch.sata_cable.v3`). Tie bag:
   the pads held both long edges by 4-8 mm of film each; hand 2 mm higher and rolled 8 deg, it now pinches one sheet about 24 mm inside
   the edge (`pick.pouch.tie_bag.v2`). Found and tuned on a replay of the 100 recorded picks without robot and cameras, then the 16
   worst seeds in simulation: 16/16, max slide 64.7 -> 5.9 mm (SATA), 44.0 -> 19.8 mm (tie bag). Fresh seeds 6450-6549: 50/50 each, all with the
   first pick, every decision right, 0 of 100 over 25 mm (9 of 100 with graph v3), max 4.1 / 20.7 mm
   (`var/runs/packing/m3_skills/pouch_admission_v4/SUMMARY.md`).

   Bag leaning on the tray wall. The 16 fault seeds with that code: 15 passed. 8121 failed: the dropped SATA bag lay with one end on the
   tray wall, 15 mm higher than flat, was pinched by its lower edge, turned 86 deg over the tray and fell outside. The height was a
   constant. Now `leaning` (`perception/pouch.py`) gives the height and slope from the perceived bag and tray when the wall is under
   the cable coil (SATA only: the film of the other bags bends over the wall), and a grasp moved along the bag follows the slope. Offline
   it reproduces 8121 and holds all 4 recorded cases; the plans of the 50 admission picks do not change. In simulation 32 fault
   seeds, 20 of them dropped so that the bag can land on the wall: 31 passed, 4 leaning bags re-picked, max slide 4.3 mm (4 leaning bags at
   the flat height: 4.5-44 mm, one lost). 8146 failed for another reason: the bag fell onto the tie bag, SAM3 sees one instance.

   The wrist check's hand template now belongs to a closure (`perception/assets/wrist_grip.json`). Q-Latch keeps graph v3.
   Graph v4, both picks and the 4 other changed cards reviewed and admitted 2026-12-26. Runs and numbers: `var/runs/packing/lab31_early/README.md`.

   Open:
   - The lift is not checked: with a moved grasp the index tip can brush the top of the tray wall (8113, held in 3 of 3).
   - Some spots leave only a grasp turned >= 20 deg and moved (8116 once in two re-plans, 6366 in the admission, held).
   - The perceived tray is off by 5 mm median, 11 mm at 95 %; 3 of 306 admission picks still plan onto the wall.
   - Far right at +28 deg (9933): right joint1 at its limit, not changed.
   - A SATA bag with only its film end or its long side against the tray wall (middle 3-10 mm up) is planned as flat; the v3 grasp held it every time
     (8 picks, max slide 16 mm). Raising the hand for it is no option: 5 mm too high loses 2 of 20 flat bags.
   - A bag that lies on another bag is one SAM3 instance and is not found (8146 SATA on the tie bag, 3751 tie bag on the Q-Latch).
   - Nothing watches the bag while it is lowered; a bag lost over the tray is only seen by the tray gate.
