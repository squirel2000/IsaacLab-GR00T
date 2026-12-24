# Upstream report: VBD loses kinematic-body velocity under per-step world resets

Decision D5 (2026-12-15): keep the agent-side fix (`openarm_agent/runtime/multiworld.keep_kinematic_pose_history`)
and report upstream. Filing is an outward action from the user's GitHub account, so the drafts here wait for it.

- `repro.py`: Newton-only CPU reproduction (no Isaac Lab, no project code). Expected output:
  `A: no reset ... cloth dragged 24.4 mm` / `B: reset(world_mask) each step ... cloth dragged 0.0 mm`.
  Run: `engines/sim/IsaacLab/.venv/bin/python -I repro.py`.
- `newton_issue.md`: file first, at newton-physics/newton (owners of the kinematic `body_qd` contract; related
  #5416 open, #3659 closed unmerged; no existing issue for this symptom as of 2026-12-15).
- `isaaclab_issue.md`: file second, at isaac-sim/IsaacLab, linking the Newton issue.
- Project unit test of the same mechanism: `openarm_agent/tests/packing/test_vbd_kinematic_history.py`.
