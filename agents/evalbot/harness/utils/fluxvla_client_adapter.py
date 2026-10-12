"""FluxVLA policy client (ZeroMQ REQ + msgpack).

FluxVLA's own server (fluxvla/engines/runners/serving/zmq_server.py, pinned 3fe5d10)
takes {"endpoint": "predict_action", "data": {"obs_data": bytes, "unnorm_key": str}},
where obs_data is msgpack of {img_key: HWC uint8, "qpos": float32[26],
"task_description": str}, runs the config's inference transforms, and replies with an
already-denormalized npy action chunk, or {"error": str}. The encoding below mirrors
serializers.ObsSerializer.to_bytes, so evalbot needs only pyzmq + msgpack, not the
FluxVLA env. Images are sent raw via np.save (as `{"__ndarray__": True, "data": npy}`,
decoded server-side by decode_array), matching upstream behaviour for any key not in
its JPEG_KEYS set -- our camera_* keys are not in that set, so the server never JPEGs
them and channel order is preserved exactly as the rollout produced it.
"""
from __future__ import annotations

import io
import time
from typing import Any, Callable, Sequence

import msgpack
import numpy as np

DEFAULT_IMG_KEY_MAP = (("video.camera_head", "camera_head"),
                       ("video.camera_wrist_L", "camera_wrist_L"),
                       ("video.camera_wrist_R", "camera_wrist_R"))
DEFAULT_ACTION_SPLIT = (("left_arm", 7), ("right_arm", 7), ("left_hand", 6), ("right_hand", 6))
STATE_ORDER = ("state.left_arm", "state.right_arm", "state.left_hand", "state.right_hand")


def _npy(a: np.ndarray) -> bytes:
    buf = io.BytesIO()
    np.save(buf, a, allow_pickle=False)
    return buf.getvalue()


def encode_obs(obs: dict[str, Any]) -> bytes:
    enc: dict[str, Any] = {}
    for k, v in obs.items():
        if isinstance(v, np.ndarray):
            enc[k] = {"__ndarray__": True, "data": _npy(v)}
        elif isinstance(v, str):
            enc[k] = v
        else:
            raise TypeError(f"cannot encode observation key {k!r} of type {type(v).__name__}")
    return msgpack.packb(enc)


class ZmqTransport:
    """REQ socket that survives a lost reply: on timeout the socket is rebuilt, because a
    REQ socket that sent without receiving refuses every further send."""

    def __init__(self, host: str, port: int):
        import zmq
        self._zmq = zmq
        self._ctx = zmq.Context.instance()
        self._addr = f"tcp://{host}:{port}"
        self._sock = None
        self._open()

    def _open(self) -> None:
        self._sock = self._ctx.socket(self._zmq.REQ)
        self._sock.setsockopt(self._zmq.LINGER, 0)
        self._sock.connect(self._addr)

    def retarget(self, host: str, port: int) -> None:
        self.close()
        self._addr = f"tcp://{host}:{port}"
        self._open()

    def request(self, payload: bytes, timeout_s: float) -> bytes:
        self._sock.send(payload)
        if self._sock.poll(int(timeout_s * 1000), self._zmq.POLLIN):
            return self._sock.recv()
        self.close()
        self._open()
        raise TimeoutError(f"no reply from FluxVLA server at {self._addr} within {timeout_s}s")

    def close(self) -> None:
        if self._sock is not None:
            self._sock.close(linger=0)
            self._sock = None


class FluxVLAClientAdapter:
    def __init__(
        self,
        host: str,
        port: int,
        task_description: str | None = None,
        img_key_map: Sequence[tuple[str, str]] = DEFAULT_IMG_KEY_MAP,
        action_split: Sequence[tuple[str, int]] = DEFAULT_ACTION_SPLIT,
        timeout_s: float = 30.0,
        connect_timeout: float = 900.0,
        unnorm_key: str = "",
        execute_steps: int | None = None,
        _transport: Any | None = None,
    ) -> None:
        # Receding horizon: return only the first `execute_steps` rows of each chunk (None = all),
        # so the rollout re-queries (replans) sooner.
        if execute_steps is not None and int(execute_steps) < 1:
            raise ValueError(f"execute_steps must be >= 1 (got {execute_steps})")
        self._execute_steps = None if execute_steps is None else int(execute_steps)
        self._img_map = tuple(img_key_map)
        self._split = tuple(action_split)
        self._task = task_description
        self._timeout = float(timeout_s)
        self._unnorm_key = unnorm_key
        self._transport = _transport if _transport is not None else ZmqTransport(host, port)
        # Server-side model time (FluxVLA's own infer_time: only the vla.predict_action
        # call, zmq_server.py ~:242-254 -- preprocessing and denormalize_action are
        # outside this timer, as is transport), in ms. Read back via getattr() by the
        # rollout loop.
        self.last_latency_ms: float | None = None
        self._wait_ready(float(connect_timeout))

    def _call(self, endpoint: str, data: dict | None = None, timeout_s: float | None = None) -> dict:
        msg: dict[str, Any] = {"endpoint": endpoint}
        if data is not None:
            msg["data"] = data
        raw = self._transport.request(msgpack.packb(msg), self._timeout if timeout_s is None else timeout_s)
        reply = msgpack.unpackb(raw, raw=False)
        if isinstance(reply, dict) and "error" in reply:
            raise RuntimeError(f"FluxVLA server error on {endpoint}: {reply['error']}")
        return reply

    def _wait_ready(self, connect_timeout: float) -> None:
        # The server may still be loading weights while Isaac Sim boots; poll, don't fail.
        deadline = time.monotonic() + connect_timeout
        while True:
            try:
                if self._call("ping", timeout_s=5.0).get("status") == "ok":
                    return
            except TimeoutError:
                pass
            if time.monotonic() > deadline:
                raise TimeoutError(f"FluxVLA server not ready after {connect_timeout}s")
            time.sleep(2.0)

    def reset(self) -> None:
        self._call("reset")

    def get_action(self, obs: dict[str, Any]) -> dict[str, np.ndarray]:
        missing = [src for src, _ in self._img_map if src not in obs]
        if missing:
            raise ValueError(f"camera mismatch: rollout is missing {missing}; adapter expects "
                             f"{[src for src, _ in self._img_map]}")
        wire: dict[str, Any] = {}
        for src, dst in self._img_map:
            img = np.asarray(obs[src])
            if img.ndim == 4:
                if img.shape[0] != 1:
                    raise ValueError(f"observation key {src!r} has batch size {img.shape[0]}; "
                                     f"the adapter only handles a batch of 1")
                img = img[0]
            wire[dst] = np.ascontiguousarray(img.astype(np.uint8))
        states = []
        for k in STATE_ORDER:
            st = np.asarray(obs[k], dtype=np.float32)
            if st.ndim == 2:
                if st.shape[0] != 1:
                    raise ValueError(f"observation key {k!r} has batch size {st.shape[0]}; "
                                     f"the adapter only handles a batch of 1")
                st = st[0]
            states.append(st.reshape(-1))
        wire["qpos"] = np.concatenate(states)
        prompt = obs.get("annotation.human.task_description", self._task)
        prompt = prompt[0] if isinstance(prompt, (list, tuple)) else prompt
        if not prompt:
            raise ValueError("no task description in obs and none configured")
        wire["task_description"] = str(prompt)

        reply = self._call("predict_action", {"obs_data": encode_obs(wire), "unnorm_key": self._unnorm_key})
        self.last_latency_ms = float(reply["infer_time"]) * 1000.0 if "infer_time" in reply else None
        chunk = np.asarray(np.load(io.BytesIO(reply["action_data"]), allow_pickle=False), dtype=np.float64)
        while chunk.ndim > 2 and chunk.shape[0] == 1:
            chunk = chunk[0]
        width = sum(w for _, w in self._split)
        if chunk.ndim != 2 or chunk.shape[1] != width:
            raise ValueError(f"action_split covers {width} dims but the server returned shape {chunk.shape}")
        if self._execute_steps is not None:
            chunk = chunk[: self._execute_steps]
        out: dict[str, np.ndarray] = {}
        off = 0
        for name, w in self._split:
            out[f"action.{name}"] = chunk[:, off: off + w]
            off += w
        return out
