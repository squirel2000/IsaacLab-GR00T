import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "harness"))

import pyarrow as pa
import pyarrow.parquet as pq

from convert_lerobot_to_jsonl import convert

EPISODES, FRAMES = 2, 15


def build_fixture(root: Path) -> Path:
    """A minimal LeRobot v2 tree: 2 episodes x 15 frames, 26-dim state/action."""
    (root / "meta").mkdir(parents=True)
    (root / "meta" / "tasks.jsonl").write_text(
        json.dumps({"task_index": 0, "task": "pour the water into the mug"}) + "\n",
        encoding="utf-8")
    chunk = root / "data" / "chunk-000"
    chunk.mkdir(parents=True)
    for ep in range(EPISODES):
        pq.write_table(
            pa.table({
                "observation.state": [[float(i)] * 26 for i in range(FRAMES)],
                "action": [[float(i)] * 26 for i in range(FRAMES)],
                "task_index": [0] * FRAMES,
            }),
            chunk / f"episode_{ep:06d}.parquet")
    return root


class ConvertTest(unittest.TestCase):
    def test_preserves_frames_and_references_video(self):
        with tempfile.TemporaryDirectory() as tmp:
            src = build_fixture(Path(tmp) / "src")
            dst = Path(tmp) / "out"
            written = convert(src, dst)

            files = sorted(dst.glob("*.jsonl"))
            self.assertEqual(len(files), EPISODES)
            lines = [l for f in files for l in f.read_text(encoding="utf-8").splitlines() if l.strip()]
            self.assertEqual(written, len(lines))
            self.assertEqual(written, EPISODES * FRAMES)

            frame = json.loads(lines[0])
            self.assertLessEqual({"images_1", "images_2", "images_3", "state", "prompt"}, set(frame))
            self.assertEqual(frame["images_1"]["type"], "video")
            self.assertIn("head", frame["images_1"]["url"])
            self.assertIn("wrist_L", frame["images_2"]["url"])
            self.assertIn("wrist_R", frame["images_3"]["url"])
            self.assertEqual(frame["images_1"]["frame_idx"], 0)
            self.assertEqual(len(frame["state"]), 26)
            self.assertEqual(frame["prompt"], "pour the water into the mug")

    def test_frame_index_increments_within_an_episode(self):
        with tempfile.TemporaryDirectory() as tmp:
            src = build_fixture(Path(tmp) / "src")
            dst = Path(tmp) / "out"
            convert(src, dst)
            lines = sorted(dst.glob("*.jsonl"))[0].read_text(encoding="utf-8").splitlines()
            idx = [json.loads(l)["images_1"]["frame_idx"] for l in lines if l.strip()]
            self.assertEqual(idx, list(range(FRAMES)))


if __name__ == "__main__":
    unittest.main()
