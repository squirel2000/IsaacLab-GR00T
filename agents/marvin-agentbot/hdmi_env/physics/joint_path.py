"""Mean joint angles and speeds over the solver substeps of one step, for the exact mean torque of the joint drives.

The target jumps at the start of a step, so the torque changes fast inside it; the mean of start and end was off by up to 0.5 N m,
which read as 3 N at the moving hand.
"""
import torch
import warp as wp


@wp.kernel(enable_backward=False)
def _add(at_q: wp.array(dtype=wp.int32), at_qd: wp.array(dtype=wp.int32), q: wp.array(dtype=wp.float32), qd: wp.array(dtype=wp.float32),
         total: wp.array2d(dtype=wp.float32)):
    i = wp.tid()
    total[0, i] += q[at_q[i]]
    total[1, i] += qd[at_qd[i]]


class JointPath:
    """Called with the state before every substep. The simulator records the call once and replays it, so nothing may be counted in Python."""

    def __init__(self, model, names, substeps: int):
        rows = [next(i for i, label in enumerate(model.joint_label) if label.split("/")[-1] == n) for n in names]
        starts = [getattr(model, k).numpy()[rows] for k in ("joint_q_start", "joint_qd_start")]
        self.at_q, self.at_qd = (wp.array(s, dtype=wp.int32, device=model.device) for s in starts)
        self.total, self.n = wp.zeros((2, len(rows)), dtype=wp.float32, device=model.device), substeps

    def reset(self):
        self.total.zero_()

    def __call__(self, state):
        wp.launch(_add, self.at_q.shape[0], [self.at_q, self.at_qd, state.joint_q, state.joint_qd], [self.total], device=self.total.device)

    def mean(self) -> torch.Tensor:
        """2 x joints: angles, speeds."""
        return wp.to_torch(self.total) / self.n
