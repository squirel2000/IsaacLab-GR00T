import re
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
import yaml
from test_skillkit import skillkit, EXAMPLE, ROOT, unfilled


class PreflightTests(unittest.TestCase):
    def setUp(self):
        self.path = EXAMPLE / "s1_preflight.yaml"
        self.data = yaml.safe_load(self.path.read_text())

    def unfilled_init(self, edit=None):
        """Generate the preflight from the sources as they were before the gaps were filled."""
        original = skillkit.preflight_load
        def load(path):
            data = unfilled(Path(path).name, original(path))
            return edit(Path(path).name, data) if edit else data
        with patch.object(skillkit, "preflight_load", side_effect=load):
            return skillkit.preflight_init(EXAMPLE)

    def test_reproducible(self):
        self.assertEqual(skillkit.preflight_text(EXAMPLE), self.path.read_text())

    def test_reordered_lifecycle_rows(self):
        lifecycle = skillkit.KIT / "references/lifecycle.md"
        original = Path.read_text
        lines = original(lifecycle).splitlines()
        indices = [i for i, line in enumerate(lines)
                   if any(line.startswith(f"| {check['title']} |") for check in self.data["checks"])]
        rows = [lines[i] for i in indices]
        for i, row in zip(indices, reversed(rows)):
            lines[i] = row
        # Another section can have a similarly named row.
        lines.extend(["## Other section", rows[0]])
        def read(path, *args, **kwargs):
            return "\n".join(lines) if path == lifecycle else original(path, *args, **kwargs)
        with patch.object(Path, "read_text", read):
            generated = skillkit.preflight_init(EXAMPLE)
        self.assertEqual(generated["checks"], self.data["checks"])

    def test_missing_or_duplicate_lifecycle_rows(self):
        lifecycle = skillkit.KIT / "references/lifecycle.md"
        original = Path.read_text
        content = original(lifecycle)
        row = next(line for line in content.splitlines() if line.startswith("| Visibility |"))
        for replacement in ("", row + "\n" + row):
            with self.subTest(replacement=replacement):
                def read(path, *args, **kwargs):
                    return content.replace(row, replacement) if path == lifecycle else original(path, *args, **kwargs)
                with patch.object(Path, "read_text", read):
                    with self.assertRaisesRegex(skillkit.PreflightError, r"references/lifecycle.md > S1: .*Visibility"):
                        skillkit.preflight_init(EXAMPLE)

    def test_human_answer_without_evidence(self):
        data = self.unfilled_init()
        for i, check in enumerate(data["checks"]):
            for j, item in enumerate(check["inputs"]):
                if item["v"] is None:
                    item.update(v="answer", src="human")
                    with self.assertRaisesRegex(skillkit.PreflightError, re.escape(f"checks[{i}].inputs[{j}].ev")):
                        skillkit.check_preflight(self.path, data)
                    return
        self.fail("Expected a gap in the unfilled sources")

    def test_sources(self):
        import hashlib
        for source in self.data["generated_from"]:
            self.assertEqual(source["sha256"], hashlib.sha256((ROOT / source["file"]).read_bytes()).hexdigest())
        for check in self.data["checks"]:
            for item in check["inputs"]:
                if item["v"] is None:
                    self.assertTrue(item["need"] and item["ask"])
                    continue
                source = item["from"]
                value = yaml.safe_load((ROOT / source["file"]).read_text())
                for part in re.findall(r"[^.\[\]]+", source["path"]):
                    value = value[int(part) if part.isdigit() else part]
                if item["name"] == "summed phase timeouts (s)":
                    value = sum(row["timeout_s"]["v"] for row in value)
                self.assertEqual(value, item["v"])

    def test_no_gaps(self):
        self.assertEqual([item["name"] for check in self.data["checks"] for item in check["inputs"] if item["v"] is None], [])

    def test_gaps(self):
        data = self.unfilled_init()
        names = [item["name"] for check in data["checks"] for item in check["inputs"] if item["v"] is None]
        for name in ("episode length", "head_cam embodiment_cameras", "wrist_R embodiment_cameras", "hand_axes", "wrist_R model", "wrist_R depth",
                     "head_cam intrinsics", "head_cam extrinsic", "wrist_R intrinsics", "wrist_R extrinsic"):
            self.assertTrue(any(name in gap for gap in names), name)

    def test_explicit_camera_bindings(self):
        def bind(name, data):
            if name == "sensor_manifest.yaml":
                data["channels"][0]["embodiment_cameras"] = ["zed_left"]
                data["channels"][2]["embodiment_cameras"] = ["right_wrist"]
            return data
        data = self.unfilled_init(bind)
        inputs = data["checks"][1]["inputs"]
        gaps = {item["name"] for item in inputs if item["v"] is None}
        self.assertIn("zed_left intrinsics", gaps)
        self.assertIn("zed_left extrinsic", gaps)
        self.assertIn("right_wrist extrinsic", gaps)
        self.assertNotIn("head_cam embodiment_cameras", gaps)
        self.assertEqual({item["name"] for item in inputs if item.get("status") == "n/a"},
                         {"zed_right", "left_wrist"})

    def test_only_used_items_required(self):
        inputs = [item for check in self.data["checks"] for item in check["inputs"]]
        self.assertFalse(any(item["name"] in ("tray size_mm", "tray mass_kg", "left hand rest notes") for item in inputs))
        # zed_right is rendered but no channel of this task reads it.
        self.assertEqual([item["name"] for item in inputs if item.get("status") == "n/a"], ["zed_right"])
        total = next(item for item in inputs if item["name"] == "summed phase timeouts (s)")
        self.assertEqual((total["v"], total["src"], total["conf"]), (28, "suggested", "med"))

    def test_todo(self):
        self.assertEqual(skillkit.check_preflight(self.path)["todo"], 8)

    def test_results_empty(self):
        for check in self.data["checks"]:
            self.assertEqual(check["result"], dict(v=None, evidence=None, run=None))

    def test_complete(self):
        for check in self.data["checks"]:
            for item in check["inputs"]:
                if item["v"] is None:
                    item.update(v="answer", src="human", ev="human measurement")
            check["pass_if"]["src"] = "human"
            check.update(status="pass", result=dict(v=True, evidence="report", run="run"))
        # Accepting the template text leaves no limit to test against.
        self.assertEqual(skillkit.check_preflight(self.path, self.data)["confirm"], 4)
        for check in self.data["checks"]:
            check["pass_if"]["v"] = "within 5 mm"
        self.assertTrue(skillkit.check_preflight(self.path, self.data)["ready"])
        from argparse import Namespace
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "s1_preflight.yaml"
            path.write_text(yaml.safe_dump(self.data))
            self.assertEqual(skillkit.cmd_check_preflight(Namespace(file=path, json=False)), 0)

    def test_refresh(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            shutil.copytree(ROOT, root, dirs_exist_ok=True)
            task = root / EXAMPLE.relative_to(ROOT)
            path = task / "s1_preflight.yaml"
            data = skillkit.preflight_load(path)
            for check in data["checks"]:
                check.update(status="pass", result=dict(v=True, evidence="report", run="run"))
            path.write_text(yaml.safe_dump(data))
            self.assertEqual(skillkit.preflight_refresh(task), (data, [], []))
            card = (task / "task_card.yaml").read_text()
            (task / "task_card.yaml").write_text(card.replace("timeout_s: {v: 8,", "timeout_s: {v: 13,", 1))
            new, changed, _ = skillkit.preflight_refresh(task)
            self.assertEqual(changed, ["time_scale"])
            self.assertEqual([c["status"] for c in new["checks"]].count("pass"), 7)
            self.assertIsNone(new["checks"][4]["result"]["evidence"])

    def refreshed(self, edit, card=lambda text: text):
        """Refresh a copy of the example after `edit` changed S1 and `card` changed S0."""
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            shutil.copytree(ROOT, root, dirs_exist_ok=True)
            task = root / EXAMPLE.relative_to(ROOT)
            path = task / "s1_preflight.yaml"
            data = skillkit.preflight_load(path)
            for check in data["checks"]:
                check.update(status="pass", result=dict(v=True, evidence="report", run="run"))
            edit({check["id"]: check for check in data["checks"]})
            path.write_text(yaml.safe_dump(data))
            text = (task / "task_card.yaml").read_text()
            (task / "task_card.yaml").write_text(card(text))
            new, changed, replaced = skillkit.preflight_refresh(task)
            return {check["id"]: check for check in new["checks"]}, changed, replaced

    def test_refresh_keeps_measured_thresholds(self):
        limit = dict(v="2 px", src="measured", conf="high", ev="report")
        new, changed, _ = self.refreshed(lambda checks: checks["camera_consistency"].update(pass_if=limit))
        self.assertEqual((new["camera_consistency"]["pass_if"], changed), (limit, []))

    def test_refresh_after_a_method_change(self):
        new, changed, _ = self.refreshed(lambda checks: checks["conventions"].update(method="older method"))
        self.assertEqual((changed, new["conventions"]["status"]), (["conventions"], "todo"))

    def test_refresh_and_human_answers(self):
        def answer(checks):
            item = next(i for i in checks["physics_vs_spec"]["inputs"] if i["name"] == "m2_pouch mass_kg")
            item.pop("from", None)
            item.update(v=0.0185, src="human", conf="high", ev="scale")
        mass = lambda checks: next(i for i in checks["physics_vs_spec"]["inputs"] if i["name"] == "m2_pouch mass_kg")
        def card(value):
            def edit(text):
                data = yaml.safe_load(text)
                next(o for o in data["task"]["objects"] if o["id"] == "m2_pouch")["mass_kg"] = value
                return yaml.safe_dump(data)
            return edit
        for value in (None, dict(v=0.02, src="suggested", conf="low", ev="guess")):
            new, changed, replaced = self.refreshed(answer, card(value))
            self.assertEqual((mass(new)["v"], replaced), (0.0185, []))
            self.assertNotIn("physics_vs_spec", changed)
        new, changed, replaced = self.refreshed(answer, card(dict(v=0.02, src="measured", conf="high", ev="scale")))
        self.assertEqual((mass(new)["v"], replaced), (0.02, ["m2_pouch mass_kg = 0.0185"]))
        self.assertIn("physics_vs_spec", changed)

    def test_invalid_confidence_names_the_field(self):
        with self.assertRaisesRegex(skillkit.PreflightError, r"task_card.yaml > phases\[0\].timeout_s.conf"):
            self.refreshed(lambda checks: None, lambda text: re.sub(r"(timeout_s: \{v: 8, src: \w+, conf: )\w+", r"\1medium", text, count=1))

    def test_check_reports_a_broken_workspace(self):
        from argparse import Namespace
        with patch.object(skillkit, "preflight_refresh", side_effect=KeyError("commons")), patch("sys.stderr") as err:
            self.assertEqual(skillkit.cmd_check_preflight(Namespace(file=self.path, json=False)), 1)
        self.assertIn("commons", "".join(call.args[0] for call in err.write.call_args_list))

    def test_invalid_schema(self):
        self.data["schema"] = "wrong"
        with self.assertRaisesRegex(skillkit.PreflightError, "s1_preflight.yaml > schema"):
            skillkit.check_preflight(self.path, self.data)

    def test_duplicate_id(self):
        self.data["checks"][1]["id"] = self.data["checks"][0]["id"]
        with self.assertRaisesRegex(skillkit.PreflightError, r"checks\[1\].id"):
            skillkit.check_preflight(self.path, self.data)

    def test_missing_evidence(self):
        self.data["checks"][0]["status"] = "pass"
        with self.assertRaisesRegex(skillkit.PreflightError, "result.evidence"):
            skillkit.check_preflight(self.path, self.data)

    def test_overwrite(self):
        from argparse import Namespace
        with patch.object(Path, "write_text") as write:
            self.assertEqual(skillkit.cmd_preflight_init(Namespace(task_dir=EXAMPLE, out=None, force=False)), 1)
            write.assert_not_called()

    def test_exit_draft(self):
        from argparse import Namespace
        self.assertEqual(skillkit.cmd_check_preflight(Namespace(file=self.path, json=False)), 3)

    def test_exit_invalid(self):
        from argparse import Namespace
        self.assertEqual(skillkit.cmd_check_preflight(Namespace(file=EXAMPLE / "task_card.yaml", json=False)), 1)
