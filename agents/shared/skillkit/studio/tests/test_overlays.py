import json
import subprocess
import unittest
from pathlib import Path

import numpy as np
from fastapi.testclient import TestClient

from support import service
from studio.adapter import InvalidDocument
from studio.adapters.packing_analysis import PackingAnalysis
from studio.http_app import create_app
from studio.model import validate_overlay

TASK = "openarm-o6-pack-m2-pouch"


def overlay(**change):
    return dict(size=[8, 6], crop=[0, 0, 4, 3], layers=[dict(id="pouch", label=dict(en="Pouch", zh="包裝袋"), tone="overlay2")],
                shapes=[dict(layer="pouch", points=[[1, 1], [3, 1], [3, 2]], style="solid")],
                labels=[dict(layer="pouch", at=[2, 1], text=dict(en="Pouch", zh="包裝袋"))]) | change


class OverlayTests(unittest.TestCase):
    def setUp(self):
        self.s = service(self, "packing", True)
        self.a = self.s.adapter
        self.client = TestClient(create_app(self.s, "token", Path("web")), base_url="http://localhost")
        self.image = self.a.episode_runs / "sample_cam/01_plan.npz"
        self.image.parent.mkdir(parents=True)
        np.savez(self.image, left_rgb=np.zeros((6, 8, 3), dtype=np.uint8))
        self.file = PackingAnalysis(self.a, TASK).agent / "var/runs" / TASK / "overlays/overlays.json"

    def write(self, **change):
        entry = dict(bytes=self.image.stat().st_size, overlay=overlay())
        name = str(self.image.relative_to(self.s.root))
        data = dict(schema="overlays@1", episode="0_1", phases={}, visibility=[], images={name: entry},
                    poses=[dict(entry, file=name, kind="max", component="perception.pouch_sam3", episodes=3, mm=9.1, deg=0.4)]) | change
        self.file.parent.mkdir(parents=True, exist_ok=True)
        self.file.write_text(json.dumps(data))

    def images(self, item=None):
        return [b for b in self.s.analysis(TASK, "S2", item)["blocks"] if b["type"] == "image" and b["media_id"]]

    def test_without_file(self):
        self.assertTrue(self.images())
        self.assertFalse(any(b.get("overlay") for b in self.images()))

    def test_shown_with_its_source(self):
        self.write()
        block = next(b for b in self.images() if b.get("overlay"))
        self.assertEqual(block["overlay"], overlay())
        self.assertIn("overlays.json", [Path(s["file"]).name for s in block["source"]])

    def test_replaced_image_is_shown_plain(self):
        self.write()
        np.savez(self.image, left_rgb=np.zeros((9, 9, 3), dtype=np.uint8))
        self.assertTrue(self.images())
        self.assertFalse(any(b.get("overlay") for b in self.images()))

    def test_pose_error(self):
        self.write()
        poses = PackingAnalysis(self.a, TASK).overlays.poses("perception.pouch_sam3")
        self.assertEqual([(e["kind"], p) for e, p in poses], [("max", self.image)])
        self.assertEqual(PackingAnalysis(self.a, TASK).overlays.poses("place.tray"), [])

    def test_other_episode_is_not_drawn(self):
        self.write(phases=dict(reach=dict(file=str(self.image.relative_to(self.s.root)), bytes=self.image.stat().st_size,
                                          second=0.5, camera="head", overlay=overlay())))
        shown = PackingAnalysis(self.a, TASK).overlays
        self.assertEqual(shown.phase("0_1", "reach")[0], (self.image, 0.5))
        self.assertIsNone(shown.phase("0_2", "reach"))
        self.assertIsNone(shown.phase("0_1", "carry"))

    def test_errors_name_file_and_field(self):
        for change, field in ((dict(schema="overlays@9"), "schema"), (dict(images=[]), "images"),
                              (dict(images=dict(a=dict(bytes=1))), "images[a].overlay"),
                              (dict(poses=[dict(bytes=1, overlay={})]), "poses[0].file")):
            self.write(**change)
            with self.assertRaises(InvalidDocument) as caught:
                PackingAnalysis(self.a, TASK)
            self.assertEqual((Path(caught.exception.file).name, caught.exception.path), ("overlays.json", field))
        self.file.write_text("{")
        response = self.client.get(f"/api/tasks/{TASK}/stages/S2/analysis")
        self.assertEqual(response.status_code, 422, response.text)
        self.assertIn("overlays.json", response.text)

    def test_bad_outline_names_file_and_field(self):
        name = str(self.image.relative_to(self.s.root))
        self.write(images={name: dict(bytes=self.image.stat().st_size, overlay=overlay(crop=[5, 5, 9, 9]))})
        response = self.client.get(f"/api/tasks/{TASK}/stages/S2/analysis")
        self.assertEqual(response.status_code, 422, response.text)
        self.assertEqual(response.json()["path"], f"images[{name}].overlay.crop")

    def test_validation(self):
        validate_overlay(overlay(), "x")
        validate_overlay(overlay(crop=None), "x")
        shape, text = overlay()["shapes"][0], overlay()["labels"][0]
        for change, field in ((dict(size=[0, 6]), "size"), (dict(crop=[0, 0, 9, 3]), "crop"), (dict(layers={}), "layers"),
                              (dict(shapes=[shape | dict(layer="other")]), "shapes.layer"),
                              (dict(shapes=[shape | dict(style="wavy")]), "shapes.style"),
                              (dict(shapes=[shape | dict(points=[[1, "2"], [2, 2]])]), "shapes.points"),
                              (dict(labels=[text | dict(at=[1])]), "labels")):
            with self.assertRaisesRegex(ValueError, field):
                validate_overlay(overlay(**change), "x")

    def test_page(self):
        """Layers can be switched, the choice is stored, and labels do not cover each other or the camera tag."""
        subprocess.run(["node", "--input-type=module", "-e", """
            import assert from 'node:assert/strict';
            class Node {
              constructor(tag){this.tag=tag;this.children=[];this.attrs={};this.dataset={};this.offsetWidth=40;this.offsetHeight=20;
                this.style={setProperty(){}};this.className='';this.textContent='';}
              append(n){this.children.push(n);n.parentElement=this;}
              setAttribute(k,v){this.attrs[k]=v;if(k.startsWith('data-'))this.dataset[k.slice(5)]=v;}
              addEventListener(){}
              getBoundingClientRect(){return this.rect??{left:0,top:0,width:400,height:300};}
              all(){return this.children.flatMap(n=>[n,...n.all()]);}
              match(s){return s==='[data-layer]'?this.dataset.layer!=null:s[0]==='.'?this.className.split(' ').includes(s.slice(1)):this.tag===s;}
              querySelectorAll(s){const [last,outer]=s.split(' ').reverse();return this.all().filter(n=>n.match(last)&&(!outer||n.parentElement.match(outer)));}
              querySelector(s){return this.querySelectorAll(s)[0];}
            }
            const page=new Node('main'), stored={studioOverlay:'["labels"]'};
            globalThis.document={documentElement:{},createElement:t=>new Node(t),createElementNS:(_,t)=>new Node(t),querySelectorAll:s=>page.querySelectorAll(s)};
            globalThis.localStorage={getItem:k=>stored[k]??null,setItem(k,v){stored[k]=v;}};
            const {drawOverlay,overlayBar}=await import('./web/overlay.js');
            const word=en=>({en,zh:en});
            const overlay={size:[80,60],crop:[0,0,40,30],
              layers:[{id:'hand',label:word('Hand'),tone:'overlay1'},{id:'pouch',label:word('Pouch'),tone:'overlay2'}],
              shapes:[{layer:'hand',points:[[0,0],[39,0],[39,29]],style:'solid'},{layer:'pouch',points:[[10,14],[12,14],[12,16]],style:'solid'}],
              labels:[{layer:'hand',at:[11,12],text:word('<b>Hand</b>')},{layer:'pouch',at:[11,15],text:word('Pouch')},{layer:'pouch',at:[60,50],text:word('Outside')}]};
            const card=new Node('div');page.append(card);
            const tag=new Node('span');tag.className='setup-image-tag';tag.rect={left:90,top:100,width:60,height:20};
            const bar=overlayBar(card,[overlay]), frame=drawOverlay(card,overlay,'/image','Frame');
            card.append(tag);
            const button=id=>bar.children.find(b=>b.dataset.toggle===id), labels=frame.querySelectorAll('b'), svg=frame.querySelector('svg');
            assert.deepEqual(bar.children.map(b=>b.dataset.toggle),['hand','pouch','labels','zoom']);
            assert.equal(button('labels').attrs['aria-pressed'],'false');
            assert(labels.every(l=>l.hidden));
            assert.equal(labels[0].textContent,'<b>Hand</b>');
            button('labels').onclick();
            assert.deepEqual(labels.map(l=>l.hidden),[false,false,true]);
            const box=l=>[parseFloat(l.style.left),parseFloat(l.style.top),40,20];
            const boxes=[...labels.slice(0,2).map(box),[120,110,60,20]];
            for(let i=0;i<3;i++)for(let j=0;j<i;j++)
              assert(Math.abs(boxes[i][0]-boxes[j][0])>=(boxes[i][2]+boxes[j][2])/2||Math.abs(boxes[i][1]-boxes[j][1])>=(boxes[i][3]+boxes[j][3])/2,JSON.stringify(boxes));
            button('pouch').onclick();
            assert(frame.querySelectorAll('[data-layer]').every(s=>(s.style.display==='none')===(s.dataset.layer==='pouch')));
            assert(labels[1].hidden);
            assert.equal(svg.attrs.viewBox,'0 0 40 30');
            button('zoom').onclick();
            assert.equal(svg.attrs.viewBox,'0 0 80 60');
            assert.deepEqual(JSON.parse(stored.studioOverlay),['pouch','zoom']);
        """], check=True)


if __name__ == "__main__":
    unittest.main()
