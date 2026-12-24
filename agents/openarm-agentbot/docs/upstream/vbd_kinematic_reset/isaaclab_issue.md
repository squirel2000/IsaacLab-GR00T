# Draft issue for isaac-sim/IsaacLab (not filed yet; file after the Newton issue and link it)

**Title:** [Newton] Writing a kinematic body's pose every step resets its world's solver every step; with replicated
physics, VBD friction from driven kinematic bodies is lost

## Describe the bug

With the Newton backend, any asset root-transform write calls `NewtonManager.invalidate_fk`, which sets the env's
entry in `_world_reset_mask`; the next forward / step boundary calls `_reset_solver_internals(world_mask)`. For a task
that drives kinematic bodies by writing their pose every physics step (here: finger pads that follow the fingertips
and touch a VBD cloth pouch through `CouplerProxy` MJWarp + VBD), this means a masked `SolverVBD.reset` every step.
VBD rebaselines the pose history of every body in the selected world on reset, so the pads look static to VBD and
contact friction never drags the pouch (Newton issue: <link>).

With `replicate_physics=False` the pads live in Newton's global world `-1`, which a per-env mask does not select, so
the task works; with `replicate_physics=True` it fails.

## Steps to reproduce

- Scene: kinematic rigid bodies driven by a per-step root-pose write, in contact with VBD particles, `num_envs >= 1`,
  `replicate_physics=True`.
- Observed: pouch rise when the hand lifts: 0.0 mm (`replicate_physics=True`, one world) vs 48.6 mm
  (`replicate_physics=False`), same seed. Materials, contact candidate pairs (26,166) and pad tracking error (0 mm)
  are identical in both modes.
- Newton-only reproduction (no Isaac Lab): `repro.py` from the Newton issue.

## Expected behavior

A pose write on a kinematic body should not request a solver reset of its world (it is a drive, not a teleport), or
the write API should offer a variant that skips the reset.

## Workaround

Agent-side patch of `SolverVBD.reset` that keeps the per-world pose history of kinematic bodies (full resets still
rebaseline). 150 paired episodes then match `replicate_physics=False` per seed.

## System info

Isaac Lab develop (late Nov 2026, 3.0 Newton backend), newton 1.5.2, warp 1.16.0, Ubuntu 22.04, RTX 4090.
