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

