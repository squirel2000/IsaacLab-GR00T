# Handoff at the end of M5 (2026-11-23)

Snapshot of the interfaces M4–M5 added and the items left open at that point. The current state (deployed version,
results, roadmap) is in [`../../README.md`](../../README.md); the deployed graph and pipeline are recorded in
`registry/DEPLOYED.json`. The rules learned in M4–M5 moved to the runbook
([`../../SKILL_LIBRARY_RUNBOOK.md`](../../SKILL_LIBRARY_RUNBOOK.md), section 10). Details: `DESIGN.md` and `REPORT.md`
in this folder and in `../m4/`.

## New interfaces
- `robo_api.clear_path`, `run_skill_to_approach(clear_m=)` (legs played separately; per-leg arm joints in the result).
- `runner.graph_handlers.skill_approach`: args `clear_m`, `from_idle`; outcome `missed` from the proprio reach check;
  handoff `diag_gt` (diagnostic only).
- `openarm_agent/graph/edit/`: `digest` (onset evidence), `ops` (7 typed ops), `gate.evaluate(..., kinematics=)`,
  `propose` / `propose_loop`, `kinematics` (CPU Pink-IK replica; `approach_check` for the gate).
  Runner: `tools/live_propose.py`; offline acceptance: `tools/offline_check.py`.
- Tests: `tests/test_graph_edit.py`, `test_graph_edit_kinematics.py`.

## Open at the end of M5
- Contact-geometry validation (held-out seeds or real collision meshes).
- Look-back to idle occasionally pushes the mug (M3 4151, M4 4218): residual, unchanged since v1.
- VLA weak grasp (4115) is policy variance.
