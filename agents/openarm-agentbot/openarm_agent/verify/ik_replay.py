"""CPU replay of the OpenArm Pink IK on Isaac Lab 3.0 (Packing): the offline check before a simulator run.

Same tasks as the simulator's controller (openarm_robot_cfg.OPENARM_IK_ACTION_CFG + the Packing scene's
NullSpacePostureTask): link7 frame tasks (position 8, orientation 2, lm_damping 10, gain 0.5) and a null-space posture
pull toward the scene's arm start posture (cost 0.5, lm_damping 1). Model: the committed 3.0 kinematics URDF
(local_models/openarm_linkerhand/openarm_linkerhand_o6_kinematic.urdf), arm joints only, robot base at (0, 0, 0.24).

Quasi-static drive: one IK solve per env step, q <- clip(q + v * dt, limits); the PD lag of the joints is ignored.
``validate`` compares that against recorded simulator traces before anything is concluded from it.
"""

from __future__ import annotations

import importlib.util
from functools import lru_cache
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pink
import pinocchio as pin
from pink.tasks import FrameTask
from qpsolvers import SolverError
from scipy.spatial.transform import Rotation

from openarm_agent.runtime import quat
from openarm_agent.runtime.action_coord import EEF_OFFSETS
from openarm_agent.workspace import ws_path

SIDES = ("left", "right")
ARM_JOINTS = tuple(f"openarm_{side}_joint{i}" for side in SIDES for i in range(1, 8))
WRISTS = ("openarm_left_link7", "openarm_right_link7")
BASE_POS = np.array([0.0, 0.0, 0.24])
ENV_DT = 1 / 30  # sim dt 1/120 x decimation 4
# packing_scene_0_env_cfg.py arm_init_state (posture target), order = ARM_JOINTS
POSTURE = (0.4749, 0.4637, -0.7727, 2.0969, -0.8301, 0.3207, 0.3850,
           -0.4749, 0.4637, 0.7727, 2.0969, 0.8301, 0.3207, -0.3850)
LIMIT_TOL = 1e-3


def urdf_path() -> Path:
    return ws_path("isaaclab") / "local_models/openarm_linkerhand/openarm_linkerhand_o6_kinematic.urdf"


@lru_cache(maxsize=1)
def _posture_task_class():
    """isaaclab's NullSpacePostureTask, loaded from its file (the package __init__ needs Kit)."""
    path = ws_path("isaaclab") / "source/isaaclab/isaaclab/controllers/pink_ik/null_space_posture_task.py"
    spec = importlib.util.spec_from_file_location("_null_space_posture_task", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module.NullSpacePostureTask


@lru_cache(maxsize=2)
def _model(urdf: str):
    full = pin.buildModelFromUrdf(urdf)
    locked = [i for i, name in enumerate(full.names) if i and name not in ARM_JOINTS]
    reduced = pin.buildReducedModel(full, locked, pin.neutral(full))
    order = [list(reduced.names).index(name) - 1 for name in ARM_JOINTS]  # pink index of each ARM_JOINTS entry
    return reduced, np.array(order)


class ArmIK:
    """Pink IK on the two arms. Joint vectors are in ARM_JOINTS order (left 1-7, right 1-7)."""

    def __init__(self, urdf: str | Path | None = None, posture=POSTURE):
        self.model, self._pink_index = _model(str(urdf or urdf_path()))
        self.data = self.model.createData()
        self.lower = self.model.lowerPositionLimit[self._pink_index]
        self.upper = self.model.upperPositionLimit[self._pink_index]
        q0 = self._to_pink(np.asarray(posture, float))
        self.configuration = pink.Configuration(self.model, self.model.createData(), q0)
        self.frame_tasks = [FrameTask(w, position_cost=8.0, orientation_cost=2.0, lm_damping=10, gain=0.5) for w in WRISTS]
        posture_cls = _posture_task_class()
        cfg = SimpleNamespace(cost=0.5, gain=1.0, lm_damping=1, controlled_frames=list(WRISTS),
                              controlled_joints=list(ARM_JOINTS))  # pink_task_cfg.NullSpacePostureTaskCfg defaults
        self.posture = posture_cls(cfg)
        self.posture.set_target(q0)
        self.solve_failures = 0
        self._wrist_ids = [self.model.getFrameId(w) for w in WRISTS]
        self._q = np.asarray(posture, float).copy()

    # --------------------------------------------------------------- conversions
    def _to_pink(self, q_arm):
        q = pin.neutral(self.model)
        q[self._pink_index] = q_arm
        return q

    def _from_pink(self, q):
        return np.asarray(q)[self._pink_index]

    @staticmethod
    def wrist_target(action, side: str) -> pin.SE3:
        """Action pose (world, adjusted by action_coord: already the link7 target) -> base-frame SE3."""
        pose = np.asarray(action[0:7] if side == "left" else action[7:14], float)
        return pin.SE3(quat.to_rotation(pose[3:7]).as_matrix(), pose[:3] - BASE_POS)

    def fk(self, q_arm) -> dict:
        """World pose of each link7 and of each EEF (link7 rotated back by the action_coord offset)."""
        q = self._to_pink(q_arm)
        pin.framesForwardKinematics(self.model, self.data, q)
        out = {}
        for side, fid in zip(SIDES, self._wrist_ids):
            m = self.data.oMf[fid]
            pos = m.translation + BASE_POS
            r_wrist = Rotation.from_matrix(m.rotation)
            offset = quat.to_rotation(EEF_OFFSETS[quat.SIM_QUAT_ORDER][side])
            out[f"{side}_link7_pos"], out[f"{side}_link7_quat"] = pos, quat.from_rotation(r_wrist)
            out[f"{side}_eef_pos"], out[f"{side}_eef_quat"] = pos, quat.from_rotation(r_wrist * offset.inv())
        return out

    # --------------------------------------------------------------- stepping
    def reset(self, q_arm):
        self._q = np.clip(np.asarray(q_arm, float), self.lower, self.upper)
        return self._q.copy()

    def step(self, action, dt: float = ENV_DT) -> np.ndarray:
        for task, side in zip(self.frame_tasks, SIDES):
            task.set_target(self.wrist_target(action, side))
        self.configuration.update(self._to_pink(self._q))
        try:
            v = pink.solve_ik(self.configuration, [*self.frame_tasks, self.posture], dt, solver="daqp", safety_break=False)
        except (AssertionError, SolverError):
            self.solve_failures += 1
            return self._q.copy()
        self._q = np.clip(self._q + self._from_pink(v) * dt, self.lower, self.upper)
        return self._q.copy()

    def replay(self, actions, q0) -> np.ndarray:
        """Joint trajectory (T, 14) for a sequence of env actions, starting from q0."""
        self.reset(q0)
        return np.array([self.step(a) for a in actions])

    def at_limit(self, q_arm) -> list[str]:
        q = np.asarray(q_arm)
        hit = np.minimum(q - self.lower, self.upper - q) <= LIMIT_TOL
        return [ARM_JOINTS[i] for i in np.flatnonzero(hit)]
