# SPEC — requirements, constraints, acceptance

Owner: Claude / Human. Approved requirements here (and in the OpenSpec changes they index) win over
`PLAN.md`. If they conflict, stop and report; do not reinterpret.

## Source of requirements
Feature work is specified with OpenSpec. This file indexes those specs and does not copy them:

| Change | What | Progress (tasks.md, 2026-12-06) |
|---|---|---|
| `openspec/changes/add-rldx1-cansorting-eval/` | Evaluate RLDX-1 vs GR00T N1.7 on OpenArm can-sorting (3-way closed-loop, LoRA vs LoRA + full-FT reference) | 35 / 41 done |
| `openspec/changes/add-dm05-pourwater-eval/` | Evaluate Dexmal DM0.5 vs GR00T N1.7 on OpenArm pour-water | 17 / 81 done |

A Task Packet's `context_refs` should point at the relevant `proposal.md` / `design.md` / `specs/*/spec.md`.
Its `acceptance_criteria` must be measurable and traceable to those specs.

## Workspace-wide constraints
- Paths resolve through `workspace.yaml` / `paths.env`; nothing is hardcoded.
- Engines are pinned gitlinks. Changing a pin is a deliberate, reviewed change.
- RLDX-1 weights: non-commercial only, no military use (`agents/rldx-trainbot/charter.md`).
- Data and checkpoints stay out of Git (`datasets/`, `artifacts/`, `agents/*/var/`).
- Physical robot, ROS2 hardware, Pegasus 2×H100 and training/benchmark runs are Human-approved stages.

## Non-goals
- The dual-agent workflow does not merge, push, deploy or run hardware on its own.

## Open questions (TBD — confirm with the Human)
- TBD: a product-level requirements owner and approval channel beyond the OpenSpec proposals.
- TBD: performance and latency budgets that apply across tasks (none are stated workspace-wide today).
