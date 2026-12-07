"""CPU registry, tamper rejection and frozen entry checks."""
import importlib.util
import hashlib
import json
from pathlib import Path
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch

HERE = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location("registry_verifier", HERE / "verify_registry.py")
v = importlib.util.module_from_spec(spec)
spec.loader.exec_module(v)


class RegistryTests(unittest.TestCase):
    def test_registry(self):
        self.assertGreater(v.verify()[0], 0)

    def test_leak_rejected_without_echo(self):
        token = "synthetic_private_condition"
        path = Mock()
        path.read_bytes.side_effect = [b"safe", token.encode()]
        v.assert_no_conditions([path], [token])
        with self.assertRaisesRegex(ValueError, "^sealed condition disclosure detected$"):
            v.assert_no_conditions([path], [token])

    def test_condition_formats(self):
        row = {"condition": ["synthetic_private_condition", 1, 2, 3, 4], "seed": 12345}
        tokens = set(v.condition_tokens([row]))
        self.assertIn(row["condition"][0], tokens)
        self.assertIn(json.dumps(row["condition"]), tokens)
        self.assertNotIn(str(row["seed"]), tokens)

    def test_tampered_registry_rejected(self):
        read_bytes = Path.read_bytes
        original = json.loads(read_bytes(HERE / "skill.json"))
        cases = [("manifest_sha256", "0" * 64, "manifest digest mismatch"),
                 ("route_flags", [], "route flags mismatch"),
                 ("evidence", [{"path": (HERE / "SKILL.md").relative_to(v.ROOT).as_posix(),
                                "sha256": "0" * 64}], "evidence digest mismatch")]
        for key, value, message in cases:
            data = dict(original, **{key: value})

            def read(path):
                if path == HERE / "skill.json":
                    return json.dumps(data).encode()
                return read_bytes(path)

            with self.subTest(key=key), patch.object(Path, "read_bytes", read):
                with self.assertRaisesRegex(ValueError, "^" + message + "$"):
                    v.verify()

    def test_snapshot_pin_tamper_rejected(self):
        data = json.loads((HERE / "skill.json").read_bytes())
        with patch.object(Path, "read_text", return_value=f"{'0' * 64}  {v.MANIFEST}\n"):
            with self.assertRaisesRegex(ValueError, "^manifest pin mismatch$"):
                v.verify_snapshot(data)

    def test_admission_digest_tamper_rejected(self):
        deployed = json.loads((HERE / "DEPLOYED.json").read_bytes())
        deployed["admission"]["sha256"] = "0" * 64
        with self.assertRaisesRegex(ValueError, "^admission digest mismatch$"):
            v.verify_admission(deployed, [], v.ROOT)

    def test_snapshot_runtime_parser_and_relocation(self):
        data = json.loads((HERE / "skill.json").read_bytes())
        runner = v.load_module("registry_runtime_test", HERE / "run_snapshot.py")
        bootstrap, entries = v.verify_snapshot(data)
        snapshot = v.paths.repo_path(v.ROOT, data["snapshot"])
        fixture = HERE / "synthetic_output"
        row = {"condition": ["FAKE_TRAIN", 0., 0., 0., 0.], "seed": 12345}
        with patch.object(sys, "path", sys.path[:]), patch.object(sys, "meta_path", sys.meta_path[:]):
            bootstrap.SNAP = snapshot
            bootstrap.configure(entries)
            import admission_route as route
            from cpu_args import lab_parser

            argv = route.command(row, fixture)
            args = lab_parser(route.LAB_SOURCE)(argv)
            self.assertEqual(argv[-8:-2], data["route_flags"])
            self.assertEqual(args["out"], fixture)
            self.assertEqual(args["eps_velocity"], .001)
            self.assertTrue(args["fh_slip_detect"] and args["fh_slip_correct"])
            self.assertGreater(bootstrap.check_loaded(entries), 0)
            frozen = v.load_module("registry_frozen_entry_test", snapshot / "sim_entry.py")
            code = runner.simulator_code(frozen, route, fixture)
            self.assertIn(str(fixture), code.co_consts)
        self.assertFalse(fixture.exists())

    def test_external_plan_digest_and_cardinality(self):
        runner = v.load_module("registry_runtime_plan_test", HERE / "run_snapshot.py")
        directory = HERE / "synthetic_plan"
        rows = [{"seed": idx} for idx in range(40)]
        payload = json.dumps(rows).encode()
        sha = hashlib.sha256(payload).hexdigest()
        with patch.object(Path, "read_bytes", return_value=payload), patch.object(
            Path, "read_text", return_value=f"{sha}  heldout.json\n",
        ):
            self.assertEqual(runner.read_plan(directory), (rows, sha))
        with patch.object(Path, "read_bytes", return_value=payload), patch.object(
            Path, "read_text", return_value=f"{'0' * 64}  heldout.json\n",
        ):
            with self.assertRaisesRegex(ValueError, "^external plan digest mismatch$"):
                runner.read_plan(directory)
        short_payload = json.dumps(rows[:-1]).encode()
        short_sha = hashlib.sha256(short_payload).hexdigest()
        with patch.object(Path, "read_bytes", return_value=short_payload), patch.object(
            Path, "read_text", return_value=f"{short_sha}  heldout.json\n",
        ):
            with self.assertRaisesRegex(ValueError, "^external plan cardinality mismatch$"):
                runner.read_plan(directory)

    def test_redacted_label_keeps_full_condition_checks(self):
        rows = [{"condition": ["synthetic_placeholder", n, 2, 3, 4]} for n in (1, 2)]
        tokens = set(v.condition_tokens(rows))
        self.assertNotIn("synthetic_placeholder", tokens)
        self.assertIn(json.dumps(rows[0]["condition"]), tokens)
        self.assertIn(json.dumps(rows[1]["condition"]), tokens)

    def test_registration_has_only_relative_paths(self):
        absolute_path = re.compile(r"""(?:^|[\s`"']|=)/(?:[\w.~+-]+/)*[\w.~+-]+""", re.MULTILINE)
        for path in HERE.rglob("*"):
            if path.is_file():
                with self.subTest(file=path.name):
                    source = path.read_text()
                    self.assertNotIn("/" + "home/", source)
                    self.assertNotRegex(source, absolute_path)

    def test_root_discovery_in_copied_tree(self):
        with tempfile.TemporaryDirectory() as temp:
            fake_root = Path(temp) / "checkout"
            copied = fake_root / HERE.relative_to(v.ROOT)
            shutil.copytree(HERE, copied)
            (fake_root / "workspace.yaml").write_text("tactilebot: agents/tactilebot\n")
            paths = v.load_module("copied_hdmi_registry_paths", copied / "paths.py")
            self.assertEqual(paths.find_repo_root(), fake_root)

    def test_snapshot_pin_manifest_and_route_match_archive(self):
        archive = v.ROOT / v.ARCHIVE
        for filename in ("skill.json", "DEPLOYED.json"):
            tracked = json.loads((HERE / filename).read_bytes())
            frozen = json.loads((archive / filename).read_bytes())
            snapshot = v.paths.repo_path(v.ROOT, tracked["snapshot"])
            self.assertEqual(snapshot, Path(frozen["snapshot"]))
            self.assertEqual(tracked["manifest_sha256"], frozen["manifest_sha256"])
            self.assertEqual(v.digest(snapshot / v.MANIFEST), frozen["manifest_sha256"])
            if filename == "skill.json":
                self.assertEqual(v.paths.repo_path(v.ROOT, tracked["pin_path"]), Path(frozen["pin_path"]))
                for key in ("route_flags", "route_extra", "route_common", "command_builder"):
                    self.assertEqual(tracked[key], frozen[key])

    def test_entry_refuses_existing_output_and_bad_plan_digest(self):
        with tempfile.TemporaryDirectory() as temp:
            plan = Path(temp)
            (plan / "heldout.json").write_text("[]")
            (plan / "heldout.sha256").write_text(f"{'0' * 64}  heldout.json\n")
            for out, error in ((plan, "FileExistsError"), (plan / "fresh", "ValueError")):
                with self.subTest(error=error):
                    result = subprocess.run(
                        [sys.executable, "-I", "-B", str(HERE / "run_snapshot.py"), "1",
                         "--plan-dir", str(plan), "--out", str(out)],
                        env=dict(os.environ, DISPLAY=":0", CUDA_VISIBLE_DEVICES=""),
                        capture_output=True, text=True, check=False,
                    )
                    self.assertEqual(result.returncode, 1)
                    self.assertEqual(result.stdout, "")
                    self.assertEqual(result.stderr, f"v5.1 entry failed ({error})\n")
            self.assertFalse((plan / "fresh").exists())


if __name__ == "__main__":
    unittest.main(verbosity=1)
