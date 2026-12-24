import json
import copy
import os
from pathlib import Path
import unittest
from studio.annotation import evaluate, read_text, validate
from studio.adapter import InvalidDocument
from studio.adapters.packing import Packing
from studio.workspace import Workspace
from studio.service import Conflict
from support import service


class AnnotationTests(unittest.TestCase):
    def fixture(self):
        s=service(self,"packing",copy=True)
        task=s.adapter.episode_task
        source=dict(demo=dict(id="0",label="Demo",frames=10,fps=30,used_for="Simulated episode 0",episodes=[dict(id="0",label="Demo"),dict(id="1",label="Other")],media=[]),
                    phases=[dict(id="reach",label="Reach",text="Move",steps=[dict(id="move",label="Move",text="Move",
                        effector="arm",action="move",object="object",event="event",end=5)],end=5,
                        condition=dict(metric="height",op="le",limit=10),confirmed=False,author="signals",source_phase="reach",timeout_s=8)],
                    anchors=[],metrics=[dict(id="height",phase="reach",label=dict(en="Height",zh="高度"),unit="mm",op="le",
                        limit=10,event=dict(en="Event",zh="事件"),values=[5,None],episode_ids=["0","1"],keywords=["height","高度"])],
                    claims=[dict(keywords=["contact","接觸"],reason=dict(en="No contact record",zh="無接觸紀錄"))],
                    sources=[],missing=[],signals=[],objects=[],effectors=[])
        s.adapter.annotation_source=lambda task_id,episode_id=None:copy.deepcopy(source)
        return s,task,source

    def test_holds(self):
        _,_,source=self.fixture()
        phase=source["phases"][0]
        hold=evaluate(phase,source)
        self.assertEqual(hold["held"],1)
        self.assertEqual(hold["failing"],[dict(episode="1",value=None)])

    def test_text(self):
        _,_,source=self.fixture()
        for phrase in ("put it down nicely","把袋子放好"):
            phase=copy.deepcopy(source["phases"][0]);phase["text"]=phrase
            read_text(phase,source)
            self.assertIsNone(phase["condition"])
            self.assertTrue(evaluate(phase,source)["vague"])
        phase=copy.deepcopy(source["phases"][0]);phase["text"]="height 2 cm without contact"
        read_text(phase,source)
        self.assertEqual(phase["condition"]["limit"],20)
        self.assertTrue(evaluate(phase,source)["uncovered"])

    def test_confirmation_and_version(self):
        s,task,_=self.fixture()
        view=s.annotations.get(task)
        doc=view["annotation"]
        doc["phases"][0]["confirmed"]=True
        edited=s.annotations.edit(task,doc)["annotation"]
        self.assertFalse(edited["phases"][0]["confirmed"])
        with self.assertRaises(Conflict):
            s.annotations.edit(task,doc)
        confirmed=s.annotations.confirm(task,"reach",edited["version"])["annotation"]
        self.assertTrue(confirmed["phases"][0]["confirmed"])
        confirmed["phases"][0]["condition"]["limit"]=20
        changed=s.annotations.edit(task,confirmed)["annotation"]
        self.assertFalse(changed["phases"][0]["confirmed"])

    def test_vague_server(self):
        s,task,_=self.fixture()
        doc=s.annotations.get(task)["annotation"]
        doc["phases"][0]["text"]="把袋子放好"
        edited=s.annotations.edit(task,doc)["annotation"]
        with self.assertRaises(InvalidDocument):
            s.annotations.confirm(task,"reach",edited["version"])

    def test_vague_draft_and_ai(self):
        s,task,source=self.fixture()
        source["phases"][0]["text"]="put it down nicely"
        doc=s.annotations.get(task)["annotation"]
        self.assertIsNone(doc["phases"][0]["condition"])
        with self.assertRaises(InvalidDocument):
            s.annotations.confirm(task,"reach",0)
        doc["phases"][0].update(condition=dict(metric="height",op="le",limit=10),condition_selected=True)
        doc=s.annotations.edit(task,doc)["annotation"]
        doc=s.annotations.confirm(task,"reach",doc["version"])["annotation"]
        doc=s.annotations.suggest(task,doc["version"],"reach","把袋子放好",doc["phases"][0]["steps"],"height",10)["annotation"]
        self.assertIsNone(doc["phases"][0]["condition"])
        with self.assertRaises(InvalidDocument):
            s.annotations.confirm(task,"reach",doc["version"])
        doc["phases"][0].update(condition=dict(metric="height",op="le",limit=10),condition_selected=True)
        doc=s.annotations.edit(task,doc)["annotation"]
        self.assertTrue(s.annotations.confirm(task,"reach",doc["version"])["annotation"]["phases"][0]["confirmed"])

    def test_ignored_unit_and_null_limit(self):
        s,task,source=self.fixture()
        doc=s.annotations.get(task)["annotation"]
        doc["phases"][0]["text"]="height within 30 s and 2 cm"
        view=s.annotations.edit(task,doc)
        self.assertEqual(view["holds"]["reach"]["ignored"],["30 s"])
        self.assertEqual(view["annotation"]["phases"][0]["condition"]["limit"],20)
        doc=view["annotation"]
        doc["phases"][0]["condition"]["limit"]=None
        view=s.annotations.edit(task,doc)
        self.assertEqual(view["holds"]["reach"]["held"],0)
        with self.assertRaises(InvalidDocument):
            s.annotations.confirm(task,"reach",view["annotation"]["version"])

    def test_boundary(self):
        s,task,source=self.fixture()
        doc=s.annotations.get(task)["annotation"]
        doc["phases"][0]["end"]=11
        with self.assertRaises(InvalidDocument):
            validate(doc,source)


    def test_split_merge_confirmation(self):
        s,task,source=self.fixture()
        doc=s.annotations.get(task)["annotation"]
        confirmed=s.annotations.confirm(task,"reach",doc["version"])["annotation"]
        p=confirmed["phases"][0]
        second=copy.deepcopy(p)
        p["steps"][0]["end"]=2
        p["end"]=2
        second.update(id="move2",label="Move 2",confirmed=True)
        confirmed["phases"].append(second)
        edited=s.annotations.edit(task,confirmed)["annotation"]
        self.assertEqual([p["confirmed"] for p in edited["phases"]],[False,False])
        undo=copy.deepcopy(edited)
        p,q=edited["phases"]
        q["steps"][0]["id"]="second"
        p["steps"]+=q["steps"]
        p["end"]=q["end"]
        edited["phases"].pop()
        merged=s.annotations.edit(task,edited)["annotation"]
        self.assertEqual(len(merged["phases"]),1)
        self.assertEqual(len(merged["phases"][0]["steps"]),2)
        undo["version"]=merged["version"]
        restored=s.annotations.edit(task,undo)["annotation"]
        self.assertEqual(len(restored["phases"]),2)
        fresh=s.annotations.redraft(task,{"phase":None,"version":restored["version"]})["annotation"]
        self.assertEqual(len(fresh["phases"]),1)

    def test_merge_original_phase_then_undo(self):
        s,task,source=self.fixture()
        second=copy.deepcopy(source["phases"][0])
        second.update(id="pinch",source_phase="pinch",end=9)
        second["steps"][0].update(id="pinch",end=9,event="Later event")
        source["phases"].append(second)
        original=s.annotations.get(task)["annotation"]
        merged=copy.deepcopy(original)
        first,last=merged["phases"]
        first["steps"]+=last["steps"]
        first["end"]=last["end"]
        merged["phases"].pop()
        saved=s.annotations.edit(task,merged)["annotation"]
        original["version"]=saved["version"]
        restored=s.annotations.edit(task,original)["annotation"]
        self.assertEqual([p["id"] for p in restored["phases"]],["reach","pinch"])

    def test_ai_clears_confirmation(self):
        s,task,_=self.fixture()
        doc=s.annotations.confirm(task,"reach",0)["annotation"]
        phase=doc["phases"][0]
        suggestion=s.annotations.suggest(task,doc["version"],"reach",phase["text"],phase["steps"],"height",10)
        self.assertFalse(suggestion["annotation"]["phases"][0]["confirmed"])
        self.assertEqual(suggestion["annotation"]["phases"][0]["author"],"ai")

    def test_invalid_conditions_and_anchors(self):
        s,task,source=self.fixture()
        for field,value in (("condition",{"metric":"height","op":"le","limit":float("nan")}),
                            ("condition",{"metric":"unknown","op":"le","limit":1}),
                            ("steps",[]),("end",0)):
            doc=s.annotations.get(task)["annotation"]
            doc["phases"][0][field]=value
            with self.subTest(field=field,value=value),self.assertRaises(InvalidDocument):
                s.annotations.edit(task,doc)
        doc=s.annotations.get(task)["annotation"]
        doc["anchors"]=[dict(frame=10,name="Outside")]
        with self.assertRaises(InvalidDocument):
            s.annotations.edit(task,doc)

    def test_proposal_gate_and_comments(self):
        from unittest.mock import patch
        from studio.model import Readiness
        s,task,source=self.fixture()
        card=s.read_document(task,"task_card")
        path=s.adapter._tasks()[task]/"task_card.yaml"
        path.write_text(card["text"].replace("    contact: none","    # Keep this comment\n    contact: none",1))
        # Use all the original phases and a deterministic measured condition.
        source["demo"]["frames"]=120
        source["demo"]["media"]=[dict(id="head",file="sim/episode.webm")]
        source["phases"]=[]
        end=0
        for p in card["data"]["phases"]:
            steps=[]
            for step in p["steps"]:
                end+=10
                steps.append(dict(id=step["id"].split(".")[-1],label=step["action"],text=step["action"],
                                  action=step["action"],effector=step["effector"],object=step["object"],event="Signal",end=end))
            source["phases"].append(dict(id=p["id"],label=p["id"],text=p["intent"],steps=steps,end=end,
                                         confirmed=False,source_phase=p["id"],author="signals",timeout_s=p["timeout_s"]["v"],condition=dict(metric="height",op="le",limit=10)))
        before=path.read_text()
        preflight=s.adapter._tasks()[task]/"s1_preflight.yaml"
        preflight.unlink()
        self.assertIsNotNone(s.annotations.gate(task))
        from fastapi.testclient import TestClient
        from studio.http_app import create_app
        client=TestClient(create_app(s,"token",Path("web")),base_url="http://127.0.0.1",headers={"X-Studio-Token":"token"})
        route="/api/tasks/"+task+"/stages/S1/generate"
        response=client.post(route,json={})
        self.assertEqual(response.status_code,409)
        self.assertEqual(response.json()["reason"]["code"],"annotation_confirm")
        doc=s.annotations.get(task)["annotation"]
        for p in doc["phases"]:
            doc=s.annotations.confirm(task,p["id"],doc["version"])["annotation"]
        proposal=s.annotations.propose(task)
        self.assertTrue(proposal["check_preview"]["ok"])
        self.assertIn("# Keep this comment",proposal["new_text"])
        import yaml
        sources=yaml.safe_load(proposal["new_text"])["demo"]["sources"]
        self.assertEqual([r["kind"] for r in sources],["video","glove","tracker"])
        self.assertEqual(path.read_text(),before)
        self.assertEqual(len(s.list_proposals()),1)
        self.assertIsNotNone(s.annotations.gate(task))
        self.assertEqual(s.annotations.get(task)["proposal_status"],"pending")
        response=client.post(route,json={})
        self.assertEqual(response.status_code,409)
        self.assertEqual(response.json()["reason"]["code"],"annotation_apply")
        self.assertIn('end: {v: "Signal", src: human, conf: high, ev: "Demo frame 10, 0.333 s; confirmed on the page"}',proposal["new_text"])
        for line in before.splitlines():
            if "kind: glove" in line or "kind: tracker" in line:
                self.assertIn(line,proposal["new_text"])
        s.apply_proposal(proposal["id"],"human")
        self.assertEqual(s.annotations.get(task)["proposal_status"],"applied")
        self.assertIsNone(s.annotations.gate(task))
        with patch.object(s.adapter,"readiness",return_value=Readiness(True,0,0,[])):
            self.assertTrue(s.generate_stage(task,"S1")["check_preview"]["ok"])
        path.write_text(proposal["new_text"]+"# later edit\n")
        self.assertEqual(s.annotations.get(task)["proposal_status"],"applied")
        path.write_text(before)
        self.assertIsNone(s.annotations.get(task)["proposal_status"])
        self.assertEqual(s.annotations.gate(task)["code"],"annotation_apply")
        again=s.annotations.propose(task)
        self.assertNotEqual(again["id"],proposal["id"])
        s.apply_proposal(again["id"],"human")
        self.assertIsNone(s.annotations.gate(task))
        doc=s.annotations.get(task)["annotation"]
        doc["phases"][0]["text"]="New wording"
        s.annotations.edit(task,doc)
        self.assertIsNotNone(s.annotations.gate(task))

    def test_missing_proposal_does_not_break_listing(self):
        s,task,_=self.fixture()
        doc=s.annotations.confirm(task,"reach",0)["annotation"]
        proposal=s.annotations.propose(task)
        (s.store.directory/(proposal["id"]+".json")).unlink()
        task_row=next(row for row in s.list_tasks() if row["id"]==task)
        self.assertEqual(task_row["status"],"needs_human")
        self.assertEqual(task_row["annotation_reason"]["code"],"annotation_apply")

    def test_damaged_state_names_the_file(self):
        s,task,_=self.fixture()
        s.annotations.confirm(task,"reach",0)
        path=next(s.annotations.directory.glob("*.json"))
        good=json.loads(path.read_text())
        for field in ("proposal","phases","anchors"):
            with self.subTest(field=field):
                path.write_text(json.dumps({**good,field:7}))
                with self.assertRaises(InvalidDocument) as caught:
                    s.annotations.get(task)
                self.assertEqual(caught.exception.file,str(path))

    def test_changed_phase_list_proposal(self):
        import yaml
        s,task,_=self.fixture()
        card=s.read_document(task,"task_card")
        doc=s.annotations.get(task)["annotation"]
        p=doc["phases"][0]
        second=copy.deepcopy(p)
        p["end"]=2
        p["steps"][0]["end"]=2
        second.update(id="reach-more",label="Continue reach")
        doc["phases"].append(second)
        edited=s.annotations.edit(task,doc)["annotation"]
        for phase in edited["phases"]:
            edited=s.annotations.confirm(task,phase["id"],edited["version"])["annotation"]
        proposal=s.annotations.propose(task)
        self.assertTrue(proposal["check_preview"]["ok"])
        self.assertIn("\n  - id: reach-more",proposal["new_text"])
        value=yaml.safe_load(proposal["new_text"])
        # The person confirmed the time limit with the phase.
        self.assertEqual(value["phases"][1]["timeout_s"]["src"],"human")
        self.assertEqual(value["phases"][1]["timeout_s"]["conf"],"high")
        self.assertEqual(value["success"],card["data"]["success"])

    def test_http_routes(self):
        from fastapi.testclient import TestClient
        from studio.http_app import create_app
        s,task,_=self.fixture()
        c=TestClient(create_app(s,"token",Path("web")),base_url="http://127.0.0.1",headers={"X-Studio-Token":"token"})
        route="/api/tasks/"+task+"/annotation"
        doc=c.get(route).json()["annotation"]
        doc["phases"][0]["text"]="put it down nicely"
        response=c.put(route,json=doc)
        self.assertEqual(response.status_code,200)
        self.assertEqual(c.put(route,json=doc).status_code,409)
        version=response.json()["annotation"]["version"]
        self.assertEqual(c.post(route+"/phases/reach/confirm",json={"version":version}).status_code,422)
        self.assertEqual(c.post(route+"/suggest",json={}).status_code,409)

    def test_mcp_does_not_offer_confirmation(self):
        import io
        import json
        from unittest.mock import patch
        from studio.mcp_server import serve
        s,task,_=self.fixture()
        output=io.StringIO()
        requests=[dict(jsonrpc="2.0",id=1,method="tools/list"),
                  dict(jsonrpc="2.0",id=2,method="tools/call",params=dict(name="confirm_annotation",arguments=dict(task_id=task)))]
        with patch("sys.stdin",io.StringIO("\n".join(map(json.dumps,requests)))),patch("sys.stdout",output):
            serve(s)
        replies=[json.loads(line)["result"] for line in output.getvalue().splitlines()]
        names={t["name"] for t in replies[0]["tools"]}
        self.assertIn("suggest_annotation",names)
        self.assertFalse(any("confirm" in name for name in names))
        self.assertTrue(replies[1]["isError"])

    def test_packing_values_without_usd(self):
        import json
        s=service(self,"packing",copy=True)
        a=s.adapter
        scene=s.root/"scene.py"
        scene.write_text("""PLATE_SIZE=.14
PLATE_HEIGHT=.02
class ObjectTableSceneCfg:
    pouch=_pouch(0, "model.usd")
def _plate_part():
    return Config(kinematic_enabled=True)
class EventCfg:
    randomize_pouches=EventTerm(params={"pose_range":{"x":(0,.1)}})
    randomize_plate=EventTerm(params={"pose_range":{"y":(-.1,.1)}})
""")
        a.config["analysis"]={a.episode_task:{"scene":"scene.py"}}
        asset=a.ws.resolve("isaaclab")/"asus_isaac/src/asus_lab/robots/openarm_with_hand.py"
        asset.parent.mkdir(parents=True)
        asset.write_text('config={"linkerhand_o6": Actuator(effort_limit_sim=2)}')
        from fastapi.testclient import TestClient
        from studio.http_app import create_app
        client=TestClient(create_app(s,"token",Path("web")),base_url="http://127.0.0.1")
        response=client.get("/api/tasks/"+a.episode_task+"/values")
        self.assertEqual(response.status_code,200,response.text)
        view=response.json()
        rows={r["id"]:r for g in view["groups"] for r in g["rows"]}
        for id in ("size","mass"):
            self.assertEqual(rows[id]["state"],"could_not_read")
            self.assertIn("packing.usd.command",rows[id]["note"]["en"])
        for id in ("start","position","tray_size","effort"):
            self.assertIsNotNone(rows[id]["simulator"])
            self.assertTrue(rows[id]["source"])
        # Sources are workspace-relative, and the card's four digits are the same value.
        self.assertFalse(any(rows[id]["source"].startswith("/") for id in ("start","tray_size","effort")))
        self.assertEqual(rows["tray_size"]["state"],"empty")
        scene.write_text(scene.read_text().replace("PLATE_SIZE=.14","PLATE_SIZE=.1400712"))
        a_view=lambda:{r["id"]:r for g in client.get("/api/tasks/"+a.episode_task+"/values").json()["groups"] for r in g["rows"]}
        self.assertEqual(a_view()["tray_size"]["simulator"][0],140.0712)
        from studio.annotation import propose_values
        s.apply_proposal(propose_values(s,a.episode_task,dict(rows=["tray_size"],real={}))["id"],"reviewer")
        self.assertEqual(a_view()["tray_size"]["state"],"same")
        self.assertEqual(rows["effort"]["note"]["en"],"Solver setting")
        self.assertIsNone(rows["effort"]["path"])
        json.dumps(view,allow_nan=False)

    def test_usd_helper_failures(self):
        import sys
        from studio.adapters.packing_values import usd
        s,_,_=self.fixture()
        path=s.adapter._tasks()[s.adapter.episode_task]/"task_card.yaml"
        self.assertIsNone(usd(s.adapter,path)[0])
        for code in ("raise SystemExit(1)","print('not json')","import time; time.sleep(1)","print('{}')"):
            s.adapter.config["usd"]=dict(command=[sys.executable,"-c",code],timeout=.1)
            result,reason=usd(s.adapter,path)
            self.assertIsNone(result)
            self.assertTrue(reason)

    def test_values_proposal_separates_real(self):
        import yaml
        from studio.annotation import propose_values
        s,task,_=self.fixture()
        row=dict(id="mass",path=["task","objects",0,"mass_kg"],simulator=.004,state="differs",unit="kg",source="model.usd")
        position=dict(id="position",path=None,simulator="x -0.02 … 0.02 m",state="differs",unit="",source="scene.py",dr=dict(param="tray pose",dist="uniform",perturbs_pose=True,remove_not_randomized_prefix="tray pose"))
        s.adapter.physical_values=lambda task_id:dict(groups=[dict(rows=[row,position])])
        p=propose_values(s,task,dict(rows=["mass","position"],real={}))
        card=yaml.safe_load(p["new_text"])
        self.assertEqual(card["task"]["objects"][0]["mass_kg"]["v"],.004)
        self.assertNotIn("mass_kg_real",card["task"]["objects"][0])
        self.assertFalse(any(v.startswith("tray pose") for v in card["dr"]["not_randomized"]))
        self.assertTrue(p["check_preview"]["ok"])
        p=propose_values(s,task,dict(rows=[],real={"mass":dict(value=.01,unit="kg",evidence="Weighed")}))
        card=yaml.safe_load(p["new_text"])
        self.assertEqual(card["task"]["objects"][0]["mass_kg"]["v"],.02)
        self.assertEqual(card["task"]["objects"][0]["mass_kg_real"]["v"],.01)
        self.assertTrue(p["check_preview"]["ok"])
        size=dict(id="size",path=["task","objects",0,"size_mm"],simulator=[54.123456,89.123456,7.512345],state="differs",unit="mm",source="model.usd",real_parts=3)
        s.adapter.physical_values=lambda task_id:dict(groups=[dict(rows=[size])])
        p=propose_values(s,task,dict(rows=["size"],real={"size":dict(value=[54,89,8],unit="mm",evidence="Measured")}))
        obj=yaml.safe_load(p["new_text"])["task"]["objects"][0]
        self.assertEqual(obj["size_mm"]["v"],"54.12 x 89.12 x 7.512")
        self.assertEqual(obj["size_mm_real"]["v"],[54,89,8])
        size.update(simulator=None,state="could_not_read")
        p=propose_values(s,task,dict(rows=[],real={"size":dict(value=[54,89,8],unit="mm",evidence="Measured")}))
        self.assertEqual(yaml.safe_load(p["new_text"])["task"]["objects"][0]["size_mm_real"]["v"],[54,89,8])
        with self.assertRaises(InvalidDocument) as exc:
            propose_values(s,task,dict(rows=[],real={"size":dict(value=54,unit="mm",evidence="Measured")}))
        self.assertEqual(exc.exception.path,"real.size")
        self.assertTrue(p["check_preview"]["ok"])

    def test_malformed_card_annotation(self):
        import yaml
        from unittest.mock import patch
        from test_episodes import packing_fixture
        from fastapi.testclient import TestClient
        from studio.http_app import create_app
        import numpy as np
        s=service(self,"packing",copy=True)
        a=s.adapter
        packing_fixture(a)
        task=a.episode_task
        path=a._tasks()[task]/"task_card.yaml"
        original=yaml.safe_load(path.read_text())
        client=TestClient(create_app(s,"token",Path("web")),base_url="http://127.0.0.1")
        result=([1]*5,list(range(11)),[1,2,3,4],[np.zeros(1000)]*3)
        for field in ("intent","end"):
            card=copy.deepcopy(original)
            if field=="intent":
                del card["phases"][0][field]
            else:
                card["phases"][0][field]="bad"
            path.write_text(yaml.safe_dump(card))
            with patch("studio.adapters.packing_annotation.measure",return_value=result):
                response=client.get("/api/tasks")
                self.assertEqual(response.status_code,200,response.text)
                row=next(r for r in response.json() if r["id"]==task)
                self.assertEqual(row["annotation_reason"]["code"],"annotation_invalid")
                response=client.get("/api/tasks/"+task+"/annotation")
                self.assertEqual(response.status_code,422,response.text)
                self.assertIn("task_card.yaml",response.json()["file"])
                self.assertEqual(response.json()["path"],"phases[0]."+field)

    def test_timeout(self):
        s,task,source=self.fixture()
        source["durations"]={"reach":[1.5,None]}
        doc=s.annotations.confirm(task,"reach",0)["annotation"]
        doc["phases"][0]["timeout_s"]=None
        doc=s.annotations.edit(task,doc)["annotation"]
        self.assertFalse(doc["phases"][0]["confirmed"])
        with self.assertRaises(InvalidDocument) as exc:
            s.annotations.confirm(task,"reach",doc["version"])
        self.assertEqual(exc.exception.path,"timeout_s")
        doc["phases"][0]["timeout_s"]=2
        doc=s.annotations.edit(task,doc)["annotation"]
        doc=s.annotations.confirm(task,"reach",doc["version"])["annotation"]
        proposal=s.annotations.propose(task)
        self.assertIn('timeout_s: {v: 2, src: human, conf: high, ev: "slowest of 1 successful episodes 1.5 s"}',proposal["new_text"])

    def test_synthetic_measurements(self):
        import numpy as np
        from studio.adapters.packing_annotation import measure
        n=12
        q=np.zeros((n,26))
        q[:,20]=[.5,.5,.6,.9,.9,.9,.9,.9,.7,.5,.5,.5]
        h=np.zeros((n,7)); h[:,2]=[.6,.6,.6,.6,.63,.65,.67,.67,.64,.61,.61,.61]
        plate=np.zeros((n,7));plate[:,2]=.5974
        h[:6,0]=.2;h[6:,0]=.01
        bodies=np.zeros((n,1,3));bodies[:,:,2]=.57
        quat=np.zeros((n,1,4));quat[:,:,3]=1
        z=dict(joint_pos=q,pouch_pose=h,plate_pose=plate,hand_body_pos=bodies,hand_body_quat=quat,
               right_eef_pos=np.zeros((n,3)),hand_body_names=["R_index_distal"])
        ep=dict(graph_run=dict(events=[dict(node="hold_check",step=4,_diag=dict(rise_mm=30)),dict(node="home",step=10)]))
        vals,*_=measure(z,ep)
        self.assertEqual(vals,[12,30,52.6,10,0])
        q[:,20]=.5
        self.assertIsNone(measure(z,ep)[0][0])


@unittest.skipUnless(os.environ.get("STUDIO_REAL_ROOT"),"STUDIO_REAL_ROOT unset")
class RealAnnotation(unittest.TestCase):
    def test_real_counts(self):
        a=Packing(Workspace(Path(os.environ["STUDIO_REAL_ROOT"])),{})
        source=a.annotation_source(a.episode_task)
        labels={e["id"]:e["label"] for e in source["demo"]["episodes"]}
        from tempfile import TemporaryDirectory
        from studio.service import StudioService
        from studio.http_app import create_app
        from fastapi.testclient import TestClient
        from unittest.mock import patch
        import time
        with TemporaryDirectory() as state:
            s=StudioService(a,Path(state),a.ws.root)
            c=TestClient(create_app(s,"token",Path("web")),base_url="http://127.0.0.1",headers={"X-Studio-Token":"token"})
            route="/api/tasks/"+a.episode_task
            original=Path.read_text
            reads=[]
            def count(path,*args,**kwargs):
                if path.parent==a.episode_runs and path.suffix==".json":
                    reads.append(path)
                return original(path,*args,**kwargs)
            with patch.object(Path,"read_text",count):
                for endpoint in ("/api/tasks",route):
                    start=time.monotonic()
                    response=c.get(endpoint)
                    self.assertEqual(response.status_code,200,response.text)
                    print(endpoint,round(time.monotonic()-start,3),"s")
                self.assertEqual(reads,[])
            response=c.get(route+"/annotation")
            self.assertEqual(response.status_code,200,response.text)
            view=response.json()
            self.assertEqual(len({e["id"] for e in view["demo"]["episodes"]}),303)
            self.assertEqual(sum(e["viewer_id"] is None for e in view["demo"]["episodes"]),3)
            doc=view["annotation"]
            doc["phases"][0]["text"]+="."
            response=c.put(route+"/annotation",json=doc)
            self.assertEqual(response.status_code,200,response.text)
            doc=response.json()["annotation"]
            for p in doc["phases"]:
                response=c.post(route+"/annotation/phases/"+p["id"]+"/confirm",json={"version":doc["version"]})
                self.assertEqual(response.status_code,200,response.text)
                doc=response.json()["annotation"]
            response=c.post(route+"/annotation/propose",json={})
            self.assertEqual(response.status_code,200,response.text)
            self.assertTrue(response.json()["check_preview"]["ok"])
            response=c.get(route+"/values")
            self.assertEqual(response.status_code,200,response.text)
        self.assertEqual(len(source["durations"]["carry"]),303)
        self.assertAlmostEqual(source["durations"]["carry"][list(labels).index("0_30007")],8.5)
        self.assertAlmostEqual(max(v for v in source["durations"]["carry"] if v is not None),262/30)
        self.assertEqual(next(p for p in source["phases"] if p["id"]=="carry")["timeout_s"],6)
        for m in source["metrics"]:
            self.assertEqual(len(m["values"]),303)
            failed=[labels[e] for e,v in zip(m["episode_ids"],m["values"])
                    if v is None or (v>m["limit"] if m["op"]=="le" else v<m["limit"])]
            self.assertEqual(failed,["0_30028","0_30198","0_30252"] if m["id"]=="clear" else [])
