"""VBD pose history of kinematic bodies under per-world resets (runtime/multiworld.keep_kinematic_pose_history), on
CPU with Newton's own SolverVBD.

Reproduces the replicated-world pinch failure first: a kinematic body in world 0 moved by 10 mm, then a per-world reset
(as Isaac Lab issues before every step once the body was written) -> VBD's input-state update rebaselines its history
and the 10 mm displacement VBD would see is gone. With the patch the displacement survives; a full reset
(world_mask=None) still rebaselines, and a global-world body (the one-world cfg) is unaffected either way.
"""
import pytest

wp = pytest.importorskip("warp")
newton = pytest.importorskip("newton")
from newton.solvers import SolverVBD  # noqa: E402


def _solver(world):
    b = newton.ModelBuilder()
    if world >= 0:
        b.begin_world()
    body = b.add_body(xform=wp.transform((0.0, 0.0, 1.0), wp.quat_identity()), mass=1.0)
    b.add_shape_box(body, hx=0.01, hy=0.01, hz=0.01)
    b.body_flags[body] = int(newton.BodyFlags.KINEMATIC)
    if world >= 0:
        b.end_world()
    b.color()
    model = b.finalize(device="cpu")
    solver = SolverVBD(model)
    state = model.state()
    return model, solver, state


def _moved_history(world, world_mask):
    """First step baseline, move the body 10 mm, reset, input-state update -> displacement VBD sees (mm)."""
    model, solver, state = _solver(world)
    solver.coupling_notify_input_state_update(state, newton.StateFlags.BODY_Q, dt=0.01)  # first step: baseline
    solver._rigid_pose_rebaseline_mask.zero_()  # the step consumed it
    q = state.body_q.numpy()
    q[0][2] += 0.010
    state.body_q.assign(q)
    mask = None if world_mask is None else wp.array(world_mask, dtype=wp.bool, device="cpu")
    solver.reset(state, world_mask=mask, flags=0)
    solver.coupling_notify_input_state_update(state, newton.StateFlags.BODY_Q, dt=0.01)
    prev = solver.body_q_prev.numpy()[0][2]
    return round((state.body_q.numpy()[0][2] - prev) * 1000, 3)


def test_reproduces_the_failure_without_the_patch():
    if getattr(SolverVBD.reset, "_agentbot_kinematic_history", False):
        pytest.skip("patch already installed in this process")
    assert _moved_history(0, [True, False]) == 0.0  # world 0 kinematic body: displacement lost
    assert _moved_history(-1, [True, False]) == 10.0  # global body (one-world cfg): kept


def test_patch_keeps_kinematic_history_per_world():
    from openarm_agent.runtime import multiworld

    multiworld.keep_kinematic_pose_history()
    assert _moved_history(0, [True, False]) == 10.0
    assert _moved_history(-1, [True, False]) == 10.0
    assert _moved_history(0, None) == 0.0  # a full reset still rebaselines
    multiworld.keep_kinematic_pose_history()  # idempotent
    assert getattr(SolverVBD.reset, "_agentbot_kinematic_history", False)
