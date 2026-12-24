import re
import unittest
from unittest.mock import patch
from pathlib import Path
import yaml
from fastapi.testclient import TestClient
from studio.http_app import create_app
from studio.model import Readiness
from studio.adapter import NotSupported
from support import service

TID = "openarm-o6-pack-m2-pouch"


class PreflightStudio(unittest.TestCase):
    def setUp(self):
        self.s = service(self, "packing", True)
        self.a = self.s.adapter
        self.path = self.a._tasks()[TID] / "s1_preflight.yaml"
        self.client = TestClient(create_app(self.s, "token", Path("web")), base_url="http://127.0.0.1",
                                 headers={"X-Studio-Token": "token"})
        self.route = f"/api/tasks/{TID}/stages/S1"

    def test_s0_contract(self):
        self.assertEqual(self.a.stage_readiness(TID, "S0"), self.a.readiness(TID).to_dict())

    def test_s1_contract(self):
        result = self.a.stage_readiness(TID, "S1")
        self.assertEqual(result["todo"], 8)
        self.assertEqual(result["required"], sum(s["required"] for s in result["sections"]))

    def test_toy_contract(self):
        toy = service(self, "toybench", True).adapter
        self.assertTrue(toy.stage_readiness("reach_target", "evaluate")["ready"])
        with self.assertRaises(NotSupported):
            toy.stage_readiness("reach_target", "report")

    def test_route(self):
        response = self.client.get(self.route + "/readiness")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["todo"], 8)

    def test_locked(self):
        self.assertEqual([s.status for s in self.a.stage_states(TID)[1:3]], ["locked", "locked"])

    def test_needs_human(self):
        with patch.object(self.a, "readiness", return_value=Readiness(True, 0, 0, [])):
            self.assertEqual([s.status for s in self.a.stage_states(TID)[1:3]], ["needs_human", "locked"])

    def test_passed(self):
        data = yaml.safe_load(self.path.read_text())
        for check in data["checks"]:
            for item in check["inputs"]:
                if item["v"] is None:
                    item.update(v="answer", src="human", ev="human measurement")
            check["pass_if"].update(v="within 5 mm", src="human")
            check.update(status="pass", result=dict(v=True, evidence="report", run="run"))
        self.path.write_text(yaml.safe_dump(data))
        with patch.object(self.a, "readiness", return_value=Readiness(True, 0, 0, [])):
            states = self.a.stage_states(TID)
            self.assertEqual(states[1].status, "passed")
            self.assertNotEqual(states[2].status, "locked")

    def test_generate(self):
        self.path.unlink()
        with patch.object(self.a, "readiness", return_value=Readiness(True, 0, 0, [])):
            response = self.client.post(self.route + "/generate")
        self.assertEqual(response.status_code, 200, response.text)
        proposal = response.json()
        self.assertEqual(proposal["status"], "pending")
        self.assertFalse(self.path.exists())
        self.assertTrue(proposal["check_preview"]["ok"])
        with patch.object(self.a, "readiness", return_value=Readiness(True, 0, 0, [])):
            response = self.client.post("/api/proposals/" + proposal["id"] + "/apply", json={"approved_by": "human"})
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(self.path.read_text(), proposal["new_text"])

    def test_existing_generate(self):
        response = self.client.post(self.route + "/generate")
        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.json()["error"], "Preflight already exists")
        self.assertTrue(response.json()["file"].endswith("s1_preflight.yaml"))
        self.assertEqual(response.json()["path"], "$")

    def test_result_approved_during_the_refresh(self):
        card = self.path.parent / "task_card.yaml"
        card.write_text(card.read_text().replace("timeout_s: {v: 8,", "timeout_s: {v: 13,", 1))
        generate = self.a.generate_stage
        def late(*args):
            out = generate(*args)
            self.path.write_text(self.path.read_text() + "# approved in between\n")
            return out
        with patch.object(self.a, "readiness", return_value=Readiness(True, 0, 0, [])):
            with patch.object(self.a, "generate_stage", side_effect=late):
                proposal = self.client.post(self.route + "/generate").json()
            applied = self.client.post("/api/proposals/" + proposal["id"] + "/apply", json={"approved_by": "human"})
        self.assertEqual(applied.status_code, 409, applied.text)
        self.assertIn("# approved in between", self.path.read_text())

    def test_replaced_answers_are_named(self):
        ref, text = self.a._preflight_ref(TID), self.path.read_text()
        with patch.object(self.a, "generate_stage", return_value=(ref, text, ["pouch mass_kg = 0.0185"])):
            note = self.client.post(self.route + "/generate").json()["note"]
        self.assertTrue(note.endswith("these answers are replaced: pouch mass_kg = 0.0185"), note)

    def test_unreadable_source_is_reported(self):
        card = self.path.parent / "task_card.yaml"
        card.write_text(re.sub(r"(timeout_s: \{v: 8, src: \w+, conf: )\w+", r"\1medium", card.read_text(), count=1))
        result = self.a.stage_readiness(TID, "S1")
        self.assertFalse(result["ready"])
        self.assertIn("task_card.yaml > phases[0].timeout_s.conf", result["error"])
        self.assertNotIn(str(self.a.ws.root), result["error"])

    def test_record_result_keeps_a_later_limit(self):
        route = f"/api/tasks/{TID}/documents/s1_preflight/proposals"
        edits = [dict(path=["checks", 4, "status"], value="n/a"), dict(path=["checks", 4, "result", "evidence"], value="report.md"),
                 dict(path=["checks", 4, "reason"], value="no timer", add=True)]
        data = yaml.safe_load(self.path.read_text())
        data["checks"][4]["pass_if"].update(v="factor 1.5", src="human")
        self.path.write_text(yaml.safe_dump(data, sort_keys=False))
        proposal = self.client.post(route, json={"edits": edits}).json()
        self.assertTrue(proposal["check_preview"]["ok"], proposal)
        check = yaml.safe_load(proposal["new_text"])["checks"][4]
        self.assertEqual((check["pass_if"]["v"], check["status"], check["reason"]), ("factor 1.5", "n/a", "no timer"))
        self.assertLess(max(map(len, proposal["diff"].splitlines())), 300)

    def test_outdated_inputs(self):
        folder = self.path.parent
        data = yaml.safe_load(self.path.read_text())
        for check in data["checks"]:
            check.update(status="pass", result=dict(v=True, evidence="report", run="run"))
        data["checks"][4]["pass_if"].update(v="factor 1.5", src="human")
        self.path.write_text(yaml.safe_dump(data))
        self.assertEqual(self.a.stage_readiness(TID, "S1")["stale"], [])
        card = (folder / "task_card.yaml").read_text()
        (folder / "task_card.yaml").write_text(card.replace("timeout_s: {v: 8,", "timeout_s: {v: 13,", 1))
        ready = Readiness(True, 0, 0, [])
        self.assertEqual(self.a.stage_readiness(TID, "S1")["stale"], ["time_scale"])
        with patch.object(self.a, "readiness", return_value=ready):
            self.assertEqual(self.a.stage_states(TID)[1].summary["en"], "Inputs outdated for 1 checks")
            proposal = self.client.post(self.route + "/generate").json()
            self.assertTrue(proposal["check_preview"]["ok"])
            applied = self.client.post("/api/proposals/" + proposal["id"] + "/apply", json={"approved_by": "human"})
        self.assertEqual(applied.status_code, 200, applied.text)
        result = self.a.stage_readiness(TID, "S1")
        self.assertEqual((result["stale"], result["todo"], result["passed"]), ([], 1, 7))
        scale = next(s["check"] for s in result["sections"] if s["id"] == "time_scale")
        self.assertEqual(scale["pass_if"]["v"], "factor 1.5")
        self.assertEqual(next(i["v"] for i in scale["inputs"] if i["name"] == "reach timeout_s"), 13)

    def test_locked_generate(self):
        self.path.unlink()
        response = self.client.post(self.route + "/generate")
        self.assertEqual(response.status_code, 409, response.text)
        self.assertTrue(response.json()["file"].endswith("s1_preflight.yaml"))
        self.assertEqual(response.json()["path"], "$")
        self.assertFalse(self.path.exists())
        self.assertEqual(self.s.list_proposals(), [])

    def test_invalid_replacement(self):
        response = self.client.post(f"/api/tasks/{TID}/documents/s1_preflight/proposals",
                                    json={"replace": {"value": "answer"}})
        self.assertEqual(response.status_code, 400)
        self.assertTrue(response.json()["file"].endswith("s1_preflight.yaml"))
        self.assertEqual(response.json()["path"], "replace")

    def test_missing(self):
        self.path.unlink()
        self.assertTrue(self.client.get(self.route + "/readiness").json()["missing"])
        with patch.object(self.a, "readiness", return_value=Readiness(True, 0, 0, [])):
            state = self.a.stage_states(TID)[1]
        self.assertEqual(state.status, "needs_human")
        self.assertIn("s1_preflight.yaml missing", state.summary["en"])

    def test_locked_stage_evidence(self):
        self.path.unlink()
        report = self.path.parent / "existing_report.md"
        report.write_text("Prior evidence")
        relative = str(report.relative_to(self.a.ws.root))
        self.a.config["stage_evidence"] = {"S1": [relative], "S2": [relative]}
        with patch.object(self.a, "readiness", return_value=Readiness(True, 0, 0, [])):
            states = self.a.stage_states(TID)
        self.assertEqual(states[2].status, "locked")
        for state in states[1:3]:
            self.assertIn({"label": report.name, "path": relative}, state.evidence)

    def test_check_preview_relative_path(self):
        relative = str(self.path.relative_to(self.a.ws.root))
        for text, field in (("checks: wrong", "schema"), ("[]", "$"), ("[", "$")):
            with self.subTest(text=text):
                report = self.a.check(TID, "s1_preflight", text)
                self.assertFalse(report.ok)
                self.assertTrue(report.errors[0].startswith(f"{relative} > {field}: "), report.errors)

    def test_malformed(self):
        self.path.write_text("checks: wrong")
        response = self.client.get(self.route + "/readiness")
        self.assertEqual(response.status_code, 422)
        self.assertEqual(response.json()["path"], "schema")
        doc = self.client.get(f"/api/tasks/{TID}/documents/s1_preflight")
        self.assertEqual(doc.status_code, 200)
        self.assertEqual(doc.json()["text"], "checks: wrong")

    def unbind_head_camera(self):
        """Recreate the pre-fill state: head_cam unbound, head cameras without calibration."""
        folder = self.path.parent
        manifest = yaml.safe_load((folder / "sensor_manifest.yaml").read_text())
        manifest["channels"][0].pop("embodiment_cameras")
        (folder / "sensor_manifest.yaml").write_text(yaml.safe_dump(manifest, sort_keys=False))
        task = yaml.safe_load((folder / "task_card.yaml").read_text())["task"]
        robot_path = self.a.ws.root / task["embodiment"]
        robot = yaml.safe_load(robot_path.read_text())
        for camera in robot["cameras"]:
            if camera["id"].startswith("zed"):
                camera.update(intrinsics=None, extrinsic=None)
        robot_path.write_text(yaml.safe_dump(robot, sort_keys=False))
        self.path.write_text(self.a.kit.preflight_text(folder))

    def test_answer_proposal(self):
        self.unbind_head_camera()
        data = yaml.safe_load(self.path.read_text())
        input = data["checks"][1]["inputs"][0]
        self.assertIsNone(input["v"])
        before = self.path.read_text()
        response = self.client.post(f"/api/tasks/{TID}/documents/s1_preflight/proposals",
                                   json={"replace": {"path": ["checks", 1, "inputs", 0],
                                                     "value": {"name": input["name"], "v": ["zed_left"], "src": "human",
                                                               "conf": "high", "ev": "human measurement"}}})
        self.assertEqual(response.status_code, 200, response.text)
        self.assertTrue(response.json()["check_preview"]["ok"])
        self.assertEqual(self.path.read_text(), before)
        applied = self.client.post("/api/proposals/" + response.json()["id"] + "/apply",
                                   json={"approved_by": "human"})
        self.assertEqual(applied.status_code, 200, applied.text)
        readiness = self.client.get(self.route + "/readiness").json()
        required = [item["message"] for item in readiness["sections"][1]["items"]
                    if item["level"] == "required"]
        self.assertTrue(any("zed_left intrinsics" in message for message in required), required)
        self.assertTrue(any("zed_left extrinsic" in message for message in required), required)
        self.assertFalse(any("Which embodiment camera(s) does head_cam" in message for message in required))

    def test_generate_conflict(self):
        self.path.unlink()
        with patch.object(self.a, "readiness", return_value=Readiness(True, 0, 0, [])):
            proposal = self.client.post(self.route + "/generate").json()
            other = self.client.post(self.route + "/generate").json()
            self.assertEqual(self.client.post("/api/proposals/" + proposal["id"] + "/apply",
                                             json={"approved_by": "human"}).status_code, 200)
            self.assertEqual(self.client.post("/api/proposals/" + other["id"] + "/apply",
                                             json={"approved_by": "human"}).status_code, 409)
