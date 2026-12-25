"""Three ways to bring the hand to a pose: position, admittance, impedance. SI units; poses are of the TCP in base_link.

The socket frame gives the directions of stiffness and force (z out of the socket). `load` is the force that the surroundings should put on the
hand in that frame: +5 along z means the hand presses with 5 N into the socket.
"""
import numpy as np
from scipy.spatial.transform import Rotation


def guard(goal: np.ndarray, before: np.ndarray, force, limit: float, frame=np.eye(3)) -> np.ndarray:
    """The goal without the part that presses deeper on an axis of the socket frame whose force is over the limit [N]. Way out and sideways stay free."""
    step = frame.T @ (goal[:3, 3] - before[:3, 3])
    step[(np.abs(force) > limit) & (step * np.asarray(force) < 0)] = 0
    out = goal.copy()
    out[:3, 3] = before[:3, 3] + frame @ step
    return out


class Position:
    """The arm goes where it is told. Forces only come from the arm's own give, about 40 N/mm."""

    name, drive = "position", True

    def __init__(self, arm, spec: dict, dt: float, frame=np.eye(3)):
        self.arm, self.spec, self.dt, self.frame = arm, spec, dt, np.asarray(frame, float)

    def start(self, q):
        self.q = np.array(q, float)

    def anchor(self, goal: np.ndarray) -> np.ndarray:
        """Pose that is commanded right now. As the new goal it changes nothing, so the rules can change without a jump."""
        return self.arm.tcp(self.q)

    def __call__(self, goal: np.ndarray, stiffness, load, wrench, state) -> np.ndarray:
        """Joint angles to send. wrench = estimate in base axes at the TCP; state = measured joint angles, speeds."""
        self.q = self.arm.solve(goal, self.q)
        return self.q


class Admittance(Position):
    """An outer loop on top of position following: measured force in, small shift of the commanded position out.

    M dv/dt + B v + K x = force - load. x is added to the goal; the arm below stays stiff, so its force estimate stays good.
    """

    name = "admittance"

    def start(self, q):
        super().start(q)
        self.x, self.v = np.zeros(3), np.zeros(3)

    def anchor(self, goal):
        self.x, self.v = np.zeros(3), np.zeros(3)
        return super().anchor(goal)

    def __call__(self, goal, stiffness, load, wrench, state):
        k, b = (np.array([s[0], s[0], s[1]], float) for s in (stiffness, self.spec["damping"]))
        m, dt = self.spec["mass"], self.dt
        force = self.frame.T @ wrench[:3] - load
        self.v = (m * self.v + dt * (force - k * self.x)) / (m + dt * b + dt**2 * k)  # implicit, stable for any stiffness
        self.x = self.x + dt * self.v
        shifted = goal.copy()
        shifted[:3, 3] += self.frame @ self.x
        self.q = self.arm.solve(shifted, self.q)
        return self.q


class Impedance(Position):
    """The joint drives are off and the joint torques imitate a spring and a damper between the hand and the goal."""

    name, drive = "impedance", False

    def start(self, q):
        super().start(q)
        self.rest, self.heavy = np.array(q, float), None

    def anchor(self, goal):
        return goal.copy()

    def __call__(self, goal, stiffness, load, wrench, state):
        """Joint torques on top of the weight."""
        q, qd = state
        j, now = self.arm.jacobian(q), self.arm.tcp(q)
        if self.heavy is None:  # mass felt at the hand; the arm hardly moves, so once is enough
            inertia = np.array([self.arm.torque(q, 0.0, e, self.spec["armature"]) - self.arm.torque(q) for e in np.eye(7)]).T
            self.inverse = np.linalg.inv(inertia)
            self.heavy = 1 / np.diag(j @ self.inverse @ j.T)
        turn = np.zeros((6, 6))
        turn[:3, :3] = turn[3:, 3:] = self.frame
        k = np.r_[stiffness[0], stiffness[0], stiffness[1], np.full(3, self.spec["turn_stiffness"])].astype(float)
        d = 2 * np.sqrt(k * self.heavy)
        miss = turn.T @ np.r_[goal[:3, 3] - now[:3, 3], Rotation.from_matrix(goal[:3, :3] @ now[:3, :3].T).as_rotvec()]
        pull = k * miss - d * (turn.T @ (j @ qd)) - np.r_[load, 0, 0, 0]
        ks = self.spec["spare_stiffness"]
        spare = ks * (self.rest - q) - 2 * np.sqrt(ks * self.spec["armature"]) * 2 * qd
        free = np.eye(7) - j.T @ np.linalg.solve(j @ self.inverse @ j.T, j @ self.inverse)  # torques that do not move the hand
        return j.T @ (turn @ pull) + free @ spare


MODES = {c.name: c for c in (Position, Admittance, Impedance)}
