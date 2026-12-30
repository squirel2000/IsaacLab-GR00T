"""Synthetic datasets with one planted fault each. Run: python -m unittest discover -s agents/databot/tests -p 'test_curation.py'"""
import csv
import json
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import cv2
import numpy as np
import pandas as pd
import yaml

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from curation import objects as O  # noqa: E402
from curation import policy as P  # noqa: E402
from curation.baseline import build  # noqa: E402
from curation.checks.registry import get_all_checks, get_check_by_name, resolve_check_process  # noqa: E402
from curation.config_utils import CONFIGS, load_config  # noqa: E402
from curation.episode import group_of  # noqa: E402
from curation.signals import stopped  # noqa: E402
from offline import recipe as R  # noqa: E402
from offline.adapters import load_card, lerobot_v2  # noqa: E402
from offline.cli import scan  # noqa: E402
from offline.objects import learn, learn_view  # noqa: E402

CFG = load_config()

ARM = [f"openarm_left_joint{i}" for i in range(1, 3)] + [f"openarm_right_joint{i}" for i in range(1, 3)] + ["R_index_mcp_pitch"]
T = 90
REAL = "OpenArm_O6_Packing_Real_dataset_"


def scene(seed, w=160, h=120):
    """A textured still background, so a shift of the camera can be seen."""
    rng = np.random.default_rng(seed)
    x = np.full((h, w), 110, np.uint8)
    for _ in range(60):
        a, b = rng.integers(0, w - 14), rng.integers(0, h - 14)
        cv2.rectangle(x, (int(a), int(b)), (int(a + rng.integers(4, 14)), int(b + rng.integers(4, 14))), int(rng.integers(0, 255)), -1)
    return x


def make(root: Path, n=6, seed=0, cams=("head", "wrist_R"), undeclared=None, state=None, video=None, bad=None, swap=False):
    """state(s, a, rng) and video(cam, frames, e) plant a fault; bad limits it to one episode."""
    rng = np.random.default_rng(seed)
    (root / "meta").mkdir(parents=True)
    feats = {k: {"dtype": "float32", "shape": [len(ARM)], "names": [list(ARM)]} for k in ("observation.state", "action")}
    feats |= {f"observation.images.{c}": {"dtype": "video", "shape": [3, 120, 160]} for c in cams if c != undeclared}
    (root / "meta/info.json").write_text(json.dumps({"codebase_version": "v2.0", "robot_type": "openarm_linkerhand_o6", "fps": 30.0, "features": feats}))
    (root / "meta/tasks.jsonl").write_text(json.dumps({"task_index": 0, "task": "pick"}) + "\n")
    still = {"head": scene(1), "wrist_R": scene(2)}
    t = np.arange(T) / 30
    for e in range(n):
        hit = bad is None or e == bad
        burst = np.clip(np.sin(2 * np.pi * (t / 3 - rng.uniform(0, .1))), 0, None) * rng.uniform(.9, 1.1)     # moves, then rests
        act = np.zeros((T, 5))
        act[:, 2], act[:, 3] = np.cumsum(burst) / 12, -np.cumsum(burst) / 16
        act[:, 4] = 1 / (1 + np.exp(-(t - 1.5) * 8))                                   # the hand closes once
        path = np.roll(act[:, 2], 1) - act[0, 2]
        path[0] = path[1]
        act[:, 2:] += rng.normal(0, 1e-3, (T, 3))
        st = np.roll(act, 1, axis=0)
        st[0] = st[1]
        if state and hit:
            st, act = state(st, act, rng)
        p = root / f"data/chunk-000/episode_{e:06d}.parquet"
        p.parent.mkdir(parents=True, exist_ok=True)
        pd.DataFrame({"observation.state": list(st.astype("f4")), "action": list(act.astype("f4")), "timestamp": t, "task_index": 0}).to_parquet(p)
        shown = {}
        for c in cams:
            fr = shown[c] = []
            for k in range(T):                                                          # a block follows the arm
                x = still[c].copy()
                at = int(10 + path[k] * 14)
                x[30:90, max(at, 0):at + 30] = 230
                if c != "head":
                    x = np.roll(x, at * 2, axis=1)
                fr.append(np.clip(x + rng.normal(0, 3, x.shape), 0, 255).astype(np.uint8))
        for c in cams:
            fr = shown[{"head": "wrist_R", "wrist_R": "head"}[c] if swap and hit else c]
            if video and hit:
                fr = video(c, fr, e)
            v = root / f"videos/chunk-000/observation.images.{c}/episode_{e:06d}.mp4"
            v.parent.mkdir(parents=True, exist_ok=True)
            w = cv2.VideoWriter(str(v), cv2.VideoWriter_fourcc(*"mp4v"), 30, (160, 120))
            for x in fr:
                w.write(cv2.cvtColor(x, cv2.COLOR_GRAY2BGR))
            w.release()
    return root


def on(cam, f):
    return lambda c, fr, e: f(fr) if c == cam else fr


class Case(unittest.TestCase):
    def setUp(self):
        self._t = tempfile.TemporaryDirectory()
        self.d = Path(self._t.name)
        self.addCleanup(self._t.cleanup)

    def scan(self, *roots, **kw):
        self.out = self.d / f"out{len(list(self.d.glob('out*')))}"
        return scan(list(roots), self.out, workers=4, **kw)

    def codes(self, r):
        return {f["check"] for f in r["findings"]}


class Checks(Case):
    def expect(self, code, verdict, only=2, name="SL1", **kw):
        """The planted episode gets the code and the verdict; every other episode stays clean."""
        rs = self.scan(make(self.d / (REAL + name), bad=only, **kw))
        for i, r in enumerate(rs):
            if only is None or i == only:
                self.assertIn(code, self.codes(r), r["findings"])
                self.assertEqual(r["verdict"], verdict, r["reasons"])
            else:
                self.assertEqual((r["verdict"], r["findings"]), ("PASS", []))

    def test_clean_set_passes(self):
        for r in self.scan(make(self.d / (REAL + "SL1"))):
            self.assertEqual((r["verdict"], r["decision"], r["findings"]), ("PASS", "keep", []))

    def test_stuck_camera_is_never_used(self):
        self.expect("camera.stuck", "REJECT_HARD", video=on("wrist_R", lambda f: [f[0]] * T))

    def test_camera_that_dies_during_the_episode(self):
        self.expect("camera.stuck", "REJECT_HARD", video=on("wrist_R", lambda f: f[:30] + [f[30]] * (T - 30)))

    def test_a_stopped_picture_is_still_stopped_when_the_codec_renews_it(self):
        step = np.r_[np.full(40, 2.0), np.tile([0.8, 0.1] + [0.0] * 8, 6)]                  # as in 0813 episode 143
        self.assertEqual(np.flatnonzero(stopped(step, 15, 0.05, 0.55, 1.0)).tolist(), list(range(40, 100)))
        self.assertFalse(stopped(np.tile([2.0, 0.0, 0.0], 30), 15, 0.05, 0.55, 1.0).any())        # 10 pictures a second, but live

    def test_black_camera(self):
        self.expect("camera.black", "REJECT_HARD", video=on("wrist_R", lambda f: [x * 0 for x in f]))

    def test_freeze_in_the_middle(self):
        self.expect("camera.freeze", "REJECT_CANDIDATE", video=on("head", lambda f: f[:30] + [f[30]] * 25 + f[55:]))

    def test_frame_of_another_lens(self):
        self.expect("camera.glitch", "WARN", video=on("head", lambda f: f[:50] + [scene(9)] + f[51:]))

    def test_lens_covered_slowly(self):
        dim = lambda k: max(0.0, 1 - max(0, 1 - abs(k - 50) / 30) * 1.6)       # fades out and in, no jump of 40 levels
        self.expect("camera.covered", "REJECT_CANDIDATE", video=on("wrist_R", lambda f: [(x * dim(k)).astype(np.uint8) for k, x in enumerate(f)]))

    def test_covered_lens(self):
        self.expect("camera.covered", "REJECT_CANDIDATE", video=on("wrist_R", lambda f: f[:50] + [x // 12 for x in f[50:]]))

    def test_wrist_camera_that_does_not_follow_the_arm(self):
        rng = np.random.default_rng(0)                       # live picture with sensor noise, but of a parked hand
        self.expect("camera.wrong_view", "REJECT_CANDIDATE", video=on("wrist_R", lambda f: [np.clip(scene(2) + rng.normal(0, 3, (120, 160)), 0, 255).astype(np.uint8) for _ in f]))

    def test_moved_head_camera(self):
        self.expect("camera.moved", "WARN", video=on("head", lambda f: [np.roll(x, 3, axis=1) for x in f]))

    def test_swapped_cameras(self):
        self.expect("camera.swapped", "REJECT_CANDIDATE", swap=True)

    def test_picture_and_joints_out_of_step(self):
        self.expect("sync.delay", "REJECT_CANDIDATE", video=on("head", lambda f: [f[0]] * 0 + f[8:] + f[-8:]))

    def test_delays_that_scatter_judge_nobody(self):
        r = {"cohort": "c", "dataset": "d", "card": {"camera_mounts": {"value": {"head": "fixed"}}}, "metrics": {"cam_delay/head": 5}, "skipped": {}}
        for spread, codes in ((1.0, ["sync.delay"]), (4.0, [])):
            base = {"cohorts": {}, "setups": {"d": {"pictures": {}, "delay": {"head": [0.0, spread]}}}}
            q = {**r, "metrics": {**r["metrics"], "fixed_cameras": ["head"]}, "skipped": {}}
            self.assertEqual([f.check for f in get_check_by_name("sync_delay")(CFG).compare(q, base)], codes)
            self.assertEqual("delay/head" in q["skipped"], not codes)
        for lags, scatter in (([0] * 14 + [8], 0.0), ([0] * 7 + [8], 0.0), ([0] * 12 + [4] * 4, 4.0)):       # one faulty episode is not scatter
            rs = [{**r, "verdict": "PASS", "card": {**r["card"], "outcome": {"value": "success"}}, "metrics": {"cam_delay/head": x}} for x in lags]
            with self.subTest(lags=lags):
                b = build([{**x, "metrics": {**x["metrics"], "pictures": {"head": np.zeros((240, 320), np.uint8)}}} for x in rs], "b", CFG)
                self.assertEqual(b["setups"]["d"]["delay"]["head"], [0.0, scatter])

    def test_nan(self):
        def f(s, a, rng):
            s[3, 0] = np.nan
            return s, a
        self.expect("data.nonfinite", "REJECT_HARD", state=f)

    def test_one_frame_jump(self):
        def f(s, a, rng):
            s[40:, 2] += 0.6
            return s, a
        self.expect("motion.jump", "REJECT_CANDIDATE", state=f)

    def test_joint_reading_that_stops(self):
        def f(s, a, rng):
            s[8:30, 2:4] = s[8, 2:4]
            return s, a
        self.expect("motion.stuck", "REJECT_CANDIDATE", state=f)

    def test_robot_waits_most_of_the_time(self):
        def f(s, a, rng):
            s[25:], a[25:] = s[25], a[25]
            return s, a
        self.assertEqual([self.codes(r) for r in self.scan(make(self.d / (REAL + "SL1"), n=2, bad=1, state=f), video=False)], [set(), {"motion.idle"}])

    def test_camera_slower_than_the_file_says(self):
        self.expect("camera.repeats", "WARN", video=on("wrist_R", lambda f: [f[k // 4 * 4] for k in range(T)]))

    def test_blur_is_held_against_the_group(self):
        base = {"cohorts": {"c": {"n": 40, "metrics": {"cam_sharp/head": [100.0, 5.0]}}}, "setups": {}}
        for sharp, codes in ((80, []), (60, ["camera.blur"]), (140, [])):                      # sharper than the others is no fault
            r = {"cohort": "c", "dataset": "d", "metrics": {"cam_sharp/head": sharp}, "skipped": {}}
            self.assertEqual([f.check for f in get_check_by_name("camera_blur")(CFG).compare(r, base)], codes)

    def test_command_the_robot_does_not_follow(self):
        def f(s, a, rng):
            a[:, 2] += 0.5
            return s, a
        self.expect("command.offset", "REJECT_CANDIDATE", state=f)

    def test_finger_holding_an_object_is_no_offset(self):
        def f(s, a, rng):                                  # most of the episode the object keeps the finger off its command
            a[:, 4] = np.clip((np.arange(T) - 10) / 10, 0, 1)
            s[:, 4] = np.where((np.arange(T) > 14) & (np.arange(T) < 76), 0.4, a[:, 4])
            return s, a
        for r in self.scan(make(self.d / (REAL + "SL1"), state=f), video=False):
            self.assertNotIn("command.offset", self.codes(r), r["findings"])

    def test_arm_nobody_used_is_left_out_and_the_episode_stays(self):
        def f(s, a, rng):
            a[:, 0] = 0.5                                  # tracker lying on the table, robot arm at its start pose
            return s, a
        rs = self.scan(make(self.d / "OpenArm_O6_CanSorting_Real_Dataset_0408", state=f), video=False)
        self.assertEqual({(r["verdict"], tuple(r["drop_limbs"])) for r in rs}, {("WARN", ("left_arm",))})

    def test_command_updated_too_slowly(self):
        def f(s, a, rng):
            a[:, 2:4] = np.repeat(a[::12, 2:4], 12, axis=0)[:T]
            return s, a
        self.expect("command.held", "REJECT_CANDIDATE", state=f)

    def test_second_grasp_in_a_success(self):
        def f(s, a, rng):
            x = np.clip(np.sin(np.arange(T) / T * 4 * np.pi), 0, 1)
            s[:, 4] = a[:, 4] = x
            return s, a
        self.expect("label.regrasp", "WARN", state=f)

    def test_hand_that_starts_half_closed_grasps_once(self):
        def f(s, a, rng):
            x = np.interp(np.arange(T), [0, 15, 30, 45, 75, 85], [.9, .9, .1, 1, 1, 0])
            s[:, 4] = a[:, 4] = x
            return s, a
        self.assertEqual({r["verdict"] for r in self.scan(make(self.d / (REAL + "SL1"), state=f), video=False)}, {"PASS"})

    def test_robot_never_moves(self):
        self.expect("motion.none", "REJECT_HARD", state=lambda s, a, rng: (s * 0, a * 0))

    def test_leader_arm_is_left_out_and_the_episode_stays(self):
        def f(s, a, rng):
            s[:, 0], s[:, 1] = a[:, 2], -a[:, 3]           # joint 2 is mirrored, as on the real leader arm
            return s, a
        rs = self.scan(make(self.d / "OpenArm_O6_CanSorting_Real_Dataset_0408", state=f))
        self.assertEqual({(r["verdict"], tuple(r["drop_limbs"])) for r in rs}, {("WARN", ("left_arm",))})

    def test_two_hands_commanded_alike_are_no_leak(self):
        def f(s, a, rng):                                  # a simulation script moves both sides the same way
            s[:, 0], s[:, 1], a[:, 0], a[:, 1] = a[:, 2], a[:, 3], a[:, 2], a[:, 3]
            return s, a
        rs = self.scan(make(self.d / (REAL + "SL1"), state=f), video=False)
        self.assertEqual({(r["verdict"], tuple(r["drop_limbs"])) for r in rs}, {("PASS", ())})

    def test_finger_on_its_way_in_simulation_is_no_late_command(self):
        def f(s, a, rng):                                  # the script sets the target at once, the finger follows slowly
            a[:, 4], s[:, 4] = (np.arange(T) > 30) * 1.0, np.clip((np.arange(T) - 30) / 30, 0, 1)
            return s, a
        for name, late in ((REAL + "SL1", True), ("OpenArm_O6_Packing1_Base_Sim_dataset_1", False)):
            for r in self.scan(make(self.d / name, state=f), video=False):
                self.assertEqual("command.held" in self.codes(r), late, r["findings"])


class Records(Case):
    def test_groups_follow_names_not_positions(self):
        want = {"openarm_left_joint1": "left_arm", "gallop_right_joint7": "right_arm", "L_index_mcp_pitch": "left_hand",
                "rh_thumb_cmc_yaw": "right_hand", "waist_yaw_joint": "torso", "head_pitch_joint": "torso",
                "right_eef_r6d_0": "right_eef", "left_gripper": "left_gripper"}
        self.assertEqual({k: group_of(k) for k in want}, want)

    def test_undeclared_camera_is_reported(self):
        rs = self.scan(make(self.d / (REAL + "SL5"), n=1, undeclared="wrist_R"))
        self.assertIn("camera.undeclared", self.codes(rs[0]))

    def test_copies_share_a_lineage(self):
        a, b, c = (make(self.d / (REAL + n), n=3, seed=s) for n, s in (("SL6", 1), ("SL6_EEF", 1), ("SL7", 2)))
        self.assertEqual(len({r["lineage"] for r in self.scan(a, b, c, video=False)}), 6)

    def test_a_stuck_camera_does_not_make_two_episodes_one_recording(self):
        same = scene(7)
        rs = self.scan(make(self.d / (REAL + "SL3"), n=3, video=on("wrist_R", lambda f: [same] * T)))
        self.assertEqual(len({r["lineage"] for r in rs}), 3)

    def test_unknown_dataset_is_a_gap_not_a_pass(self):
        rs = self.scan(make(self.d / "SomeNewRobot_x", n=2), video=False)
        self.assertEqual({r["verdict"] for r in rs}, {"WARN"})
        self.assertIn("card.missing", self.codes(rs[0]))

    def test_generated_timestamps_are_not_called_free_of_drops(self):
        self.assertIn("dropped_frames", self.scan(make(self.d / (REAL + "SL1"), n=1), video=False)[0]["skipped"])

    def test_dropped_frames_show_on_a_real_clock(self):
        a = make(self.d / (REAL + "SL1"), n=1)
        p = a / "data/chunk-000/episode_000000.parquet"
        d = pd.read_parquet(p)
        t = d["timestamp"].to_numpy() + np.random.default_rng(0).uniform(-2e-3, 2e-3, T)      # camera time stamps jitter
        t[40:] += 4 / 30                                                                      # four frames never arrived
        d.assign(timestamp=t).to_parquet(p)
        r = self.scan(a, video=False)[0]
        self.assertIn("data.dropped_frames", self.codes(r))
        self.assertNotIn("dropped_frames", r["skipped"])

    def test_every_finding_is_one_line_with_dataset_and_episode(self):
        a = make(self.d / (REAL + "SL3"), n=3, bad=2, video=on("wrist_R", lambda f: [f[0]] * T))
        b = make(self.d / (REAL + "R1C1"), n=3, bad=2, video=on("wrist_R", lambda f: [f[0]] * T))
        self.scan(a, b)
        rows = list(csv.DictReader(open(self.out / "issues.csv", encoding="utf-8-sig")))
        self.assertEqual([(r["dataset"], r["episode"], r["check"], r["scope"]) for r in rows],
                         [(x.name, "2", "camera.stuck", "camera:wrist_R") for x in (a, b)])
        self.assertEqual(rows[0]["same_recording"], f"{b.name}:2")
        self.assertTrue(Path(rows[0]["video"]).is_file())

    def test_human_data_is_judged_by_the_head_camera_and_the_right_side_only(self):
        """The wrist cameras lie beside the operator: one is stuck, and the left arm never moves away from its start pose."""
        def f(s, a, rng):
            a[:, 0] += .5
            return s, a
        a = make(self.d / (REAL + "SL1_HR"), n=3, video=on("wrist_R", lambda f: [f[0]] * T), state=f)
        for r in self.scan(a, labels=self.marks(a, 3)):
            self.assertEqual((r["verdict"], r["drop_cameras"], r["drop_limbs"]), ("PASS", ["wrist_R"], ["left_arm"]), r["findings"])
            self.assertIn("camera/wrist_R", r["skipped"])
        R.build({"name": "h", "scan": str(self.out), "episodes": [f"{a.name}:*"]}, self.d / "S", P.load())
        self.assertEqual([p.name for p in (self.d / "S/videos/chunk-000").iterdir()], ["observation.images.head"])
        x = R.select({"name": "h", "scan": "", "episodes": [f"{a.name}:*"], "cameras": ["head", "wrist_R"]}, R.records(self.out), P.load())
        self.assertEqual((x[0], x[1][0]["why"]), ([], "camera wrist_R is not used in this recording"))

    def test_a_stuck_head_camera_still_stops_human_data(self):
        a = make(self.d / (REAL + "SL1_HR"), n=2, bad=1, video=on("head", lambda f: [f[0]] * T))
        self.assertEqual([r["verdict"] for r in self.scan(a, labels=self.marks(a, 2))], ["PASS", "REJECT_HARD"])

    def test_the_list_of_used_limbs_is_held_against_the_data(self):
        def f(s, a, rng):
            s[:, 0] = a[:, 0] = np.linspace(0, .6, T)
            return s, a
        a = make(self.d / (REAL + "SL1_HR"), n=2, bad=1, state=f)
        rs = self.scan(a, video=False, labels=self.marks(a, 2))
        self.assertEqual([self.codes(r) for r in rs], [set(), {"use.moves"}])
        ep = next(iter(lerobot_v2(a)))
        ep.card["use"] = {"value": {"cameras": ["head", "chest"]}}
        self.assertIn("use.absent", {f.check for f in get_check_by_name("use_scope")(CFG).find(ep, {})})

    def marks(self, a, n):
        f = self.d / "marks.jsonl"
        f.write_text("".join(json.dumps({"dataset": a.name, "episode": i, "outcome": "success", "by": "op", "origin": "human"}) + "\n" for i in range(n)))
        return f

    def test_covered_lens_names_its_frames(self):
        a = make(self.d / (REAL + "SL1"), n=1, video=on("wrist_R", lambda f: f[:50] + [x // 12 for x in f[50:58]] + f[58:]))
        self.assertIn("frames 50 to 57", next(f["detail"] for f in self.scan(a)[0]["findings"] if f["check"] == "camera.covered"))

    def test_card_rules(self):
        self.assertEqual(load_card(REAL + "SL3_HRA_EEF", "x")["source"]["value"], "human_retargeted")
        self.assertEqual(load_card(REAL + "SL2_failed", "x")["outcome"]["value"], "failure")
        self.assertEqual(load_card("OpenArm_O6_Packing_DAgger_RaC_rollout_success", "x")["source"]["value"], "real_policy")

    def test_label_file_wins_and_names_its_author(self):
        a, f = make(self.d / (REAL + "SL1"), n=2), self.d / "labels.jsonl"
        f.write_text(json.dumps({"dataset": a.name, "episode": 1, "outcome": "failure", "by": "op1", "origin": "human"}) + "\n")
        self.assertEqual([r["card"]["outcome"]["value"] for r in self.scan(a, video=False, labels=f)], ["success", "failure"])
        f.write_text(json.dumps({"dataset": a.name, "episode": 1, "outcome": "bad", "by": "op1", "origin": "human"}) + "\n")
        with self.assertRaisesRegex(ValueError, r"labels.jsonl:1: outcome='bad'"):
            self.scan(a, video=False, labels=f)

    def test_only_candidates_can_be_released(self):
        a = make(self.d / (REAL + "SL1"), n=2, video=lambda c, f, e: [f[0]] * T if e == 0 and c == "wrist_R" else (f[:30] + [f[30]] * 25 + f[55:] if e == 1 and c == "head" else f))
        rel = self.d / "releases.jsonl"
        rel.write_text("".join(json.dumps({"uid": f"{a.name}:main:{i:06d}", "check": c, "by": "qa", "reason": "seen"}) + "\n"
                               for i, c in ((0, "camera.stuck"), (1, "camera.freeze"))))
        self.assertEqual([r["verdict"] for r in self.scan(a, releases=rel)], ["REJECT_HARD", "WARN"])

    def test_frozen_baseline_judges_one_new_episode(self):
        good = make(self.d / "a" / (REAL + "SL1"))
        self.scan(good)
        one = make(self.d / "b" / (REAL + "SL1"), n=1, seed=5, video=on("head", lambda f: [np.roll(x, 3, axis=1) for x in f]))
        self.assertIn("camera.moved", self.codes(self.scan(one, baseline=self.out / "baseline.json")[0]))

    def test_never_writes_into_a_source_or_over_a_scan(self):
        a = make(self.d / (REAL + "SL8"), n=1)
        with self.assertRaisesRegex(ValueError, "inside the source"):
            scan([a], a / "qa")
        self.scan(a, video=False)
        with self.assertRaisesRegex(FileExistsError, "already exists"):
            scan([a], self.out)

    def test_wrong_folder_names_the_file(self):
        with self.assertRaisesRegex(FileNotFoundError, "meta/info.json"):
            list(lerobot_v2(self.d))

    def test_every_code_has_a_verdict_and_every_check_is_listed_once(self):
        listed = [c for names in CFG.process.values() for c in names]
        self.assertEqual(sorted(listed), sorted(c.name for c in get_all_checks()))
        self.assertEqual({c for n in listed for c in get_check_by_name(n).codes}, set(CFG.policy["checks"]))
        for level, names in CFG.process.items():
            self.assertEqual({get_check_by_name(n).category for n in names}, {level})
        self.assertLessEqual({k for n in listed for k in get_check_by_name(n).keys}, set(CFG.thresholds))


def held(shape):
    """The wrist camera sees this in the hand from the moment it has closed; 0 is nothing."""
    def f(fr):
        for k in range(50, T):
            fr[k] = fr[k].copy()
            if shape == 1:
                cv2.circle(fr[k], (80, 60), 34, 255, -1)
            elif shape == 2:
                fr[k][:, 60:100:12] = 0
        return fr
    return on("wrist_R", f)


def coarse(pictures, threads=4):
    """Stands in for the image model, which is not in git."""
    x = np.stack([cv2.resize(cv2.cvtColor(p, cv2.COLOR_BGR2GRAY), (24, 18), interpolation=cv2.INTER_AREA).ravel() for p in pictures]).astype(np.float32) - 110
    return x / np.linalg.norm(x, axis=1, keepdims=True)


class Objects(Case):
    """Pictures of the held object against the task the episode is labelled with."""
    @classmethod
    def setUpClass(cls):
        cls._t = tempfile.TemporaryDirectory()
        cls.home = Path(cls._t.name)
        cls.addClassCleanup(cls._t.cleanup)
        (cls.home / O.MODEL).write_bytes(b"model")
        for p in (mock.patch.dict("os.environ", CURATION_MODELS=str(cls.home)), mock.patch.object(O, "embed", coarse),
                  mock.patch("curation.checks.video_quality.task_object.CONFIGS", cls.home)):
            p.start()
            cls.addClassCleanup(p.stop)
        roots = [cls.labelled(cls.home, "SL1", "pick the ring", 1, 12), cls.labelled(cls.home, "SL2", "pick the comb", 2, 12)]
        roots.append(cls.labelled(cls.home, "SL1", "pick the ring", 3, 12, "OpenArm_O6_Packing_DAgger_RaC_"))
        scan(roots, cls.home / "scan", workers=4)
        cls.info = learn(cls.home / "scan", cls.home / "objects.npz", 4)

    @staticmethod
    def labelled(folder, name, task, shape, n=1, kind=REAL):
        root = make(folder / (kind + name), n=n, seed=shape, video=held(shape))
        (root / "meta/tasks.jsonl").write_text(json.dumps({"task_index": 0, "task": task}) + "\n")
        return root

    def judge(self, name, task, shape):
        c = get_check_by_name("task_object")(CFG)
        r = {"metrics": {}, "measured": {}, "findings": [], "skipped": {}}
        c.measure(next(iter(lerobot_v2(self.labelled(self.d, name, task, shape)))), r)
        return r

    def test_learning_reports_how_well_it_does_on_recordings_it_has_not_seen(self):
        v = self.info["views"]["real|openarm_linkerhand_o6|right hand"]
        self.assertEqual((v["tasks"], v["tested"]["named"], v["tested"]["differ"]), ([["pick the comb"], ["pick the ring"]], 24, []))

    def test_corrections_are_not_learned_from(self):
        v = self.info["views"]["real|openarm_linkerhand_o6|right hand"]
        self.assertEqual(v["episodes"], {"pick the ring": 12, "pick the comb": 12})

    def test_right_object(self):
        r = self.judge("SL3", "pick the ring", 1)
        self.assertEqual((r["findings"], r["skipped"]), ([], {}))

    def test_wrong_object_names_what_it_looks_like(self):
        f = self.judge("SL3", "pick the ring", 2)["findings"]
        self.assertEqual([x["check"] for x in f], ["task.wrong_object"])
        self.assertIn("looks like 'pick the comb' (right hand), labelled 'pick the ring'", f[0]["detail"])

    def test_an_empty_hand_is_a_gap_not_a_wrong_object(self):
        r = self.judge("SL3", "pick the ring", 0)
        self.assertEqual(r["findings"], [])
        self.assertIn("no view shows the object", r["skipped"]["task_object/view"])

    def test_unknown_task_and_missing_model_are_gaps(self):
        self.assertIn("0 accepted episodes of 'pick the can'", self.judge("SL3", "pick the can", 1)["skipped"]["task_object"])
        with mock.patch.dict("os.environ", CURATION_MODELS=str(self.d)):
            self.assertIn("dinov2_small.onnx is missing", self.judge("SL4", "pick the ring", 2)["skipped"]["task_object"])

    def rows(self, shapes, wrong=0):
        rng, out = np.random.default_rng(0), []
        for t, s in enumerate(shapes):
            for i in range(30):
                centre = np.eye(8, dtype=np.float32)[s if t or i >= wrong else 5]
                out.append({"dataset": f"d{i // 10}", "index": i, "task": f"task {t}",
                            "x": {"object": centre + rng.normal(0, .1, (5, 8)).astype("f4"), "nothing": rng.normal(0, .1, (3, 8)).astype("f4")}})
        return out

    def test_tasks_that_look_the_same_become_one_group(self):
        info, _ = learn_view(self.rows([0, 0, 3]), CFG)
        self.assertEqual(info["tasks"], [["task 0", "task 1"], ["task 2"]])

    def test_wrong_labels_among_the_accepted_episodes_are_found_too(self):
        info, _ = learn_view(self.rows([0, 5], wrong=5), CFG)
        self.assertEqual((info["tasks"], len(info["tested"]["differ"])), ([["task 0"], ["task 1"]], 5))

    def test_a_larger_number_need_not_mean_closed(self):
        x = np.r_[np.full(30, .1), np.full(40, .9), np.full(20, .1)][:, None]
        self.assertEqual(O.holding(x, .2, .65, .35), O.holding(1 - x, .2, .65, .35))
        self.assertTrue(all(30 <= k < 70 for k in O.holding(x, .2, .65, .35)[0]))


class Configs(Case):
    """What a person changes without touching code."""
    def folder(self, name, old, new):
        shutil.copytree(CONFIGS, self.d / "configs")
        f = self.d / "configs" / name
        self.assertIn(old, f.read_text())
        f.write_text(f.read_text().replace(old, new, 1))
        return self.d / "configs"

    def test_a_threshold_changes_the_result(self):
        ep = next(iter(lerobot_v2(make(self.d / (REAL + "SL1"), n=1, video=on("wrist_R", lambda f: f[:50] + [x // 2 for x in f[50:]])))))
        run = lambda cfg: get_check_by_name("camera_covered")(cfg).run(ep)[:2]
        self.assertEqual(run(CFG), ("REJECT_CANDIDATE", "SIGNAL_REJECT"))
        self.assertEqual(run(CFG.with_thresholds({"light_jump": 200})), ("PASS", "SIGNAL_PASS"))
        self.assertEqual(run(load_config(self.folder("thresholds.yaml", "light_jump: 40", "light_jump: 200"))), ("PASS", "SIGNAL_PASS"))

    def test_a_verdict_changes_without_code(self):
        ep = next(iter(lerobot_v2(make(self.d / (REAL + "SL1"), n=1, video=on("wrist_R", lambda f: f[:50] + [x // 12 for x in f[50:]])))))
        cfg = load_config(self.folder("policy.yaml", "camera.covered:      {verdict: REJECT_CANDIDATE", "camera.covered:      {verdict: WARN"))
        self.assertEqual(get_check_by_name("camera_covered")(cfg).run(ep)[0], "WARN")

    def test_mistakes_name_the_file_and_the_field(self):
        with self.assertRaisesRegex(ValueError, r"thresholds.yaml: light_jump='x' is not a number"):
            load_config(self.folder("thresholds.yaml", "light_jump: 40", "light_jump: x"))
        with self.assertRaisesRegex(KeyError, "camera_stuk"):
            resolve_check_process({"video_quality": ["camera_stuk"]})


class Training(Case):
    def recipe(self, *eps, **kw):
        return {"name": "mix", "scan": str(self.out), "episodes": list(eps), **kw}

    def test_recipe_reproduces_a_recombined_set(self):
        a, b = make(self.d / (REAL + "SL1"), n=4, seed=1), make(self.d / (REAL + "SL2"), n=4, seed=2)
        self.scan(a, b)
        want = [f"{a.name}:3", f"{b.name}:0", f"{a.name}:1"]
        R.build(self.recipe(*want), self.d / "R1", P.load(), copy=True)
        self.assertEqual([json.loads(x)["source"] for x in open(self.d / "R1/meta/episodes.jsonl")], [f"{a.name}:main:000003", f"{b.name}:main:000000", f"{a.name}:main:000001"])
        card = self.d / "R1"
        again = card.rename(self.d / (REAL + "R1C1"))
        self.scan(a, b, again)
        x = R.like(again.name, self.out)
        self.assertEqual((x["recipe"]["episodes"], x["no_source_found"]), (want, []))

    def test_rejected_failed_and_copied_episodes_stay_out_with_a_reason(self):
        a = make(self.d / (REAL + "SL1"), n=3, seed=1, bad=0, video=on("wrist_R", lambda f: [f[0]] * T))
        b = make(self.d / (REAL + "SL1_copy"), n=3, seed=1)
        lab = self.d / "l.jsonl"
        lab.write_text(json.dumps({"dataset": a.name, "episode": 1, "outcome": "failure", "by": "op", "origin": "human"}) + "\n")
        self.scan(a, b, labels=lab)
        x = R.build(self.recipe(f"{a.name}:*", f"{b.name}:2"), self.d / "out_set", P.load())
        self.assertEqual(x["episodes"], 1)
        self.assertEqual([y["why"].split(" ")[0] + y["why"].split(" ")[1] for y in x["left_out"]], ["REJECT_HARDcamera.stuck", "outcomeis", "samerecording"])
        self.assertFalse(any("000000" in str(Path(v).resolve()) and "SL1/" in str(Path(v).resolve()) for v in (self.d / "out_set").glob("videos/**/*.mp4")))

    def test_leaving_the_stuck_camera_out_does_not_bring_the_episode_back(self):
        a = make(self.d / (REAL + "SL3"), n=2, bad=0, video=on("wrist_R", lambda f: [f[0]] * T))
        self.scan(a)
        x = R.build(self.recipe(f"{a.name}:*", cameras=["head"]), self.d / "S", P.load())
        self.assertEqual((x["episodes"], [y["uid"] for y in x["left_out"]]), (1, [f"{a.name}:main:000000"]))

    def test_leader_arm_is_gone_from_the_training_set(self):
        def f(s, a, rng):
            s[:, 0], s[:, 1] = a[:, 2], -a[:, 3]
            return s, a
        a = make(self.d / "OpenArm_O6_CanSorting_Real_Dataset_0408", n=2, state=f)
        self.scan(a)
        R.build(self.recipe(f"{a.name}:*"), self.d / "S", P.load())
        info, mod = (json.loads((self.d / "S/meta" / n).read_text()) for n in ("info.json", "modality.json"))
        self.assertEqual(info["features"]["observation.state"]["names"], [ARM[2:]])
        self.assertEqual(mod["state"], {"right_arm": {"start": 0, "end": 2}, "right_hand": {"start": 2, "end": 3}})
        src, new = (pd.read_parquet(p / "data/chunk-000/episode_000001.parquet") for p in (a, self.d / "S"))
        np.testing.assert_array_equal(np.stack(src["observation.state"])[:, 2:], np.stack(new["observation.state"]))

    def test_validation_split_is_stable_and_keeps_copies_together(self):
        few, more = [f"r{i}" for i in range(200)], [f"r{i}" for i in range(400)]
        self.assertEqual(R._holdout(few, .2), R._holdout(more, .2) & set(few))

    def test_recipe_errors_name_the_field(self):
        p = self.d / "r.yaml"
        p.write_text(yaml.safe_dump({"name": "x", "scan": "s", "episodes": ["a:1"], "camera": ["head"]}))
        with self.assertRaisesRegex(ValueError, "r.yaml: unknown field 'camera'"):
            R.load(p)


if __name__ == "__main__":
    unittest.main()
