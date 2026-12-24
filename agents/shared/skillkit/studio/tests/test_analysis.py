import json
import os
from pathlib import Path
import unittest
import unittest.mock
from fastapi.testclient import TestClient
import numpy as np

from support import service
from studio.http_app import create_app
from studio.model import AnalysisView
from studio.adapter import InvalidDocument
from studio.adapters.packing_analysis import PackingAnalysis

TASK = "openarm-o6-pack-m2-pouch"


class AnalysisTests(unittest.TestCase):
    def setUp(self):
        self.s = service(self, "packing", True)
        self.a = self.s.adapter
        self.client = TestClient(create_app(self.s, "token", Path("web")), base_url="http://localhost")
        self.base = f"/api/tasks/{TASK}/stages/"
        self.data = PackingAnalysis(self.a, TASK)

    def test_ground(self):
        view = self.s.analysis(TASK, "S2")
        self.assertTrue(view["items"])
        self.assertIn("v2", view["selected"])
        self.assertTrue(any(b["status"] == "not_run" for b in view["blocks"] if b["type"] == "image"))

    def test_tray_gate_frame(self):
        folder = self.a.episode_runs / "1_1_cam"
        folder.mkdir(parents=True)
        path = folder / "05_tray_gate.npz"
        np.savez(path, left_rgb=np.zeros((2, 2, 3), dtype=np.uint8))
        self.assertEqual(self.data.frame("tray_gate"), path)
        graph = json.loads(self.data.graph.read_text())
        verifier = next(n["component"][0] for n in graph["nodes"] if n["id"] == "tray_gate")
        view = self.s.analysis(TASK, "S2", verifier)
        self.assertTrue(any(b["type"] == "image" and b["status"] == "available" for b in view["blocks"]))

    def test_http(self):
        for stage in ("S2", "S3", "S4"):
            response = self.client.get(self.base + stage + "/analysis")
            self.assertEqual(response.status_code, 200, response.text)
            for b in response.json()["blocks"]:
                self.assertTrue(b["source"] or b["status"] in ("not_run", "no_data"))
        self.assertEqual(self.client.get(self.base + "S0/analysis").status_code, 200)
        self.assertEqual(self.client.get(self.base + "S2/analysis?item=unknown").status_code, 404)
        self.assertEqual(self.client.get(self.base + "S2/analysis/media/unknown").status_code, 404)

    def test_counts(self):
        self.data.round.parent.mkdir(parents=True)
        from collections import Counter
        paths = [
            ["plan:planned","pick:lifted","hold_check:held","carry:carried","place:released","home:done","tray_gate:in_tray"],
            ["plan:planned","pick:lifted","hold_check:missed","regrasp:retry","pick:lifted","hold_check:held","carry:dropped","recover_drop:lost"],
            ["plan:lost"],
        ]
        self.data.round.write_text(json.dumps({"episodes":[{"path":p} for p in paths]}))
        graph = self.s.analysis(TASK,"S3")["blocks"][0]
        expected = Counter((entry, following.split(":")[0]) for p in paths for entry,following in zip(p,p[1:]+["END"]))
        ends = {n["id"] for n in graph["nodes"] if n["role"]=="end"}
        self.assertEqual(graph["total_episodes"],len(paths))
        for edge in graph["edges"]:
            self.assertEqual(edge["count"],expected[(edge["src"]+":"+edge["on"],"END" if edge["dst"] in ends else edge["dst"])],edge)

    def test_recorded_alias_counts(self):
        self.data.round.parent.mkdir(parents=True)
        self.data.round.write_text(json.dumps({"episodes":[{"path":["pick:lifted","hold:held","carry:carried"]}]}))
        edges = self.s.analysis(TASK, "S3")["blocks"][0]["edges"]
        counts = {(e["src"], e["dst"]): e["count"] for e in edges}
        self.assertEqual(counts["pick", "hold_check"], 1)
        self.assertEqual(counts["hold_check", "carry"], 1)

    def test_unmatched_transition(self):
        self.data.round.parent.mkdir(parents=True)
        path = ["pick:lifted", "carry:carried", "place:released", "home:done", "tray_gate:in_tray"]
        self.data.round.write_text(json.dumps({"episodes": [{"path": path}]}))
        blocks = self.s.analysis(TASK, "S3")["blocks"]
        unmatched = next(b for b in blocks if b["id"] == "unmatched")
        self.assertEqual(unmatched["rows"], [{"values": ["pick", "lifted", "carry", 1]}])
        self.assertIn("(1)", unmatched["title"]["en"])

    def test_bad_packing_config(self):
        for options, field in [(None, "analysis"), ({TASK: None}, f"analysis.{TASK}"),
                               ({TASK: "bad"}, f"analysis.{TASK}")]:
            self.a.config["analysis"] = options
            response = self.client.get(self.base + "S2/analysis")
            self.assertEqual(response.status_code, 422, response.text)
            self.assertEqual(response.json()["file"], "studio config")
            self.assertEqual(response.json()["path"], field)
            self.assertEqual(self.client.get(self.base + "S5/analysis").status_code, 422)

    def test_bad_toy_config(self):
        s = service(self, "toybench", True)
        ref = s.adapter.documents("reach_target")[0]
        client = TestClient(create_app(s, "token", Path("web")), base_url="http://localhost")
        for data, field in [({}, "seeds"), ({"seeds": 4}, "seeds"), ({"seeds": [1]}, "threshold"),
                            ({"seeds": [1], "threshold": .5}, "episodes")]:
            (s.root / ref.path).write_text(json.dumps(data))
            response = client.get("/api/tasks/reach_target/stages/report/analysis")
            self.assertEqual(response.status_code, 422, response.text)
            self.assertEqual(response.json()["file"], ref.path)
            self.assertEqual(response.json()["path"], field)

    def test_episode_media_with_bad_analysis_config(self):
        from test_episodes import packing_fixture, stub_media
        packing_fixture(self.a)
        stub_media(self.s)
        self.a.config["analysis"] = {"missing-task": {}}
        response = self.client.get(f"/api/tasks/{TASK}/episodes/0/media/camera")
        self.assertEqual(response.status_code, 200, response.text)

    def test_missing_edge(self):
        graph=json.loads(self.data.graph.read_text())
        graph["edges"].pop(0)
        self.data.graph.write_text(json.dumps(graph))
        checks=self.s.analysis(TASK,"S3")["blocks"][-1]
        self.assertEqual(checks["items"][0]["state"],"failed")

    def test_missing_round(self):
        graph=self.s.analysis(TASK,"S3")["blocks"][0]
        self.assertIsNone(graph["total_episodes"])
        self.assertTrue(all(e["count"] is None for e in graph["edges"]))

    def test_malformed(self):
        self.data.graph.write_text("[]")
        r=self.client.get(self.base+"S3/analysis")
        self.assertEqual(r.status_code,422)
        self.assertIn("graph",r.json()["file"])

    def test_undescribed(self):
        self.data.checks.mkdir(parents=True)
        (self.data.checks/"other_check.py").write_text('"""Description."""')
        (self.data.checks/"other_check.json").write_text('{"group":[1,2],"n":5,"verdict":"pass"}')
        view=self.s.analysis(TASK,"S4")
        self.assertNotIn('"passed"',json.dumps(view))
        self.assertIn("No verdict",json.dumps(view))
        keys = next(b for b in view["blocks"] if b["id"] == "keys")
        self.assertIn({"label": "n", "value": 5}, keys["rows"])
        self.assertIn({"label": "verdict", "value": "pass"}, keys["rows"])

    def test_media(self):
        path=self.a.episode_runs/"sample_cam"/"01_plan.npz"
        path.parent.mkdir(parents=True)
        np.savez(path,left_rgb=np.zeros((4,5,3),dtype=np.uint8))
        mid=next(b["media_id"] for b in self.s.analysis(TASK,"S2")["blocks"] if b.get("media_id"))
        first=self.s.analysis_media_path(TASK,"S2",mid)
        self.assertEqual(first.suffix,".jpg")
        self.assertEqual(first,self.s.analysis_media_path(TASK,"S2",mid))
        self.assertEqual(self.client.get(self.base+"S2/analysis/media/"+mid).status_code,200)
        np.savez(path,left_rgb=np.zeros((4,5),dtype=np.uint8))
        self.assertEqual(self.client.get(self.base+"S2/analysis/media/"+mid).status_code,422)
        np.savez_compressed(path, left_rgb=np.zeros((4,5,3), dtype=np.uint8))
        path.write_bytes(path.read_bytes()[:-22])
        response = self.client.get(self.base+"S2/analysis/media/"+mid)
        self.assertEqual(response.status_code, 422, response.text)
        self.assertEqual(response.json()["file"], str(path.relative_to(self.s.root)))
        self.assertEqual(response.json()["path"], "left_rgb")

    def test_media_escape(self):
        path=self.a.episode_runs/"sample_cam"/"01_plan.npz"
        path.parent.mkdir(parents=True)
        target=self.s.root/"outside.npz"
        np.savez(target,left_rgb=np.zeros((4,5,3),dtype=np.uint8))
        path.symlink_to(target)
        mid=next(b["media_id"] for b in self.s.analysis(TASK,"S2")["blocks"] if b.get("media_id"))
        self.assertEqual(self.client.get(self.base+"S2/analysis/media/"+mid).status_code,400)

    def test_nan(self):
        view=AnalysisView("x","x","",[],None,[dict(id="x",type="kv",title="x",source=[dict(file="x")],rows=[dict(label="x",value=float("nan"))])])
        self.assertIsNone(view.to_dict()["blocks"][0]["rows"][0]["value"])

    def test_invalid_block(self):
        view=AnalysisView("x","x","",[],None,[dict(id="x",type="graph",title="x",source=[])])
        with self.assertRaises(ValueError):
            view.to_dict()

    def test_toybench(self):
        s=service(self,"toybench",True)
        view=s.analysis("reach_target","report")
        self.assertEqual(len({b["type"] for b in view["blocks"]}),20)
        self.assertTrue(all(b["source"] for b in view["blocks"]))

    @unittest.skipUnless(os.environ.get("STUDIO_REAL_ROOT"), "STUDIO_REAL_ROOT unset")
    def test_real_design(self):
        from studio.workspace import Workspace
        from studio.adapters.packing import Packing
        a=Packing(Workspace(Path(os.environ["STUDIO_REAL_ROOT"])),{})
        view=a.analysis(TASK,"S4","place_design_check").to_dict()
        row=next(b for b in view["blocks"] if b["type"]=="distribution")["rows"][-1]
        values=[v["value"] for v in row["values"]]
        self.assertEqual(len(values),60)
        self.assertEqual(sum(v is not None and v<=9 for v in values),0)
        self.assertEqual(min(v for v in values if v is not None),43.0)
        flow = next(b for b in view["blocks"] if b["type"] == "flow")
        verdict = flow["steps"][-1]
        self.assertEqual(verdict["state"], "open")
        for expected in ("0/59", "no value: 2003", "2017 (118.6 mm)", "threshold to confirm"):
            self.assertIn(expected, verdict["detail"]["en"])
        self.assertTrue(any(src["file"].endswith("packing_checks.yaml") for src in flow["source"]))
        self.assertTrue(any(src["file"].endswith("place_design_check.py") for src in flow["source"]))

    @unittest.skipUnless(os.environ.get("STUDIO_REAL_ROOT"), "STUDIO_REAL_ROOT unset")
    def test_real_counts(self):
        from studio.workspace import Workspace
        from studio.adapters.packing import Packing
        from collections import Counter
        a = Packing(Workspace(Path(os.environ["STUDIO_REAL_ROOT"])), {})
        analysis = PackingAnalysis(a, TASK)
        episodes = json.loads(analysis.round.read_text())["episodes"]
        counts = Counter()
        for episode in episodes:
            path = [entry.replace("hold:", "hold_check:", 1) if entry.startswith("hold:") else entry
                    for entry in episode["path"]]
            counts.update((entry, dst.split(":")[0]) for entry, dst in zip(path, path[1:] + ["END"]))
        graph = a.analysis(TASK, "S3").to_dict()["blocks"][0]
        ends = {node["id"] for node in graph["nodes"] if node["role"] == "end"}
        self.assertEqual(graph["total_episodes"], len(episodes))
        for edge in graph["edges"]:
            entry = edge["src"] + ":" + edge["on"]
            expected = counts[entry, edge["dst"]]
            if edge["dst"] in ends:
                expected += counts[entry, "END"]
            self.assertEqual(edge["count"], expected, edge)

    def test_source_escape(self):
        v=AnalysisView("x","x","",[],None,[dict(id="x",type="text",title="x",source=[dict(file="../x")],text="x")])
        with self.assertRaises(ValueError):
            v.to_dict()

    def test_audience(self):
        v=AnalysisView("x","x","",[],None,[dict(id="x",type="text",title="x",source=[dict(file="x")],text="x",audience="invalid")])
        with self.assertRaises(ValueError):
            v.to_dict()

    def test_missing_source(self):
        v=AnalysisView("x","x","",[],None,[dict(id="x",type="text",title="x",source=[],text="x")])
        with self.assertRaises(ValueError):
            v.to_dict()

    def test_invalid_rows(self):
        v=AnalysisView("x","x","",[],None,[dict(id="x",type="kv",title="x",source=[dict(file="x")],rows="x")])
        with self.assertRaises(ValueError):
            v.to_dict()

    def test_no_checks(self):
        view=self.s.analysis(TASK,"S4")
        self.assertEqual(view["blocks"][0]["status"],"not_run")

    def test_unknown_node(self):
        self.assertEqual(self.client.get(self.base+"S3/analysis?item=unknown").status_code,404)

    def test_unknown_check(self):
        self.assertEqual(self.client.get(self.base+"S4/analysis?item=unknown").status_code,404)

    def test_graph_selection(self):
        view=self.s.analysis(TASK,"S3","pick")
        self.assertEqual(view["selected"],"pick")

    def test_unsupported_toy(self):
        s=service(self,"toybench",True)
        from studio.adapter import NotSupported
        with self.assertRaises(NotSupported):
            s.analysis("reach_target","evaluate")

    def test_nonfinite(self):
        v=AnalysisView("x","x","",[],None,[dict(id="x",type="kv",title="x",source=[dict(file="x")],rows=[dict(label="x",value=float("inf"))])])
        self.assertIsNone(v.to_dict()["blocks"][0]["rows"][0]["value"])

    def test_configured_rule_and_failure_media(self):
        from PIL import Image
        self.data.checks.mkdir(parents=True)
        folder = self.data.checks
        (folder/"place_design_check.py").write_text('"""Description."""')
        (folder/"place_design_check.json").write_text(json.dumps({"real60/as_run":{"2025":{"cross_mm":8}},"real60/all":{"2025":{"cross_mm":43}}}))
        spec = folder/"rules.json"
        frame = folder/"failure.png"
        Image.new("RGB",(2,2)).save(frame)
        relative = lambda p: str(p.relative_to(self.a.ws.root))
        options = {"check_specs":{"place_design_check":relative(spec)}}
        self.a.config["analysis"] = {TASK:options}
        rule = dict(metric="cross_mm",unit="mm",threshold=9,direction="le",sample_set="real60",
                    designs=["as_run","all"],failed_seeds={"2025":{}},failure_frames={"2025":relative(frame)})
        spec.write_text(json.dumps(rule))
        for threshold in (9,4):
            rule["threshold"] = threshold
            spec.write_text(json.dumps(rule))
            blocks = self.s.analysis(TASK,"S4")["blocks"]
            for b in blocks:
                if b["type"] in ("flow","distribution"):
                    self.assertIn(relative(spec),[src["file"] for src in b["source"]])
            self.assertEqual(next(b for b in blocks if b["type"]=="distribution")["threshold"]["value"],threshold)
        mid = next(b["media_id"] for b in blocks if b.get("media_id"))
        self.assertEqual(self.client.get(self.base+"S4/analysis/media/"+mid).status_code,200)
        outside = self.a.ws.root/"outside.png"
        Image.new("RGB",(2,2)).save(outside)
        frame.unlink()
        frame.symlink_to(outside)
        self.assertEqual(self.client.get(self.base+"S4/analysis/media/"+mid).status_code,400)

    def test_malformed_analysis_config_does_not_stop_startup(self):
        import sys
        from unittest import mock
        import yaml
        from studio import __main__ as entry
        config = self.a.ws.root / "studio.yaml"
        for analysis in (None, "bad", {TASK: None}, {TASK: "bad"}, {TASK: {}}):
            config.write_text(yaml.safe_dump({"packing": {"analysis": analysis}}))
            with (mock.patch.object(sys, "argv", ["studio", "serve", "--adapter", "packing", "--config", str(config)]),
                  mock.patch.object(entry, "Workspace", return_value=self.a.ws),
                  mock.patch.dict(os.environ, {"STUDIO_STATE_DIR": str(self.a.ws.root / "state")}),
                  mock.patch("uvicorn.run") as run):
                entry.main()
            run.assert_called_once()

    def test_simulator_truth_is_auditor_only(self):
        graph = json.loads(self.data.graph.read_text())
        graph["edges"][0]["gt"] = True
        self.data.graph.write_text(json.dumps(graph))
        block = next(b for b in self.s.analysis(TASK, "S3")["blocks"] if b["type"] == "graph")
        self.assertEqual(block["audience"], "auditor")
        with unittest.mock.patch.object(PackingAnalysis, "sections", return_value={"Flow": "uses _diag height"}):
            block = next(b for b in self.s.analysis(TASK, "S2")["blocks"] if b["type"] == "motion_path")
        self.assertEqual(block["audience"], "auditor")

    def test_inline_rule_without_values(self):
        self.data.checks.mkdir(parents=True)
        (self.data.checks/"x_check.py").write_text('"""Description."""')
        (self.data.checks/"x_check.json").write_text(json.dumps({"s/a": {"1": {"m": 1}}, "s/b": {"1": {"m": None}, "2": {"m": 20}}}))
        rule = dict(metric="m", unit="mm", threshold=9, direction="le", sample_set="s", designs=["a", "b"], failed_seeds={"1": {}})
        self.a.config["analysis"] = {TASK: {"check_specs": {"x_check": rule}}}
        flow = next(b for b in self.s.analysis(TASK, "S4", "x_check")["blocks"] if b["type"] == "flow")
        verdict = flow["steps"][-1]["detail"]["en"]
        self.assertIn("not cleared: 1 (no data)", verdict)
        self.assertNotIn("None", verdict)
        self.assertIn("studio config", [src["file"] for src in flow["source"]])

    def test_late_missing(self):
        for stage in ("S5","S6","S7"):
            response=self.client.get(self.base+stage+"/analysis")
            self.assertEqual(response.status_code,200,response.text)
            blocks=response.json()["blocks"]
            if stage in ("S5","S6"):
                self.assertTrue(any(b.get("status")=="not_run" for b in blocks))
            else:
                intervals=next(b for b in blocks if b["type"]=="intervals")
                self.assertTrue(intervals["rows"])
                matrix = next(b for b in blocks if b.get("check_matrix"))
                for row in matrix["rows"][3:5]:
                    self.assertTrue(all(c["state"] == "open" for c in row["cells"]))
                self.assertTrue(any(src["file"].endswith("registry.json") for src in intervals["source"]))

    def test_late_counts(self):
        self.data.round.parent.mkdir(parents=True)
        episodes=[
            dict(task=1,seed=1,kind="nominal",success=True,path=["plan:planned"],wrong_decisions=[],steps=1),
            dict(task=1,seed=2,kind="nominal",success=False,path=["plan:lost"],wrong_decisions=["plan lost at [1,2]"],steps=1),
            dict(task=2,seed=3,kind="nominal",success=True,path=["hold_check:held"],wrong_decisions=["hold held"],steps=1),
            dict(task=2,seed=4,kind="nominal",success=True,path=["tray_gate:in_tray"],wrong_decisions=["tray in_tray"],steps=1),
        ]
        self.data.round.write_text(json.dumps(dict(episodes=episodes)))
        rehearsal=self.s.analysis(TASK,"S5")
        matrix=next(b for b in rehearsal["blocks"] if b["type"]=="matrix")
        self.assertEqual([(c["k"],c["n"]) for c in matrix["rows"][0]["cells"]],[(1,2),(2,2)])
        diagnosis=self.s.analysis(TASK,"S6")
        groups=next(b for b in diagnosis["blocks"] if b["type"]=="signatures")["groups"]
        expected={}
        for ep in episodes:
            if not ep["success"]:
                expected.setdefault(ep["path"][-1],[]).append((ep["seed"],False))
            elif ep["wrong_decisions"]:
                expected.setdefault({"hold":"hold_check","tray":"tray_gate"}[ep["wrong_decisions"][0].split()[0]],[]).append((ep["seed"],True))
        self.assertEqual({g["raw_id"]:sorted((s["seed"],s["success"]) for s in g["seeds"]) for g in groups},expected)
        self.assertEqual(sum(g["count"] for g in groups),sum(map(len,expected.values())))
        self.assertTrue(any(b.get("status")=="not_run" for b in diagnosis["blocks"]))
        self.assertTrue(any(r["label"]=={"en":"Next round","zh":"下一回合"} and r["value"]["en"]=="Not run" for b in diagnosis["blocks"] if b["type"]=="kv" for r in b["rows"]))
        self.assertTrue(all("[1,2]" not in str(b) for b in diagnosis["blocks"] if b["audience"]!="auditor"))

    def test_round_notes_scoped(self):
        plan=self.data.agent/"docs/milestones/packing/PLAN.md"
        plan.parent.mkdir(parents=True)
        plan.write_text("# Plan")
        self.data.round.parent.mkdir(parents=True)
        second=self.data.round.parent/"round2/analysis.json"
        second.parent.mkdir()
        episode=dict(task=1,seed=3650,kind="nominal",success=False,path=["repick:lost"],wrong_decisions=[],steps=1)
        self.data.round.write_text(json.dumps(dict(episodes=[episode])))
        second.write_text(json.dumps(dict(episodes=[dict(episode,path=["plan:lost"])])))
        first=self.s.analysis(TASK,"S6")
        self.assertEqual(first["items"][0]["label"]["en"],"Repick lost")
        later=self.s.analysis(TASK,"S6",first["items"][1]["id"])
        self.assertEqual(later["items"][1]["raw_id"],"plan:lost")
        self.assertNotIn("full-size bag",str(later["blocks"]))

    def test_bad_late_config(self):
        for key,value in (("rounds","one/analysis.json"),("rounds",[1]),("admission_runs",["x"]),("admission_runs",{"x":1})):
            with self.subTest(key=key,value=value):
                self.a.config["analysis"]={TASK:{key:value}}
                response=self.client.get(self.base+"S7/analysis")
                self.assertEqual(response.status_code,422,response.text)
                self.assertEqual((response.json()["file"],response.json()["path"]),("studio config",key))

    def test_directions_and_fault_rows(self):
        self.data.round.parent.mkdir(parents=True)
        base=dict(task=1,wrong_decisions=[],steps=1)
        self.data.round.write_text(json.dumps(dict(episodes=[
            dict(base,seed=1,kind="nominal",success=True,path=["plan:planned"]),
            dict(base,seed=2,kind="F1 pick miss",success=True,path=["repick:planned"]),
            dict(base,seed=3650,kind="F1 pick miss",success=False,path=["repick:lost"])])))
        plan=self.data.agent/"docs/milestones/packing/PLAN.md"
        self.assertFalse(plan.exists())
        view=self.s.analysis(TASK,"S5")
        self.assertEqual(next(b for b in view["blocks"] if b["id"]=="directions")["status"],"not_run")
        self.assertNotIn("full-size bag",str(self.s.analysis(TASK,"S6")["blocks"]))
        plan.parent.mkdir(parents=True)
        plan.write_text("# Plan")
        view=self.s.analysis(TASK,"S5")
        directions=next(b for b in view["blocks"] if b["id"]=="directions")
        self.assertTrue(directions["items"])
        for d in directions["items"]:
            self.assertEqual(d["author"],"not_recorded")
            self.assertTrue(d["source"][0]["file"].endswith("PLAN.md"))
        rows=next(b for b in view["blocks"] if b["type"]=="matrix")["rows"]
        self.assertEqual(sorted((r["cells"][0]["k"],r["cells"][0]["n"]) for r in rows),[(1,1),(1,2)])
        self.assertIn("full-size bag",str(self.s.analysis(TASK,"S6")["blocks"]))

    def test_rehearsal_seed_overlap_and_media(self):
        registry=json.loads(self.a.registry.read_text())
        graph=next(n for n in registry["nodes"] if n["id"]=="graph.collect.packing.v2")
        graph["evidence"]=[dict(run="own_run",split="admission",seeds=[7],n=1,**{"pass":1},gate=">= 1/1 per object")]
        self.a.registry.write_text(json.dumps(registry))
        folder=self.a.ws.root/"elsewhere/own"
        ep=dict(task=1,seed=7,kind="nominal",success=True,path=["plan:planned"],wrong_decisions=[],steps=1)
        for file in (self.data.round,folder/"analysis.json"):
            file.parent.mkdir(parents=True)
            file.write_text(json.dumps(dict(episodes=[ep])))
        (folder/"frozen.md5").write_text("0  x.py")
        self.a.config["analysis"]={TASK:{"admission_runs":{"own_run":"elsewhere/own"}}}
        rows=next(b for b in self.s.analysis(TASK,"S7")["blocks"] if b["id"]=="run_checks")["rows"]
        self.assertEqual([rows[0]["cells"][0]["state"],rows[2]["cells"][0]["state"]],["failed","open"])
        roots=self.a.analysis_media_roots(TASK)
        self.assertIn(folder,roots)
        self.assertTrue(all(r!=self.a.ws.root and r.is_relative_to(self.a.ws.root) for r in roots))

    def test_nonfinite_sweep(self):
        sweep=self.data.round.parent/"sweep/analysis.json"
        sweep.parent.mkdir(parents=True)
        sweep.write_text(json.dumps(dict(n=1,success=1,classes={},axes={"constant":dict(rank_biserial=float("nan"),p=1,success_by_tercile=[1,1,1])})))
        self.a.config["analysis"]={TASK:{"sweep":str(sweep)}}
        self.data.round.write_text(json.dumps(dict(episodes=[])))
        response=self.client.get(self.base+"S5/analysis")
        self.assertEqual(response.status_code,200,response.text)
        self.assertIn("constant",response.text)
        self.assertIn("No data",response.text)
        selected=self.client.get(self.base+"S5/analysis?item=1")
        self.assertTrue(any(b["type"]=="matrix" for b in selected.json()["blocks"]))

    def test_invalid_notes_source(self):
        from unittest.mock import patch
        original=Path.read_text
        def read(path,*args,**kwargs):
            if path.name=="packing_notes.yaml":
                return "directions: [{title: example}]\nsignatures: []"
            return original(path,*args,**kwargs)
        with patch.object(Path,"read_text",read):
            response=self.client.get(self.base+"S5/analysis")
        self.assertEqual(response.status_code,422,response.text)
        self.assertTrue(response.json()["file"].endswith("packing_notes.yaml"))
        self.assertEqual(response.json()["path"],"directions[0].src")

    def test_admission_two_objects(self):
        registry=json.loads(self.a.registry.read_text())
        graph=next(n for n in registry["nodes"] if n["id"]=="graph.collect.packing.v2")
        graph["evidence"]=[dict(run="packing_m3b_admission_replay",split="admission",seeds=[1,2],n=2,**{"pass":2},gate="every decision unchanged",passed=True),dict(run="synthetic_pair",split="admission",seeds=[1,2,3,4],n=4,**{"pass":3},gate=">= 1/2 per object",wrong_decisions=0,benchmark="DR on; deploy observations only")]
        self.a.registry.write_text(json.dumps(registry))
        folder=self.data.round.parent/"admission"
        folder.mkdir(parents=True)
        episodes=[dict(task=task,seed=seed,kind="nominal",success=success,path=["plan:planned"],wrong_decisions=wrong,steps=1)
                  for task,seed,success,wrong in [(1,1,True,[]),(1,2,False,["plan lost"]),(2,3,True,[]),(2,4,True,[])]]
        (folder/"analysis.json").write_text(json.dumps(dict(episodes=episodes)))
        self.a.config["analysis"]={TASK:{"admission_runs":{"synthetic_pair":str(folder)}}}
        (folder/"run").mkdir()
        (folder/"run/run_meta.json").write_text(json.dumps({"domain_rand":True}))
        view=self.s.analysis(TASK,"S7")
        results=[r for b in view["blocks"] if b["type"]=="intervals" for r in b["rows"] if r.get("run_id")=="synthetic_pair"]
        self.assertEqual([(r["k"],r["n"],r["seeds"]) for r in results],[(1,2,[1,2]),(2,2,[3,4])])
        matrix=next(b for b in view["blocks"] if b.get("check_matrix"))
        cols=[i for i,c in enumerate(matrix["columns"]) if "synthetic_pair" in c["en"]]
        decisions=[matrix["rows"][1]["cells"][i] for i in cols]
        self.assertEqual([c["state"] for c in decisions],["failed","passed"])
        self.assertTrue(all("admission/analysis.json" in c["value"] for c in decisions))
        self.assertTrue(all(matrix["rows"][3]["cells"][i]["state"] == "passed" and "run_meta.json" in matrix["rows"][3]["cells"][i]["value"] for i in cols))
        self.assertTrue(all(matrix["rows"][4]["cells"][i]["state"] == "open" for i in cols))
        self.assertTrue(all("Admission replay" not in c["en"] for c in matrix["columns"]))
        self.assertFalse(any(r["run_id"]=="packing_m3b_admission_replay" for b in view["blocks"] if b["type"]=="intervals" for r in b["rows"]))
        replay = next(i for b in view["blocks"] if b["type"]=="checklist" for i in b["items"] if i["label"]["en"]=="Admission replay")
        self.assertIn("2/2", replay["note"]["en"])

    def test_admission_one_folder_per_object_evidence(self):
        registry=json.loads(self.a.registry.read_text())
        graph=next(n for n in registry["nodes"] if n["id"]=="graph.collect.packing.v2")
        graph["evidence"]=[dict(run=run,split="admission",seeds=seeds,n=2,**{"pass":2},gate=">= 1/2 per object",wrong_decisions=0)
                           for run,seeds in (("own_a","1-2"),("own_b",[3,4]))]
        self.a.registry.write_text(json.dumps(registry))
        folder=self.data.round.parent/"admission"
        folder.mkdir(parents=True)
        (folder/"analysis.json").write_text(json.dumps(dict(episodes=[
            dict(task=task,seed=seed,kind="nominal",success=seed!=4,path=["plan:planned"],wrong_decisions=[],steps=1)
            for task,seed in ((0,1),(0,2),(1,3),(1,4))])))
        self.a.config["analysis"]={TASK:{"admission_runs":{"own_a":str(folder),"own_b":str(folder)}}}
        view=self.s.analysis(TASK,"S7")
        rows=[(r["run_id"],r["k"],r["n"],r["seeds"]) for b in view["blocks"] if b["type"]=="intervals" for r in b["rows"] if r["run_id"].startswith("own_")]
        self.assertEqual(rows,[("own_a",2,2,[1,2]),("own_b",1,2,[3,4])])

    def test_gate_rate(self):
        from studio.adapters.packing_late import gate_rate
        self.assertEqual(gate_rate(">= 48/50 per object"),.96)
        self.assertIsNone(gate_rate(">= 96%"))

    def test_seed_overlap(self):
        from studio.adapters.packing_late import seed_set
        self.assertEqual(seed_set("1-3, 8") & seed_set([3,4,8]),{3,8})

    def test_admission_interval(self):
        import math
        registry=json.loads(self.a.registry.read_text())
        node=next(n for n in registry["nodes"] if n["id"]=="graph.collect.packing.v2")
        node["evidence"]=[dict(run="synthetic",split="admission",seeds=[1,2,3,4],n=4,**{"pass":3},gate=">= 3/4",wrong_decisions=0),
                          dict(run="dev",split="dev",seeds=[4],n=1,**{"pass":1})]
        self.a.registry.write_text(json.dumps(registry))
        view=self.s.analysis(TASK,"S7")
        row=next(r for b in view["blocks"] if b["type"]=="intervals" for r in b["rows"] if r.get("run_id")=="synthetic")
        p=3/4
        z=1.96
        center=(p+z*z/8)/(1+z*z/4)
        half=z*math.sqrt(p*(1-p)/4+z*z/64)/(1+z*z/4)
        self.assertAlmostEqual(row["lower"],center-half)
        self.assertAlmostEqual(row["upper"],center+half)
        self.assertEqual(row["gate"],.75)
        checks=next(b for b in view["blocks"] if b.get("check_matrix"))
        column=next(i for i,c in enumerate(checks["columns"]) if "synthetic" in c["en"])
        self.assertEqual(checks["rows"][0]["cells"][column]["state"],"failed")
        self.assertTrue(checks["source"])

    def test_new_block_shapes(self):
        s=service(self,"toybench",True)
        view=s.adapter.analysis("reach_target","report")
        fields={"matrix":"rows","items":"items","signatures":"groups","trace":"entries","intervals":"rows","axes":"rows"}
        for kind,field in fields.items():
            with self.subTest(kind=kind):
                block=next(b for b in view.blocks if b["type"]==kind)
                old=block[field]
                block[field]=[{}]
                with self.assertRaises(ValueError):
                    view.to_dict()
                block[field]=old
        view.to_dict()

    def test_notes_sources(self):
        import yaml
        plan=Path("../../../openarm-agentbot/docs/milestones/packing/PLAN.md").read_text()
        notes=yaml.safe_load(Path("studio/adapters/packing_notes.yaml").read_text())
        for row in notes["directions"]+notes["signatures"]:
            for src in [row["src"]] + ([row["fix_src"]] if row.get("fix_src") else []):
                heading,bullet=src.split(" | ")
                self.assertTrue(any(line.lstrip("# ")==heading for line in plan.splitlines() if line.startswith("#")))
                self.assertIn("- "+bullet,plan)


    def test_no_admission_evidence(self):
        registry=json.loads(self.a.registry.read_text())
        for node in registry["nodes"]:
            node["evidence"]=[e for e in node.get("evidence",[]) if e.get("split")!="admission"]
        self.a.registry.write_text(json.dumps(registry))
        view=self.s.analysis(TASK,"S7")
        self.assertTrue(any(b.get("status")=="not_run" for b in view["blocks"]))
        self.assertFalse(any(i["state"]=="passed" for b in view["blocks"] if b["type"]=="checklist" for i in b["items"]))
