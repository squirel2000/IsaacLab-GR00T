"""The control loop of the hand, 500 times a second: estimate the force, apply the limit of the phase, run the chosen mode, write everything down."""
import numpy as np

from hdmi_env.config.load import load
from hdmi_env.control.compliance import MODES, guard
from hdmi_env.env.cell import DT
from hdmi_env.sensors.wrench import WrenchEstimator


class ForceStop(RuntimeError):
    """The force went over the hard limit."""


def wrench_spec(mode: str) -> dict:
    """Error model of the force estimate. The real arm estimates worse in its impedance mode."""
    m, names = load("measured"), ("gain", "noise", "hysteresis", "drift", "delay")
    return {n: m[f"impedance_{n}" if mode == "impedance" else n] for n in names}


class Hand:
    """Poses are of the TCP in base_link; frame = axes of the socket in base_link, z out of the socket."""

    def __init__(self, cell, mode: str = "admittance", seed: int = 0, frame=np.eye(3)):
        self.cell, self.mode, self.spec, self.frame = cell, mode, load("control"), np.asarray(frame, float)
        cell.drive(MODES[mode].drive)
        self.q = cell.target[0, cell.arm_ids].cpu().numpy().astype(float)
        self.control = MODES[mode](cell.arm, self.spec | {"armature": cell.r["arm_armature"]}, DT, self.frame)
        self.control.start(self.q)
        self.estimator = WrenchEstimator(cell.arm, wrench_spec(mode), DT, cell.r["arm_armature"], seed)
        self.goal, self.load = cell.arm.tcp(self.q), np.zeros(3)
        self.state, self.speed = cell.arm_state(), np.zeros(7)
        self.clean, self.wrench, self.untared, self.tared = np.zeros(6), np.zeros(6), np.zeros(6), False
        self.rows, self.highest = [], 0.0
        self.enter("approach")

    def enter(self, phase: str) -> np.ndarray:
        """Take the stiffness and force limit of a phase. Returns the pose that is commanded now; go on from there."""
        self.phase, self.rule = phase, self.spec["phases"][phase]
        self.goal = self.control.anchor(self.goal)
        return self.goal.copy()

    def tcp(self) -> np.ndarray:
        """Reached TCP pose, from the measured joint angles."""
        return self.cell.arm.tcp(self.state[0])

    def force(self) -> np.ndarray:
        """Estimated force of the surroundings on the hand in the socket frame [N], with the errors of the real arm."""
        return self.frame.T @ self.wrench[:3]

    def tare(self):
        """Zero the force estimate. Only without contact."""
        self.untared, self.tared = self.wrench.copy(), True
        self.estimator.tare(self.state, self.cell.opening())
        self.clean, self.wrench = self.estimator(self.state, self.cell.opening())

    def look(self):
        """Read the arm and its force estimate as if the hand had been at rest here for a while."""
        self.state, self.speed = self.cell.arm_state(), self.cell.speeds()
        for _ in range(self.estimator.late.maxlen):
            self.clean, self.wrench = self.estimator(self.state, self.cell.opening())

    def tick(self, goal: np.ndarray, load=(0.0, 0.0, 0.0)):
        """One control step towards a pose. load = wanted force of the surroundings on the hand in the socket frame [N]."""
        self.load = np.array(load, float)
        if self.tared:
            goal = guard(goal, self.goal, self.force(), self.rule["limit"], self.frame)
        self.goal = goal
        felt = self.wrench if self.tared else np.zeros(6)  # without a zero the estimate is off by some newtons
        out = self.control(goal, self.rule["stiffness"], self.load, felt, (self.state[0], self.speed))
        if self.control.drive:
            self.cell.aim(out)
            self.q = np.array(out)
        else:
            self.cell.twist(out)
        self.cell.step()
        self.state, self.speed = self.cell.arm_state(), self.cell.speeds()
        self.clean, self.wrench = self.estimator(self.state, self.cell.opening())
        self._write()
        self.highest = max(np.linalg.norm(self.wrench[:3]), np.linalg.norm((self.wrench + self.untared)[:3]) if self.tared else 0.0)
        if self.tared and self.highest > self.spec["stop_force"]:  # also before taring: a wrong zero must not hide a high force
            raise ForceStop(f"{self.highest:.0f} N in phase {self.phase}")

    def _write(self):
        s = self.cell.plug_state()
        self.rows.append(dict(t=s.t, phase=self.phase, q_command=self.q.copy(), q=self.state[0].copy(), torque=self.state[1].copy(),
                              goal=self.goal[:3, 3].copy(), tcp=self.tcp()[:3, 3], load=self.load.copy(), wrench=self.wrench.copy(),
                              wrench_clean=self.clean.copy(), plug_force=self.cell.load_on_hand(), depth=s.depth, lateral=s.lateral, tilt=s.tilt,
                              push=s.push, shift=s.shift, turn=s.turn, in_hand=s.in_hand, offset=self.cell.offset()))

    def trace(self) -> dict:
        """All control steps so far as arrays."""
        return {k: np.array([r[k] for r in self.rows]) for k in self.rows[0]}
