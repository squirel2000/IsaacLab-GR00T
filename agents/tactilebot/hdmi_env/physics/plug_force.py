"""The latch springs of the socket, pushing on the free plug in every solver substep. SI units, world frame, socket axis = world z."""
import numpy as np
import warp as wp

from hdmi_env.physics.latch import Latch, latch_force, make_latch

STIFFNESS, DAMPING = 4.0e5, 140.0  # N/m, N s/m while the springs hold: 0.07 mm of give at 29 N
REACH = 0.002  # m: farther off the axis the plug is beside the hole
DEPTH, FORCE, PEAK_IN, PEAK_OUT = range(4)


@wp.kernel(enable_backward=False)
def _hold(body: wp.int32, tip: wp.vec3, mouth: wp.vec3, latch: Latch, q: wp.array(dtype=wp.transform), qd: wp.array(dtype=wp.spatial_vector),
          com: wp.array(dtype=wp.vec3), mem: wp.array(dtype=wp.float32), f: wp.array(dtype=wp.spatial_vector)):
    at = wp.transform_point(q[body], tip)
    arm = at - wp.transform_point(q[body], com[body])
    depth = mouth[2] - at[2]
    force = 0.0
    if depth > 0.0 and wp.length(wp.vec2(at[0] - mouth[0], at[1] - mouth[1])) < REACH:
        force = latch_force(latch, depth, depth - mem[DEPTH], mem[FORCE])
        speed = -(wp.spatial_top(qd[body]) + wp.cross(wp.spatial_bottom(qd[body]), arm))[2]
        r = latch_force(latch, depth, DAMPING * speed / latch.stiffness, force)  # same limits with the damping added
        push = wp.vec3(0.0, 0.0, r)
        f[body] += wp.spatial_vector(push, wp.cross(arm, push))
    mem[DEPTH] = depth
    mem[FORCE] = force
    mem[PEAK_IN] = wp.max(mem[PEAK_IN], force)
    mem[PEAK_OUT] = wp.min(mem[PEAK_OUT], force)


class PlugForce:
    """Call it with the state before every substep. reading() = depth [m], force on the plug out of the socket [N], both peaks since reset()."""

    def __init__(self, model, body: int, tip: float, mouth, c: dict):
        self.model, self.body, self.tip, self.mouth = model, body, wp.vec3(0.0, 0.0, tip), wp.vec3(*map(float, mouth))
        self.latch, self.mem = make_latch(c, model.device, STIFFNESS), wp.zeros(4, dtype=wp.float32, device=model.device)

    def __call__(self, state):
        wp.launch(_hold, 1, [self.body, self.tip, self.mouth, self.latch, state.body_q, state.body_qd, self.model.body_com, self.mem],
                  [state.body_f], device=self.model.device)

    def reset(self, depth: float = 0.0):
        self.mem.assign(np.array([depth, 0, 0, 0], np.float32))

    def reading(self) -> np.ndarray:
        return self.mem.numpy().astype(float)
