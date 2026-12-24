# Draft issue for newton-physics/newton (not filed yet)

**Title:** SolverVBD.reset(world_mask) drops the implied velocity of kinematic bodies, so a per-step masked reset
disables friction from driven kinematic bodies

## Summary

VBD infers the motion of a kinematic body from its pose history (`body_q_prev`). `SolverVBD.reset(..., world_mask=...,
flags=0)` rebaselines that history from the next step's input pose for every body in the selected worlds, kinematic
ones included. If a host calls a masked reset before every step for a world whose kinematic body it drives (Isaac Lab
3.0 does this, see below), VBD sees the body as static every step: contact friction from the moving kinematic body
to particles disappears. Bodies in the global world (`-1`) are not selected by a local-world mask, so the same scene
built as one flat world works.

## Reproduction (CPU, about 1 min)

`repro.py` (attached): a cloth patch rests on a kinematic box in world 0; the box is driven +x by writing `body_q`
(and `body_qd`) every step. Case B adds `solver.reset(state, world_mask=[True, False], flags=0)` before each step.

```
newton 1.5.2, warp 1.16.0
A: no reset                      box moved   25.0 mm, cloth dragged   24.4 mm
B: reset(world_mask) each step   box moved   25.0 mm, cloth dragged    0.0 mm
```

## Expected

One of:
- a reset with `flags=0` keeps the pose history of kinematic bodies (their pose is host-authored every step, so a
  rebaseline erases exactly the motion the host is driving), or
- a documented, reset-safe way to drive kinematic bodies with solver-visible velocity (related: #5416 pose target on
  Control; #3659 rebuilt pose baselines from `State.body_q`).

## Workaround we use

After `SolverVBD.reset`, restore the per-world rigid rebaseline flags when every body the solver steps is kinematic
(only a full reset, `world_mask=None`, rebaselines them). With it the replicated scene matches the flat one on 150
paired episodes.

## Context

Isaac Lab 3.0 (Newton backend) marks a world for solver reset whenever an asset root transform is written
(`NewtonManager.invalidate_fk` -> `_world_reset_mask` -> `_reset_solver_internals(world_mask)` before the step). A task
that drives kinematic finger pads by writing their pose every step therefore resets its world every step. With
`replicate_physics=True` (one world per env) the pads could no longer lift a VBD cloth pouch (rise 0 mm vs 49 mm on
the same seed with one flat world). Cross-linked Isaac Lab issue: <link after filing>.

Versions: newton 1.5.2, warp 1.16.0, Isaac Lab develop (late Nov 2026). The script reproduces on CPU; the Isaac Lab scene ran on CUDA (RTX 4090).
