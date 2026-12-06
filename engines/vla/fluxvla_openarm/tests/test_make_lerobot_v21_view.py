import json
import sys
import tempfile
import unittest
from pathlib import Path

import pyarrow as pa
import pyarrow.parquet as pq

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from tools.make_lerobot_v21_view import build_view  # noqa: E402

TASK = "pour the water"


def make_v20_dataset(root: Path) -> None:
    (root / "meta").mkdir(parents=True)
    (root / "data" / "chunk-000").mkdir(parents=True)
    (root / "videos" / "chunk-000" / "observation.images.head").mkdir(parents=True)
    (root / "videos" / "chunk-000" / "observation.images.head" / "episode_000000.mp4").write_bytes(b"x")
    info = {
        "codebase_version": "v2.0", "chunks_size": 1000, "fps": 30.0,
        "data_path": "data/chunk-{episode_chunk:03d}/episode_{episode_index:06d}.parquet",
        "video_path": "videos/chunk-{episode_chunk:03d}/{video_key}/episode_{episode_index:06d}.mp4",
        "features": {
            "observation.state": {"dtype": "float32", "shape": [2]},
            "action": {"dtype": "float32", "shape": [2]},
            "timestamp": {"dtype": "float32", "shape": [1]},
            "episode_index": {"dtype": "int64", "shape": [1]},
            "task_index": {"dtype": "int64", "shape": [1]},
            "observation.images.head": {"dtype": "video", "shape": [3, 4, 4]},
        },
    }
    (root / "meta" / "info.json").write_text(json.dumps(info))
    (root / "meta" / "tasks.jsonl").write_text(json.dumps({"task_index": 0, "task": TASK}) + "\n")
    (root / "meta" / "modality.json").write_text("{}")
    eps = [{"episode_index": i, "task": TASK, "length": 2} for i in range(2)]
    (root / "meta" / "episodes.jsonl").write_text("".join(json.dumps(e) + "\n" for e in eps))
    for i in range(2):
        base = 10.0 * i
        t = pa.table({
            "observation.state": [[base + 0, base + 1], [base + 2, base + 3]],
            "action": [[base + 1, base + 1], [base + 3, base + 5]],
            "timestamp": [0.0, 1 / 30],
            "episode_index": [i, i],
            "task_index": [0, 0],
        })
        pq.write_table(t, root / "data" / "chunk-000" / f"episode_{i:06d}.parquet")


class BuildViewTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        tmp = Path(self._tmp.name)
        self.src, self.dst = tmp / "src", tmp / "view"
        make_v20_dataset(self.src)
        self.src_info_before = (self.src / "meta" / "info.json").read_text()

    def tearDown(self):
        self._tmp.cleanup()

    def test_data_and_videos_are_symlinks_to_source(self):
        build_view(self.src, self.dst)
        for sub in ("data", "videos"):
            self.assertTrue((self.dst / sub).is_symlink())
            self.assertEqual((self.dst / sub).resolve(), (self.src / sub).resolve())

    def test_info_is_bumped_to_v21_and_source_is_untouched(self):
        build_view(self.src, self.dst)
        self.assertEqual(json.loads((self.dst / "meta" / "info.json").read_text())["codebase_version"], "v2.1")
        self.assertEqual((self.src / "meta" / "info.json").read_text(), self.src_info_before)
        self.assertFalse((self.src / "meta" / "episodes_stats.jsonl").exists())

    def test_episodes_get_a_tasks_list(self):
        build_view(self.src, self.dst)
        eps = [json.loads(l) for l in (self.dst / "meta" / "episodes.jsonl").read_text().splitlines()]
        self.assertEqual([e["tasks"] for e in eps], [[TASK], [TASK]])

    def test_episode_stats_are_per_episode_and_skip_video_features(self):
        n = build_view(self.src, self.dst)
        self.assertEqual(n, 2)
        rows = [json.loads(l) for l in (self.dst / "meta" / "episodes_stats.jsonl").read_text().splitlines()]
        self.assertEqual([r["episode_index"] for r in rows], [0, 1])
        s = rows[1]["stats"]["observation.state"]
        self.assertEqual(s["min"], [10.0, 11.0])
        self.assertEqual(s["max"], [12.0, 13.0])
        self.assertEqual(s["mean"], [11.0, 12.0])
        self.assertEqual(s["count"], [2])
        self.assertNotIn("observation.images.head", rows[0]["stats"])
        self.assertIn("action", rows[0]["stats"])

    def test_meta_side_files_are_copied(self):
        build_view(self.src, self.dst)
        for name in ("tasks.jsonl", "modality.json"):
            self.assertTrue((self.dst / "meta" / name).is_file())

    def test_refuses_existing_destination(self):
        self.dst.mkdir()
        with self.assertRaises(FileExistsError):
            build_view(self.src, self.dst)

    def test_rejects_unknown_codebase_version(self):
        info = json.loads((self.src / "meta" / "info.json").read_text())
        info["codebase_version"] = "v3.0"
        (self.src / "meta" / "info.json").write_text(json.dumps(info))
        with self.assertRaises(ValueError):
            build_view(self.src, self.dst)


if __name__ == "__main__":
    unittest.main()
