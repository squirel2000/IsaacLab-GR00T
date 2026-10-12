import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "harness"))

import numpy as np

from utils.dm05_client_adapter import Dm05ClientAdapter


class FakePost:
    """Stands in for requests.post; records the body and returns a fixed chunk."""

    def __init__(self, horizon: int = 2, dim: int = 26):
        self.body = None
        self._chunk = [[0.1 * (k + 1)] * dim for k in range(horizon)]

    def __call__(self, url, json, timeout):
        self.body = json
        chunk = self._chunk

        class Response:
            status_code = 200

            @staticmethod
            def json():
                return {"actions": chunk, "metadata": {"latency_ms": 12.3}}

            @staticmethod
            def raise_for_status():
                return None

        return Response()


def make_obs(cameras=("video.camera_head", "video.camera_wrist_L", "video.camera_wrist_R")):
    obs = {c: np.zeros((1, 4, 4, 3), np.uint8) for c in cameras}
    obs.update({
        "state.left_arm": np.zeros((1, 7)), "state.right_arm": np.zeros((1, 7)),
        "state.left_hand": np.zeros((1, 6)), "state.right_hand": np.zeros((1, 6)),
        "annotation.human.task_description": ["pour the water"],
    })
    return obs


class Dm05AdapterTest(unittest.TestCase):
    def test_request_keys_are_contiguous_and_state_is_ordered(self):
        post = FakePost()
        adapter = Dm05ClientAdapter(host="h", port=1, _post=post)
        adapter.get_action(make_obs())

        observation = post.body["observation"]
        self.assertEqual(list(observation["images"]), ["1", "2", "3"])
        self.assertEqual(len(observation["state"]), 26)
        self.assertEqual(observation["prompt"], "pour the water")

    def test_action_chunk_splits_into_limb_keys(self):
        adapter = Dm05ClientAdapter(host="h", port=1, _post=FakePost(horizon=2))
        out = adapter.get_action(make_obs())

        self.assertEqual(out["action.left_arm"].shape, (2, 7))
        self.assertEqual(out["action.right_arm"].shape, (2, 7))
        self.assertEqual(out["action.left_hand"].shape, (2, 6))
        self.assertEqual(out["action.right_hand"].shape, (2, 6))

    def test_camera_count_mismatch_raises_on_first_observation(self):
        # The adapter knows its image prompts at construction but only learns how many
        # cameras the rollout supplies on the first call, so this is where it must fail.
        adapter = Dm05ClientAdapter(host="h", port=1, image_prompts=["Head"], _post=FakePost())
        with self.assertRaises(ValueError) as ctx:
            adapter.get_action(make_obs())
        msg = str(ctx.exception).lower()
        self.assertIn("image prompt", msg)
        # All 3 default cameras must be recognised, so the mismatch is 3 vs 1 prompt,
        # not an accidental one caused by a camera key the adapter doesn't know.
        self.assertIn("supplied 3 cameras", msg)

    def test_action_split_wider_than_the_response_raises(self):
        adapter = Dm05ClientAdapter(host="h", port=1, _post=FakePost(dim=14))
        with self.assertRaises(ValueError):
            adapter.get_action(make_obs())

    def test_records_server_latency_from_metadata(self):
        # FakePost.json() returns {"actions": ..., "metadata": {"latency_ms": 12.3}}.
        adapter = Dm05ClientAdapter(host="h", port=1, _post=FakePost())
        self.assertIsNone(adapter.last_latency_ms)  # default before any call
        adapter.get_action(make_obs())
        self.assertEqual(adapter.last_latency_ms, 12.3)

    def test_latency_is_none_when_metadata_is_missing(self):
        # A malformed/older-server response with no "metadata" key at all must not crash
        # a 200-episode run — the adapter should just fall back to None.
        class FakePostNoMetadata(FakePost):
            def __call__(self, url, json, timeout):
                self.body = json
                chunk = self._chunk

                class Response:
                    status_code = 200

                    @staticmethod
                    def json():
                        return {"actions": chunk}

                    @staticmethod
                    def raise_for_status():
                        return None

                return Response()

        adapter = Dm05ClientAdapter(host="h", port=1, _post=FakePostNoMetadata())
        adapter.get_action(make_obs())
        self.assertIsNone(adapter.last_latency_ms)

if __name__ == "__main__":
    unittest.main()
