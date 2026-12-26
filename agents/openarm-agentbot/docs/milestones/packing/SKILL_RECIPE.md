# Packing skill recipe: how Q-Latch became an admitted skill, and how to repeat it

Written 2026-12-09 after the M.2 Q-Latch pouch passed Packing M3 (admission 50/50, head camera only). It is the
procedure for the SATA cable bag and the cable-tie bag. Details and numbers live in `PLAN.md` (per step) and the
living report (R1–R12); this file keeps only the order, the gates, the tools and what went wrong.

Registry and card procedures: `docs/SKILL_LIBRARY_RUNBOOK.md`. This file does not repeat them.

## 1. The flow

Every step answers one question, and every new design first passes an offline CPU check. That check reproduces the
previous failure and then clears the new design. Only after that does the design run in the simulator, with DR on,
one Packing simulator at a time.

| Step | Question | Q-Latch (what it took) | Tool | Gate |
|---|---|---|---|---|
| S1 baseline (M2.1) | How good is the scripted object-centric skill, DR on? | 30 seeds: 28/30 | `python -m openarm_agent packing` (sidecar + trace per episode) | failure modes named |
| S2 failure analysis (M2.2) | Where does each failure start: reach, pinch, carry or place? | Pink IK replay = simulator (FK 0.00 mm, 33/34 outcomes) | `verify/ik_replay.py`, `verify/packing_reach.py` | offline replay reproduces the failures |
| S3 fix loop (M2.3a–c) | Which change removes each cause? | dwell + motion select 59/60; place carry 60/60 | `failure_analysis/*_check.py`, then sim on paired + fresh seeds | each fix attributed separately; 0 regressions on paired seeds |
| S4 tolerance (M2.3 R6–R9) | Which pick-pose errors still succeed? This is the perception budget. | closure 0.53 → 0.56; planar ±15 mm / ±10° 40/40 | `runtime/pick_perturb.py` (`--pick_sweep`, `frame="pouch"`), `pinch_window.py` | budget stated in the pouch frame |
| S5 registry (M2 output) | What is the skill, its region and its failure modes? | slot `pick.pouch.m2_qlatch` v2, `place.tray` v1 | `tools/build_registry.py`, cards | skill-lint 0 errors |
| S6 graph on simulator poses (M3a) | Do checks and recoveries catch every injected fault? | nominal 20/20 with no check firing; faults 15/15 | `--graph --faults`, `m3a_graph/offline/check_signals.py` | 0 false alarms on M2 traces; every fault recovered |
| S7 perception (M3b) | Can the head camera replace the simulator's poses? | R11 18/19; round 2 9/10 | `--perception sam3`, `m3b_perception/cache_obs.py` + `eval_rules.py` | every decision right on the dev views |
| S8 admission | Fresh seeds, frozen code, perceived | 50/50 (9000–9049) | `admission/`, `analyze_perceived.py` | ≥ 48/50 per pouch, every decision right |

Order inside a round: offline check → simulator (stop as soon as a failure is diagnosable) → analysis → fix → the
same seed again (the report clip) → fresh seeds.

## 2. What transfers to a new pouch, and what must be measured again

| Part | Transfers as is | Re-measure per pouch |
|---|---|---|
| Motion: per-episode motion select (grasp yaw ±30° × path × shift along the bag, Pink preview; fingertips ≥ 5 mm from the tray wall, the place takes the shift back), pinch dwell, paced segments, place clearance, place carry | yes (flow-driven, `runtime/motion_variants.py`; a pick without `pre_target` dwells at the target) | reach coverage of the pouch's own grasp orientation (offline, 300 layouts); how far the grasp may move along the bag (`verify/packing_reach.py` ALONG_*: SATA 28 mm from a 24-pick sweep, others 16 mm from the ±15 mm pose tolerance) |
| Pinch closure t | no | t vs slip and drop under pose error. Q-Latch: 0.53 slipped under error, 0.56 held. Collector values: SATA tripod 0.565 (more squeezes the coil out), tie bag 0.532 (pads 4 mm into each other) |
| Pick pose `rel_pose`, pre-target height | no | fingertip start height above the table at the close onset (Q-Latch: success ≤ 14 mm, nominal ~3 mm) |
| Carry and place | partly | how the bag hangs (Q-Latch centre ~15 cm below the wrist): wall crossing, slip in the pinch, release drop |
| Hold / carry / tray thresholds | the method | the numbers come from that pouch's M2 traces (Q-Latch: rise ≥ 10 mm, growth > 30 mm, tray < 60.5 mm) |
| Perception | table-plane refit, other-bag rules, the graph's "where does the bag lie" questions | SAM3 prompt and size test (sizes: Q-Latch 50 × 81, tie bag 73 × 109, SATA 41 × 119 mm) |
| Perception budget | planar ±15 mm / ±10° (camera error) | whether this pouch's pick tolerates it (one planar sweep) |

## 3. Mistakes made on Q-Latch, and the corrections (read before each step)

### Reach and motion

- **A reach failure here comes from the path, not from an unreachable target.** Every failing target was reachable
  from the start posture. The local Pink IK plus the null-space posture slid right joint1 into its limit during the
  descent. Rotating the grasp about the pouch's vertical axis put the IK on another branch, but the branch is
  sensitive (±10° fails), so the choice is made per episode by a ~0.1 s offline preview rather than fixed.
- **A pinch closed while the arm still lagged gives a shallow pinch.** The collector closes the hand during the
  pre-target → target segment, so the arm can still be ~5 mm off when the fingers meet the bag. Arrive open, then
  pinch while holding the target (dwell, +30 steps).
- **The place approach z must have a floor.** The collector's DR approach offset is unbounded (std 20 mm) and put
  the approach below the target, so the bag was dragged over the 20 mm tray wall.
- **A long transport stalls the wrist.** Right joint6 hit its limit, the wrist lagged up to 18 cm and then swept.
  Carry like a person instead: go up to ≥ 8 cm over the target, hold 30 steps, then descend vertically.
  - Pacing alone halved the lag but left the crossing as it was. Each fix is checked on its own.
- **Keep episodes under ~850 steps.** The env times out at 900 steps (30 s), stabilisation included.
- **(SATA) Only the finger pads touch a pouch, so reason with the pads.** The env proxies three kinematic boxes
  (index, middle, thumb distal) into the pouch solver. Index-link origins missed one of the two SATA failures; the pad
  boxes (`verify/pad_clearance.py`, URDF FK of arm + commanded hand = simulator 0.0 mm) separate both.
- **(SATA) A rotated grasp near the joint1 limit lags on the descent and sweeps the pads.** Both S1 failures were
  far-right +22° layouts whose motion select rotated the grasp (−10° / +20°). The replayed arm lagged up to 35 mm on
  the 12 cm descent and put the index pad 12 mm onto the 13.5 mm thick, 41 mm wide pouch (flipped on edge) or 0.8 mm
  from its side (lifted before the pinch, slid out in the carry); successes kept ≥ 4.8 mm. The thin tie bag took pads
  5 mm onto its film. Fix (S3): hover + hold 3 cm above the pick before descending (`pick_hover`), open the tripod
  wider (t 0.38 → 0.30, +5 mm per side, pads no lower), and gate the motion select on pad clearance ≥ 3 mm for SATA.
  S3: 22/22 (both failures + 20 fresh), simulator pad clearance ≥ 7.6 mm.
- **(SATA) Check the fingertips against the tray, over the pinch too.** A re-pick beside the tray put a fingertip on the 20 mm
  wall, or swept it in while closing; the hand is pushed 2–4 mm and the bag slips (9 of 10 bad re-picks). A gap checked over
  the descent alone missed the sweep. Fix: ≥ 5 mm for all five fingertips from the descent to the end of the pinch, else move the
  grasp along the bag and take the shift back in the place. Move before you turn: a grasp turned ≥ 20° and moved ≥ 16 mm
  pivots the bag 17–107° (24-pick sweep). Isaac Lab 3.1, 12 fault scenes 12/12, admission 50/50 per pouch.
- **A pick that is wrong on one simulator version can pass on another.** The same grasps on the wall held 5 of 5 on Isaac Lab
  3.0 and went bad 5 of 13 on 3.1. Look at what the plan touches, not only at whether the bag was held.
- **(SATA, tie bag) A pad on the bag is a sweep problem, not a landing problem.** With the hover the descent is
  vertical: under S4 pose error SATA pads landed up to 1.7 mm onto the edge and still pinched (20/20), and the thin tie
  bag took pads 12.8 mm onto its film (20/20). The offline gate (believed pose) is therefore conservative; keep it for
  thick bags only and do not read its "true clearance < 3 mm" predictions as failures.

### Grasp

- **Finger joints carry no hold signal in simulation.** They track the command to ~1e-3 rad whether the bag is
  held or not, because the bag is a soft FEM body. Detect the hold from the bag instead: on simulator poses, the
  centroid rise at wrist +5 cm; on the camera, whether the bag still lies where it was planned.
- **A pose sweep about the hand's own axes is not a perception error.** The hand z axis is nearly horizontal and the
  index tip sits 186 mm from it, so a 1° yaw lifts the tip 1.9 mm. R6/R7 missed because of the fingertip START
  HEIGHT (16–27 mm vs ≤ 14 mm for successes). Model a camera error as a rigid planar error of the bag frame
  (`PickDelta.frame="pouch"`); that keeps every fingertip at its nominal height (R9 40/40).
- **Check fingertip data before telling a story.** The "index lands outside the edge" explanation of R6/R7 was
  wrong; the logged link poses (`HandBodies` in the trace) showed the height. Log the link poses from the first sweep
  on.
- **Separate slip from pose misses before changing the closure.** R6's 11 "no lift" were 5 closure slips plus 6 pose
  misses. 0.56 fixed the slips with 0 regressions on the paired seeds.

### Graph and fault injection

- **Put a perception error on the pose the planner reads, not on the skill constants.** Once a gate reads the
  pouch pose (the SATA pad gate), a `pick_delta` on the constants lets it see the true pouch and pick a candidate
  that compensates the error. S4 on the graph uses the fault `pouch_error` (believed pose = P·E; same pick target
  as `PickDelta(frame="pouch")` to 1e-16), so every planning-time check sees only the belief, as with the camera.
- **Inject a drop at the release speed.** An instant full open (R10a) threw the bag off the table and made the FEM
  diverge. Inject over 30 steps, end the episode as `end_lost` when the bag is off the table, and let a simulator
  error fail only its own episode.
- Re-plans start from the measured wrist pose. In M3b they first retreat to the rest pose, so the arm does not hide
  the bag.
- **(SATA, tie bag) A pick-miss injection must miss for the new grasp.** Q-Latch's misses were hand-frame pose
  deltas found by its own sweep (tips starting ≥ 16 mm above the table). For another grasp use a pouch-frame target
  offset and check it offline first (`m3_skills/pouch_rounds/miss_check.py`: +4 cm puts the lowest pad ≥ 22 mm over
  the bag top at the close onset; +3 cm left SATA at 12.6 mm).
- **(SATA, tie bag) S6 is short when the graph and checks are unchanged.** S4 already runs graph v1 (40 episodes, no
  check fired) and the GT signals are checked offline on the S1 / S3 traces (`check_signals.py`, now writing next to
  the run). The fault classes then run once, on the deployable graph v2 (`pouch_rounds/`).

### Perception

- **Ask where the bag LIES, never where it is in the hand.** The fingers hide a bag in the hand; a bag lying on the
  table is fully visible. Every check is phrased that way.
- **Prompt plus size.** Three similar bags lie in the scene. "small plastic bag" once took another bag;
  `segment_all` "smallest plastic bag" plus a visible-size test works for Q-Latch. A new pouch needs its own prompt
  and size test, checked offline on cached views first.
- **The head rig is randomised at reset** (±5 mm, ±1°, up to ~15 mm on the table). Refit the camera tilt and height
  to the table plane on every look. Use a thin SVD: the full one built a 25k × 25k U and took 6 s per look (14 ms
  thin, same estimate).
- **The other-bag exclusion needs a "seen elsewhere" test.** A bag that slid half under another bag lay within 6 cm
  of that bag's first-look place and was discarded as that bag (3480). Exclude only if that bag is not seen elsewhere
  in the view. The candidate must also lie on the table top. The carry check stays strict.
- **The carry check misses some table drops** (1 of 3 caught): a crumpled bag, or one under the arm. The tray gate
  backs it up. Loosening the carry size test was rejected because it gave 2 false drops on admission views.
- **A bag fully under another bag cannot be seen** (3431). This is a known limit, not a bug.
- **(SATA, tie bag) The rest-pose right hand and the image border cut far-right bags.** At y ≈ −0.33 m the fingers
  cover part of the bag (tie bag 2317: 61.7 instead of 73 mm wide → no target), and a SATA bag at the bottom-right
  corner is cut by the image border (2218: long-axis error 32 mm from the point mean). Fixes for the two new pouches
  only: the first look may take a partly covered bag (long side passes, short side up to 25 mm short,
  `PARTIAL_FIRST_M`), and the bag centre is the midpoint of the 1–99 % spans along the principal axes
  (`CENTRE = extent`; S4 errors now SATA dx ≤ 9.9 / dy ≤ 16.6 mm, tie bag dx ≤ 13.7 / dy ≤ 9.2 mm, within the S4 box).
- **(SATA, tie bag) A bag in the tray does not lie flat.** The 13.5 mm SATA bag leans on a wall of the 121 mm tray and
  shows its side face (131–146 mm long, 62.7 mm wide); a film bunches up (centroid 23 mm high). The home tray gate
  said "not found" → repick → lost in 5 of 40 S4 home views. Inside the tray: height cap 40 mm, SATA loose long side
  155 mm, and a confident (score ≥ 0.2) instance narrower than the tray floor counts (`IN_TRAY_*`).
- **(SATA, tie bag) A covered bag only shrinks.** After a 15 cm place miss the bag landed beside or onto the Q-Latch
  (S7 3650 / 3651 / 3750). The Q-Latch then showed only its uncovered part (19.8–27.6 × 82 mm, or nothing), so
  "the other bag is seen elsewhere" failed, and the full-size bag next to it was discarded as the Q-Latch → repick
  lost. Outside the carry check, an instance with a side more than 15 mm longer than a first-look bag's is never that
  bag (`larger_than_other`). Offline on all 2339 cached views: 9 views change, all fixes, Q-Latch 0.
- **(SATA, tie bag) The reset pose is randomised, and an inward hand hides a near-right bag.** The right hand starts
  anywhere in eef x 0.03–0.16, y −0.40…−0.23 m. In S7 3701 it sat 9 cm inward over the tie bag (37.9 × 61.6 mm seen)
  → first look lost. Graph v2 of the new pouches re-looks once from the home pose (`relook` node). A proxy that needs no
  hand mesh — the wrist's distance to the camera ray through the bag — separates the looks: every covered first look
  is ≤ 13.4 cm, all 178 above it found the bag, and home gives ≥ 16.6 cm for every recorded bag position
  (`pouch_rounds/relook_check.py`).
- **Under-the-arm misses stay with the tray gate.** A drop right after the pick (3631 / 3731) or a missed pinch
  (3720) lies under the arm while it moves, so the carry / hold check reads "carried" / "held". The tray gate catches
  all of them, as on Q-Latch (R12 3461 / 3462). Count these as recovered with one wasted place, not as fixes to make.
  S8 round 2 tie bag 9277 is the nominal case: the bag slipped out of the pinch on the fast move to the tray and lay
  under the forearm for the rest of the carry. No cue on the present cameras separates it (1,867 carry views: the
  held bag shows near the wrist in only 67 % of the last carry looks; head depth under the fingertips is 0 points in
  many held views; a one-look cut-piece rule fires on 34 held views; zero-shot SAM3 on the wrist camera scores the
  dropped frames higher, because the bags on the table are in view and the held bag is often edge-on). A wrist
  in-hand check would need a trained classifier. The source is the tie-bag pinch (S8 rounds 1–2: 5 tie carries slid > 20 mm,
  23–106 mm, one dropped; SATA 0; the same-seed rerun of 9277 slid 33 mm and held).
- **Film slides out of a closed hand because of where it is pinched, not because of the motion.** Tie bag: the pads swept both
  long edges together and held each by 4–8 mm of film; the arch between them pulled an edge out. SATA: closed too far, the film
  between the pads becomes an arch that creeps up the tilted thumb pad. A slower carry or descent, or a deeper pinch, does not help.
  Look at the cross-section between the pads first (replay the recorded pad paths with the bag alone, 50 picks in 2–5 min), then
  change the grasp: SATA closure 0.565 → 0.53, tie-bag hand 2 mm higher and rolled 8°. Compare on all picks: the 12 worst alone
  improve under any change.
- **Plan the re-pick at the height the bag really lies at.** A dropped bag can rest on the tray wall; the first pick never shows it,
  because every bag starts flat on the table. SATA 8121: 15 mm higher, pinched by its lower edge, lost over the tray. Take the height from
  the geometry (bag, wall, table) and only when it applies: a hand 5 mm too high already loses flat bags. Test drops that end on the
  wall on purpose (hand opened 50 steps after the lift).
- **A bag on top of another bag is one SAM3 instance.** S7 round 2 3751: the misplaced tie bag landed on the Q-Latch
  and came back as one 95.4 × 107.8 mm instance, just above the loose size → lost. Widening the loose size towards
  the tray floor's 98–136 mm is not worth the false "in the tray" risk; this is the place-miss injection's known
  limit, like Q-Latch R11 3431.
- **(SATA, tie bag) The hand at the hold point can hide a missed bag.** S8 9109: the fingers came down on the tray's
  near wall and missed; at the hold look the hand covered 54 mm of the 119 mm bag (38.8 × 65.4 mm seen, 31 mm from
  where it lay), so no size test passed and the hold read "held". Near where the bag lay, a confident lying instance
  that is the target cut short (one side matches, neither longer, long side ≥ 40 mm) and not another bag is the
  missed bag. Held hold views: the nearest such instance was 115 mm away (rule 50 mm).
- **(SATA, tie bag) A bag can come down on the tray wall.** S8 9211: the tie bag turned ~70° in the pinch over a
  316 mm carry and landed across the wall (61.1 mm from the centre; the other 103 tie placements ≤ 50.3 mm). Its
  centroid estimate was 18.7 mm up and outside the opening → "not found" → repick lost. In the home view and the
  re-plan, a target-size instance within 35 mm outside the opening has the in-tray height cap (40 mm). Not in the
  hold / carry checks, where a bag held a few cm up next to the tray must not read as lying.
- **(SATA, tie bag) SAM3 can miss the tray.** S8 round 2 9294: no "orange tray" mask at the tray gate with the
  bag in the tray 25.7 mm off centre, so every instance read as outside → repick → lost. The tray is a fixed fixture
  (0.0 mm drift in all 100 round-2 episodes), so a view without a tray mask uses the tray of the last plan look.
  Rare: 16 of 4,790 cached views had no tray mask, 12 of them carry views (no decision changed there).
- **A bag in the tray also spoils the tray's own mask.** Graph v3's admission had one wrong tray gate per pouch, each time
  with the bag in the tray: lying across it splits the mask (SATA 9583: 58 × 118 mm, centre 26 mm off), leaning on
  the wall stretches it (Q-Latch 9536: 113 × 137 mm, 17 mm off). Trust the tray only at its full size (100–130 mm; all 389
  plan looks measured 111–130 mm, ≤ 14.8 mm off), otherwise use the plan look's tray. Q-Latch now has the 40 mm in-tray
  height cap too. 12 of 6,554 cached views change, all fixes; bags really outside still read outside.
- **Know the pick's geometric limit.** A bag lying ≲ 11 cm in front of the tray and inside its y span puts the
  index / middle fingers on the tray's near wall (9109: finger links −7.6 mm past the wall line; every other one of
  238 picks ≥ +7.8 mm, all lifted; round 2 9154 had the same layout). The checks now call it a miss and the budget runs out; a fix (a grasp point
  shifted along the bag, or pushing the bag clear first) is a pick change, not a perception rule.
- **The table-plane refit corrects tilt and height, not yaw or xy.** The head rig's reset offset (±5 mm, ±1°) stays
  in the estimate and grows with distance: 3701's relook plan was 21.8 mm off (tray seen 12.2 / 8.7 mm off in the
  same view) and the thin film was still picked. Check the tray error of the same view before blaming a rule.

### Wrist camera: is the bag in the hand? (graph v3)

- **The head places the bag, the wrist answers "in the hand".** The head camera cannot see a bag under the hand: with a
  closed, empty hand it noticed 45 of 82 carry looks, head and wrist together 71 of 82; no held bag read as gone in
  444 carry looks (D405 + ZED 2i depth noise, 58 recorded episodes).
- **Ask in the hand's frame, not in the image.** A fixed image window read the tray wall behind an empty hand as a bag
  (6011, 6041). The camera is fixed to the hand, so test for something within 25 mm of the grip point that is not the
  hand (depth template of the closed empty hand per grasp, `verify/wrist_template.py`). The tray wall came to 30 mm.
- **Pixels without depth are evidence, but not alone.** A D405 measures nothing nearer than 7 cm, where much of a held
  bag is. Blank pixels support measured ones; blank only = unsure, and the head decides (tie bag: 48 of 123 looks).
- **Colour alone does not work** (a bag on the table behind the fingers looks the same), but it keeps "empty" honest:
  a bag held edge-on at the grip point had 0 measured pixels, SAM3 still saw it → unsure, no false drop (6141).
- **An earlier alarm needs a second look.** The wrist reports a drop while the arm still hides the bag from the head, so
  `recover_drop` found nothing (6041, 6141, 6243). It now goes home and looks again before it gives up.
- **Real depth changes the head rules too.** With noise the SATA film is no longer filtered away, so the bag measures
  up to 53 x 141 mm (`NOISY_FOOTPRINT_M`); a 2 % depth error can move the table out of the plane search, and the fit then
  took a steep surface for the table (3 of 160 tries on 6250). Tilt over 6 deg is now refused and the search widened.
- **The wrist cannot tell which bag it sees.** A pick 6 cm off pinched the SATA bag beside the Q-Latch (new layout 8012): the
  wrist said "in the hand", the head saw the Q-Latch still lying (score 0.70), and the wrong bag went to the tray. When
  the head sees the target with score ≥ 0.2 within 25 mm of where it was planned, the hand holds another bag (hold: missed;
  carry: dropped after two looks). The place matters: a first version used the score alone, and in 9667 the pick had dragged
  the SATA bag aside, the arm cut it to Q-Latch size (score 0.84), and a held bag was put down as dropped. Those were the
  only 3 confident misreads in 5,364 views with the target in the hand, 42 mm and more from the planned place.
- **A rule fitted on recorded views needs views in which things move.** The scan behind the score-only rule had 4,752 views
  and none with a dragged neighbour bag. The next 21 fresh seeds had one.
- **Running a failed seed again does not test a fix**: the bag lands elsewhere. Judge the recorded failed view with the old
  and the new code.
- **Admission round 1 (150 episodes): the wrist answer was never wrong** in 306 hold / carry decisions, and it kept two
  Q-Latch bags the head read as missed. All three errors came from the tray gate (see the tray mask rule above).
- **Still open:** the noise is a model from data sheets. Measure the real camera (transparent film, below 10 cm) and make
  the hand templates on the robot. An opened hand is "unsure" by design; such drops are left to the head and tray gate.

### Evaluation hygiene

- **Before any perception change, replay the rules offline on cached views.** Run SAM3 once per view
  (`cache_obs.py`), then `eval_rules.py` old vs new. The admission views must keep every decision. That is what keeps
  an earlier admission valid after a change. `decisions_dump.py OUT.json` before and after, then `--diff`, lists
  every changed decision as FIX / BREAK / pose (the SATA / tie-bag rules: 6 FIX, 0 changes on the 1450 Q-Latch views).
  A change of the pose estimator needs the cache rebuilt (the cache stores the estimates).
- **A rerun of a seed differs.** The head-rig DR offset comes from a run-level RNG, not the episode seed, and Newton
  physics is not reproducible from run to run. Compare rates and decision paths, not frames.
- **Score every decision, not only the episode.** In `analyze_perceived.py`, a carry "dropped" is wrong unless the
  bag landed in the tray, and "lost" is wrong when the bag is still on the table.
- **Keep the splits clean.** Dev evidence may not cover admission seeds; replays of admission views go into separate
  evidence (`packing_m3b_admission_replay`).
- **An admission round fails on the decision clause too.** S8 round 1 met the success gate (49 + 49 / 50) with two
  wrong decisions. Fix offline on the cached views, confirm on the failing seeds (split `rerun`: those seeds are used
  now), then admit again on fresh seeds (round 2: 9150–9199 / 9250–9299). A round that changes shared code after one pouch met
  the gate keeps that pouch's admission only if the offline replay of its admission views shows 0 changed decisions
  (round-2 tray memory: SATA 0 changes → only the tie bag runs round 3, 9400–9449: 50/50, every decision right). A fix
  for a rare input (no tray mask: 16 of 4,790 views) may never fire in the next round; say so, its evidence stays offline.
- **Check the names.** SATA cable bag = 41 × 119 mm, thick (coil ~10 mm). Cable-tie bag = 73 × 109 mm, flat film.
  The notes had them swapped for a day.

### Running

- One Packing simulator at a time: two in parallel are each ~1.9× slower, so nothing is gained.
- Wait for a slot with `tools/sim_slot_wait.sh`. Never edit a launcher while bash runs it (bash reads scripts
  incrementally).
- Episode time: ~160 s on simulator poses, ~235 s perceived, 300–500 s with faults.

## 4. SATA cable bag and cable-tie bag: plan

Seeds (one range per pouch, so runs never share a layout by accident):

| Step | SATA cable (task 1) | Cable-tie bag (task 2) |
|---|---|---|
| S1 transfer baseline | 1100– | 1200– |
| S3/S4 fresh checks, sweeps | 2200– | 2300– |
| S6/S7 dev rounds | 3600– | 3700– |
| S8 admission | 9100–9149 (round 2: 9150–9199; 9300–9349 kept for a round 3) | 9200–9249 (round 2: 9250–9299; round 3: 9400–9449) |

- **S1 transfer baseline.** Instead of the raw collector run, use Q-Latch's motion (dwell, motion select, paced,
  place clearance, place carry) with the pouch's own collector grasp. The raw collector numbers are M1.4: SATA 4/4,
  tie bag 2/4 (one joint1 limit, one carry drop). The path fixes are pouch-independent, so this measures what is
  left. The offline reach preview over 300 sampled layouts runs before the simulator.
- **S4.** The planar perception sweep (±15 mm / ±10°) comes first; a hand-axis sweep only if the planar one fails.
- **S6/S7.** The graph's pick node, the checks' thresholds and the perception prompt / size come from the pouch's
  registry node and its own M2 traces. The graph and the checks stay the same.

Code that is Q-Latch-only today and must take the pouch as a parameter:

- `runtime/packing_graph.py`: `PICK`
- `runtime/pick_perturb.py`: `PICK_SKILL`, `PINCH`
- `runtime/skill_overrides.py`: the node table
- `runtime/task_runner.py`: `PICK_T0`
- `perception/pouch.py`: `SAM3_PROMPTS`, `FOOTPRINT_M`, `HALF_THICKNESS_M`

All done (12-09): `packing_graph.graph_for(pouch, version)` and `POUCH_SKILLS`; per-pouch tables in `pick_perturb`,
`skill_overrides`, `perception/pouch.py` (plus `CENTRE`, `PARTIAL_FIRST_M`, `IN_TRAY_*`, `larger_than_other` for
the new pouches = registry `perception.pouch_sam3.v2`; after S8 round 1 also the hold cut-short rule and the tray-wall
band); graph v2 of the new pouches adds the `relook` node;
`tools/build_registry.py` per-pouch nodes; `analyze_perceived.py` takes the task index. The runner's
`summarize.py` does not read graph episodes: S4 has `planar_sweep/summarize_s4.py`.
