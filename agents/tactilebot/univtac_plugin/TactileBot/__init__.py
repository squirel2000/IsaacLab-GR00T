"""UniVTAC policy plugin: wraps policy.ACT and applies tactilebot stress conditions.

Selected with `policy_name: TactileBot` in a deploy YAML; `tb_condition` picks C0..C4.
"""
import importlib
import sys
from pathlib import Path

import numpy as np
import torch

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "harness"))
import perturb  # noqa: E402

from .._base_policy import BasePolicy  # noqa: E402

VISUAL_CAMERAS = ("head", "wrist")


def _patch_object_noise(task_name, extra_xyz, extra_euler):
    from envs._base_task import BaseTask
    task_cls = importlib.import_module(f"envs.{task_name}").Task
    perturb.install_reset_scoped_noise(BaseTask, task_cls, extra_xyz, extra_euler)


class Policy(BasePolicy):
    def __init__(self, args):
        self.condition = args.get("tb_condition", "C0")
        self.params = perturb.CONDITIONS[self.condition]
        ok, why = perturb.condition_support(self.condition, args["task_name"])
        if not ok:
            raise RuntimeError(f"condition {self.condition} unsupported: {why}")
        if "extra_xyz" in self.params:
            _patch_object_noise(args["task_name"], self.params["extra_xyz"], self.params["extra_euler"])
        self.inner = importlib.import_module("policy.ACT").Policy(args)
        self.model = self.inner.model
        self.buffers = {c: perturb.LatencyBuffer(self.params.get("latency_steps", 0))
                        for c in VISUAL_CAMERAS}
        print(f"[TactileBot] condition={self.condition} params={self.params}", flush=True)

    def _perturb_image(self, cam, img):
        arr = img.detach().cpu().numpy() if isinstance(img, torch.Tensor) else np.asarray(img)
        if "occlude_box" in self.params:
            arr = perturb.occlude(arr, self.params["occlude_box"])
        if "downscale" in self.params:
            arr = perturb.degrade(arr, self.params["downscale"])
        if self.params.get("latency_steps", 0):
            arr = self.buffers[cam].push(arr)
        if isinstance(img, torch.Tensor):
            return torch.as_tensor(arr, dtype=img.dtype, device=img.device)
        return arr

    def eval(self, task, observation):
        if any(k in self.params for k in ("occlude_box", "downscale", "latency_steps")):
            cams = observation.get("observation", {})
            for cam in VISUAL_CAMERAS:
                if cam in cams and "rgb" in cams[cam]:
                    cams[cam]["rgb"] = self._perturb_image(cam, cams[cam]["rgb"])
        return self.inner.eval(task, observation)

    def reset(self):
        for b in self.buffers.values():
            b.reset()
        self.inner.reset()

    def close(self):
        if hasattr(self.inner, "close"):
            self.inner.close()
