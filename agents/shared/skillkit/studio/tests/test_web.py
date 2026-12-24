import re
import subprocess
import unittest
from pathlib import Path


class Web(unittest.TestCase):
    def node(self, code):
        subprocess.run(["node", "--input-type=module", "-e", code], check=True)

    def test_languages(self):
        self.node("""import {STRINGS} from './web/i18n.js';
            import assert from 'node:assert/strict';
            assert(Object.keys(STRINGS.en).length > 0);
            assert.deepEqual(Object.keys(STRINGS.en).sort(), Object.keys(STRINGS.zh).sort());""")

    def test_icons(self):
        names = set()
        for path in Path("web").glob("*.js"):
            if path.name != "icons.js":
                names.update(re.findall(r"\b(?:icon|glyph)\([^\n]*?['\"]([a-z]+)['\"]\)", path.read_text()))
        source = Path("web/app.js").read_text()
        for variable in ("statusIcon", "stageIcons", "sectionIcons", "navs"):
            assignment = re.search(rf"const {variable}\s*=([^;]+);", source).group(1)
            if variable == "navs":
                names.update(re.findall(r",\s*'([a-z]+)'\]", assignment))
            elif variable == "stageIcons":
                names.update(re.findall(r"'([a-z]+)'", assignment))
            else:
                names.update(re.findall(r":'([a-z]+)'", assignment))
        names.update({"sun", "moon", "play", "pr", "sparkle", "user", "check", "box", "file"})
        import json
        self.node(f"""import {{icon}} from './web/icons.js';
            import assert from 'node:assert/strict';
            for(const name of {json.dumps(sorted(names))}) assert(/<(path|circle|rect) /.test(icon(name)), name);""")

    def test_theme_tokens(self):
        css = Path("web/style.css").read_text()
        for theme in ("dark", "light"):
            self.assertRegex(css, rf":root\[data-theme={theme}\]\s*\{{")
        rest = re.sub(r":root(?:\[data-theme=(?:dark|light)\])?\s*\{[^}]*\}", "", css)
        literals = re.findall(r"#[0-9a-fA-F]{3,8}\b|rgba?\(", rest)
        self.assertTrue(set(literals) <= {"#fff", "#0e1216"}, literals)

    def test_no_external_urls(self):
        for path in Path("web").rglob("*"):
            if path.is_file():
                self.assertNotRegex(path.read_text(), r"https?://")

    def test_error_message(self):
        self.node("""import {errorMessage} from './web/errors.js';
            import assert from 'node:assert/strict';
            assert.equal(errorMessage({file:'task_card.yaml',path:'phases[1].steps',error:'expected a list',status:422},422),'task_card.yaml > phases[1].steps: expected a list (422)');""")

    def test_navigation_refreshes_cached_reads(self):
        self.node("""import fs from 'node:fs';
            import assert from 'node:assert/strict';
            const source=fs.readFileSync('web/app.js','utf8');
            const apiSource=source.slice(source.indexOf('let readCache='),source.indexOf('function card('));
            const renderSource=source.slice(source.indexOf('async function render()'),source.indexOf('async function init()'));
            let status='running', reads=0, observed;
            const fetch=async path=>({ok:true,json:async()=>{
                if(path==='/api/tasks')return [{id:'task',title:'Task'}];
                reads++;
                return {status};
            }});
            const select={value:'task',replaceChildren(){}};
            const surface={classList:{remove(){},toggle(){}},removeAttribute(){},
                cloneNode(){return this;},replaceChildren(){},replaceWith(){},dispatchEvent(){}};
            const $=id=>id==='task-select'?select:surface;
            let generation=0,timer,stopEpisode,task,tasks,discussion,analysisAnchor,view='overview';
            const el=(tag,message)=>{if(tag==='p')throw Error(message);return {};};
            const t=x=>x,encode=encodeURIComponent,shell=async()=>{},rail=()=>{};
            const overviewSource="async function overview(){observed=(await api('/tasks/task')).status;await api('/tasks/task');}";
            await eval('(async()=>{'+apiSource+renderSource+overviewSource+
                "await render();assert.equal(observed,'running');assert.equal(reads,1);"+
                "status='passed';await render();assert.equal(observed,'passed');assert.equal(reads,2);})()");
        """)

    def test_intake_malformed_readiness_keeps_document_panels(self):
        self.node("""import fs from 'node:fs';
            import assert from 'node:assert/strict';
            const source=fs.readFileSync('web/app.js','utf8');
            const intakeSource=source.slice(source.indexOf('async function intake('),source.indexOf('async function intake(')+source.slice(source.indexOf('async function intake(')).indexOf('  cont.disabled=!readiness.ready'));
            const s={id:'S0'},task={stages:[s,{id:'S1'}]};
            const docs=['task_card','sensor_manifest','embodiment'].map(id=>({ref:{id}}));
            const panels=[],asks=[],messages=[],control={};
            const main={},inspector={};
            const setupHeading=()=>({}),title=x=>x.id,t=x=>x,button=()=>control;
            const base=()=>'/tasks/task',encode=encodeURIComponent;
            const api=async()=>{throw Error('task_card.yaml > phases[0]: expected a mapping (422)');};
            const el=(tag,text)=>messages.push(text);
            const documentPanel=(parent,doc)=>{assert.equal(parent,main);panels.push(doc.ref.id);};
            const ask=(parent,endpoint)=>{assert.equal(parent,inspector);asks.push(endpoint);};
            await eval('(async()=>{'+intakeSource+'} await intake(main,inspector,s,docs);})()');
            assert.equal(control.disabled,true);
            assert.deepEqual(panels,docs.map(doc=>doc.ref.id));
            assert.equal(asks.length,3);
            assert(messages.some(message=>message.includes('phases[0]')));
        """)

    def test_preflight_generate_locked(self):
        self.node("""import fs from 'node:fs';
            import assert from 'node:assert/strict';
            const source=fs.readFileSync('web/app.js','utf8');
            const preflightSource=source.slice(source.indexOf('async function preflight('),source.indexOf("  el('p',readiness.required",source.indexOf('async function preflight(')));
            const buttons=[], main={}, inspector={}, readiness={missing:true};
            const setupHeading=()=>({}), reviewFirst=()=>{}, t=x=>x, title=x=>x.id, el=()=>({}), glyph=()=>{};
            const card=()=>({classList:{add(){}}});
            const button=(parent,label)=>{buttons.push(label);return {};};
            await eval('(async()=>{'+preflightSource+'} await preflight(main,inspector,{status:"locked"},readiness);})()');
            assert(!buttons.includes('s1_generate'));
            await eval('(async()=>{'+preflightSource+'} await preflight(main,inspector,{status:"needs_human"},readiness);})()');
            assert(buttons.includes('s1_generate'));
        """)

    def test_preflight_locked_with_file_switches(self):
        self.node("""import fs from 'node:fs';
            import assert from 'node:assert/strict';
            const source=fs.readFileSync('web/app.js','utf8');
            const start=source.indexOf('async function preflight(');
            const preflightSource=source.slice(start,source.indexOf('  const i=sections.findIndex',start));
            let calls=0,section,jump,setupMode='drawings';
            const setupHeading=()=>({}),reviewFirst=()=>{},checkIcons={},t=x=>x,title=x=>x.id,glyph=()=>{};
            const el=()=>({style:{setProperty(){}}}),card=()=>({classList:{add(){}}});
            const button=()=>({}),setupSwitch=()=>{calls++;return {};};
            await eval('(async()=>{'+preflightSource+'} await preflight({}, {}, {id:"S1",status:"locked"},{missing:true});})()');
            assert.equal(calls,0);
            await eval('(async()=>{'+preflightSource+'} await preflight({}, {}, {id:"S1",status:"locked"},{sections:[{id:"check",status:"todo"}]});})()');
            assert.equal(calls,1);assert.equal(setupMode,'drawings');
        """)

    def test_preflight_malformed_readiness_keeps_document_panels(self):
        self.node("""import fs from 'node:fs';
            import assert from 'node:assert/strict';
            const source=fs.readFileSync('web/app.js','utf8');
            const lifecycleSource=source.slice(source.indexOf('async function lifecycle('),source.indexOf('async function render()'));
            const ref={id:'s1_preflight'}, s={id:'S1',documents:[ref],evidence:[]};
            const task={stages:[{id:'S0'},s]}, stage='S1', info={capabilities:{readiness:true}};
            const main={}, inspector={}, panels=[], messages=[];
            const base=()=>'/tasks/task', encode=encodeURIComponent, t=x=>x, lang='en';
            const api=async path=>{
                if(path.endsWith('/analysis'))throw Object.assign(Error('Unsupported'),{status:409});
                if(path.endsWith('/readiness'))throw Object.assign(Error('s1_preflight.yaml > schema: expected schema (422)'),{status:422});
                if(path.endsWith('/documents/s1_preflight'))return {ref,text:'checks: wrong',data:{checks:'wrong'}};
                if(path.endsWith('/runs'))return [];
                throw Error(path);
            };
            const heading=()=>{}, title=x=>x.id, status=()=>{}, card=()=>{}, ask=()=>{};
            const el=(tag,text)=>messages.push(text);
            const documentPanel=(parent,doc)=>{assert.equal(parent,main);panels.push(doc.ref.id);};
            await eval('(async()=>{'+lifecycleSource+'await lifecycle(main,inspector,0);})()');
            assert.deepEqual(panels,['s1_preflight']);
            assert(messages.some(message=>message?.includes('schema')));
        """)

    def test_event_details_readable(self):
        source = Path("web/app.js").read_text()
        self.assertNotIn("JSON.stringify(event.detail)", source)
        self.assertIn("detailPairs(event.detail).slice(0,3)", source)

    def test_filtered_episode_empty_state(self):
        self.node("""import fs from 'node:fs';
            import assert from 'node:assert/strict';
            const source=fs.readFileSync('web/app.js','utf8');
            const refresh=source.slice(source.indexOf('  async function refresh(){'),source.indexOf("  for(const [id,label] of [['all'"));
            const initial=[{id:'0'}], messages=[];
            const api=async()=>[], endpoint='/episodes', encode=encodeURIComponent;
            const search={value:'missing'}, outcome='all', taskFilter='';
            const filters={children:[]}, taskFilters={children:[]};
            const entries={replaceChildren(){}}, content=entries, inspector=entries;
            let currentRequest=0, epoch=0, generation=0, selected;
            const pause=()=>{}, t=x=>x, el=(tag,message)=>messages.push(message);
            await eval('(async()=>{'+refresh+'await refresh();})()');
            assert.deepEqual(messages,['no_matching_episodes']);
            initial.length=0;
            await eval('(async()=>{'+refresh+'await refresh();})()');
            assert.deepEqual(messages,['no_matching_episodes','no_episodes']);
        """)

    def test_section_tile_count(self):
        self.node("""import fs from 'node:fs';
            import assert from 'node:assert/strict';
            const source=fs.readFileSync('web/app.js','utf8');
            const tilesSource=source.slice(source.indexOf("  const tiles=el('div',null,main,'section-tiles');"),source.indexOf('  const active=sections.find'));
            const css=fs.readFileSync('web/style.css','utf8');
            assert(css.includes('repeat(var(--section-count,1),minmax(0,1fr))'));
            for(const count of [7,8,9]){
                const main={}, readiness={sections:[
                    ...Array.from({length:count},(_,i)=>({id:'section'+i,title:'Section '+i})),
                    {id:'questions',title:'Questions'}]};
                const rendered=[], properties={};
                const tiles={style:{setProperty:(key,value)=>properties[key]=value}};
                const el=(tag,text,parent,cls)=>cls==='section-tiles'?tiles:{append(){}};
                const t=x=>x, sectionNames={}, sectionIcons={}, glyph=()=>{}, reviewFirst=()=>{}, banner={};
                const button=(parent,label)=>{rendered.push(label);return {};};
                let section;
                eval(tilesSource);
                assert.equal(rendered.length,count);
                assert.equal(properties['--section-count'],count);
            }
        """)

    def test_event_detail_formatting(self):
        self.node("""import fs from 'node:fs';
            import assert from 'node:assert/strict';
            import {STRINGS} from './web/i18n.js';
            const source=fs.readFileSync('web/app.js','utf8');
            const helpers=source.slice(source.indexOf('    function detailPairs('),source.indexOf('    function draw(){',source.indexOf('    function detailPairs(')));
            const formatted=eval(helpers+"detailPairs({cands:[{id:1,score:0.5}],attempt:1}).map(([k,v])=>k+': '+formatDetail(v))");
            assert.deepEqual(formatted,['cands: id: 1, score: 0.500','attempt: 1']);
            assert.equal(STRINGS.zh.Other,'其他');
        """)

    def test_episode_metadata_formats_nested_values(self):
        self.node("""import fs from 'node:fs';
            import assert from 'node:assert/strict';
            const source=fs.readFileSync('web/app.js','utf8');
            const loop=source.slice(source.indexOf('    const metadata=card('),source.indexOf('    let updates=[]'));
            const helpers=source.slice(source.indexOf('    function detailPairs('),source.indexOf('    function draw(){',source.indexOf('    function detailPairs(')));
            const row={seed:42,frames:90,fps:30,attempts:1};
            const episode={meta:{dr:{pose_offsets:[0.1],obs_delay_steps:2}}};
            const inspector={}, t=x=>x, card=()=>({}), values=[];
            const el=(tag,value)=>{if(tag==='code')values.push(value);return {};};
            eval(helpers+loop);
            assert(values.includes('pose_offsets: 0.100, obs_delay_steps: 2'));
            assert(values.every(value=>!value.includes('[object Object]')));
        """)

    def test_latest_result_is_not_the_best(self):
        self.node("""import fs from 'node:fs';
            import assert from 'node:assert/strict';
            const line=fs.readFileSync('web/app.js','utf8').match(/const latestResult=(.*);/)[1];
            const pick=eval(line);
            assert.equal(pick([{k:9,split:'admission'},{k:5,split:'admission'},{k:10,passed:true}]).k,5);
            assert.equal(pick([{k:9,passed:true},{k:7,passed:true},{k:2,passed:false}]).k,7);
            assert.equal(pick([{k:9},{k:3}]).k,3);
            assert.equal(pick([]),undefined);
        """)

    def test_messages_are_translated(self):
        prompt=Path("studio/prompt.py").read_text()
        message=re.search(r'raise Conflict\("(prompt\.command[^"]+)"\)',prompt).group(1)
        self.assertIn("'"+message+"':",Path("web/i18n.js").read_text())

    def test_episode_deep_link_selects_available_task(self):
        self.node("""import fs from 'node:fs';
            import assert from 'node:assert/strict';
            const source=fs.readFileSync('web/app.js','utf8');
            const initSource=source.slice(source.indexOf('async function init()'),source.indexOf('init().catch('));
            let tasks,info,view;
            const shown=[];
            const select={value:'a'}, nodes={'task-select':select,search:{},close:{},main:{replaceChildren(){}}};
            const $=id=>nodes[id], el=(tag,text)=>{shown.push(text);return {};}, t=key=>key, document={addEventListener(){}};
            const location={hash:'#episode'};
            const rows=[{id:'a',has_episodes:false},{id:'b',has_episodes:true}];
            const api=async path=>path==='/tasks'?rows:{};
            let selected;
            const render=async()=>{selected=select.value;};
            await eval('(async()=>{'+initSource+'await init();})()');
            assert.equal(view,'episodes');
            assert.equal(shown[0],'loading…');
            assert.equal(selected,'b');
            rows[0].has_episodes=true;select.value='a';
            await eval('(async()=>{'+initSource+'await init();})()');
            assert.equal(selected,'a');
            rows.forEach(row=>row.has_episodes=false);select.value='a';
            await eval('(async()=>{'+initSource+'await init();})()');
            assert.equal(selected,'a');
        """)

    def test_unavailable_episode_view(self):
        self.node("""import fs from 'node:fs';
            import assert from 'node:assert/strict';
            const source=fs.readFileSync('web/app.js','utf8');
            const viewer=source.slice(source.indexOf('async function episodeViewer('));
            const task={has_episodes:false}, main={}, messages=[];
            const t=x=>x, el=(tag,text,parent)=>{assert.equal(parent,main);messages.push(text);};
            const api=()=>{throw Error('Unexpected request');};
            await eval('(async()=>{'+viewer+' await episodeViewer(main,{},0);})()');
            assert.deepEqual(messages,['no_episodes']);
            assert(source.includes("if(task?.has_episodes) navs.push"));
        """)

    def test_playback_uses_ready_camera(self):
        self.node("""import fs from 'node:fs';
            import assert from 'node:assert/strict';
            const source=fs.readFileSync('web/app.js','utf8');
            const toggleSource=source.slice(source.indexOf('    function toggle(){'),source.indexOf('    main.onkeydown='));
            let playing=false, frame=0, speed=1, animation, calls=0, tick;
            const videos=[{readyState:0,dataset:{failed:'true'}},
                {readyState:2,dataset:{},play(){calls++;return Promise.resolve();},currentTime:0}];
            const play={}, playbackMessage={}, row={fps:30,frames:90}, epoch=0,generation=0;
            const pause=()=>{playing=false;}, update=()=>{};
            const requestAnimationFrame=fn=>{tick=fn;return 1;};
            eval(toggleSource+"toggle();");
            assert.equal(playing,true);
            assert.equal(calls,1);
            videos[1].currentTime=0.5;
            tick();
            assert.equal(frame,15);
        """)

    def test_playback_unavailable_feedback(self):
        self.node("""import fs from 'node:fs';
            import assert from 'node:assert/strict';
            const source=fs.readFileSync('web/app.js','utf8');
            const toggleSource=source.slice(source.indexOf('    function toggle(){'),source.indexOf('    main.onkeydown='));
            let playing=false;
            const play={}, playbackMessage={}, t=x=>x;
            for(const [videos,message] of [
                [[{readyState:0,dataset:{failed:'true'}}],'video_error'],
                [[{readyState:0,dataset:{}}],'preparing_video'],
                [[], 'video_error']
            ]){
                eval(toggleSource+"toggle();");
                assert.equal(playing,false);
                assert.equal(playbackMessage.textContent,message);
            }
        """)

    def test_analysis_module(self):
        self.node("""import {renderAnalysis} from './web/analysis.js';
            import assert from 'node:assert/strict';
            assert.equal(typeof renderAnalysis,'function');""")
        source = Path("web/analysis.js").read_text()
        self.assertNotIn("innerHTML", source)
        self.assertIn("createElementNS", source)
        self.assertIn("aria-label", source)

    def test_analysis_preserves_stage_panels(self):
        self.node("""import fs from 'node:fs';
            import assert from 'node:assert/strict';
            const source=fs.readFileSync('web/app.js','utf8');
            const lifecycleSource=source.slice(source.indexOf('async function lifecycle('),source.indexOf('async function render()'));
            const ref={id:'environment'}, recorded=[];let malformed=false;
            const setup={id:'setup',documents:[],evidence:[]};
            const ground={id:'S2',documents:[ref],evidence:[],gate:'gate text',status:'locked'};
            let stage='setup', analysisAnchor;
            const task={stages:[setup,ground]}, info={capabilities:{readiness:true,results:true}};
            const main={classList:{add(){}}}, inspector={};
            const base=()=>'/tasks/task', encode=encodeURIComponent, t=x=>x, lang='en';
            const api=async path=>{
                if(path.endsWith('/analysis')){recorded.push('analysis');if(malformed)throw Object.assign(Error('round.json > episodes: invalid (422)'),{status:422});return {};}
                if(path.endsWith('/documents/environment'))return {ref};
                if(path.endsWith('/results')||path.endsWith('/runs'))return [];
                throw Error(path);
            };
            const intake=()=>recorded.push('intake'), heading=(m,t,g)=>recorded.push(g);
            const title=x=>x.id,status=()=>{},card=()=>{},ask=()=>recorded.push('ask');
            const el=(tag,text)=>{if(text?.includes?.('422'))recorded.push(text);return {};}, documentPanel=(m,d)=>recorded.push(d.ref.id);
            const renderAnalysis=()=>recorded.push('blocks'),results=()=>recorded.push('results');
            await eval('(async()=>{'+lifecycleSource+'await lifecycle(main,inspector,0);})()');
            assert.deepEqual(recorded,['intake']);
            stage='S2';
            await eval('(async()=>{'+lifecycleSource+'await lifecycle(main,inspector,0);})()');
            assert.deepEqual(recorded,['intake','analysis','blocks','environment','results','ask']);
            malformed=true;recorded.length=0;
            await eval('(async()=>{'+lifecycleSource+'await lifecycle(main,inspector,0);})()');
            assert.deepEqual(recorded,['analysis','gate text','round.json > episodes: invalid (422)','environment','results','ask']);
        """)

    def test_analysis_renderers(self):
        self.node("""import {renderAnalysis} from './web/analysis.js';
            import assert from 'node:assert/strict';
            class Node {
                children=[];attrs={};textContent='';classList={add(){}};
                append(n){this.children.push(n);}
                replaceChildren(){this.children=[];}
                setAttribute(k,v){this.attrs[k]=v;}
                get text(){return [this.textContent,...this.children.map(n=>n.text)].join(' ');}
            }
            globalThis.document={createElement:()=>new Node(),createElementNS:()=>new Node()};
            const blocks=[
                {type:'text',text:'sample prose'},
                {type:'kv',rows:[{label:'field',value:null}]},
                {type:'table',columns:[{label:'heading'}],rows:[{values:['cell']},{values:[123456.78]}]},
                {type:'image',media_id:null,caption:'missing frame',status:'not_run'},
                {type:'graph',nodes:[{id:'a',label:'node a',role:'start'}],edges:[]},
                {type:'distribution',rows:[{label:'series',values:[{id:'seed',value:2}]}],unit:'mm',threshold:{value:1,direction:'le'}},
                {type:'motion_path',points:[{label:'step',height_m:0.1}],reference_lines:[]},
                {type:'checklist',items:[{label:'rule',state:'passed',note:'note'}]},
                {type:'flow',steps:[{label:'designs',detail:['alpha','beta']}]}
            ].map(b=>({...b,id:b.type,title:b.type,source:[]}));
            const root=new Node();
            renderAnalysis(root,{title:'Analysis',items:[],blocks,selected:'a'},()=>{},'/analysis');
            for(const expected of ['sample prose','field','No data','heading','cell','missing frame','Not run','node a','series','seed','step','rule','Passed','alpha, beta','123456.78'])
                assert(root.text.includes(expected),expected);
            const descendants=n=>[n,...n.children.flatMap(descendants)];
            const flow=descendants(root).find(n=>n.className==='analysis-flow');
            const card=descendants(root).find(n=>n.className?.includes('analysis-type-flow'));
            assert(flow&&card&&!card.className.split(' ').includes('analysis-flow'));
            const image={type:'image',title:'No clip recorded',caption:'No clip recorded',media_id:null,status:'not_run',source:[]};
            const prose={type:'text',title:'Details',text:'sample',compact:true,source:[]};
            renderAnalysis(root,{title:'CPU check',items:[],blocks:[image,prose,prose,blocks[2],prose]},()=>{},'/analysis',null,'CPU check');
            const cards=descendants(root).filter(n=>n.className?.includes('analysis-card'));
            assert.deepEqual(cards.map(n=>n.className.includes('analysis-compact')),[false,true,true,false,false]);
            const frame=id=>({...image,media_id:id,status:'ok'});
            const frames=new Node();
            renderAnalysis(frames,{title:'Failures',items:[],blocks:['a','b','c'].map(frame).concat(blocks[2])},()=>{},'/analysis');
            assert.deepEqual(descendants(frames).filter(n=>n.className?.includes('analysis-card')).map(n=>n.className.includes('analysis-compact')),[true,true,true,false]);
            const checks=new Node();
            renderAnalysis(checks,{title:'Checks',items:[],blocks:[{type:'matrix',id:'m',title:'m',source:[],check_matrix:true,columns:['run'],rows:[{label:'frozen',cells:[{state:'not_run',value:'Not run',display:'Not run'}]},{label:'wrong',cells:[{state:'passed',value:'0',display:'0 wrong'}]}]}]},()=>{},'/analysis');
            assert.equal(checks.text.match(/Not run/g).length,1);
            assert(checks.text.includes('Passed · 0 wrong'));
            assert.equal(root.text.match(/CPU check/g).length,1);
            assert.equal(root.text.match(/No clip recorded/g).length,1);
        """)

    def test_setup_switch_without_drawings(self):
        self.node(r"""import fs from 'node:fs';
            import assert from 'node:assert/strict';
            const source=fs.readFileSync('web/app.js','utf8');
            const switchSource=source.slice(source.indexOf('function setupSwitch('),source.indexOf('async function intake('));
            const t=x=>x,encode=encodeURIComponent,base=()=>'/tasks/task',generation=1,render=()=>{},renderSetup=()=>{};
            for(const status of [409,422]){
                let setupMode='drawings';
                const nodes=[],messages=[];
                const el=(tag,text,parent,cls)=>{const node={cls};nodes.push(node);if(text)messages.push(text);return node;};
                const button=()=>({}),api=async()=>{throw Object.assign(Error('card.yaml > field (422)'),{status});};
                await eval('(async()=>{'+switchSource+"setupSwitch({}, {id:'S0'});for(let i=0;i<5;i++)await Promise.resolve();})()");
                assert.equal(nodes.find(n=>n.cls==='setup-answers').hidden,false);
                assert.equal(Boolean(nodes.find(n=>n.cls==='setup-drawings').hidden),status===409);
                assert.equal(messages.some(m=>m.includes('card.yaml')),status===422);
            }
        """)

    def test_comment_drawer_module(self):
        self.node("""import {commentDrawer} from './web/comments.js';
            import assert from 'node:assert/strict';
            assert.equal(typeof commentDrawer,'function');""")
        source=Path("web/comments.js").read_text()
        self.assertNotIn("innerHTML",source)
        self.assertIn("5000",source)
        self.assertIn("Escape",source)
        self.assertIn("toggle.focus()",source)

    def test_comment_reply_error(self):
        self.node("""import {commentDrawer} from './web/comments.js';
            import assert from 'node:assert/strict';
            class Node {
              constructor(tag){this.tag=tag;this.children=[];this.value='';this.style={};this.classList={toggle(){}};}
              append(n){this.children.push(n);}
              replaceChildren(){this.children=[];}
              querySelector(){return this;}
              setAttribute(){}
              contains(){return false;}
              addEventListener(){}
              focus(){}
            }
            const main=new Node('main');
            globalThis.document={createElement:tag=>new Node(tag),querySelector:()=>null};
            globalThis.localStorage={getItem:()=>null,setItem(){}};
            const api=async (path,body)=>{
              if(body)throw Error('Reply rejected');
              return [{id:'a',author:'human',time:'2026-01-01T12:00:00Z',kind:'comment',status:'open',text:'Review',messages:[],proposal_ids:[]}];
            };
            const drawer=commentDrawer(main,'task','S6',api,()=>{});
            const walk=n=>[n,...n.children.flatMap(walk)];
            const toggle=main.children[0];toggle.onclick();
            await new Promise(r=>setTimeout(r,0));
            const thread=walk(main).find(n=>n.className==='comment-thread');
            const reply=walk(thread).find(n=>n.textContent==='Reply');reply.onclick();
            const send=walk(thread).find(n=>n.textContent==='Send');await send.onclick();
            assert(walk(thread).some(n=>n.textContent==='Reply rejected'));
            drawer.stop();
        """)

    def test_setup_switch_and_navigation(self):
        self.node(r"""import fs from 'node:fs';
            import assert from 'node:assert/strict';
            const source=fs.readFileSync('web/app.js','utf8');
            const switchSource=source.slice(source.indexOf('function setupSwitch('),source.indexOf('async function intake('));
            let setupMode='drawings',section,generation=1,rendered=0,drawn=0;
            const t=x=>x,encode=encodeURIComponent,base=()=>'/tasks/task';
            const nodes=[],buttons=[];
            const el=(tag,text,parent,cls)=>{const node={cls};nodes.push(node);return node;};
            const button=(parent,label,fn)=>{buttons.push({label,fn});return {};};
            const render=async()=>{rendered++;};
            const api=async()=>({blocks:[]});
            const renderSetup=()=>{drawn++;};
            await eval('(async()=>{'+switchSource+"setupSwitch({}, {id:'S0'});await Promise.resolve();await Promise.resolve();})()");
            assert.equal(nodes.find(n=>n.cls==='setup-drawings').hidden,false);
            assert.equal(nodes.find(n=>n.cls==='setup-answers').hidden,true);
            assert.equal(drawn,1);
            await buttons.find(b=>b.label==='setup_fill').fn();
            assert.equal(setupMode,'fill');
            assert.equal(rendered,1);
            const tileSource=source.match(/\(\)=>\{section=item.id;jump=0;setupMode='fill';return render\(\);\}/)[0];
            const item={id:'sensors'};let jump=9;
            setupMode='drawings';await eval(tileSource)();
            assert.equal(section,'sensors');assert.equal(jump,0);assert.equal(setupMode,'fill');
            const jumpSource=source.match(/async function move\(delta\)\{[\s\S]*?\n    \}/)[0];
            const allItems=[{section:'sensors'},{section:'robot'}],focus=()=>{};
            setupMode='drawings';await eval('(async()=>{'+jumpSource+'await move(1);})()');
            assert.equal(section,'robot');assert.equal(setupMode,'fill');
        """)
