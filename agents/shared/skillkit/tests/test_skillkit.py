import importlib.util
from pathlib import Path
import shutil
import tempfile
import unittest

import yaml

KIT = Path(__file__).resolve().parents[1]
# Frozen documents, so the tests do not follow the live ones while people fill them in.
ROOT = KIT / "tests/fixtures/pouch_workspace"
EXAMPLE = ROOT / "agents/shared/skillkit/examples/packing_m2_pouch"
ENV = ROOT / "agents/shared/commons/environments/isaaclab30_openarm_o6.yaml"
RECORD = EXAMPLE / "reproduction_record.yaml"
spec = importlib.util.spec_from_file_location("skillkit", KIT / "tools/skillkit.py")
skillkit = importlib.util.module_from_spec(spec)
spec.loader.exec_module(skillkit)


def unfilled(name, data):
    """Return the source document as it was before the Packing S0/S1 gaps were filled (2026-12-22)."""
    if name == "sensor_manifest.yaml":
        data["channels"] = [channel for channel in data["channels"] if channel["id"] != "wrist_L"]
        for channel in data["channels"]:
            channel.pop("embodiment_cameras", None)
            if channel["id"] == "wrist_R":
                channel.update(model=None, depth=None)
    elif name == "openarm_o6.yaml":
        data["urdf"] = {"path": None, "sha256": None}
        for arm in data["arms"]:
            arm.update(joint_limits_rad=None, vel_limits=None, torque_limits=None)
        for camera in data["cameras"]:
            camera["extrinsic"] = None
            if camera["id"].startswith("zed"):
                camera["intrinsics"] = None
        data["conventions"]["hand_axes"] = None
    elif name == "isaaclab30_openarm_o6.yaml":
        data.pop("episode_length_s", None)
    return data


def unfill_files(*paths):
    for path in paths:
        path.write_text(yaml.safe_dump(unfilled(path.name, yaml.safe_load(path.read_text())), sort_keys=False))


class SkillkitTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        (self.root / "workspace.yaml").touch()
        commons = self.root / "agents/shared/commons"
        shutil.copytree(ROOT / "agents/shared/commons/embodiments", commons / "embodiments")
        shutil.copytree(ROOT / "agents/shared/commons/failures", commons / "failures")
        self.task = self.root / "task"
        shutil.copytree(EXAMPLE, self.task)
        self.card = yaml.safe_load((self.task / "task_card.yaml").read_text())
        self.transfer = {
            "from": {"skill": "pick.pouch", "version": "v1", "env": "source"},
            "to_env": "target",
            "applicability": [{"id": "visible", "verdict": "met", "ev": "camera"}],
            "phases": [{"id": ph["id"], "decision": "reuse", "why": "same design"}
                       for ph in self.card["phases"]],
        }
        self.record = yaml.safe_load(RECORD.read_text())

    def check_transfer(self):
        self.card["transfer"] = self.transfer
        (self.task / "task_card.yaml").write_text(yaml.safe_dump(self.card))
        return skillkit.check(self.task)

    def check_record(self):
        p = self.root / "record.yaml"
        p.write_text(yaml.safe_dump(self.record))
        return skillkit.check_record(p)

    def test_wilson_50(self):
        self.assertAlmostEqual(skillkit.wilson_lower(50, 50), 0.929, places=3)

    def test_wilson_20(self):
        self.assertAlmostEqual(skillkit.wilson_lower(20, 20), 0.839, places=3)

    def test_example(self):
        for example in (EXAMPLE, KIT / "examples/packing_m2_pouch"):
            self.assertEqual(skillkit.check(example).errors, [])

    def visibility_report(self, **rule):
        with tempfile.TemporaryDirectory() as tmp:
            task = Path(tmp) / "task"
            shutil.copytree(EXAMPLE, task)
            path = task / "task_card.yaml"
            card = yaml.safe_load(path.read_text())
            card["phases"][0]["required_obs"][0]["visibility"] = rule
            path.write_text(yaml.safe_dump(card))
            return skillkit.check(task)

    def test_visibility_rule(self):
        before = skillkit.check(EXAMPLE)
        rep = self.visibility_report(when="phase_start", view="full")
        self.assertEqual(rep.errors, before.errors)
        rep = self.visibility_report(when="whole_phase", view="partial", any_of=["head_cam", "wrist_R"])
        self.assertEqual(rep.errors, before.errors)
        self.assertTrue(any("'wrist_R' is not deploy-allowed yet" in w for w in rep.warnings))

    def test_visibility_rule_errors(self):
        good = dict(when="phase_start", view="full")
        for change, field in ((dict(when="start"), "when"), (dict(view=None), "view"), (dict(any_of=[]), "any_of"),
                              (dict(any_of=["wrist_R"]), "any_of"), (dict(any_of=["head_cam", "nope"]), "any_of"),
                              (dict(any_of=["head_cam", "proprio"]), "any_of"), (dict(camera="head"), "camera")):
            with self.subTest(change=change):
                errors = self.visibility_report(**{**good, **change}).errors
                self.assertTrue(any(e.startswith(f"card.phases[0].required_obs[0].visibility.{field}:") for e in errors), errors)

    def test_transfer_valid(self):
        self.assertEqual(self.check_transfer().errors, [])

    def test_transfer_bad_verdict(self):
        self.transfer["applicability"][0]["verdict"] = "bad"
        self.assertIn("verdict", self.check_transfer().errors[0])

    def test_transfer_unmet(self):
        self.transfer["applicability"][0]["verdict"] = "unmet"
        self.assertIn("replacement", self.check_transfer().errors[0])

    def test_transfer_missing_phase(self):
        self.transfer["phases"].pop()
        self.assertIn("missing phase", self.check_transfer().errors[0])

    def test_transfer_missing_card_phase_id(self):
        del self.card["phases"][0]["id"]
        self.transfer["phases"].pop(0)
        omitted = self.transfer["phases"].pop()["id"]
        errors = self.check_transfer().errors
        self.assertTrue(any("phase id missing" in error for error in errors))
        self.assertTrue(any(f"missing phase {omitted}" in error for error in errors))

    def test_transfer_duplicate_phase(self):
        self.transfer["phases"].append(self.transfer["phases"][0].copy())
        self.assertIn("duplicate", self.check_transfer().errors[0])

    def test_transfer_uncertain(self):
        self.transfer["applicability"][0]["verdict"] = "uncertain"
        report = self.check_transfer()
        self.assertEqual(report.errors, [])
        self.assertTrue(any("uncertain applicability" in q for q in report.questions))

    def test_env(self):
        self.assertEqual(skillkit.check_env(ENV).errors, [])

    def test_env_missing_interface(self):
        data = yaml.safe_load(ENV.read_text())
        del data["interface"]
        p = self.root / "env.yaml"
        p.write_text(yaml.safe_dump(data))
        self.assertEqual(skillkit.check_env(p).errors, [f"{p}: missing interface"])

    def test_record(self):
        self.assertEqual(skillkit.check_record(RECORD).errors, [])
        self.assertEqual(len(skillkit.check_record(RECORD).warnings), 4)

    def test_record_wrong_wilson(self):
        self.record["outcome"]["wilson_lb"] = 0.5
        errors = self.check_record().errors
        self.assertEqual(len(errors), 1)
        self.assertIn("wilson_lb", errors[0])

    def test_record_bad_decision(self):
        self.record["phases"][0]["decision"] = "bogus"
        errors = self.check_record().errors
        self.assertEqual(len(errors), 1)
        self.assertIn("decision", errors[0])

    def test_record_missing_why(self):
        del self.record["phases"][0]["why"]
        errors = self.check_record().errors
        self.assertEqual(len(errors), 1)
        self.assertIn("why", errors[0])

    def test_record_bad_verdict(self):
        self.record["applicability"] = [{"id": "visible", "verdict": "bogus", "ev": "camera"}]
        errors = self.check_record().errors
        self.assertEqual(len(errors), 1)
        self.assertIn("verdict", errors[0])

    def test_record_unmet(self):
        self.record["applicability"] = [{"id": "visible", "verdict": "unmet", "ev": "camera"}]
        errors = self.check_record().errors
        self.assertEqual(len(errors), 1)
        self.assertIn("replacement", errors[0])

    def test_record_k_gt_n(self):
        self.record["outcome"]["success"] = "21/20"
        errors = self.check_record().errors
        self.assertEqual(len(errors), 1)
        self.assertIn("success", errors[0])

    def test_record_unknown_code(self):
        self.record["new_failure_codes"] = ["UNKNOWN_CODE"]
        errors = self.check_record().errors
        self.assertEqual(len(errors), 1)
        self.assertIn("unknown failure code", errors[0])

    def test_record_known_code(self):
        self.record["new_failure_codes"] = ["PICK_MISS"]
        self.assertEqual(self.check_record().errors, [])

    def test_record_admission_dr_off(self):
        self.record["outcome"].update(split="admission", dr=False)
        errors = self.check_record().errors
        self.assertEqual(len(errors), 1)
        self.assertIn("outcome.dr", errors[0])

    def test_record_null_identity(self):
        for key in ("skill", "version", "verb", "env"):
            with self.subTest(key=key):
                self.record = yaml.safe_load(RECORD.read_text())
                self.record[key] = None
                errors = self.check_record().errors
                self.assertEqual(len(errors), 1)
                self.assertIn(f"{key} must be a non-empty string", errors[0])

    def test_record_malformed_taxonomy(self):
        (self.root / "agents/shared/commons/failures/pick.yaml").write_text("codes: not-a-list\n")
        self.record["new_failure_codes"] = ["PICK_MISS"]
        errors = self.check_record().errors
        self.assertEqual(len(errors), 1)
        self.assertIn("malformed", errors[0])

    def test_record_transfer_of_v1(self):
        self.assertEqual(self.record["transfer_of"], "pick.pouch.m2_qlatch.v1")


    def readiness(self):
        (self.task / "task_card.yaml").write_text(yaml.safe_dump(self.card))
        return skillkit.readiness(self.task)

    def test_readiness_example_counts(self):
        result = skillkit.readiness(EXAMPLE)
        self.assertFalse(result["ready"])  # nothing required, but 26 suggested values still need a human
        self.assertEqual(result["required"], 0)
        self.assertEqual(result["confirm"], 26)
        self.assertEqual([s["id"] for s in result["sections"]],
                         ["robot", "sensors", "objects", "flow", "phases", "success", "budget", "questions", "other"])

    def test_objects_required(self):
        self.card["task"].pop("objects")
        self.assertEqual(self.readiness()["sections"][2]["required"], 1)

    def test_other_confirmation(self):
        self.card["demo"]["extra"] = {"v": 1, "src": "suggested", "conf": "low"}
        result = self.readiness()
        self.assertTrue(any(item["path"] == "card.demo.extra" for item in result["sections"][-1]["items"]))

    def test_embodiment_shape(self):
        path = self.root / self.card["task"]["embodiment"]
        robot = yaml.safe_load(path.read_text())
        robot["arms"][0] = "text"
        path.write_text(yaml.safe_dump(robot))
        self.assertFalse(self.readiness()["ready"])
        self.assertTrue(any(e.startswith("embodiment.arms[0]:") for e in skillkit.check(self.task).errors))

    def test_missing_embodiment(self):
        self.card["task"]["embodiment"] = "missing.yaml"
        self.assertEqual(self.readiness()["sections"][0]["required"], 1)

    def test_missing_steps(self):
        self.card["phases"][0].pop("steps")
        result = self.readiness()
        self.assertEqual(result["sections"][4]["required"], 1)

    def test_malformed_steps(self):
        for steps, path in (("approach, descend", "card.phases[0].steps"),
                            (["text"], "card.phases[0].steps[0]")):
            with self.subTest(steps=steps):
                self.card["phases"][0]["steps"] = steps
                result = self.readiness()
                self.assertFalse(result["ready"])
                self.assertTrue(any(item["path"] == path and item["level"] == "required"
                                    for item in result["sections"][4]["items"]))
                report = skillkit.check(self.task)
                self.assertTrue(any(error.startswith(path + ":") for error in report.errors))

    def test_malformed_phase_and_channel(self):
        self.card["phases"][0] = "text"
        path = self.task / "sensor_manifest.yaml"
        manifest = yaml.safe_load(path.read_text())
        manifest["channels"][0] = "text"
        path.write_text(yaml.safe_dump(manifest))
        result = self.readiness()
        self.assertFalse(result["ready"])
        required = {item["path"] for section in result["sections"]
                    for item in section["items"] if item["level"] == "required"}
        self.assertTrue({"card.phases[0]", "manifest.channels[0]"} <= required)

    def test_missing_step_fields(self):
        self.card["phases"][0]["steps"] = [{}]
        self.assertEqual(self.readiness()["sections"][4]["required"], 4)

    def test_flow(self):
        self.card["phases"][0].pop("post")
        self.card["phases"][1]["id"] = self.card["phases"][0]["id"]
        self.assertEqual(self.readiness()["sections"][3]["required"], 2)

    def unfill(self):
        unfill_files(self.root / self.card["task"]["embodiment"], self.task / "sensor_manifest.yaml")

    def test_robot_components(self):
        self.unfill()
        path = self.root / self.card["task"]["embodiment"]
        robot = yaml.safe_load(path.read_text())
        robot["usd"]["path"] = None
        path.write_text(yaml.safe_dump(robot))
        section = self.readiness()["sections"][0]
        self.assertEqual(section["required"], 9)
        self.assertEqual(section["confirm"], 2)
        self.assertEqual(sum("joint_limits_rad" in item["path"] for item in section["items"]), 2)
        self.assertEqual(sum("extrinsic" in item["path"] for item in section["items"]), 4)

    def test_sensor_components(self):
        self.unfill()
        section = self.readiness()["sections"][1]
        self.assertEqual(section["required"], 2)
        self.assertEqual(section["confirm"], 2)
        self.assertEqual({item["path"] for item in section["items"] if item["level"] == "required"},
                         {"manifest.channels[2].model", "manifest.channels[2].depth"})

    def test_confirmation_sections(self):
        result = self.readiness()
        counts = {s["id"]: s["confirm"] for s in result["sections"]}
        self.assertEqual(counts["objects"], 1)
        self.assertEqual(counts["phases"], 16)
        self.assertEqual(counts["success"], 2)
        self.assertEqual(counts["budget"], 3)
        self.assertEqual(counts["questions"], 1)

    def test_readiness_complete(self):
        def confirm(node):
            if isinstance(node, dict):
                if "src" in node:
                    node.update(src="human", conf="high")
                for value in node.values():
                    confirm(value)
            elif isinstance(node, list):
                for value in node:
                    confirm(value)
        confirm(self.card)
        self.card["open_questions"] = []
        robot_path = self.root / self.card["task"]["embodiment"]
        robot = yaml.safe_load(robot_path.read_text())
        for arm in robot["arms"]:
            arm.update(joint_limits_rad=[[-1, 1]], vel_limits=[1])
        for camera in robot["cameras"]:
            camera.update(intrinsics="fixture", extrinsic="fixture")
        robot_path.write_text(yaml.safe_dump(robot))
        sensor_path = self.task / "sensor_manifest.yaml"
        manifest = yaml.safe_load(sensor_path.read_text())
        for channel in manifest["channels"]:
            channel["status"] = "confirmed"
            if channel["id"] == "wrist_R":
                channel.update(model="fixture camera", depth={"has": False, "range_m": None})
        sensor_path.write_text(yaml.safe_dump(manifest))
        result = self.readiness()
        self.assertTrue(result["ready"])
        self.assertEqual((result["required"], result["confirm"]), (0, 0))
        self.assertEqual(skillkit.check(self.task).errors, [])

    def test_sensor_incomplete_depth(self):
        self.unfill()
        path = self.task / "sensor_manifest.yaml"
        manifest = yaml.safe_load(path.read_text())
        manifest["channels"][0]["depth"] = {"has": True, "range_m": None}
        path.write_text(yaml.safe_dump(manifest))
        self.assertEqual(self.readiness()["sections"][1]["required"], 3)
