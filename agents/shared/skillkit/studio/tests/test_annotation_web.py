import subprocess
import unittest


class AnnotationWeb(unittest.TestCase):
    def test_timeline_operations(self):
        code = """
            import assert from 'node:assert/strict';
            import {moveBoundary,splitAt,mergeNext} from './web/annotate.js';
            const doc={phases:[
              {id:'a',label:'A',confirmed:true,end:6,steps:[{id:'x',end:3,event:'First'},{id:'y',end:6,event:'Second'}]},
              {id:'b',label:'B',confirmed:true,end:10,event:'Last',steps:[{id:'z',end:10,event:'Last'}]}
            ]};
            const before=structuredClone(doc);
            assert.equal(moveBoundary(doc,0,1,7,11),7);
            assert.equal(doc.phases[0].end,7);
            assert.equal(doc.phases[0].confirmed,false);
            assert.equal(doc.phases[1].confirmed,false);
            assert.equal(moveBoundary(doc,0,0,100,11),6);
            assert(splitAt(doc,0,0,2,false));
            assert.equal(doc.phases[0].steps.length,3);
            assert(mergeNext(doc,0,0,false));
            assert(splitAt(doc,0,0,2,true));
            assert.equal(doc.phases.length,3);
            assert(mergeNext(doc,0,0,true));
            assert.equal(doc.phases.length,2);
            assert(mergeNext(doc,0,0,true));assert.equal(doc.phases[0].event,'Last');
            assert.equal(before.phases[0].end,6);
        """
        subprocess.run(["node","--input-type=module","-e",code],check=True)

    def test_editor_save_drag_and_conflict(self):
        code = """
            import assert from 'node:assert/strict';
            import {annotate} from './web/annotate.js';
            import {t} from './web/i18n.js';
            class Node {
              constructor(tag){this.tagName=tag.toUpperCase();this.children=[];this.attrs={};this.dataset={};this.value='';this.textContent='';
                this.style={setProperty(){}};this.classList={add:x=>this.className+=' '+x,remove:x=>this.className=this.className.replace(x,''),toggle(){}};
                this.className='';this.clientWidth=100;this.offsetWidth=20;}
              append(...nodes){for(const n of nodes){if(typeof n==='object'){n.parentElement=this;this.children.push(n);}}}
              replaceChildren(...nodes){this.children=[];this.append(...nodes);}
              get firstChild(){return this.children[0];}
              get lastChild(){return this.children.at(-1);}
              select(){}
              setAttribute(k,v){this.attrs[k]=String(v);}
              addEventListener(){}
              insertAdjacentHTML(){}
              focus(){document.activeElement=this;}
              getBoundingClientRect(){return {left:0,width:100};}
              setPointerCapture(){this.captured=true;}
              hasPointerCapture(){return this.captured;}
              querySelectorAll(s){const match=n=>s.split(',').some(q=>{
                if(q.startsWith('.'))return n.className.split(' ').includes(q.slice(1));
                if(q.startsWith('[data-phase]'))return n.dataset.phase!==undefined;
                if(q.startsWith('[data-boundary=')){const [_,id,cls]=q.match(/"([^"]+)"\\]\\.(.*)/)||[];return n.dataset.boundary===id&&n.className.split(' ').includes(cls);}
                return n.tagName===q.toUpperCase();
              });return this.children.flatMap(n=>[...(match(n)?[n]:[]),...n.querySelectorAll(s)]);}
              querySelector(s){return this.querySelectorAll(s)[0];}
            }
            globalThis.document={createElement:t=>new Node(t),createElementNS:(_,t)=>new Node(t)};
            const root=new Node('main'), label={en:'Height',zh:'高度'};
            const view={demo:{id:'0',episodes:[{id:'0',label:'Demo'}],fps:10,frames:10,media:[]},
              annotation:{version:0,episode:'0',anchors:[],draft_boundaries:[8],draft_steps:[8],phases:[{id:'phase',label:'Move',text:'Move',author:'signals',
                end:8,confirmed:false,timeout_s:2,steps:[{id:'step',label:'Move',text:'Move',effector:'arm',action:'move',object:'object',end:8,event:'Event'}],condition:{metric:'height',op:'le',limit:10}}]},
              metrics:[{id:'height',label,op:'le',unit:'mm',limit:10,event:label,values:[1],episode_ids:['0']}],holds:{phase:{offered:['height']}},
              objects:[],effectors:[],signals:[],sources:[]};
            let conflict=false,saved=[],last;
            const request=async (suffix,doc,method)=>{if(conflict)throw Object.assign(Error('stale'),{status:409});
              saved.push(structuredClone(doc));last=structuredClone(doc);last.version++;last.phases[0].author='human';return {...view,annotation:last};};
            annotate(root,view,request,()=>{});
            const button=key=>root.querySelectorAll('button').find(b=>b.children.some(n=>n.textContent===t(key)));
            const word=()=>root.querySelector('textarea'), settle=()=>new Promise(r=>setTimeout(r,420));
            word().focus();word().value='put it down nicely';word().oninput();
            assert(button('an_confirm').disabled);
            await settle();assert.equal(word().value,'put it down nicely');
            const select=root.querySelectorAll('select').find(n=>n.attrs['aria-label']===t('an_condition'));
            select.value='height';select.onchange();await settle();
            assert.equal(word().value,'put it down nicely');assert(!button('an_confirm').disabled);
            const handle=root.querySelector('.major');
            handle.onpointerdown({preventDefault(){},pointerId:1});
            handle.onpointermove({pointerId:1,clientX:90});handle.onpointermove({pointerId:1,clientX:100});handle.onpointerup();
            await settle();assert.equal(last.phases[0].end,10);
            button('an_undo').onclick();await settle();assert.equal(last.phases[0].end,8);
            root.querySelector('.major').onkeydown({key:'ArrowRight',preventDefault(){}});
            await settle();assert.equal(last.phases[0].end,9);
            button('an_anchor').onclick();await settle();assert.equal(last.anchors.length,1);
            const anchor=root.querySelectorAll('input').find(n=>n.attrs['aria-label']===t('an_anchor_name'));
            anchor.value='Edited anchor';anchor.oninput();await settle();assert.equal(last.anchors[0].name,'Edited anchor');
            button('an_delete').onclick();await settle();assert.equal(last.anchors.length,0);
            const condition=root.querySelectorAll('select').find(n=>n.attrs['aria-label']===t('an_condition'));
            condition.value='';condition.onchange();await settle();
            word().focus();word().value='no condition here';word().oninput();await settle();
            assert(!last.phases[0].condition?.metric);
            assert.equal(String(root.querySelectorAll('input').find(n=>n.attrs['aria-label']===t('an_timeout')).value),'2');
            conflict=true;word().value='new wording';word().oninput();await settle();
            assert(root.querySelector('.annotation-reload'));assert.equal(word().value,'new wording');
        """
        subprocess.run(["node","--input-type=module","-e",code],check=True)
