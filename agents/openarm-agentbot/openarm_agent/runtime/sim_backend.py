"""Isaac Sim backend for RoboAPI. Import only after AppLauncher has started the app.

Not covered by the offline tests; exercised by the GUI runs of runtime/runner.py.
"""

from typing import Callable

import numpy as np
import torch

from openarm_agent.runtime import quat

STABILIZATION_STEPS = 30  # same as data_collect_agent.py
HEAD_CAMERAS = ("zed_left_cam", "zed_right_cam")
PERCEPTION_OBJECTS = ("mug", "mug_mat", "bottle")  # Pour-Water; other tasks pass their own


def _np(tensor) -> np.ndarray:
    """torch tensor or Isaac Lab 3.0 ProxyArray (.torch) -> numpy."""
    return getattr(tensor, "torch", tensor).detach().cpu().numpy()


class IsaacSimBackend:
    def __init__(self, env, device: str, idle_action: np.ndarray | None = None, task_done_fn: Callable | None = None,
                 perception_objects: tuple = PERCEPTION_OBJECTS):
        self.env = env
        self.perception_objects = tuple(perception_objects)
        self.device = device
        self.obs = None
        self.idle_action = idle_action
        self.task_done_fn = task_done_fn
        self.debug_pick_trace = None
        self.recorder = None
        self.observers = []  # objects with on_step(obs, action), e.g. runtime.trace.EpisodeTrace

    def reset(self, seed=None):
        if seed is not None:
            torch.manual_seed(int(seed))
            np.random.seed(int(seed))
        self.obs, _ = self.env.reset(seed=None if seed is None else int(seed))
        if self.idle_action is not None:
            for _ in range(STABILIZATION_STEPS):
                self.step(self.idle_action)
        return self.obs

    def step(self, action: np.ndarray):
        """action is already adjusted (adjust_action_coord) by RoboAPI."""
        actions = torch.tensor(action, dtype=torch.float, device=self.device).repeat(self.env.num_envs, 1)
        self.obs, _, _, _, _ = self.env.step(actions)
        if self.recorder is not None:
            self.recorder.sample(self.obs)
        for observer in self.observers:
            observer.on_step(self.obs, action)
        if self.debug_pick_trace is not None:
            self.debug_pick_trace.sample(action=action)
        return self.obs

    def subtask_terms(self) -> dict:
        terms = self.env.obs_buf.get("subtask_terms", {}) if hasattr(self.env, "obs_buf") else {}
        return {name: bool(value[0].item()) for name, value in terms.items()}

    def task_done(self) -> bool:
        if self.task_done_fn is None:
            return False
        return bool(self.task_done_fn(self.env)[0].item())

    def image(self, key: str) -> np.ndarray:
        return self.obs["robot_obs"][key].squeeze(0).cpu().numpy()

    def head_rig_correction(self):
        """Rigid transform from the USD pose of the zed_camera body to its physics pose: (R_corr, p_usd, p_phys).

        Camera.data.pos_w comes from USD (XformPrimView). The head camera is a kinematic rigid body whose reset
        randomization (+-5 mm, +-1 deg) is written to physics, so the USD pose can be stale. Without this the
        estimates carry a ~12 mm common-mode error.
        """
        import omni.usd
        from pxr import Usd, UsdGeom
        from scipy.spatial.transform import Rotation

        rig = self.env.scene["zed_camera"]
        root_path = rig.cfg.prim_path.replace("{ENV_REGEX_NS}", "/World/envs/env_.*").replace("env_.*", "env_0")
        stage = omni.usd.get_context().get_stage()
        m = UsdGeom.Xformable(stage.GetPrimAtPath(root_path)).ComputeLocalToWorldTransform(Usd.TimeCode.Default())
        m = m.RemoveScaleShear()
        p_usd = np.array(m.ExtractTranslation(), dtype=float)
        q = m.ExtractRotationQuat()
        r_usd = Rotation.from_quat([*q.GetImaginary(), q.GetReal()])  # Gf quaternion: explicit parts, order-free
        p_phys = _np(rig.data.root_pos_w)[0].astype(float)
        r_phys = quat.to_rotation(_np(rig.data.root_quat_w)[0])
        return r_phys * r_usd.inv(), p_usd, p_phys

    def capture_perception(self) -> dict:
        """Head stereo RGB-D + intrinsics/extrinsics + ground-truth object poses, all in world frame.

        Saved with each episode so SAM3 + depth pose estimation can be scored offline against ground truth.
        <side>_pos_w / <side>_quat_w_ros are the physics-corrected camera pose; *_usd keep Isaac Lab's reported one.
        """
        from scipy.spatial.transform import Rotation

        r_corr, p_usd, p_phys = self.head_rig_correction()
        out = {"env_origin": _np(self.env.scene.env_origins)[0]}
        for name in HEAD_CAMERAS:
            cam = self.env.scene[name]
            prefix = "left" if "left" in name else "right"
            out[f"{prefix}_rgb"] = _np(cam.data.output["rgb"])[0][..., :3].astype(np.uint8)
            out[f"{prefix}_depth"] = _np(cam.data.output["distance_to_image_plane"])[0].squeeze(-1).astype(np.float32)
            out[f"{prefix}_K"] = _np(cam.data.intrinsic_matrices)[0]
            pos_usd = _np(cam.data.pos_w)[0].astype(float)
            quat_usd = _np(cam.data.quat_w_ros)[0].astype(float)
            out[f"{prefix}_pos_w_usd"] = pos_usd
            out[f"{prefix}_quat_w_ros_usd"] = quat_usd
            out[f"{prefix}_pos_w"] = r_corr.apply(pos_usd - p_usd) + p_phys
            out[f"{prefix}_quat_w_ros"] = quat.from_rotation(r_corr * quat.to_rotation(quat_usd))
        for name in self.perception_objects:
            obj = self.env.scene[name]
            out[f"gt_{name}_pos_w"] = _np(obj.data.root_pos_w)[0]
            out[f"gt_{name}_quat_w"] = _np(obj.data.root_quat_w)[0]
        return out
