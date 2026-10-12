import io
import sys
import threading
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "harness"))

import cv2
import msgpack
import numpy as np
import zmq

from utils.fluxvla_client_adapter import FluxVLAClientAdapter, ZmqTransport


def npy(a):
    buf = io.BytesIO()
    np.save(buf, a, allow_pickle=False)
    return buf.getvalue()


def decode_obs(obs_data):
    out = {}
    for k, v in msgpack.unpackb(obs_data, raw=False).items():
        if isinstance(v, dict) and "__jpeg__" in v:
            out[k] = cv2.imdecode(np.frombuffer(v["data"], np.uint8), cv2.IMREAD_COLOR)
        elif isinstance(v, dict) and "__ndarray__" in v:
            out[k] = np.load(io.BytesIO(v["data"]), allow_pickle=False)
        else:
            out[k] = v
    return out


class FakeTransport:
    """Decodes requests like FluxVLA's server and answers with a fixed chunk."""

    def __init__(self, chunk=None, error=None):
        self.chunk = np.zeros((40, 26), np.float32) if chunk is None else chunk
        self.error = error
        self.requests = []

    def request(self, payload, timeout_s):
        req = msgpack.unpackb(payload, raw=False)
        self.requests.append(req)
        if req["endpoint"] == "ping":
            return msgpack.packb({"status": "ok"})
        if req["endpoint"] == "reset":
            return msgpack.packb({"status": "ok"})
        if self.error:
            return msgpack.packb({"error": self.error})
        self.last_obs = decode_obs(req["data"]["obs_data"])
        return msgpack.packb({"action_data": npy(self.chunk), "infer_time": 0.0123})

    def close(self):
        pass


def make_obs(batched=True):
    def img(v):
        a = np.full((4, 4, 3), v, np.uint8)
        return a[None] if batched else a

    def st(n, base):
        a = np.arange(base, base + n, dtype=np.float64)
        return a[None] if batched else a

    return {
        "video.camera_head": img(10), "video.camera_wrist_L": img(20), "video.camera_wrist_R": img(30),
        "state.left_arm": st(7, 0), "state.right_arm": st(7, 100),
        "state.left_hand": st(6, 200), "state.right_hand": st(6, 300),
        "annotation.human.task_description": ["pour the water"],
    }


class AdapterTest(unittest.TestCase):
    def test_qpos_is_concatenated_in_dataset_order(self):
        t = FakeTransport()
        FluxVLAClientAdapter("h", 1, _transport=t).get_action(make_obs())
        qpos = t.last_obs["qpos"]
        self.assertEqual(qpos.dtype, np.float32)
        np.testing.assert_array_equal(qpos, np.concatenate([np.arange(0, 7), np.arange(100, 107),
                                                            np.arange(200, 206), np.arange(300, 306)]))

    def test_images_arrive_under_config_img_keys_unbatched(self):
        t = FakeTransport()
        obs = make_obs()
        FluxVLAClientAdapter("h", 1, _transport=t).get_action(obs)
        for key, src in (("camera_head", "video.camera_head"), ("camera_wrist_L", "video.camera_wrist_L"),
                          ("camera_wrist_R", "video.camera_wrist_R")):
            self.assertEqual(t.last_obs[key].shape, (4, 4, 3))
            np.testing.assert_array_equal(t.last_obs[key], obs[src][0])
        self.assertEqual(t.last_obs["task_description"], "pour the water")

    def test_batched_inputs_and_batched_chunk_are_squeezed(self):
        t = FakeTransport(chunk=np.ones((1, 40, 26), np.float32))
        out = FluxVLAClientAdapter("h", 1, _transport=t).get_action(make_obs(batched=True))
        self.assertEqual(out["action.left_arm"].shape, (40, 7))
        self.assertEqual(out["action.right_hand"].shape, (40, 6))

    def test_action_chunk_splits_in_order(self):
        chunk = np.tile(np.arange(26, dtype=np.float32), (2, 1))
        out = FluxVLAClientAdapter("h", 1, _transport=FakeTransport(chunk=chunk)).get_action(make_obs())
        np.testing.assert_array_equal(out["action.left_hand"][0], np.arange(14, 20))
        np.testing.assert_array_equal(out["action.right_hand"][0], np.arange(20, 26))

    def test_execute_steps_truncates_the_chunk(self):
        # Receding horizon: execute only the first k rows of each predicted chunk, then the
        # rollout re-queries (it steps through however many rows the adapter returns).
        chunk = np.arange(16 * 26, dtype=np.float32).reshape(16, 26)
        out = FluxVLAClientAdapter("h", 1, execute_steps=8,
                                   _transport=FakeTransport(chunk=chunk)).get_action(make_obs())
        self.assertEqual(out["action.left_arm"].shape, (8, 7))
        np.testing.assert_array_equal(out["action.right_hand"], chunk[:8, 20:26])

    def test_execute_steps_default_keeps_the_whole_chunk(self):
        chunk = np.zeros((16, 26), np.float32)
        out = FluxVLAClientAdapter("h", 1, _transport=FakeTransport(chunk=chunk)).get_action(make_obs())
        self.assertEqual(out["action.left_arm"].shape, (16, 7))

    def test_execute_steps_larger_than_chunk_keeps_the_whole_chunk(self):
        chunk = np.zeros((16, 26), np.float32)
        out = FluxVLAClientAdapter("h", 1, execute_steps=40,
                                   _transport=FakeTransport(chunk=chunk)).get_action(make_obs())
        self.assertEqual(out["action.left_arm"].shape, (16, 7))

    def test_execute_steps_must_be_positive(self):
        with self.assertRaises(ValueError):
            FluxVLAClientAdapter("h", 1, execute_steps=0, _transport=FakeTransport())

    def test_action_width_mismatch_raises(self):
        a = FluxVLAClientAdapter("h", 1, _transport=FakeTransport(chunk=np.zeros((40, 32), np.float32)))
        with self.assertRaises(ValueError):
            a.get_action(make_obs())

    def test_missing_camera_raises(self):
        obs = make_obs()
        del obs["video.camera_wrist_R"]
        with self.assertRaises(ValueError) as ctx:
            FluxVLAClientAdapter("h", 1, _transport=FakeTransport()).get_action(obs)
        self.assertIn("camera", str(ctx.exception))

    def test_server_error_reply_raises_with_message(self):
        a = FluxVLAClientAdapter("h", 1, _transport=FakeTransport(error="boom in transform"))
        with self.assertRaises(RuntimeError) as ctx:
            a.get_action(make_obs())
        self.assertIn("boom in transform", str(ctx.exception))

    def test_records_server_latency(self):
        a = FluxVLAClientAdapter("h", 1, _transport=FakeTransport())
        self.assertIsNone(a.last_latency_ms)
        a.get_action(make_obs())
        self.assertAlmostEqual(a.last_latency_ms, 12.3)

    def test_falls_back_to_configured_task_description(self):
        t = FakeTransport()
        obs = make_obs()
        del obs["annotation.human.task_description"]
        FluxVLAClientAdapter("h", 1, task_description="fallback task", _transport=t).get_action(obs)
        self.assertEqual(t.last_obs["task_description"], "fallback task")

    def test_constructor_pings_until_ready(self):
        t = FakeTransport()
        FluxVLAClientAdapter("h", 1, _transport=t)
        self.assertEqual(t.requests[0]["endpoint"], "ping")

    def test_batch_of_two_images_raises(self):
        obs = make_obs()
        obs["video.camera_head"] = np.zeros((2, 4, 4, 3), np.uint8)
        with self.assertRaises(ValueError) as ctx:
            FluxVLAClientAdapter("h", 1, _transport=FakeTransport()).get_action(obs)
        self.assertIn("batch", str(ctx.exception))

    def test_batch_of_two_states_raises(self):
        obs = make_obs()
        obs["state.left_arm"] = np.zeros((2, 7), np.float64)
        with self.assertRaises(ValueError) as ctx:
            FluxVLAClientAdapter("h", 1, _transport=FakeTransport()).get_action(obs)
        self.assertIn("batch", str(ctx.exception))

    def test_unbatched_inputs_are_accepted(self):
        t = FakeTransport()
        out = FluxVLAClientAdapter("h", 1, _transport=t).get_action(make_obs(batched=False))
        qpos = t.last_obs["qpos"]
        np.testing.assert_array_equal(qpos, np.concatenate([np.arange(0, 7), np.arange(100, 107),
                                                            np.arange(200, 206), np.arange(300, 306)]))
        self.assertEqual(out["action.left_arm"].shape, (40, 7))
        self.assertEqual(out["action.right_hand"].shape, (40, 6))


class FactoryWiringTest(unittest.TestCase):
    """policy_client_factory passes the backend JSON's execute_steps to the adapter."""

    def _build(self, cfg):
        import json
        import tempfile
        import types
        from unittest import mock
        from utils import policy_client_factory
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "backend.json"
            p.write_text(json.dumps(dict({"policy": "fluxvla"}, **cfg)))
            with mock.patch("utils.fluxvla_client_adapter.FluxVLAClientAdapter") as cls:
                policy_client_factory.build_policy_client(types.SimpleNamespace(
                    policy="fluxvla", policy_config=str(p), host=None, port=None))
            return cls.call_args.kwargs

    def test_execute_steps_is_forwarded(self):
        self.assertEqual(self._build({"execute_steps": 8})["execute_steps"], 8)

    def test_execute_steps_defaults_to_none(self):
        self.assertIsNone(self._build({})["execute_steps"])


class ZmqTransportTest(unittest.TestCase):
    def _serve(self, replies):
        ctx = zmq.Context.instance()
        sock = ctx.socket(zmq.REP)
        port = sock.bind_to_random_port("tcp://127.0.0.1")

        def loop():
            for reply in replies:
                msg = sock.recv()
                if reply is not None:
                    sock.send(reply)
                else:                           # swallow: simulate a stuck server
                    sock.close(linger=0)
                    return
            sock.close(linger=0)

        th = threading.Thread(target=loop, daemon=True)
        th.start()
        return port, th

    def test_round_trip(self):
        port, th = self._serve([b"pong"])
        t = ZmqTransport("127.0.0.1", port)
        self.assertEqual(t.request(b"ping", timeout_s=5), b"pong")
        t.close()
        th.join(5)

    def test_transport_times_out_and_recovers(self):
        port, th = self._serve([None])
        t = ZmqTransport("127.0.0.1", port)
        with self.assertRaises(TimeoutError):
            t.request(b"x", timeout_s=0.5)
        th.join(5)
        port2, th2 = self._serve([b"ok"])
        t.retarget("127.0.0.1", port2)
        self.assertEqual(t.request(b"y", timeout_s=5), b"ok")   # socket was rebuilt, not wedged
        t.close()
        th2.join(5)


if __name__ == "__main__":
    unittest.main()
