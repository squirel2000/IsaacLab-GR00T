import unittest
from pathlib import Path
from unittest.mock import patch
from fastapi.testclient import TestClient
from studio.http_app import create_app
from studio.model import StageState
from support import service

TID = "openarm-o6-pack-m2-pouch"


class SignoffTests(unittest.TestCase):
    def setUp(self):
        self.s = service(self, "packing", True)
        self.client = TestClient(create_app(self.s, "token", Path("web")), base_url="http://127.0.0.1",
                                 headers={"X-Studio-Token": "token"})
        self.passed = {"S0", "S1"}
        real = self.s.adapter.stage_states
        def states(task):
            return [StageState(x.stage_id, "passed" if x.stage_id in self.passed else "locked" if x.stage_id in ("S1", "S2") and x.stage_id not in self.passed and "S1" not in self.passed
                               else "unknown" if x.stage_id in ("S2", "S3", "S4", "S5", "S6") else x.status, x.summary, x.evidence) for x in real(task)]
        for patcher in (patch.object(self.s.adapter, "stage_states", side_effect=states), patch.object(self.s.annotations, "gate", return_value=None)):
            patcher.start()
            self.addCleanup(patcher.stop)
        self.file = self.s.root / "report.md"
        self.file.write_text("result")

    def stages(self):
        return {x["id"]: x for x in self.client.get("/api/tasks/" + TID).json()["stages"]}

    def sign(self, stage, **body):
        return self.client.post(f"/api/tasks/{TID}/stages/{stage}/signoff", json={"by": "reviewer", "evidence": ["report.md"], **body})

    def test_order(self):
        stages = self.stages()
        self.assertEqual([stages[s]["status"] for s in ("S2", "S3")], ["needs_human", "unknown"])
        self.assertEqual(stages["S3"]["signoff"]["waits_for"], "S2")
        self.assertNotIn("signoff", stages["S1"])
        response = self.sign("S3")
        self.assertEqual((response.status_code, response.json()["error"]), (409, "S2 is not passed"))
        for stage in ("S2", "S3", "S4", "S5", "S6"):
            self.assertEqual(self.client.get("/api/tasks").json()[0]["current_stage"], stage)
            self.assertEqual(self.client.get("/api/tasks").json()[0]["status"], "needs_human")
            response = self.sign(stage)
            self.assertEqual(response.status_code, 200, response.text)
            self.assertEqual(response.json()["status"], "passed")

    def test_evidence_is_required(self):
        for evidence, field in ((None, "evidence"), ([], "evidence"), (["missing.md"], "evidence"), (["../x"], "evidence"), (["/etc/hostname"], "evidence"), (["agents"], "evidence"), ("report.md", "evidence")):
            with self.subTest(evidence=evidence):
                response = self.sign("S2", evidence=evidence)
                self.assertEqual((response.status_code, response.json()["path"]), (422, field), response.text)
        self.assertEqual(self.sign("S2", by=" ").status_code, 400)
        self.assertFalse(self.s.signoffs.path.exists())
        self.assertEqual(self.sign("S2", evidence=[str(self.file), "report.md"]).json()["signoff"]["record"]["evidence"][0]["path"], "report.md")

    def test_changed_evidence_reopens(self):
        self.sign("S2")
        self.sign("S3")
        self.file.write_text("another result")
        stages = self.stages()
        self.assertEqual((stages["S2"]["status"], stages["S2"]["signoff"]["changed"]), ("needs_human", ["report.md"]))
        self.assertEqual((stages["S3"]["status"], stages["S3"]["signoff"]["waits_for"]), ("locked", "S2"))
        self.assertEqual(self.sign("S2").json()["status"], "passed")
        self.file.unlink()
        self.assertEqual(self.stages()["S2"]["status"], "needs_human")

    def test_earlier_stage_reopens(self):
        self.sign("S2")
        self.passed = {"S0"}
        stage = self.stages()["S2"]
        self.assertEqual((stage["status"], stage["signoff"]["waits_for"]), ("locked", "S1"))
        self.assertIsNotNone(stage["signoff"]["record"])
        self.passed = {"S0", "S1"}
        self.assertEqual(self.stages()["S2"]["status"], "passed")

    def test_withdraw(self):
        url = f"/api/tasks/{TID}/stages/S2/signoff/withdraw"
        self.assertEqual(self.client.post(url, json={"by": "reviewer"}).status_code, 409)
        self.sign("S2")
        self.assertEqual(self.client.post(url, json={"by": "reviewer"}).json()["status"], "needs_human")
        self.assertEqual(len(self.s.signoffs.path.read_text().splitlines()), 2)

    def test_other_stages_and_agents(self):
        self.assertEqual(self.sign("S7").status_code, 409)
        self.assertEqual(self.sign("S99").status_code, 404)
        self.assertNotIn("sign_off", Path("studio/mcp_server.py").read_text())

    def test_damaged_log(self):
        self.s.signoffs.path.write_text('{"event": "signed"}\n')
        response = self.client.get("/api/tasks/" + TID)
        self.assertEqual((response.status_code, response.json()["file"], response.json()["path"]), (422, "signoffs.jsonl", "line 1"))
