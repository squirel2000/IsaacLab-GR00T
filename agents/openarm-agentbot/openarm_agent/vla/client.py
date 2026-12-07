"""Phase 3: let the FluxVLA GR00T N1.7 pour-water policy drive part of an episode in the skill (Pink IK) env.

The policy was trained and evaluated with joint-position actions (env built with /current_env/use_joint_space),
while the skills and the collector play EEF targets through the Pink IK action term. Both terms of
Isaac-Pour-Water-OpenArm-DexHand-v0 take 26 numbers per step (IK: 2 x 7 EEF + 12 fingers; joint: 14 arm + 12
fingers), so during a VLA segment the env's "arm_action_cfg" term is swapped for a JointPositionAction term
built on the same robot, and swapped back afterwards. The policy then sees exactly the control it was trained
with and the skills keep the collector's IK path.

Per step this mirrors agents/evalbot/harness/gr00t_infer_agent.py (the 90/100 FluxVLA E1b eval): head/wrist_L/
wrist_R RGB as-is (640x480, so run with --head_camera sim640), 26-dim robot_joint_pos as state, one request per
40-step chunk, every step of the chunk executed, EMA alpha 0.3 warm-started from the current joint pose.

The evalbot harness modules are loaded by file path: both it and gr00t_script ship a top-level package named
"utils".
"""

import importlib.util
import os
import time
from pathlib import Path
from types import SimpleNamespace
from typing import Callable

import numpy as np
import torch

from openarm_agent.workspace import ws_path

HARNESS_UTILS = (Path(os.environ["OPENARM_EVALBOT_HARNESS"]) if os.environ.get("OPENARM_EVALBOT_HARNESS") else ws_path("eval_harness")) / "utils"
POUR_WATER_PROMPT = "take the mug on the mug mat, and pour water from the bottle into the mug."
CAMERA_OBS = {"video.camera_head": "rgb_image", "video.camera_wrist_L": "wrist_L_image",
              "video.camera_wrist_R": "wrist_R_image"}
ARM_TERM = "arm_action_cfg"
EMA_ALPHA = 0.3
# Action-order joint name prefixes of each side (arm joints openarm_<side>_joint*, O6 fingers L_*/R_*).
SIDE_PREFIXES = {"left": ("openarm_left", "L_"), "right": ("openarm_right", "R_")}


def side_indices(action_joint_names, side: str) -> list[int]:
    """Indices of one side's arm and finger joints in the 26-dim joint action."""
    return [i for i, name in enumerate(action_joint_names) if name.startswith(SIDE_PREFIXES[side])]


def load_harness_module(name: str):
    spec = importlib.util.spec_from_file_location(f"evalbot_{name}", HARNESS_UTILS / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class JointActionSwap:
    """Context manager: the env's arm action term is a joint-position term inside, the original outside."""

    def __init__(self, env, joint_term):
        self.terms = env.action_manager._terms
        self.joint_term = joint_term
        self.original = None

    def __enter__(self):
        self.original = self.terms[ARM_TERM]
        if self.original.action_dim != self.joint_term.action_dim:
            raise RuntimeError(f"action dims differ: {self.original.action_dim} vs {self.joint_term.action_dim}")
        self.terms[ARM_TERM] = self.joint_term
        return self

    def __exit__(self, *exc):
        self.terms[ARM_TERM] = self.original
        return False


class VlaPolicy:
    """One FluxVLA policy-server connection plus the joint-space plumbing to step the env with its chunks."""

    def __init__(self, env, host: str = "127.0.0.1", port: int = 3333, prompt: str = POUR_WATER_PROMPT,
                 alpha: float = EMA_ALPHA, client=None, mapper=None, joint_term=None):
        self.env = env
        self.prompt = prompt
        if joint_term is None or mapper is None:
            from isaaclab_tasks.manager_based.manipulation.playground_openarm.dexhand_bimanual.config.openarm_robot_cfg import (
                OPENARM_JOINT_ACTION_CFG,
            )
            cfg = OPENARM_JOINT_ACTION_CFG.copy()
            joint_term = joint_term or cfg.class_type(cfg, env)
            mapper = mapper or load_harness_module("joint_mapper").JointMapper(
                SimpleNamespace(actions=SimpleNamespace(arm_action_cfg=cfg)), env.scene.articulations["robot"])
        self.joint_term = joint_term
        self.mapper = mapper
        if client is None:
            adapter = load_harness_module("fluxvla_client_adapter")
            client = adapter.FluxVLAClientAdapter(host, port, task_description=prompt)
        self.client = client
        self.filter = load_harness_module("filter").LowPassFilter(alpha=alpha)

    @staticmethod
    def joint_pos(obs) -> np.ndarray:
        return obs["robot_obs"]["robot_joint_pos"][0].cpu().numpy().astype(np.float64)

    def request(self, obs) -> dict:
        robot = obs["robot_obs"]
        gr00t_obs = {key: robot[obs_key].cpu().numpy() for key, obs_key in CAMERA_OBS.items()}
        gr00t_obs.update(self.mapper.map_isaac_obs_to_gr00t_state(self.joint_pos(obs)))
        gr00t_obs["annotation.human.task_description"] = [self.prompt]
        return gr00t_obs

    def act(self, backend, max_steps: int, until: Callable | None = None, warm_start: bool = True,
            on_step: Callable | None = None, hold_side: str | None = None) -> dict:
        """Run policy chunks until `until(backend)` is true after a step, or max_steps env steps.

        warm_start seeds the EMA with the current joint pose (E1b), so the first command does not jump.
        on_step(backend) runs after every env step (RoboAPI records the episode video there).
        hold_side ("left"/"right") keeps that arm and hand at their joint pose from the segment start: the policy
        drives both arms on the whole-task schedule, and in P3.4 its right arm knocked the bottle over (seeds 6, 15)
        or reached for it (seed 9) while the left hand was still handling the mug.
        Returns steps, chunks, why it stopped and the mean server round trip.
        """
        start = self.mapper.current_joint_pos_action_order(self.joint_pos(backend.obs))
        if warm_start:
            self.filter.reset(init=start)
        held = side_indices(self.mapper.isaacsim_env_action_joint_names, hold_side) if hold_side else []
        hold_values = torch.as_tensor(np.asarray(start, dtype=np.float32).reshape(-1)[held])
        steps, chunks, latency, stopped = 0, 0, [], "max_steps"
        with JointActionSwap(self.env, self.joint_term):
            while steps < max_steps and stopped == "max_steps":
                t0 = time.monotonic()
                action = self.client.get_action(self.request(backend.obs))
                latency.append(time.monotonic() - t0)
                chunk = np.asarray(self.mapper.map_gr00t_action_to_isaac_action(action), dtype=np.float32)
                chunk = torch.as_tensor(chunk[:, None, :])
                chunk = self.filter.filter(chunk)
                if held:
                    chunk[..., held] = hold_values.to(chunk.dtype)
                chunks += 1
                for row in chunk:
                    backend.obs, _, terminated, truncated, _ = self.env.step(row.to(self.env.device).repeat(self.env.num_envs, 1))
                    steps += 1
                    if on_step is not None:
                        on_step(backend)
                    if until is not None and until(backend):
                        stopped = "until"
                        break
                    if bool(terminated.any()) or bool(truncated.any()):
                        stopped = "env_done"
                        break
                    if steps >= max_steps:
                        break
        return {"steps": steps, "chunks": chunks, "stopped": stopped,
                "server_ms_mean": float(np.mean(latency) * 1000) if latency else None}
