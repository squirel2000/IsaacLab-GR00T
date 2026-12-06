# M4: collision-free pick approach (graph v2)

Claude, 2026-11-22. User choice: fix the approach path ("改修接近路徑防撞杯") after the diagnosis in `diag/DIAG.md`
showed that 3 of the 4 "VLA dropped the mug mid-air" episodes were knocked over by the skill moves *before* the VLA
started. Candidate 1a (proprio stop on VLA opening) was dropped: it cannot act on those 3.

## Problem
Before the VLA pick segment the left hand makes three moves, all with the open hand (thumb extended):
1. `look away`: idle + (0, 0.15, 0.10) m, so the head camera sees the mug (main, `--look_away`).
2. `look back`: straight line back to the DR idle pose (EEF z 0.78–0.83 m).
3. `approach_pick`: straight line from idle to the skill's approach pose (EEF z ≈ 0.777 m), rotating the wrist on the way.

Moves 2 and 3 run at about approach height. When the mug yaw is ≈ 39–45°, the approach pose lies on the far (−y) side
of the mug from the idle pose, so the straight line sweeps the thumb across the mug rim (4180: move 3; 4151: move 2;
4111: before VLA step 0). Knock-overs: 3 in ~20 episodes at yaw ≥ 39°, none below 30° over 300 episodes.

## Change (one new component, one new graph version)
`motion.approach_clear.v1`: approach from above.
- Skip `look back`. The hand goes from the look-away pose straight into the approach move.
- The approach move becomes: go vertically to z_clear at the current xy (down from the look-away pose, which is
  ≥ 12 cm from the mug in y), move at z_clear to above the approach pose (turning to the approach orientation), then
  descend vertically onto the approach pose.
- z_clear = approach z + `clear_m`, `clear_m` = 0.05 m. Geometry measured at the approach pose (`m4geo_direct`, link
  positions in `diag_gt.bodies`): the four fingers are *above* the mug (z ≈ 0.71–0.72), the lowest link is the thumb
  distal at z ≈ 0.68 on the robot side of the mug, i.e. at about rim height while travelling at approach height.
  +5 cm puts it ≈ 4–5 cm above the rim.
- Revision (smoke 1, clear_m = 0.12 with the transit at max(start z, z_clear) ≈ 0.90 m): no knock-over, but the wrist
  turning at 0.90 m left the arm in another IK branch (elbow up, in the head camera's view) and the approach was missed
  by 17–33 mm. Smoke 2 (0.05, transit at z_clear): 4/4 reached (0.3–1.5 mm), 0 knock-overs, left-arm joints within
  0.014–0.135 rad of the straight-line arrival (redundancy), so the VLA must be re-verified.
- The approach pose itself, and so the VLA's start pose, is unchanged. Only the path to it changes.

Graph `graph.pour_water.v2` = v1 with `approach_pick.args.clear_m = 0.05`, graph field `"look_back": false`, and
component `motion.approach_clear.v1` on `approach_pick`. Nothing else changes (stops, G1/G3/G5, recovery).

Registry: new slot `motion.approach` with `COUPLED_WITH policy.vla_n17_150k` (the VLA's start state comes from this
move) and `COUPLED_WITH perception.sam3` (the approach targets the perceived mug). `Registry.impact` lists the reruns.

## Why not the alternatives
- Thumb tucked during transit: changes the hand state the VLA starts from (its training distribution), and the thumb
  must be re-opened next to the mug.
- Yaw-dependent detour: the same effect with more code. From above covers every yaw.
- Upright check (G3) after the approach only turns a knock-over into an earlier abort; no success gain.

## Diagnostics (not decision inputs)
The approach segment record gains `diag_gt` (`check_quiet()` + true mug position) so each run reports the mug tilt and
xy shift at the VLA handoff. The graph never reads it.

## Plan and gates
1. **Bench (no VLA), GUI + recording, DR on.** Bench graphs `approach → end`, two arms on the same seeds: the
   37 seeds with mug yaw ≥ 28° from M1-5/M3 (0–49, 4100–4199; includes 4111, 4142, 4151, 4180).
   - A: direct path (v1 behaviour). Expect knock-overs to reproduce on some of 4111/4151/4180.
   - B: approach from above.
   - Gate: B has 0 knock-overs (GT tilt > 30° at handoff) and no mug shift > 5 mm; A–B difference attributed per seed.
2. **Full pipeline, fresh seeds 4200–4249**, graph v2, FluxVLA on .185, GUI + recording, DR on.
   - Gate: ≥ 90 % (and compared with v1's 48/50). Kinematic-limit seeds labeled, not chased.
   - VLA failures that are not knock-overs (the 4185 type) are labeled as policy failures.
3. Admit or reject `motion.approach_clear.v1`, `graph.pour_water.v2`, `pipeline.pour_water.v2` in the registry with
   this evidence. Report artifact + status page update.

## ETA (from start of runs)
- Bench: 74 episodes × ~35 s ≈ 45 min.
- Fresh: 50 episodes × ~2 min ≈ 1 h 45 min (plus recovery episodes).
- Total with analysis and report: ≈ 3.5 h.
