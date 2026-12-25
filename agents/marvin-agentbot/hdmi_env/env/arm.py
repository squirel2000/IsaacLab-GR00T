"""Kinematics and gravity torques of one arm with its gripper, read from the robot USD. SI units, base_link frame."""
import numpy as np
from pxr import Usd, UsdPhysics
from scipy.spatial.transform import Rotation

AXES = dict(zip("XYZ", np.eye(3)))
G = 9.81


def _pose(p, q) -> np.ndarray:
    m = np.eye(4)
    m[:3, :3] = Rotation.from_quat([*q.GetImaginary(), q.GetReal()]).as_matrix()
    m[:3, 3] = p
    return m


class Arm:
    def __init__(self, usd, side: str):
        stage = Usd.Stage.Open(str(usd))
        self.side, self.names = side, [f"tianji_{side}_joint{i}" for i in range(1, 8)]
        self._joints, self._mass = {}, {}
        limits = {}
        for p in stage.Traverse():
            if p.IsA(UsdPhysics.Joint):
                j = UsdPhysics.Joint(p)
                parent, child = j.GetBody0Rel().GetTargets(), j.GetBody1Rel().GetTargets()
                if not child or child[0].name in self._joints:  # the first joint of a body is its tree joint
                    continue
                before = _pose(j.GetLocalPos0Attr().Get(), j.GetLocalRot0Attr().Get())
                after = np.linalg.inv(_pose(j.GetLocalPos1Attr().Get(), j.GetLocalRot1Attr().Get()))
                axis = AXES.get(p.GetAttribute("physics:axis").Get() or "")
                self._joints[child[0].name] = (parent[0].name if parent else None, p.GetName(), p.GetTypeName(), before, after, axis)
                limits[p.GetName()] = [p.GetAttribute(f"physics:{k}Limit").Get() for k in ("lower", "upper")]
            if p.HasAPI(UsdPhysics.MassAPI):
                m = UsdPhysics.MassAPI(p)
                com = np.array(m.GetCenterOfMassAttr().Get(), float)
                self._mass[p.GetName()] = (m.GetMassAttr().Get() or 0.0, com if np.isfinite(com).all() else np.zeros(3))
        self.limits = np.radians([limits[n] for n in self.names])
        self._chain = {}
        self.carried = [b for b in self._joints if self._above(b)]  # bodies moved by this arm

    def _above(self, body) -> list:
        """Joints of the arm between the base and this body."""
        if body not in self._chain:
            parent, name, *_ = self._joints.get(body, (None, None))
            up = self._above(parent) if parent and parent != "base_link" else []
            self._chain[body] = up + [name] if name in self.names else up
        return self._chain[body]

    def frame(self, body: str, q, opening: float = 0.0) -> np.ndarray:
        """Pose of a body in base_link. opening = distance of one finger from gel contact."""
        if body == "base_link":
            return np.eye(4)
        parent, name, kind, before, after, axis = self._joints[body]
        return self.frame(parent, q, opening) @ before @ self._move(name, kind, axis, q, opening) @ after

    def _move(self, name, kind, axis, q, opening) -> np.ndarray:
        move = np.eye(4)
        if name in self.names:
            a = q[self.names.index(name)]
            k = np.array([[0, -axis[2], axis[1]], [axis[2], 0, -axis[0]], [-axis[1], axis[0], 0]])
            move[:3, :3] += np.sin(a) * k + (1 - np.cos(a)) * k @ k
        elif "Prismatic" in kind:
            move[:3, 3] = opening * axis
        return move

    def tcp(self, q) -> np.ndarray:
        return self.frame(f"{self.side}_gripper_tcp", q)

    def _all(self, q, opening: float = 0.0) -> tuple[dict, list]:
        """Poses of all bodies of this arm, and axis and one point of every arm joint."""
        poses, lines = {"base_link": np.eye(4)}, []

        def pose(body):
            if body not in poses:
                parent, name, kind, before, after, axis = self._joints[body]
                t = pose(parent) @ before
                if name in self.names:
                    lines.append((t[:3, :3] @ axis, t[:3, 3]))
                poses[body] = t @ self._move(name, kind, axis, q, opening) @ after
            return poses[body]

        for body in self.carried:
            pose(body)
        return poses, lines

    def jacobian(self, q) -> np.ndarray:
        """6 x 7, force rows first, at the TCP."""
        poses, lines = self._all(q)
        p = poses[f"{self.side}_gripper_tcp"][:3, 3]
        return np.array([np.r_[np.cross(a, p - o), a] for a, o in lines]).T

    def torque(self, q, opening: float = 0.0, qdd=None, armature: float = 0.0) -> np.ndarray:
        """Joint torques that hold the arm still, or that give it the joint accelerations qdd (slow motion, links as point masses)."""
        poses, lines = self._all(q, opening)
        qdd = np.zeros(7) if qdd is None else np.asarray(qdd)
        axes, points = np.array([a for a, _ in lines]), np.array([o for _, o in lines])
        tau = armature * qdd
        for body in self.carried:
            mass, com = self._mass[body]
            if mass:
                n = len(self._above(body))
                arm = np.cross(axes[:n], (poses[body] @ np.r_[com, 1.0])[:3] - points[:n])  # speed of the mass per joint speed
                tau[:n] += mass * arm @ (qdd[:n] @ arm + (0, 0, G))
        return tau

    def solve(self, target: np.ndarray, seed, tol: float = 1e-6) -> np.ndarray:
        """Joint angles for a TCP pose, close to the seed."""
        q = np.array(seed, float)
        for _ in range(200):
            now = self.tcp(q)
            turn = Rotation.from_matrix(target[:3, :3] @ now[:3, :3].T).as_rotvec()
            error = np.r_[target[:3, 3] - now[:3, 3], turn]
            if np.abs(error).max() < tol:
                if (q < self.limits[:, 0]).any() or (q > self.limits[:, 1]).any():
                    break
                return q
            step = np.linalg.pinv(self.jacobian(q), rcond=1e-4) @ error
            q += step * min(1.0, 0.2 / max(np.abs(step).max(), 1e-9))
        raise ValueError(f"no joint angles for TCP {target[:3, 3].round(4)}")
