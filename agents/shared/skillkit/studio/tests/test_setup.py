import json
import math
import subprocess
import unittest
from pathlib import Path
import numpy as np
import yaml
from support import service
from studio.adapters.packing_setup import ROBOT_CONFIG, PackingSetup, read_scene, compare_range, time_value, camera_geometry, camera_pose
from studio.adapter import InvalidDocument
from studio.model import AnalysisView
from studio.media import MediaCache, MediaError

TASK="openarm-o6-pack-m2-pouch"


class SetupTests(unittest.TestCase):
    def setUp(self):
        self.s=service(self,"packing",True)
        self.a=self.s.adapter
        self.scene=self.s.root/"scene.py"
        self.a.config["analysis"]={TASK:{"scene":"scene.py"}}

    def test_ast(self):
        self.scene.write_text("""raise RuntimeError('do not execute')
A = 2
TABLE_TOP_Z = A / 4
TABLE_X = (A - 2, A + 1)
class EventCfg:
    randomize_pouches = EventTerm(params={'pose_range': {'x': (A / 4, A), 'yaw': (-.5, .5)}, 'other': unknown()})
class Env:
    def __post_init__(self):
        self.episode_length_s = A * 10
""")
        data=read_scene(self.scene)
        self.assertEqual(data["TABLE_TOP_Z"],.5)
        self.assertEqual(data["TABLE_X"],[0,3])
        self.assertEqual(data["randomize_pouches"]["x"],[.5,2])
        self.assertEqual(data["episode_length_s"],20)
        self.assertNotIn("PLATE_POS",data)

    def test_scene_in_the_asus_isaac_layout(self):
        """The task leaves the ranges to config/<robot>/env_cfg.py and sets the length in build_task."""
        scene=self.s.root/"packing/scene.py"
        robot=scene.parent/ROBOT_CONFIG
        robot.parent.mkdir(parents=True)
        scene.write_text("""class EventCfg:
    randomize_plate = EventTerm(params={'position_range': MISSING})
class Env:
    plate_range: dict = MISSING
    def build_task(self):
        self.episode_length_s = 30.0
""")
        robot.write_text("""class RobotEnv(Env):
    plate_range: dict = {'x': (-0.02, 0.02)}
    pouch_range: dict = {'x': (0.12, 0.34), 'yaw': (-0.5, 0.5)}
""")
        self.assertEqual(read_scene(scene),{"episode_length_s":30.0,"randomize_plate":{"x":[-.02,.02]},
                                            "randomize_pouches":{"x":[.12,.34],"yaw":[-.5,.5]}})

    def test_unreadable_scene_is_not_reported_as_no_difference(self):
        block=lambda:next(b for b in self.s.analysis(TASK,"S1")["blocks"] if b.get("check_id")=="dr_coverage")
        self.assertIn("could not be compared",block()["readout"]["text"]["en"])  # scene.py does not exist
        self.assertIn("scene.py",block()["readout"]["text"]["zh"])
        self.scene.write_text("TABLE_TOP_Z = .5\n")
        self.assertIn("could not read randomize_pouches",block()["readout"]["text"]["en"])
        ranges="{'x': (0.12, 0.34), 'y': (-0.34, -0.10), 'yaw': (-0.5, 0.5)}"
        self.scene.write_text(f"class E:\n    pouch_range: dict = {ranges}\n    plate_range: dict = {{'x': (0, 0)}}\n")
        self.assertNotIn("could not",block()["readout"]["text"]["en"])

    def test_compare(self):
        for bounds, expected in [([-.03,.03],"equal"),([-.01,.01],"card larger"),([-.1,.1],"card too small")]:
            self.assertEqual(compare_range("+-30 mm",bounds,"x"),expected)
        self.assertEqual(compare_range("variable",[0,1],"x"),"compare by hand")
        self.assertEqual(compare_range("+-30 mm",[-.5,.5],"yaw"),"missing axis")
        self.assertEqual(compare_range("x 0.12 … 0.34 m, yaw -0.5 … 0.5 rad",[.12,.34],"x"),"equal")
        self.assertEqual(compare_range("x 0.12 … 0.34 m, yaw -0.5 … 0.5 rad",[-.5,.5],"yaw"),"equal")

    def test_time_from_a_frame(self):
        self.assertEqual(time_value(dict(ev="demo 0_30007: frame 126, 4.2 s")),4.2)
        self.assertIsNone(time_value(dict(ev="frame 126")))

    def state(self,check_id):
        return next(b["state"] for b in self.s.analysis(TASK,"S1")["blocks"] if b.get("check_id")==check_id)

    def test_missing_and_state(self):
        s0=self.s.analysis(TASK,"S0")
        self.assertEqual([b["type"] for b in s0["blocks"]],["items","drawing","drawing","ranges","media_cards","media_cards"])
        self.assertIn("scene.py",s0["blocks"][1]["note"]["en"])
        self.assertIn("scene.py",s0["blocks"][1]["note"]["zh"])
        s1=self.s.analysis(TASK,"S1")
        self.assertTrue(all(b["state"]=="not_run" for b in s1["blocks"] if b["type"]=="check"))
        path=self.a._tasks()[TASK]/"s1_preflight.yaml"
        data=yaml.safe_load(path.read_text())
        check=data["checks"][0]
        check["status"]="fail"
        path.write_text(yaml.safe_dump(data))
        self.assertEqual(self.state(check["id"]),"not_run")
        check["result"]["v"]=False
        path.write_text(yaml.safe_dump(data))
        self.assertEqual(self.state(check["id"]),"failed")

    def test_episode_and_scene(self):
        self.scene.write_text("""TABLE_X=(.1,.6)
TABLE_Y=(-.5,.5)
TABLE_TOP_Z=.6
PLATE_POS=(.3,0)
PLATE_SIZE=.1
PLATE_HEIGHT=.02
class EventCfg:
    randomize_plate=Term(params={'position_range':{'x':(-.02,.02)}})
    randomize_pouches=Term(params={'pose_range':{'x':(.1,.3),'y':(-.3,-.1),'yaw':(-.5,.5)}})
class Env:
    def __post_init__(self):
        self.episode_length_s=30
""")
        self.a.episode_runs.mkdir(parents=True)
        path=self.a.episode_runs/"0_1.json"
        path.write_text(json.dumps(dict(success=True,steps=930,objects_at_start={"pouch":[.2,-.2,.6,0,0,0,1]})))
        joints=np.zeros((2,26));joints[:,0]=[-3.49,1.39]
        np.savez(path.with_suffix(".npz"),joint_pos=joints)
        setup=PackingSetup(self.a,TASK)
        self.assertIn("fixed but randomized",[r[3] for r in setup.dr_rows()])
        self.assertIn("missing axis",[r[3] for r in setup.dr_rows()])
        row=setup.joint_rows()[0]
        self.assertAlmostEqual(row["used_lower"],math.degrees(-3.49))
        self.assertAlmostEqual(row["used_upper"],math.degrees(1.39))
        self.assertEqual(row["near"],["lower","upper"])
        timeline,readout,warning=setup.time_figure()
        self.assertTrue(warning)
        self.assertEqual(timeline["lanes"][2]["points"][0]["time"],31)
        self.assertIn("sum 28 s",readout["en"])
        self.assertIn("margin 2 s",readout["en"])
        self.assertIn("1 / 1",readout["en"])
        view=setup.analysis("S0",None)
        self.assertEqual(view.blocks[1]["type"],"drawing")
        self.assertEqual(view.blocks[1]["subtitle"]["zh"],"1 個成功回合的模擬器起始位置")
        self.assertIn("螺絲袋",view.blocks[-1]["cards"][0]["lines"][0]["zh"])
        self.check_drawing_labels(view.blocks[1:3])
        findings={item["tag"]:item for item in view.blocks[0]["items"]}
        joint=findings["arms[0].joint_limits_rad"]
        self.assertIn("reach within 0.5°",joint["text"]["en"])
        self.assertIn("Left arm",joint["title"]["en"])
        self.assertIn("joint limits",joint["text"]["en"])
        self.assertFalse(joint["severe"])
        self.assertIn("Card: fixed.",findings["dr.not_randomized[0]"]["text"]["en"])
        self.assertIn("yaw ±0.5 rad (not in the card)",findings["dr.items[1].range"]["text"]["en"])
        self.assertIn("200 × 200 mm",findings["dr.items[1].range"]["text"]["en"])
        self.assertTrue(findings["dr.items[0].range"]["manual"])
        self.assertFalse(findings["dr.items[1].range"]["manual"])

    def check_drawing_labels(self,drawings):
        """Labels of the real drawings stay inside the figure and apart from each other."""
        subprocess.run(["node","--input-type=module","-e",r"""import {renderSetup} from './web/analysis.js';
            import {setLang} from './web/i18n.js';
            import assert from 'node:assert/strict';
            let input='';for await(const chunk of process.stdin)input+=chunk;
            let width;
            class Node {
                constructor(tag){this.tag=tag;this.children=[];this.attrs={};this.style={};}
                append(n){this.children.push(n);}
                replaceChildren(){this.children=[];}
                setAttribute(k,v){this.attrs[k]=v;}
                get clientWidth(){return width;}
            }
            globalThis.document={documentElement:{},createElement:tag=>new Node(tag),createElementNS:(_,tag)=>new Node(tag)};
            const all=n=>[n,...n.children.flatMap(all)];
            const drawings=JSON.parse(input);assert(drawings.length);
            for(width of [320,440,560,800])for(const language of ['en','zh'])for(const drawing of drawings){
                setLang(language);
                const root=new Node('main');renderSetup(root,{blocks:[drawing]},()=>{},'');
                const nodes=all(root),surface=Number(nodes.find(n=>n.tag==='svg'&&n.attrs.role).attrs.viewBox.split(' ')[2]);
                const boxes=nodes.filter(n=>n.attrs.class?.startsWith('setup-label')).map(n=>{
                    const w=[...n.textContent].reduce((sum,c)=>sum+(c.charCodeAt(0)>255?12.5:6.7),0);
                    const x=+n.attrs.x-(n.attrs['text-anchor']==='middle'?w/2:n.attrs['text-anchor']==='end'?w:0);
                    return {text:n.textContent,x,y:+n.attrs.y-12,w,h:13};
                });
                assert(boxes.length);
                for(const [i,a] of boxes.entries()){
                    assert(a.x>=0&&a.x+a.w<=surface,JSON.stringify({surface,a}));
                    for(const b of boxes.slice(i+1))assert(a.x>=b.x+b.w||b.x>=a.x+a.w||a.y>=b.y+b.h||b.y>=a.y+a.h,JSON.stringify({surface,a,b}));
                }
            }
        """],input=json.dumps([{k:v for k,v in d.items() if k!="group"} for d in drawings]),text=True,check=True)

    def test_hand_labels(self):
        drawings=[b for b in PackingSetup(self.a,TASK).analysis("S1",None).blocks if b["type"]=="drawing"]
        self.assertTrue(drawings)
        self.check_drawing_labels(drawings)

    def test_phase_times_name_the_field(self):
        setup=PackingSetup(self.a,TASK)
        card=yaml.safe_load(setup.files["task_card.yaml"].read_text())
        card["phases"][0].update(start=dict(ev="t=5 s"),end=dict(ev="t=1 s"))
        setup.files["task_card.yaml"].write_text(yaml.safe_dump(card))
        for stage in ("S0","S1"):
            with self.assertRaises(InvalidDocument) as caught:
                self.s.analysis(TASK,stage)
            self.assertTrue(caught.exception.file.endswith("task_card.yaml"))
            self.assertEqual(caught.exception.path,"phases[0].end")

    def test_scene_reader_limits_and_angles(self):
        self.scene.write_text("BIG=[0]*10**12\nROWS=[1]*3\nOK=2*3\n")
        values=read_scene(self.scene)
        self.assertEqual(values,{"OK":6})
        self.assertEqual(compare_range("+-10 deg",[-math.radians(10),math.radians(10)],"roll"),"equal")
        self.assertEqual(compare_range("+-10 mm",[-.1,.1],"pitch"),"missing axis")

    def test_camera_axes(self):
        r=lambda axes:camera_pose({"extrinsic":{"v":dict(rig_in_world=dict(pos_m=[0,0,1],quat_xyzw=[0,0,0,1]),pos_m=[0,0,0],quat_xyzw=[0,0,0,1],axes=axes)}})
        self.assertAlmostEqual(r("ros_optical")[1],-90)
        self.assertAlmostEqual(r("opengl")[1],90)
        self.assertAlmostEqual(r("world")[1],0)
        with self.assertRaisesRegex(ValueError,"extrinsic.v.axes"):
            r("unknown")

    def test_missing_hand_axis(self):
        setup=PackingSetup(self.a,TASK)
        data=yaml.safe_load(setup.emb_file.read_text())
        del data["conventions"]["hand_axes"]["v"]["right"]["finger_dir"]
        setup.emb_file.write_text(yaml.safe_dump(data))
        with self.assertRaises(InvalidDocument) as caught:
            self.s.analysis(TASK,"S1")
        self.assertTrue(caught.exception.file.endswith("openarm_o6.yaml"))
        self.assertEqual(caught.exception.path,"conventions.hand_axes.v.right.finger_dir")

    def test_setup_defaults_follow_episode_task(self):
        folder=self.a._tasks()[TASK]
        card=folder/"task_card.yaml"
        data=yaml.safe_load(card.read_text())
        data["task"]["id"]="another-task"
        card.write_text(yaml.safe_dump(data))
        self.a.episode_task="another-task"
        setup=PackingSetup(self.a,"another-task")
        self.assertEqual(setup.episodes,self.a.episode_runs)
        self.assertEqual(setup.prefix,"0_")
        self.assertEqual(setup.phase_map["carry"],"carry")

    def test_camera_math(self):
        setup=PackingSetup(self.a,TASK)
        camera=setup.emb["cameras"][0]
        hf,vf=camera_geometry(camera)
        self.assertAlmostEqual(hf,math.degrees(2*math.atan(320/357.0526)))
        self.assertAlmostEqual(vf,math.degrees(2*math.atan(240/357.0526)))
        pos,pitch=camera_pose(camera)
        angle=2*math.atan2(.462,.887)
        self.assertAlmostEqual(pitch,math.degrees(angle))
        self.assertAlmostEqual(pos[2],1.153-.0152*math.sin(angle)+.0151*math.cos(angle))

    def test_malformed_scene(self):
        self.scene.write_text("TABLE_X='wrong'")
        with self.assertRaises(InvalidDocument) as caught:
            self.s.analysis(TASK,"S0")
        self.assertEqual(caught.exception.path,"TABLE_X")

    def test_still_no_ffmpeg(self):
        file=self.s.root/"video.mp4"
        file.write_bytes(b"video")
        cache=MediaCache(self.s.root/"state",{"ffmpeg":"/missing/ffmpeg"})
        with self.assertRaises(MediaError):
            cache.prepare_still(file,0)

    def test_model(self):
        for type_, fields, bad in [
            ("drawing",dict(unit="m",axes=["x","y"],bounds=[[0,1],[0,1]],shapes=[],scale_bar=.1),{"bounds":[[1,0],[0,1]]}),
            ("ranges",dict(unit="°",rows=[]),{"rows":[{}]}),
            ("timeline",dict(unit="s",end=1,lanes=[],reference_lines=[]),{"end":0}),
            ("media_cards",dict(cards=[]),{"cards":[{}]}),
            ("check",dict(check_id="test",state="not_run",readout=dict(text="",tone="info"),method="",pass_if="",threshold_to_confirm=False,learned_from=""),{"state":"todo"}),
        ]:
            block=dict(id=type_,type=type_,title=type_,source=[dict(file="input",path="$")],**fields)
            view=AnalysisView("S0","Test","",[],None,[block])
            view.to_dict()
            block.update(bad)
            with self.subTest(type_=type_), self.assertRaises(ValueError):
                view.to_dict()

    def test_malformed_episode_and_card(self):
        import yaml
        self.a.episode_runs.mkdir(parents=True)
        path=self.a.episode_runs/"0_1.json"
        path.write_text(json.dumps(dict(success=True,steps=3,objects_at_start={"pouch":[1,2]})))
        with self.assertRaises(InvalidDocument) as caught:
            self.s.analysis(TASK,"S0")
        self.assertEqual(caught.exception.path,"objects_at_start.pouch")
        self.assertTrue(caught.exception.file.endswith("0_1.json"))
        path.write_text(json.dumps(dict(success=True,steps=3,objects_at_start={"pouch":[1,2,3,0,0,0,0]})))
        with self.assertRaises(InvalidDocument) as caught:
            self.s.analysis(TASK,"S1")
        self.assertEqual(caught.exception.path,"objects_at_start.pouch")
        self.assertTrue(caught.exception.file.endswith("0_1.json"))
        path.write_text(json.dumps(dict(success=False,steps=3)))
        card=self.a._tasks()[TASK]/"task_card.yaml"
        data=yaml.safe_load(card.read_text())
        data["phases"][0]["timeout_s"]["v"]="bad"
        card.write_text(yaml.safe_dump(data))
        with self.assertRaises(InvalidDocument) as caught:
            self.s.analysis(TASK,"S0")
        self.assertEqual(caught.exception.path,"phases[0].timeout_s")

    def test_media_roots(self):
        from unittest.mock import patch
        self.a.episode_runs.mkdir(parents=True)
        path=self.a.episode_runs/"0_1.json"
        path.write_text(json.dumps(dict(success=True,steps=3)))
        capture=path.with_name("0_1_cam")/"01_plan.npz"
        capture.parent.mkdir()
        np.savez(capture,left_rgb=np.zeros((2,2,3),dtype=np.uint8))
        self.assertTrue(self.s.analysis_media_path(TASK,"S0","phase-reach").is_file())
        outside=self.s.root/"outside.jpg"
        outside.write_bytes(b"not allowed")
        with patch.object(self.a,"analysis_media_path",return_value=outside):
            with self.assertRaises(ValueError):
                self.s.analysis_media_path(TASK,"S0","phase-reach")

    def test_unknown_preflight_check_and_empty_pass(self):
        path=self.a._tasks()[TASK]/"s1_preflight.yaml"
        data=yaml.safe_load(path.read_text())
        check=data["checks"][0]
        check["status"]="pass"
        data["checks"].append(dict(id="future_check",title="Future check",learned_from="Evidence",method="Method",status="todo",result={"v":None},pass_if={"v":"Condition"},inputs=[]))
        path.write_text(yaml.safe_dump(data))
        blocks=self.s.analysis(TASK,"S1")["blocks"]
        self.assertEqual(self.state(check["id"]),"not_run")
        self.assertEqual(blocks[-1]["id"],"future_check")
        self.assertEqual(blocks[-1]["type"],"check")
        check["result"]["v"]=True
        path.write_text(yaml.safe_dump(data))
        self.assertEqual(self.state(check["id"]),"passed")

    def test_a_new_task_from_the_template(self):
        folder=self.a.folders[0]/"new-task"
        folder.mkdir()
        card=(Path(__file__).parents[2]/"templates/task_card.yaml").read_text().replace("<robot>-<hand>-<verb>-<object>","new-task")
        (folder/"task_card.yaml").write_text(card)
        (folder/"sensor_manifest.yaml").write_text((Path(__file__).parents[2]/"templates/sensor_manifest.yaml").read_text().replace("<task id>","new-task"))
        self.assertEqual({t.id:t.title for t in self.a.list_tasks()}["new-task"],"new-task")
        view=self.s.analysis("new-task","S0")
        text=json.dumps(view,ensure_ascii=False)
        self.assertIn("還沒有示範檔",text)
        self.assertNotIn("None",text)
        self.assertNotIn(self.a.dataset.name,json.dumps([b["source"] for b in view["blocks"]]))
        self.assertEqual(self.a.physical_values("new-task")["groups"],[])
    def test_malformed_card_syntax(self):
        path=self.a._tasks()[TASK]/"task_card.yaml"
        path.write_text("task: [")
        with self.assertRaises(InvalidDocument) as caught:
            self.s.analysis(TASK,"S0")
        self.assertTrue(caught.exception.file.endswith("task_card.yaml"))
        self.assertEqual(caught.exception.path,"task.id")
