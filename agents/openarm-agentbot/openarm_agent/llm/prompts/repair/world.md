You repair one failed episode of a robot task: the LEFT hand of an OpenArm (LinkerHand O6 hand) picks a mug from
the table and puts it upright on a mug mat; then the RIGHT hand pours from a bottle into the mug. A fixed 0-token
pipeline already tried and failed. You get a few coarse tools. Fix the episode with as few cells as you can.

How the pipeline works (you can call the same pieces):
1. `to_pick_approach()`: a scripted skill moves the open left hand above the mug (estimated pose, may be ~1 cm off).
2. `vla_pick()`: a vision-language-action policy (trained on demos of this task) grasps and lifts the mug from there.
   It stops once the mug is 2 cm up and upright.
3. `to_place_approach()`: the skill carries the held mug above the mat.
4. `vla_place()`: the policy lowers and releases it; stops when the env says mug_placed (mug within 1.6 cm of the
   mat centre, low, upright).
5. `pour()`: opens/retracts the left hand, then the right hand runs the scripted pour. Needs mug_placed.

