import unittest
from support import service
from test_episodes import packing_fixture
from studio.model import *
from studio.adapter import NotSupported

class Conformance(unittest.TestCase):
    def test_contract(self):
        for name in ("packing", "toybench"):
            with self.subTest(adapter=name):
                a = service(self,name,True).adapter
                if name == "packing":
                    packing_fixture(a)
                caps = a.capabilities()
                self.assertIsInstance(caps,Capabilities)
                tasks = a.list_tasks()
                self.assertTrue(tasks)
                for task in tasks:
                    self.assertIsInstance(task,TaskSummary)
                    stages = a.stages(task.id)
                    states = a.stage_states(task.id)
                    self.assertEqual([s.id for s in stages],[s.stage_id for s in states])
                    self.assertTrue(all(isinstance(s,StageDef) for s in stages))
                    self.assertTrue(all(isinstance(s,StageState) for s in states))
                    for doc in a.documents(task.id):
                        self.assertIsInstance(doc,DocumentRef)
                        if doc.check:
                            self.assertIsInstance(a.check(task.id,doc.id),CheckReport)
                        else:
                            with self.assertRaises(NotSupported): a.check(task.id,doc.id)
                    self.assertTrue(all(isinstance(r,ResultRow) for r in a.results(task.id)))
                    self.assertEqual(a.runs(task.id),[])
                tid=tasks[0].id
                if caps.episodes:
                    rows = a.list_episodes(tid, {})
                    self.assertTrue(rows)
                    self.assertTrue(all(isinstance(row, EpisodeSummary) for row in rows))
                    for row in rows:
                        ep = a.get_episode(tid, row.id)
                        self.assertIsInstance(ep, Episode)
                        self.assertEqual(ep.summary, row)
                        self.assertTrue(ep.cameras)
                        self.assertTrue(ep.tiers)
                        for camera in ep.cameras:
                            path = a.media_path(tid, row.id, camera["media_id"]).resolve()
                            self.assertTrue(path.is_file())
                            self.assertTrue(any(path.is_relative_to(root.resolve()) for root in a.media_roots()))
                        for tier in ep.tiers:
                            self.assertIn(tier["source"], {"recorded", "annotated", "heuristic"})
                            self.assertIsInstance(tier["segments"], list)
                        self.assertLessEqual(len(ep.signals["state"]), 400)
                else:
                    for fn, args in ((a.list_episodes, (tid, {})), (a.get_episode, (tid, "0")),
                                     (a.media_path, (tid, "0", "camera"))):
                        with self.assertRaises(NotSupported):
                            fn(*args)
                if caps.launch:
                    r=a.launch(tid,stages[1].id,{"delay":1})
                    self.assertIsInstance(r,RunInfo)
                    self.assertIsInstance(a.run_events(r.id),list)
                    self.assertIsInstance(a.stop(r.id),RunInfo)
                else:
                    for fn,args in ((a.launch,(tid,stages[0].id,{})),(a.stop,("x",)),(a.run_events,("x",))):
                        with self.assertRaises(NotSupported): fn(*args)
    def test_packing_example(self):
        a=service(self,"packing").adapter
        tid="openarm-o6-pack-m2-pouch"
        states=a.stage_states(tid)
        self.assertEqual(len(states),9)
        self.assertEqual(states[0].status,"needs_human")
        self.assertEqual(states[8].status,"passed")
        self.assertEqual(len(a.check(tid,"task_card").questions),23)
        row=a.results(tid)[-1]
        self.assertEqual((row.k,row.n),(20,20))
        self.assertAlmostEqual(row.wilson_lb,.839,places=3)
    def test_packing_results_include_the_admission_of_the_graph(self):
        a=service(self,"packing").adapter
        tid="openarm-o6-pack-m2-pouch"
        rows=[r for r in a.results(tid) if r.split=="admission"]
        self.assertTrue(rows)
        self.assertTrue(all(r.id.startswith("graph.collect.packing.v") for r in rows))
        self.assertEqual((rows[0].k,rows[0].n),(50,50))
    def test_packing_short_title(self):
        from studio.adapters.packing import short_title
        self.assertEqual(short_title("pick the pouch"),"pick the pouch")
        self.assertEqual(short_title("pick the pouch and drop it; done when it lies inside",40),"pick the pouch and drop it")
        self.assertEqual(short_title("pick the pouch, and drop it",17),"pick the pouch…")
        a=service(self,"packing").adapter
        self.assertTrue(all(not t.title.endswith((" ",",",";")) for t in a.list_tasks()))
    def test_toy_tasks(self):
        a=service(self,"toybench").adapter
        self.assertEqual(len(a.list_tasks()),6)
        self.assertEqual([s.id for s in a.stages("reach_target")],["setup","evaluate","report"])

    def test_packing_draft_cards(self):
        s = service(self, "packing", True)
        folder = s.adapter.folders[0]
        for name, content in (("draft", "task: {summary: draft}"),
                              ("malformed", "task: ["),
                              ("missing_summary", "task: {id: missing_summary}")):
            (folder / name).mkdir()
            (folder / name / "task_card.yaml").write_text(content)
        tid = "openarm-o6-pack-m2-pouch"
        with self.assertLogs("studio.adapters.packing", level="WARNING") as logs:
            tasks = {t.id: t for t in s.adapter.list_tasks()}
            self.assertIn(tid, tasks)
            self.assertEqual(tasks["missing_summary"].status, "failed")
            self.assertEqual(len(tasks), 2)
        self.assertTrue(any("draft" in msg for msg in logs.output))
        self.assertTrue(any("malformed" in msg for msg in logs.output))

    def test_packing_malformed_steps(self):
        import yaml
        s = service(self, "packing", True)
        tid = "openarm-o6-pack-m2-pouch"
        path = s.adapter._tasks()[tid] / "task_card.yaml"
        original = path.read_text()
        for steps in ("approach, descend", ["text"]):
            with self.subTest(steps=steps):
                path.write_text(original)
                card = yaml.safe_load(original)
                card["phases"][0]["steps"] = steps
                edited = yaml.safe_dump(card)
                proposal = s.propose_text(tid, "task_card", edited, "human")
                self.assertFalse(proposal["check_preview"]["ok"])
                path.write_text(edited)
                tasks = {t["id"]: t for t in s.list_tasks()}
                self.assertEqual(tasks[tid]["status"], "failed")
                self.assertEqual(s.get_task(tid)["stages"][0]["status"], "failed")
                self.assertFalse(s.get_readiness(tid)["ready"])

    def test_packing_identity_preview(self):
        import yaml
        s = service(self, "packing", True)
        tid = "openarm-o6-pack-m2-pouch"
        doc = s.read_document(tid, "task_card")
        for key in ("id", "summary"):
            with self.subTest(key=key):
                card = yaml.safe_load(doc["text"])
                del card["task"][key]
                p = s.propose_text(tid, "task_card", yaml.safe_dump(card), "human")
                self.assertFalse(p["check_preview"]["ok"])
        p = s.propose_field(tid, "task_card", ["task", "id"], "changed", "human")
        self.assertFalse(p["check_preview"]["ok"])
        self.assertEqual(s.read_document(tid, "task_card")["text"], doc["text"])

    def test_packing_embodiment_document_scope(self):
        import yaml
        a = service(self, "packing", True).adapter
        tid = "openarm-o6-pack-m2-pouch"
        path = a._tasks()[tid] / "task_card.yaml"
        card = yaml.safe_load(path.read_text())
        self.assertIn("embodiment", {doc.id for doc in a.documents(tid)})
        card["task"]["embodiment"] = "workspace.yaml"
        path.write_text(yaml.safe_dump(card))
        self.assertNotIn("embodiment", {doc.id for doc in a.documents(tid)})

    def test_readiness_contract(self):
        for name in ("packing", "toybench"):
            a = service(self, name).adapter
            self.assertTrue(a.capabilities().readiness)
            for task in a.list_tasks():
                result = a.readiness(task.id)
                self.assertIsInstance(result, Readiness)
                self.assertEqual(result.required, sum(s.required for s in result.sections))
                self.assertEqual(result.confirm, sum(s.confirm for s in result.sections))
                self.assertEqual(result.ready, not (result.required or result.confirm))

    def test_packing_gate(self):
        a = service(self, "packing").adapter
        tid = "openarm-o6-pack-m2-pouch"
        self.assertFalse(a.readiness(tid).ready)
        self.assertEqual([s.status for s in a.stage_states(tid)[:2]], ["needs_human", "locked"])

    def test_toy_gate(self):
        a = service(self, "toybench").adapter
        self.assertTrue(a.readiness("reach_target").ready)
        self.assertFalse(a.readiness("insert_peg").ready)
        self.assertEqual(a.stage_states("insert_peg")[1].status, "locked")
        with self.assertRaises(ValueError):
            a.launch("insert_peg", "evaluate", {})

    def test_toy_missing_config(self):
        import json
        a = service(self, "toybench", True).adapter
        path = a.folder / "reach_target.json"
        path.write_text(json.dumps({}))
        self.assertEqual(a.readiness("reach_target").required, 3)
        self.assertEqual(a.stage_states("reach_target")[1].status, "locked")

    def test_episodes_disabled_contract(self):
        a = service(self, "packing", True).adapter
        self.assertFalse(a.capabilities().episodes)
        tid = a.episode_task
        for fn, args in ((a.list_episodes, (tid, {})), (a.get_episode, (tid, "0")),
                         (a.media_path, (tid, "0", "camera"))):
            with self.assertRaises(NotSupported):
                fn(*args)
