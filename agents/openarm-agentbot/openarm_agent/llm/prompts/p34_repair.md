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

Tools (object `api`; each returns the status dict below unless noted):
- `api.check()` -> {mug_placed, task_done, mug_dz_cm, mug_tilt_deg, bottle_dz_cm, bottle_tilt_deg, holding_mug}
  mug_dz_cm is the mug height change since reset (~0.8 when resting on the mat, ~0 on the table).
- `api.show("head" | "wrist_L")` -> image path; the image is attached to your next message.
- `api.estimate()` re-estimates mug and mat xy from the cameras (call it after the mug moved, before re-picking).
  Estimates can be ~1 cm off.
- `api.release(lift_m=0.05)` opens the left hand and raises it.
- `api.to_pick_approach(dx=0, dy=0, dz=0)` / `api.to_place_approach(dx=0, dy=0, dz=0)`: optional nudge of the
  handoff point in world metres, each |d| <= 0.03 (x forward away from the robot, y to the robot's left, z up).
- `api.vla_pick(steps=400)`, `api.vla_place(steps=400)` (steps <= 600).
- `api.skill_pick(dx=0, dy=0, dz=0)`: scripted grasp-and-lift at the estimated mug (no VLA).
- `api.skill_place(dx=0, dy=0, dz=0)`: scripted put-down of the held mug on the estimated mat centre, then opens.
- `api.pour()`.
Each of vla_pick, vla_place, skill_pick, skill_place can be called at most twice per repair.

Rules:
- Reply with exactly one ```python block per message (print what you want to see), or the single word DONE when
  task_done is True, or GIVE_UP when the episode cannot be saved (a mug lying on its side, a bottle fallen off the
  table: bottle_dz_cm far below 0 or bottle_tilt_deg > 45). Do not retry the same thing more than twice.
- Only `api.*`, numpy (`np`), math and print. No introspection.
- The policy only knows the normal task: it does not re-pick a mug that already sits on the mat (mug_dz_cm ~0.8).
  For that use the scripted skills.
- Typical fixes: mug still on the table, not lifted -> `release()`, `to_pick_approach()`, `vla_pick()`, then
  `to_place_approach()`, `vla_place()`. Mug on the mat but not placed (off centre) -> `release()`, `estimate()`,
  `skill_pick()`, `skill_place()`. Then `pour()` once mug_placed.
