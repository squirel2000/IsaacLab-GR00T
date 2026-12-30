"""The path of a new recording: manifest.json + MCAP -> run.py -> qa.json. Needs the package mcap (see README, 環境)."""
import contextlib
import io
import json
import struct
import sys
import tempfile
import unittest
from pathlib import Path

import numpy as np
import pandas as pd

sys.path[:0] = [str(Path(__file__).resolve().parents[1]), str(Path(__file__).resolve().parent)]
from curation.config_utils import load_config  # noqa: E402
from curation.mcap_utils import declared_fields, joint_state  # noqa: E402
from curation.run import main  # noqa: E402
from test_curation import ARM, T, make, on  # noqa: E402

try:
    from mcap.writer import Writer
except ImportError:
    Writer = None

SCENARIOS = load_config().scenarios
T0 = 1_788_000_000_000_000_000


def text_cdr(s: str) -> bytes:
    b = s.encode() + b"\0"
    return b"\0\1\0\0" + struct.pack("<I", len(b)) + b


def joints_cdr(ns: int, names: list[str], x) -> bytes:
    b = bytearray(struct.pack("<iII", ns // 10**9, ns % 10**9, 1) + b"\0")
    for v in (struct.pack("<I", len(names)), *(struct.pack("<I", len(n) + 1) + n.encode() + b"\0" for n in names), struct.pack("<I", len(x))):
        b += b"\0" * (-len(b) % 4) + v
    b += b"\0" * (-len(b) % 8) + np.asarray(x, "<f8").tobytes() + struct.pack("<II", 0, 0)
    return b"\0\1\0\0" + bytes(b)


def session(lerobot: Path, out: Path, n: int, extra: dict | None = None, lost: range = range(0), unlisted: bool = False) -> Path:
    """The same episodes as a capture session: one MCAP for all of them, one mp4 per camera and episode."""
    (out / "raw").mkdir(parents=True)
    (out / "raw/videos").symlink_to(lerobot / "videos/chunk-000")
    man = {"session_id": "s1", "robot_type": "openarm_linkerhand_o6", "episodes": [], **(extra or {})}
    with open(out / "raw/raw_0.mcap", "wb") as f:
        w = Writer(f)
        w.start("ros2", "test")
        kind = {k: w.register_schema(k, "ros2msg", b"") for k in ("sensor_msgs/msg/JointState", "std_msgs/msg/String")}
        ch = {t: w.register_channel(t, "cdr", kind[k]) for k, ts in (("sensor_msgs/msg/JointState", ("/joint_states", "/joint_actions")),
                                                                     ("std_msgs/msg/String", ("/dataset/frame_metadata", "/dataset/event"))) for t in ts}
        put = lambda t, ns, d: w.add_message(ch[t], ns, d, ns)
        for e in range(n):
            d = pd.read_parquet(lerobot / f"data/chunk-000/episode_{e:06d}.parquet")
            uid, start = 100 + e, T0 + e * 10 * 10**9
            ids = dict(session_id="s1", episode_uid=uid)
            put("/dataset/event", start, text_cdr(json.dumps({**ids, "event_type": "EPISODE_START", "task_text": "pick", "task_index": 0})))
            for k in range(T):
                ns = start + round(k / 30 * 1e9)
                order = [*range(1, len(ARM)), 0]                              # joint order in the message is not the order in training
                put("/joint_states", ns, joints_cdr(ns, [ARM[i] for i in order] + ["extra"], [*d["observation.state"][k][order], 9]))
                put("/joint_actions", ns, joints_cdr(ns, ARM, d["action"][k]))
                if k not in lost:
                    put("/dataset/frame_metadata", ns + 1000, text_cdr(json.dumps({**ids, "frame_index": k, "stamp_ns": ns})))
            end = start + round(T / 30 * 1e9)
            put("/dataset/event", end, text_cdr(json.dumps({**ids, "event_type": "EPISODE_END", "outcome": "saved"})))
            if unlisted and e == n - 1:
                continue
            cams = [p.name for p in (lerobot / "videos/chunk-000").iterdir()]
            man["episodes"].append({"episode_index": e, "episode_uid": uid, "outcome": "saved", "start_ns": start, "end_ns": end, "frames": T,
                                    "videos": {c.rpartition(".")[2]: {"path": f"raw/videos/{c}/episode_{e:06d}.mp4", "frame_count": T} for c in cams}})
        w.finish()
    (out / "manifest.json").write_text(json.dumps(man))
    return out


class Declared(unittest.TestCase):
    def test_an_episode_overrides_its_session(self):
        man = {"source": "real_teleop", "use": {"cameras": ["head"]}, "episodes": [{"episode_index": 0}, {"episode_index": 1, "use": {"limbs": ["right_*"]}}]}
        self.assertEqual([declared_fields(man, i, SCENARIOS)["use"] for i in (0, 1)], [{"cameras": ["head"]}, {"limbs": ["right_*"]}])

    def test_mistakes_name_the_field(self):
        for bad, why in (({"use": {"camera": ["head"]}}, r"manifest.json: use.camera is unknown"), ({"use": {"cameras": "head"}}, r"use.cameras='head' is not a list"),
                         ({"source": "human"}, r"manifest.json: source='human' is not one of"), ({"scenario": "x"}, r"scenario='x' is not one of real_bimanual")):
            with self.subTest(bad), self.assertRaisesRegex(ValueError, why):
                declared_fields(bad, 0, SCENARIOS)

    def test_joint_message(self):
        ns, names, x = joint_state(joints_cdr(T0 + 5, ["a", "long_name", "xy"], [1.5, -2, 3]))
        self.assertEqual((ns, names, list(x)), (T0 + 5, ["a", "long_name", "xy"], [1.5, -2, 3]))


@unittest.skipIf(Writer is None, "the package mcap is not installed")
class Run(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.d = Path(t.name)

    def run_(self, ses: Path, *args) -> tuple[int, list[dict], str]:
        with contextlib.redirect_stdout(io.StringIO()) as out:
            code = main([str(ses / "raw/raw_0.mcap"), str(ses / "manifest.json"), "--out", str(self.d / "qa"), *args])
        return code, [json.loads(p.read_text()) for p in sorted((self.d / "qa").glob("*.qa.json"))], out.getvalue()

    def test_stuck_camera_and_the_layout_of_the_report(self):
        lr = make(self.d / "lr", n=2, bad=1, video=on("wrist_R", lambda f: [f[0]] * T))
        code, qa, _ = self.run_(session(lr, self.d / "s", 2, {"source": "real_teleop"}))
        self.assertEqual((code, [q["verdict"] for q in qa]), (1, ["PASS", "REJECT_HARD"]))
        q = qa[1]
        self.assertLessEqual({"episode_id", "task_index", "task_text", "status", "categories"}, set(q))            # what the first version wrote
        self.assertEqual({k: v["result"] for k, v in q["categories"].items()}, {"episode_integrity": "PASS", "video_quality": "REJECT_HARD", "motion_quality": "PASS"})
        self.assertEqual(q["categories"]["video_quality"]["checks"]["camera_stuck"], "REJECT_HARD")

    def test_what_training_does_not_take_is_not_judged(self):
        lr = make(self.d / "lr", n=1, video=on("wrist_R", lambda f: [f[0]] * T))
        for name, extra, args in (("a", {"source": "human_retargeted"}, ()), ("b", {"scenario": "human_right_arm"}, ()), ("c", {}, ("--scenario", "human_right_arm")),
                                  ("d", {"source": "real_teleop", "use": {"cameras": ["head"]}}, ())):
            with self.subTest(name):
                code, qa, _ = self.run_(session(lr, self.d / name, 1, extra), *args)
                self.assertEqual((code, qa[-1]["verdict"], qa[-1]["drop_cameras"]), (0, "PASS", ["wrist_R"]))

    def test_nothing_declared_checks_everything_and_says_so(self):
        code, qa, out = self.run_(session(make(self.d / "lr", n=1), self.d / "s", 1))
        self.assertEqual((code, qa[0]["verdict"]), (0, "WARN"))
        self.assertIn("'source' is not declared", out)

    def test_dropped_frames_show_on_the_camera_time_stamps(self):
        _, qa, _ = self.run_(session(make(self.d / "lr", n=1), self.d / "s", 1, {"source": "real_teleop"}, lost=range(40, 44)))
        self.assertEqual(qa[0]["categories"]["episode_integrity"]["checks"]["dropped_frames"], "WARN")

    def test_a_recording_missing_from_the_manifest_is_named(self):
        _, qa, out = self.run_(session(make(self.d / "lr", n=2), self.d / "s", 2, {"source": "real_teleop"}, unlisted=True))
        self.assertEqual(len(qa), 1)
        self.assertIn("episode_uid 101: ended as 'saved' in the MCAP, missing from manifest.json", out)


if __name__ == "__main__":
    unittest.main()
