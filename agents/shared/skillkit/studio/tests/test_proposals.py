import unittest
import json
from unittest.mock import patch
from support import service
from studio.service import Conflict

class Proposals(unittest.TestCase):
    def setUp(self):
        self.s=service(self,"toybench",True)
        self.t="reach_target"
    def propose(self,value=7): return self.s.propose_field(self.t,"config",["episodes"],value,"human")
    def test_diff(self): self.assertIn('+  "episodes": 7',self.propose()["diff"])
    def test_preview(self):
        self.assertFalse(self.propose(0)["check_preview"]["ok"])
        self.assertTrue(self.s.run_check(self.t,"config")["ok"])
    def test_apply(self):
        p=self.propose()
        self.s.apply_proposal(p["id"],"person")
        self.assertEqual(self.s.read_document(self.t,"config")["data"]["episodes"],7)
    def test_audit(self):
        p=self.propose()
        self.s.apply_proposal(p["id"],"person")
        self.assertEqual(json.loads((self.s.store.directory/"audit.jsonl").read_text())["approved_by"],"person")
    def test_conflict(self):
        p,q=self.propose(),self.propose(9)
        self.s.apply_proposal(p["id"],"person")
        with self.assertRaises(Conflict): self.s.apply_proposal(q["id"],"person")
        self.assertEqual(self.s.get_proposal(q["id"])["status"],"conflict")
        self.assertEqual(self.s.read_document(self.t,"config")["data"]["episodes"],7)
    def test_reject(self):
        p=self.propose()
        self.assertEqual(self.s.reject_proposal(p["id"],"person","reason")["status"],"rejected")
        stored = self.s.get_proposal(p["id"])
        self.assertEqual(stored["rejected_by"], "person")
        self.assertEqual(stored["rejection_reason"], "reason")
        with self.assertRaises(Conflict): self.s.apply_proposal(p["id"],"person")
    def test_approval(self):
        with self.assertRaises(ValueError): self.s.apply_proposal(self.propose()["id"],"")
    def test_list(self):
        p=self.propose()
        self.assertEqual(self.s.list_proposals(self.t,"pending"),[p])

    def test_apply_checker_exception(self):
        p = self.propose()
        with patch.object(self.s.adapter, "check", side_effect=RuntimeError("checker failed")):
            self.s.apply_proposal(p["id"], "person")
        self.assertEqual(self.s.get_proposal(p["id"])["status"], "applied")
        self.assertEqual(self.s.read_document(self.t, "config")["data"]["episodes"], 7)
        rows = (self.s.store.directory / "audit.jsonl").read_text().splitlines()
        self.assertEqual(len(rows), 1)
        check = json.loads(rows[0])["check"]
        self.assertFalse(check["ok"])
        self.assertIn("checker failed", check["errors"][0])
