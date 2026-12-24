import unittest
from pathlib import Path
from fastapi.testclient import TestClient
from unittest.mock import patch
from studio.model import CheckReport
from studio.http_app import create_app
from support import service

class HTTP(unittest.TestCase):
    def client(self,s):
        return TestClient(create_app(s,"token",Path("web")),base_url="http://127.0.0.1",headers={"X-Studio-Token":"token"})
    def test_flow(self):
        for name,path,value in (("packing",["task","summary"],"Changed"),("toybench",["episodes"],8)):
            with self.subTest(adapter=name):
                s=service(self,name,True)
                c=self.client(s)
                self.assertEqual(c.get("/api/info").json()["name"],name)
                tid=c.get("/api/tasks").json()[0]["id"]
                base="/api/tasks/"+tid
                task=c.get(base).json()
                doc=task["stages"][0]["documents"][0]["id"]
                route=base+"/documents/"+doc
                old=c.get(route).json()["text"]
                p=c.post(route+"/proposals",json={"path":path,"value":value}).json()
                self.assertEqual(c.get(route).json()["text"],old)
                self.assertEqual(c.post("/api/proposals/"+p["id"]+"/apply",json={"approved_by":"reviewer"}).status_code,200)
                self.assertEqual(c.get(route).json()["text"],p["new_text"])
                self.assertTrue(c.post(route+"/check").json()["ok"])
                self.assertTrue(c.get(base+"/results").json())
    def test_page_files_are_revalidated(self):
        c=self.client(service(self,"toybench"))
        for path in ("/","/app.js","/style.css"):
            self.assertEqual(c.get(path).headers["Cache-Control"],"no-cache")
        etag=c.get("/app.js").headers["ETag"]
        self.assertEqual(c.get("/app.js",headers={"If-None-Match":etag}).status_code,304)
    def test_live(self):
        s=service(self,"toybench")
        c=self.client(s)
        base="/api/tasks/reach_target/runs"
        r=c.post(base,json={"stage_id":"evaluate","spec":{"delay":0,"episodes":3}}).json()
        route="/api/runs/"+r["id"]
        self.assertIn("event: end",c.get(route+"/stream").text)
        self.assertEqual(len(c.get(route+"/events").json()),3)
        r=c.post(base,json={"stage_id":"evaluate","spec":{"delay":1}}).json()
        self.assertEqual(c.post("/api/runs/"+r["id"]+"/stop").json()["state"],"stopped")
    def test_exact_bytes(self):
        s=service(self,"toybench",True)
        c=self.client(s)
        route="/api/tasks/reach_target/documents/config"
        old=c.get(route).json()["text"]
        p=c.post(route+"/proposals",json={"path":["episodes"],"value":42}).json()
        c.post("/api/proposals/"+p["id"]+"/apply",json={"approved_by":"person"})
        self.assertEqual(c.get(route).json()["text"],old.replace('"episodes": 5','"episodes": 42'))
    def test_index(self):
        c=self.client(service(self,"toybench"))
        self.assertIn('content="token"',c.get("/").text)

    def test_missing_body_keys(self):
        c = self.client(service(self, "toybench"))
        route = "/api/tasks/reach_target/documents/config"
        for endpoint, body in (("proposals", {}), ("proposals", {"path": ["episodes"]}),
                               ("proposals", {"value": 8}), ("prompt", {})):
            with self.subTest(endpoint=endpoint, body=body):
                response = c.post(route + "/" + endpoint, json=body)
                self.assertEqual(response.status_code, 400)
                self.assertIn("requires", response.json()["error"])

    def test_shared_document(self):
        c = self.client(service(self, "packing"))
        base = "/api/tasks/openarm-o6-pack-m2-pouch"
        task = c.get(base).json()
        refs = {d["id"]: d for stage in task["stages"] for d in stage["documents"]}
        self.assertTrue(refs["environment"]["shared"])
        self.assertFalse(refs["task_card"]["shared"])
        self.assertTrue(c.get(base + "/documents/environment").json()["ref"]["shared"])

    def test_readiness(self):
        s = service(self, "packing")
        tid = s.list_tasks()[0]["id"]
        result = self.client(s).get(f"/api/tasks/{tid}/readiness")
        self.assertEqual(result.status_code, 200)
        # With collected episodes on this machine the annotation adds its own reason.
        body = result.json()
        body.pop("annotation_reason", None)
        self.assertEqual(body, s.adapter.kit.readiness(s.adapter._tasks()[tid]))

    def test_readiness_malformed_documents(self):
        import yaml
        s = service(self, "packing", True)
        tid = s.list_tasks()[0]["id"]
        c = self.client(s)
        base = f"/api/tasks/{tid}"
        for doc_id, key, item_path in (
                ("task_card", "phases", "card.phases[0]"),
                ("sensor_manifest", "channels", "manifest.channels[0]")):
            with self.subTest(doc=doc_id):
                path = s.adapter._tasks()[tid] / (doc_id + ".yaml")
                original = path.read_text()
                data = yaml.safe_load(original)
                data[key][0] = "text"
                path.write_text(yaml.safe_dump(data))
                try:
                    response = c.get(base + "/readiness")
                    self.assertEqual(response.status_code, 422)
                    self.assertEqual(set(response.json()), {"error", "file", "path", "status"})
                    self.assertTrue(response.json()["file"].endswith(doc_id + ".yaml"))
                    self.assertEqual(response.json()["path"], item_path.split(".", 1)[1])
                    self.assertFalse(s.get_readiness(tid)["ready"])
                    detail = c.get(base)
                    self.assertEqual(detail.status_code, 200)
                    task = detail.json()
                    self.assertEqual(task["stages"][0]["status"], "failed")
                    self.assertEqual(task["stages"][1]["status"], "locked")
                    self.assertIn(response.json()["file"] + " > " + response.json()["path"],
                                  task["stages"][0]["summary"])
                    for doc in ("task_card", "sensor_manifest", "embodiment"):
                        self.assertEqual(c.get(base + "/documents/" + doc).status_code, 200)
                finally:
                    path.write_text(original)

    def test_launch_body(self):
        c = self.client(service(self, "toybench"))
        route = "/api/tasks/reach_target/runs"
        for response in (c.post(route), c.post(route, json=[]), c.post(route, json={}),
                         c.post(route, json={"stage_id":"evaluate", "spec":[]})):
            self.assertEqual(response.status_code, 400)
            self.assertIn("error", response.json())

    def test_stream_thread(self):
        import threading
        s = service(self, "toybench")
        c = self.client(s)
        run = s.launch("reach_target", "evaluate", {"episodes": 1, "delay": 0})
        original = s.run_events
        threads = []
        def events(*args):
            threads.append(threading.current_thread().name)
            return original(*args)
        s.run_events = events
        self.assertIn("event: end", c.get(f"/api/runs/{run['id']}/stream").text)
        self.assertTrue(threads)
        self.assertTrue(all(name.startswith("asyncio_") for name in threads))

    def test_multi_field_proposal(self):
        s = service(self, "packing", True)
        c = self.client(s)
        tid = s.list_tasks()[0]["id"]
        route = f"/api/tasks/{tid}/documents/task_card"
        old = c.get(route).json()["text"]
        path = ["phases", 0, "steps", 0, "end"]
        result = c.post(route+"/proposals", json={"edits":[
            {"path":path+["src"], "value":"human"},
            {"path":path+["conf"], "value":"high"}]})
        self.assertEqual(result.status_code, 200)
        proposal = result.json()
        self.assertEqual(len(proposal["check_preview"]["questions"]), 22)
        self.assertEqual(c.get(route).json()["text"], old)
        self.assertEqual(c.post("/api/proposals/"+proposal["id"]+"/apply",
                                json={"approved_by":"reviewer"}).status_code, 200)
        self.assertEqual(c.get(route).json()["text"], proposal["new_text"])

    def test_draft_does_not_block_tasks(self):
        s = service(self, "packing", True)
        folder = s.adapter.folders[0]/"draft"
        folder.mkdir()
        (folder/"task_card.yaml").write_text("task: {id: draft_x}")
        c = self.client(s)
        response = c.get("/api/tasks")
        self.assertEqual(response.status_code, 200)
        rows = {row["id"]: row for row in response.json()}
        self.assertEqual(rows["draft_x"]["status"], "failed")
        self.assertEqual(c.get("/api/tasks/openarm-o6-pack-m2-pouch").status_code, 200)
        self.assertEqual(c.get("/api/tasks/draft_x").status_code, 200)
        self.assertEqual(c.get("/api/tasks/draft_x/documents/task_card").status_code, 200)

    def test_answer_open_question(self):
        s=service(self,"packing",True)
        c=self.client(s)
        route="/api/tasks/"+s.adapter.episode_task+"/documents/task_card"
        question=c.get(route).json()["data"]["open_questions"][0]
        for body,status in ((dict(index=0,question=question,answer="  "),422),(dict(index=0,question="Changed?",answer="Yes"),409),
                            (dict(index=5,question=question,answer="Yes"),409),("Yes",422)):
            with self.subTest(body=body):
                response=c.post(route+"/proposals",json={"answer":body})
                self.assertEqual(response.status_code,status,response.text)
                self.assertIn("task_card.yaml",str(response.json()))
        proposal=c.post(route+"/proposals",json={"answer":dict(index=0,question=question,answer=" Yes, the same mount ")}).json()
        self.assertEqual(c.post("/api/proposals/"+proposal["id"]+"/apply",json={"approved_by":"reviewer"}).status_code,200)
        card=c.get(route).json()["data"]
        self.assertNotIn(question,card["open_questions"])
        self.assertEqual(card["answered_questions"],[dict(question=question,answer="Yes, the same mount")])

    def test_analysis_flag(self):
        s=service(self,"packing")
        c=self.client(s)
        task="/api/tasks/"+s.adapter.episode_task
        flags={stage["id"]:stage["analysis"] for stage in c.get(task).json()["stages"]}
        self.assertEqual([id for id,on in flags.items() if not on],["S8"])
        self.assertEqual(c.get(task+"/stages/S8/analysis").status_code,409)

    def test_check_report_paths_are_relative(self):
        s=service(self,"packing",True)
        with patch.object(s.adapter,"check",return_value=CheckReport(False,[f"{s.root}/agents/card.yaml: bad"],[],[])):
            self.assertEqual(s.run_check(s.adapter.episode_task,"task_card")["errors"],["agents/card.yaml: bad"])
