"""Two GF220 fingers squeeze a body, with soft gels: each gel is a stiff pad on springs whose stiffness comes from sensors/gel.py.

World axes as in the gripper base frame: x across the finger, y closing direction, z towards the finger tip; z = 0 is the middle of the gel.
"""
import numpy as np
import warp as wp

import newton
from newton.solvers import SolverMuJoCo

from hdmi_env.config.load import load

DT, IMPRATIO, FRICTION = 0.00025, 1000.0, 1.0  # as in physics/grip.py
FINGERS = (1, -1)  # direction in which the gel faces: finger 1 to +y, finger 2 to -y


class GelGrip:
    def __init__(self, geom: str, half: float, springs: dict, at=(0.0, 0.0), friction: float = FRICTION, copies: int = 1, device=None):
        """geom = MJCF attributes of the body [m], half = its half thickness along y [m], at = its x, z [m], springs = Gel.springs().
        The springs act at the middle of the contact. For a round body give stiff tilt springs: a flat pad cannot wrap around it.
        copies = the same scene many times over, to find rare solver errors; readings are of the first one."""
        c = load("gf220")
        lz, lx = (s / 2e3 for s in c["size"])
        look = f'condim="4" friction="{friction} 0.005 0.0001" solref="{2 * DT} 1" solimp="0.99 0.999 0.0001"'
        k = [springs["v"] * 1e3, springs["normal"] * 1e3, springs["u"] * 1e3, springs["tilt_u"] * 1e-3, springs["twist"] * 1e-3, springs["tilt_v"] * 1e-3]
        m, i, t = 0.2, 2e-5, 0.002  # kg, kg m2, m. With 0.05 kg about one step in 30000 comes out wrong and the plug jumps up to 5 mm
        def finger(name, n):
            y = -n * (half + t)
            springy = "".join(f'<joint type="{kind}" axis="{" ".join(str(int(a == b)) for b in range(3))}" stiffness="{s:.6g}" damping="{1.4 * (s * w) ** 0.5:.6g}"/>'
                              for kind, a, s, w in zip(["slide"] * 3 + ["hinge"] * 3, (0, 1, 2) * 2, k, [m] * 3 + [i] * 3))
            return (f'<body name="{name}" pos="{at[0]} {y} {at[1]}"><joint axis="0 {n} 0" type="slide" damping="20"/><inertial pos="0 0 0" mass="0.1" diaginertia="1e-4 1e-4 1e-4"/>'
                    f'<body name="gel_{name}">{springy}<inertial pos="0 0 0" mass="{m}" diaginertia="{i} {i} {i}"/>'
                    f'<geom type="box" pos="{-at[0]} 0 {-at[1]}" size="{lx} {t} {lz}" contype="2" conaffinity="1" {look}/></body></body>')
        one, b = newton.ModelBuilder(), newton.ModelBuilder()
        one.add_mjcf(f'<mujoco><worldbody><body name="held" pos="{at[0]} 0 {at[1]}"><freejoint/><geom {geom} mass="0.03" contype="1" conaffinity="2" {look}/></body>'
                   f'{finger("a", 1)}{finger("b", -1)}</worldbody></mujoco>')
        b.replicate(one, copies)
        self.model, self.copies = b.finalize(device=device), copies
        self.model.set_gravity((0.0, 0.0, 0.0))
        self.solver = SolverMuJoCo(self.model, solver="newton", integrator="implicitfast", cone="elliptic", impratio=IMPRATIO, iterations=100,
                                   ls_iterations=50, tolerance=1e-8, njmax=200, nconmax=64, use_mujoco_contacts=False)
        self.pipeline = newton.CollisionPipeline(self.model)
        self.contacts = self.pipeline.contacts()
        self.s0, self.s1, self.control = self.model.state(), self.model.state(), self.model.control()
        self.k, self.half, self.time = np.array(k), half, 0.0
        self.block, self.graph = 40, None  # 10 ms

    def _steps(self):
        for _ in range(self.block):
            self.pipeline.collide(self.s0, self.contacts)
            self.solver.step(self.s0, self.s1, self.control, self.contacts, DT)
            self.s0, self.s1 = self.s1, self.s0

    def run(self, grip: float, push=(0.0, 0.0, 0.0), seconds: float = 0.1, twist: float = 0.0, ramp: bool = True):
        """Squeeze with grip [N] per finger while a force push [N] and a moment about y [N m] act on the body; both grow linearly if ramp."""
        n = max(int(round(seconds / 0.01)), 1)
        if self.model.device.is_cuda and self.graph is None:
            with wp.ScopedCapture(device=self.model.device) as cap:
                self._steps()
            self.graph = cap.graph
        old = getattr(self, "load", np.zeros(6))
        new = np.array([*push, 0.0, twist, 0.0], float)
        for i in range(n):
            f = np.zeros((self.copies, self.model.joint_dof_count // self.copies), np.float32)
            f[:, :6] = old + (new - old) * ((i + 1) / n if ramp else 1.0)
            f[:, [6, 13]] = grip
            self.control.joint_f.assign(f.ravel())
            wp.capture_launch(self.graph) if self.graph else self._steps()
        self.load, self.time = new, self.time + n * 0.01

    def places(self) -> np.ndarray:
        """Position of the held body in every copy, m."""
        return self.s0.joint_q.numpy().reshape(self.copies, -1)[:, :3].astype(float)

    def body(self) -> np.ndarray:
        """Pose of the held body, m."""
        q, t = self.s0.joint_q.numpy()[:7].astype(float), np.eye(4)
        t[:3, :3], t[:3, 3] = np.array(wp.quat_to_matrix(wp.quat(*q[3:7]))).reshape(3, 3), q[:3]
        return t

    def finger(self, which: int) -> dict:
        """Finger 0 or 1: position of the undeformed gel surface [m] and what the body does to the gel: force (x, y, z) [N], moment about y [N m]."""
        q = self.s0.joint_q.numpy()[7 + 7 * which:14 + 7 * which].astype(float)
        n = FINGERS[which]
        return dict(surface=-n * self.half + n * q[0], force=self.k[:3] * q[1:4], twist=float(self.k[4] * q[5]), moved=q[1:4])
