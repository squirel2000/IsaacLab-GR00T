"""DM0.5 (Dexmal OpenDM) policy client.

DM0.5 serves POST /v1/infer over HTTP with base64 images, while GR00T and
RLDX-1 speak ZeroMQ — so this is a transport adapter, not a new harness. The
rollout loop only ever sees get_action(obs).

Image keys must be contiguous 1-based strings mapping IN ORDER to the service's
--inference-config.image-prompts. A silent mismatch there would feed the wrist
view where the model expects the head view, so it is checked and raised.

Images are encoded with cv2, not Pillow: episode_data_saver.py and
pegasus_deploy.py's REQUIRED_PY_PACKAGES already depend on cv2 being present
on both the local and Pegasus boxes, while Pillow is not a declared
dependency anywhere in this harness. cv2.imencode also wants BGR, while the
rollout loop's obs frames are RGB, so the cvtColor below is load-bearing, not
decorative.
"""
from __future__ import annotations

import base64
from typing import Any, Callable, Sequence

import cv2
import numpy as np

DEFAULT_IMAGE_PROMPTS = ("Head", "Left wrist", "Right wrist")
# rollout-loop obs keys, in the same order as DEFAULT_IMAGE_PROMPTS.
# "video.camera_head", not bare "video.camera": gr00t_infer_agent.py's own obs-building
# (main(), ~line 341) only emits bare "video.camera" for the single-camera N1.5
# backward-compat case (pov_list == ["head"]); for any multi-camera pov_list -- which is
# every DM0.5 run in this project, always 3 cameras -- it emits "video.camera_head"
# instead. Found by running the real harness end-to-end for the first time: the client
# raised "camera/image prompt count mismatch: rollout supplied 2 cameras" because bare
# "video.camera" was never present in a 3-camera obs dict, silently dropping the head
# camera rather than erroring at the point the mismatch actually originates.
OBS_CAMERA_KEYS = ("video.camera_head", "video.camera_wrist_L", "video.camera_wrist_R")
DEFAULT_ACTION_SPLIT = (("left_arm", 7), ("right_arm", 7), ("left_hand", 6), ("right_hand", 6))
STATE_ORDER = ("state.left_arm", "state.right_arm", "state.left_hand", "state.right_hand")


def _b64(img: np.ndarray) -> str:
    if img.ndim == 4:
        img = img[0]
    bgr = cv2.cvtColor(img.astype(np.uint8), cv2.COLOR_RGB2BGR)
    ok, buf = cv2.imencode(".jpg", bgr, [cv2.IMWRITE_JPEG_QUALITY, 95])
    if not ok:
        raise ValueError("cv2.imencode failed to encode observation frame as JPEG")
    return base64.b64encode(buf.tobytes()).decode("ascii")


class Dm05ClientAdapter:
    def __init__(
        self,
        host: str,
        port: int,
        image_prompts: Sequence[str] = DEFAULT_IMAGE_PROMPTS,
        action_split: Sequence[tuple[str, int]] = DEFAULT_ACTION_SPLIT,
        robot_type: str | None = None,
        speed: str = "0.5",
        history_frames: int = 5,   # matches the server default in run_eval.py; 0 disables history
        timeout_s: float = 60.0,
        _post: Callable[..., Any] | None = None,
    ) -> None:
        self._url = f"http://{host}:{port}/v1/infer"
        self._prompts = tuple(image_prompts)
        self._split = tuple(action_split)
        self._robot_type = robot_type
        self._speed = speed
        self._history_frames = int(history_frames)
        self._timeout = timeout_s
        self._history: list[str] = []
        # Server-reported latency for the most recent get_action() call, in ms. None
        # before the first call and whenever the response carries no metadata.latency_ms
        # (e.g. an older server build). This is dm05_exp.py's own server-side timer,
        # which starts before _prepare_input (base64 decode, image conversion, resize)
        # and stops after prediction -- so it covers preprocessing, inference and
        # denormalisation, but not HTTP transport or wire time (those are only in the
        # harness's own wall-clock get_action_time). Read back via getattr() so
        # gr00t/starvla/rldx clients (which have no such attribute) are unaffected.
        self.last_latency_ms: float | None = None
        if _post is not None:
            self._post = _post
        else:
            import requests
            self._post = requests.post

    def reset(self) -> None:
        self._history.clear()

    def get_action(self, obs: dict[str, Any]) -> dict[str, np.ndarray]:
        present = [k for k in OBS_CAMERA_KEYS if k in obs]
        if len(present) != len(self._prompts):
            raise ValueError(
                f"camera/image prompt count mismatch: rollout supplied {len(present)} "
                f"cameras {present} but the service was configured with "
                f"{len(self._prompts)} image prompts {list(self._prompts)}"
            )
        images = {str(i + 1): _b64(obs[k]) for i, k in enumerate(present)}

        state: list[float] = []
        for key in STATE_ORDER:
            state.extend(np.asarray(obs[key]).reshape(-1).astype(float).tolist())

        prompt = obs.get("annotation.human.task_description", [""])
        prompt = prompt[0] if isinstance(prompt, (list, tuple)) else str(prompt)

        observation: dict[str, Any] = {
            "prompt": prompt,
            "state": state,
            "images": images,
            "speed": self._speed,
        }
        if self._robot_type:
            observation["robot_type"] = self._robot_type
        if self._history_frames:
            observation["history_images"] = self._history[-self._history_frames:]

        r = self._post(self._url, json={"observation": observation}, timeout=self._timeout)
        r.raise_for_status()
        payload = r.json()
        self.last_latency_ms = (payload.get("metadata") or {}).get("latency_ms")

        if self._history_frames:
            self._history.append(images["1"])
            del self._history[: max(0, len(self._history) - self._history_frames)]

        chunk = np.asarray(payload["actions"], dtype=np.float64)   # (horizon, 26)
        out: dict[str, np.ndarray] = {}
        off = 0
        for name, width in self._split:
            out[f"action.{name}"] = chunk[:, off: off + width]
            off += width
        if off != chunk.shape[1]:
            raise ValueError(f"action_split covers {off} dims but the service returned {chunk.shape[1]}")
        return out
