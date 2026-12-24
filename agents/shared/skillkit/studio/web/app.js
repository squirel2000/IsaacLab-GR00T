import {annotate,physicalValues} from './annotate.js';
import {commentDrawer} from './comments.js';
import {renderAnalysis, renderSetup} from './analysis.js';
import {askConfirm,askFields,askValue,notice} from './dialog.js';
import {errorMessage} from './errors.js';
import {icon} from './icons.js';
import {t, lang, reasonText, setLang, STRINGS} from './i18n.js';
const $ = id => document.getElementById(id);
const token = document.querySelector('meta[name=studio-token]').content;
const query = new URLSearchParams(location.search);
let theme = query.get('theme') || localStorage.getItem('studio-theme') || 'dark';
if (!['dark','light'].includes(theme)) theme = 'dark';
function setTheme(value) {
  theme = value;
  document.documentElement.dataset.theme = value;
  localStorage.setItem('studio-theme', value);
}
setTheme(theme);
const loose=text=>{try{return JSON.parse(text);}catch{return text;}};
let setupMode = 'annotation';
let info, tasks = [], task, stage, section, view = 'overview', timer, generation = 0;
let discussion, analysisAnchor;
let follow = true, jump = 0, stopEpisode = null;
const statusMap = {passed:'pass',needs_human:'human',failed:'fail',in_progress:'run',running:'run',locked:'locked'};
const statusIcon = {pass:'checkc',human:'hand',fail:'xc',run:'loader',none:'dash',locked:'lock'};
const stageIcons = ['inbox','clip','anchor','layers','cpu','playc','zoom','shield','bookmark'];
const sectionIcons = {robot:'cpu',sensors:'camera',objects:'box',flow:'route',phases:'layers',success:'target',budget:'clock',questions:'hand'};
const checkIcons = {predicate_liveness:'checkc',camera_consistency:'camera',dr_coverage:'layers',reset_distribution:'route',time_scale:'clock',visibility:'eye',physics_vs_spec:'box',conventions:'anchor'};
const sectionNames = {robot:'r_emb',sensors:'r_sen',objects:'r_obj',flow:'r_flow',phases:'r_ph',success:'r_succ',budget:'r_bud',questions:'t_q',config:'config'};
const encode = encodeURIComponent;
const localized=v=>v&&typeof v==='object'?v[lang]??v.en:v;
const base = () => '/tasks/' + encode(task.id);
const title = s => lang === 'zh' && STRINGS.zh['stage.'+s.id] ? t('stage.'+s.id) : s.short_title || s.title;
function el(tag, text, parent, cls) {
  const node = document.createElement(tag);
  if (text != null) node.textContent = text;
  if (cls) node.className = cls;
  if (parent) parent.append(node);
  return node;
}
function glyph(parent, name) {
  const span = el('span',null,parent);
  span.innerHTML = icon(name);
  return span;
}
function button(parent,label, fn, cls='btn', glyphName) {
  const b = el('button',null,parent,cls);
  if(glyphName) glyph(b,glyphName);
  b.append(document.createTextNode(label));
  b.onclick = async () => {try {await fn();} catch(e) {notice(e.message);}};
  return b;
}
function status(parent, raw, compact=false) {
  const state = statusMap[raw] || 'none';
  const node = el('span',null,parent,'status '+state);
  glyph(node,statusIcon[state]);
  node.title=t(state);
  if(!compact) el('span',t(state),node,'status-text');
  return node;
}
let readCache=new Map();
async function api(path, body, method='POST') {
  const cache=readCache;
  const cacheable = (body===undefined && (/^\/tasks(?:\/[^/?]+(?:\/documents\/[^/?]+|\/readiness|\/results)?)?$/.test(path))) || (body===undefined&&path.includes('/episodes')) || path.endsWith('/check');
  if(cacheable&&cache.has(path))return cache.get(path);
  if(body!==undefined&&!path.endsWith('/check'))readCache.clear();
  const response=await fetch('/api'+path,body===undefined?{}:{
    method,headers:{'Content-Type':'application/json','X-Studio-Token':token},body:JSON.stringify(body)});
  const data=await response.json();
  if(!response.ok) {const error=Error(errorMessage(data.reason?{...data,error:localized(data.reason)}:{...data,error:reasonText(data.error)},response.status,response.statusText));error.status=response.status;error.reasons=data.reasons;throw error;}
  if(cacheable)cache.set(path,data);
  return data;
}
function card(parent,label) {
  const box=el('section',null,parent,'card');
  if(label) el('h2',label,box);
  return box;
}
function heading(parent,label,description) {
  const head=el('div',null,parent,'head');
  const content=el('div',null,head);
  el('h1',label,content);
  if(description) el('p',description,content);
  const actions=el('div',null,head,'acts');
  return actions;
}
function checkReport(parent,data) {
  parent.querySelector('.check-report')?.remove();
  const box=el('div',null,parent,'check-report');
  status(box,data.ok?'passed':'failed');
  for(const key of ['errors','warnings','questions'])for(const line of data[key]||[])el('p',line,box,key==='errors'?'blocking-item':'muted');
}
function empty(parent) {el('p',t('empty'),parent,'muted');}
function selectTask(id, sid) {
  $('task-select').value=id;
  stage=sid;section=null;view='lifecycle';return render();
}
async function pendingCount() {
  const rows=await api('/proposals?status=pending');
  $('bell').innerHTML=icon('bell');
  $('bell').title=t('n_props');
  if(rows.length) el('span',rows.length,$('bell'),'badge');
  return rows;
}
async function shell() {
  $('brand-icon').innerHTML=icon('layers');
  $('brand-sub').textContent=t('brandsub');
  $('adapter').replaceChildren();
  el('b',info.title,$('adapter'));
  if(info.description) el('p',info.description,$('adapter'));
  el('p',t('connected'),$('adapter'),'live');
  $('nav').replaceChildren();
  const navs=[['overview','n_overview','grid'],['lifecycle','n_life','route']];
  if(task?.has_episodes) navs.push(['episodes','n_eps','camera']);
  if(info.capabilities.live) navs.push(['runs','n_runs','play']);
  navs.push(['proposals','n_props','pr']);
  const pending=await pendingCount();
  $('search').placeholder=t('search');
  for(const [id,key,img] of navs) {
    button($('nav'),t(key)+(id==='proposals'&&pending.length?' '+pending.length:''),async()=>{
      if(id==='proposals') return proposals();
      view=id;await render();
    },id===view?'on':'',img);
  }
  $('languages').replaceChildren();
  for(const [value,label] of [['en','EN'],['zh','中文']]) button($('languages'),label,()=>{setLang(value);return render();},lang===value?'on':'');
  $('theme').innerHTML=icon(theme==='dark'?'sun':'moon');
  $('theme').title=t('theme');
  $('theme').onclick=()=>{setTheme(theme==='dark'?'light':'dark');$('theme').innerHTML=icon(theme==='dark'?'sun':'moon');};
  $('bell').onclick=()=>proposals().catch(e=>notice(e.message));
  $('avatar').innerHTML=icon('user');
  $('close').textContent=t('close');
  $('crumb').textContent=info.title+(view==='lifecycle'&&task?' / '+task.id+' / '+(task.stages?.find(s=>s.id===stage)?title(task.stages.find(s=>s.id===stage)):stage||''):' / '+t(view==='runs'?'n_runs':view==='episodes'?'n_eps':'n_overview'));
}
function rail() {
  const root=$('rail');root.replaceChildren();
  root.classList.toggle('hide',view!=='lifecycle');
  if(view!=='lifecycle'||!task?.stages) return;
  const groups=new Map();
  task.stages.forEach((s,i)=>{
    const name=s.group||'';
    if(!groups.has(name)) {
      const group=el('div',null,root,'grp');
      if(name) el('div',lang==='zh'&&STRINGS.zh['g'+name[0]]?name[0]+' '+t('g'+name[0]):name,group,'gl');
      groups.set(name,el('div',null,group,'sts'));
    }
    const b=button(groups.get(name),'',()=>{stage=s.id;section=null;return render();},'stn '+(statusMap[s.status]||'none')+(s.id===stage?' cur':''));
    b.title=s.title;
    const tile=el('span',null,b,'ic');glyph(tile,stageIcons[i]||'box');
    const tx=el('span',null,b,'tx');el('b',s.id+' '+title(s),tx);status(tx,s.status);
  });
}
function riskyDiff(diff) {
  const values={};
  for(const line of diff.split('\n')){
    const match=line.match(/^([+-])\s*([^:]*?(?:timeout|tolerance)[^:]*):\s*(?:\{\s*v:\s*)?(-?\d+(?:\.\d+)?)/i);
    if(!match)continue;
    const [,sign,key,raw]=match;
    if(sign==='-')values[key]=Number(raw);
    else if(key in values&&Number(raw)<values[key])return true;
  }
  return false;
}
const author=p=>p.author==='human'?t('author_human'):p.author;
async function proposals(selectedId) {
  const root=$('pending');root.replaceChildren();
  heading(root,t('pr_t'));
  const rows=(typeof selectedId==='string'?[await api('/proposals/'+encode(selectedId))]:await api('/proposals?status=pending')).sort((a,b)=>b.created_at.localeCompare(a.created_at));
  if(!rows.length) el('p',t('no_pending'),root);
  const when=p=>new Date(p.created_at).toLocaleString(lang==='zh'?'zh-TW':'en-GB');
  if(rows.length>1){
    const list=el('select',null,root);
    rows.forEach(p=>{const option=el('option',p.path.split('/').at(-1)+t('comma')+author(p)+t('comma')+when(p),list);option.value=p.id;});
    list.onchange=()=>{root.querySelectorAll('[data-proposal]').forEach(box=>box.hidden=box.dataset.proposal!==list.value);};
  }
  for(const p of rows) {
    const box=card(root,p.path.split('/').at(-1)+t('comma')+author(p));box.dataset.proposal=p.id;box.hidden=p!==rows[0];
    glyph(box,p.author.startsWith('llm:')?'sparkle':'user');
    el('small',when(p),box);el('p',reasonText(p.note),box);
    el('code',p.path,box);
    const detail=await api('/tasks/'+encode(p.task));
    const ref=detail.stages.flatMap(s=>s.documents).find(d=>d.id===p.doc_id);
    if(ref?.shared) el('p',t('shared'),box,'blocking-item');
    const diff=el('pre',null,box);
    p.diff.split('\n').forEach((line,i)=>el('div',String(i+1).padStart(3)+' '+line,diff,line.startsWith('+')?'added':line.startsWith('-')?'removed':''));
    const current=ref?.check?await api('/tasks/'+encode(p.task)+'/documents/'+encode(p.doc_id)+'/check',{}):null;
    const preview=p.check_preview;
    el('h3',t('pr_chk'),box);
    const stats=el('div',null,box,'stats');
    for(const [key,count] of [['errors',preview.errors.length],['warnings',preview.warnings.length],['questions',preview.questions.length]]){
      const stat=el('div',null,stats,'stat');el('b',count,stat);el('span',t(key),stat);
      if(key==='questions'&&current){const delta=count-current.questions.length;if(delta)el('span','('+(delta>0?'+':'')+delta+')',stat);}
    }
    if((current&&preview.warnings.length>current.warnings.length)||riskyDiff(p.diff)) el('p',t('risk')+', '+t('warning'),box,'blocking-item');
    const footer=el('div',null,box,'proposal-footer');
    el('span',t('approver')+', '+(localStorage.getItem('studio-approver')||'—'),footer,'muted');
    if(p.status!=='pending'){el('span',t('pr_'+p.status),footer,'status '+({applied:'pass',rejected:'fail'}[p.status]||'human'));continue;}
    button(footer,t('reject'),async()=>{
      const by=localStorage.getItem('studio-approver')||await askValue(t('approver'));if(!by?.trim())return;
      const reason=await askValue(t('reason'),'',{area:true,action:t('reject')});if(reason===null)return;
      await api('/proposals/'+p.id+'/reject',{by,reason});await pendingCount();await proposals();
    },'btn danger ghost');
    button(footer,t('approve'),async()=>{
      const by=localStorage.getItem('studio-approver')||await askValue(t('approver'),'',{action:t('approve')});if(!by?.trim())return;
      localStorage.setItem('studio-approver',by);
      try{await api('/proposals/'+p.id+'/apply',{approved_by:by});}
      catch(e){await proposals(p.id);throw e;} // the page shows what became of it, for example a conflict
      await render();await proposals();
    },'btn pri');
  }
  await shell();
  if(!$('drawer').open) $('drawer').showModal();
  root.firstElementChild?.scrollIntoView({block:'nearest'});
}
function tree(parent,value,path,help,endpoint) {
  if(value!==null&&typeof value==='object') {
    Object.entries(value).forEach(([key,child])=>{
      const next=[...path,Array.isArray(value)?Number(key):key];
      if(child!==null&&typeof child==='object'){
        const details=el('details',null,parent);el('summary',child.id||key,details);tree(details,child,next,help,endpoint);
      }else tree(parent,child,next,help,endpoint);
    });
  } else {
    const row=el('div',null,parent,'field');
    const label=el('label',String(path.at(-1)),row);
    if(help[JSON.stringify(path)])el('small',help[JSON.stringify(path)],label);
    const input=el(typeof value==='string'&&value.includes('\n')?'textarea':'input',null,row);input.value=value===null?'':shown(value);if(value===null)input.placeholder=t('empty_value');
    button(row,t('propose'),async()=>{await api(endpoint+'/proposals',{path,value:typeof value==='string'?input.value:input.value===''?null:loose(input.value)});await proposals();},'btn sm');
  }
}
function ask(parent, endpoint, initial='') {
  const box=card(parent,t('ask_h'));
  const input=el('textarea',null,box);input.placeholder=t('description');input.value=initial;
  el('p',t('ask_note'),box,'muted');
  button(box,t('ask_b'),async()=>{await api(endpoint+'/prompt',{instruction:input.value});await proposals();},'btn','sparkle');
  return input;
}
function documentPanel(parent,data, showForm=true) {
  const ref=data.ref,endpoint=base()+'/documents/'+encode(ref.id);
  const box=card(parent,ref.title);el('code',ref.path,box);
  if(ref.shared)el('p',t('shared'),box,'blocking-item');
  if(showForm&&data.data!==null){
    const form=el('details',null,box);form.open=true;el('summary',t('form'),form);tree(form,data.data,[],data.help,endpoint);
  }
  const raw=el('details',null,box);el('summary',t('raw'),raw);
  const input=el('textarea',null,raw);input.value=data.text;
  button(raw,t('propose'),async()=>{await api(endpoint+'/proposals',{text:input.value});await proposals();});
  if(ref.check)button(box,t('runcheck'),async()=>{const result=await api(endpoint+'/check',{});checkReport(box,result);});
  return box;
}
function pathParts(path) {
  return path.replace(/\[(\d+)\]/g,'.$1').split('.').slice(1).map(k=>/^\d+$/.test(k)?Number(k):k);
}
function at(data, path) {return path.reduce((value,key)=>value?.[key],data);}
function matchingDoc(item,docs) {
  const prefix=item.path.split('.')[0];
  return docs.find(d=>prefix==='card'?d.data?.phases:prefix==='manifest'?d.data?.channels:prefix==='embodiment'?d.data?.arms:d.data?.[prefix]!==undefined);
}
const itemPath=(item,doc)=>doc?.data?.[item.path]!==undefined?[item.path]:pathParts(item.path);
const shown=value=>typeof value==='string'?value:JSON.stringify(value);
// One line per field of a mapping, so that a sensor row or a pose can be read.
function valueLines(cell,value) {
  if(!value||typeof value!=='object'||Array.isArray(value)&&value.every(v=>typeof v!=='object')){cell.append(Array.isArray(value)?value.join(', '):shown(value));return;}
  const list=el('div',null,cell,'value-lines');
  for(const [key,v] of Object.entries(value)){if(v==null)continue;const row=el('p',null,list);if(!Array.isArray(value))el('b',key,row);el('span',shown(v&&typeof v==='object'&&'v' in v?v.v:v),row);}
}
// The edits that accept a suggested value as it stands, or null when only a person can fill it.
function acceptEdits(item,doc) {
  const path=itemPath(item,doc),value=doc&&at(doc.data,path);
  if(value==='proposed')return [{path,value:'confirmed'}];
  if(!value||typeof value!=='object'||!('src' in value))return null;
  return [{path:[...path,'src'],value:'human'},...('conf' in value?[{path:[...path,'conf'],value:'high'}]:[])];
}
function gapAction(item,docs,accept=false) {
  const matched=matchingDoc(item,docs);
  const doc=matched||docs[0];
  if(!doc)return;
  const endpoint=base()+'/documents/'+encode(doc.ref.id);
  const path=itemPath(item,doc);
  const value=at(doc.data,path);
  const parsed=describe(item);
  const question=item.path.match(/(?:^|\.)open_questions\[(\d+)\]$/);
  if(matched&&question)return async()=>{
    const answer=await askValue(item.message,'',{area:true,action:t('answer')});
    if(!answer?.trim())return;
    await api(endpoint+'/proposals',{answer:{index:Number(question[1]),question:item.message,answer:answer.trim()}});await proposals();
  };
  if(matched&&value&&typeof value==='object'&&'src' in value){
    return async()=>{
      const edits=[];
      if(!accept){
        const key='v' in value?'v':'range';
        const input=await askValue(parsed.name,shown(value[key]),{detail:parsed.evidence});
        if(input===null)return;
        edits.push({path:[...path,key],value:typeof value[key]==='string'?input:loose(input)});
      }
      await api(endpoint+'/proposals',{edits:[...edits,...acceptEdits(item,doc)]});await proposals();
    };
  }
  if(matched&&value!==undefined&&item.action!=='read_from_usd'&&(value===null||typeof value!=='object')){
    return async()=>{
      let proposed;
      if(accept&&value==='proposed')proposed='confirmed';
      else if(accept&&item.path==='suggested')proposed=null;
      else{
        const input=await askValue(item.message,value===null?'':shown(value));
        if(input===null)return;
        proposed=typeof value==='string'?input:loose(input);
      }
      await api(endpoint+'/proposals',{path,value:proposed});await proposals();
    };
  }
  return async()=>{
    const instruction=await askValue(t('description'),item.action==='read_from_usd'?'Read from USD: '+item.path:'Fill '+item.path,{area:true});
    if(instruction===null)return;
    await api(endpoint+'/prompt',{instruction});await proposals();
  };
}
// "path (name) = value [source, confidence] evidence", as the checker writes it.
function describe(item) {
  const match=item.message.match(/^\S+(?: \(([^)]*)\))? = (.*) \[(\w+), (\w+)\] ?(.*)$/);
  return match?{name:match[1]||item.path,value:match[2],source:match[3]+', '+match[4],evidence:match[5]}:{name:item.path};
}
function acceptAll(parent,items,docs) {
  const groups=new Map();
  for(const item of items.filter(item=>item.action==='accept_or_change')){
    const doc=matchingDoc(item,docs),edits=doc&&acceptEdits(item,doc);
    if(edits)groups.set(doc,[...(groups.get(doc)||[]),...edits]);
  }
  const count=items.filter(item=>item.action==='accept_or_change'&&acceptEdits(item,matchingDoc(item,docs))).length;
  if(count<2)return;
  button(parent,t('accept_all').replace('{n}',count),async()=>{
    let last;
    for(const [doc,edits] of groups)last=await api(base()+'/documents/'+encode(doc.ref.id)+'/proposals',{edits,note:'Accepted '+count+' suggested values'});
    await proposals(groups.size===1?last.id:undefined);
  },'btn accept-all','check');
}
function gap(parent,item,docs,before=async()=>{}) {
  const row=el('div',null,parent,'blocking-item');
  const parsed=describe(item);
  el('code',item.path,row);
  if(parsed.value){
    const line=el('p',null,row,'gap-value');
    if(parsed.name!==item.path)el('span',parsed.name,line);
    el('b',parsed.value.replace(/^'(.*)'$/,'$1'),line);el('span',parsed.source,line,'pill mute');
    if(parsed.evidence)el('p',parsed.evidence,row,'muted');
  }else el('p',item.message,row);
  el('small',reasonText(item.why),row);
  const actions=el('div',null,row,'gap-actions');
  if(item.action==='accept_or_change'){
    const doc=matchingDoc(item,docs);
    if(item.path==='suggested'||doc&&acceptEdits(item,doc)){
      button(actions,t('accept'),async()=>{await before();await gapAction(item,docs,true)();},'btn sm','check');
    }
  }
  const fn=gapAction(item,docs);
  if(fn)button(actions,t(item.action==='read_from_usd'?'fromusd':item.action==='accept_or_change'?'change':'answer'),async()=>{await before();await fn();},'btn sm');
  const doc=matchingDoc(item,docs);
  if(item.level==='required'&&doc?.data?.phases&&item.path.includes('.steps')){
    const help=el('div',null,row,'help');glyph(help,'sparkle');
    const explanation=el('div',null,help);el('b',item.message,explanation);el('span',reasonText(item.why),explanation);
    el('code',t('s_eff')+' | '+t('s_act')+' | '+t('s_obj'),explanation);
    button(help,t('h1_btn'),async()=>{
      await before();
      await api(base()+'/documents/'+encode(doc.ref.id)+'/prompt',{instruction:'Suggest '+item.path+' from the demo; cite evidence and mark suggested provenance.'});await proposals();
    },'btn sm');
  }
  return row;
}
const stepField=name=>t({effector:'s_eff',action:'s_act',object:'s_obj',end:'s_end'}[name]||name);
function phasePanel(parent,doc,items) {
  const targets=new Map();
  const phases=doc.data.phases;
  const bandBox=card(parent);el('small',t('c_phases')+', '+phases.length,bandBox,'muted');const band=el('div',null,bandBox,'band');
  phases.forEach((p,i)=>{const node=el('div',p.id,band,'p'+(i%5+1));node.style.flex='1';});
  phases.forEach((p,i)=>{
    const d=el('details',null,parent,'card phase');
    const label=el('summary',null,d,'ph');el('span',null,label,'stripe p'+(i%5+1));
    el('b',p.id,label,'nm');el('span',p.intent,label,'ds');const counts=items.filter(item=>item.path.startsWith('card.phases['+i+']'));
    const pills=el('span',null,label,'r');
    for(const [count,key] of [[p.steps?.length||0,'subn'],[counts.filter(item=>item.level==='required').length,'required'],[counts.filter(item=>item.level==='confirm').length,'suggested']])el('span',count+' '+t(key),pills,'pill '+(count&&key==='required'?'fail':count&&key==='suggested'?'human':'mute'));
    el('span','⌄',label,'chev');
    el('h3',t('subs'),d);
    const steps=Array.isArray(p.steps)?p.steps:[];
    for(const [stepIndex,step] of steps.entries()) {
      if(!step||typeof step!=='object'||Array.isArray(step))continue;
      const box=el('div',null,d,'step-row');el('code',step.id,box);const slots=el('div',null,box,'step-grid');
      for(const [key,label] of [['effector','s_eff'],['action','s_act'],['object','s_obj']]){
        const slot=el('div',null,slots,'step-slot'+(!step[key]?' missing':''));
        el('small',t(label),slot);el('span',step[key]||t('fill'),slot);
      }
      const end=el('div',null,box);el('small',t('s_end'),end);el('span',step.end?.v||t('fill'),end);
      el('code',step.end?.src||'',box,step.end?.src==='suggested'?'status human':'');
      const stepItems=counts.filter(item=>item.path.startsWith('card.phases['+i+'].steps['+stepIndex+']'));
      for(const item of stepItems)targets.set(item.path,box);
      if(stepItems.length)button(box,t('change'),async()=>{
        let item=stepItems[0];
        if(stepItems.length>1){
          const selection=await askValue(t('h_field'),'0',{choices:stepItems.map((entry,index)=>[String(index),stepField(entry.path.split('.').at(-1))])});
          item=selection===null?null:stepItems[Number(selection)];
          if(!item)return;
        }
        let accept=false;
        if(item.level==='confirm'){
          const choice=await askValue(describe(item).value||item.message,'accept',{detail:describe(item).evidence,choices:[['accept',t('accept')],['change',t('change')]]});
          if(choice===null)return;
          accept=choice==='accept';
        }
        await gapAction(item,[doc],accept)?.();
      },'btn sm');
      if(!stepItems.length)button(box,t('edit'),async()=>{
        const key=await askValue(step.id,'end',{choices:['effector','action','object','end'].map(name=>[name,stepField(name)])});
        if(key===null)return;
        const value=await askValue(stepField(key),(key==='end'?step.end?.v:step[key])??'');
        if(value===null)return;
        const path=['phases',i,'steps',stepIndex,key];
        if(key==='end')path.push('v');
        await api(base()+'/documents/'+encode(doc.ref.id)+'/proposals',{path,value}).then(proposals);
      },'btn sm');
    }
    const fields={...p};delete fields.steps;delete fields.id;delete fields.intent;
    for(const [key,value] of Object.entries(fields)){
      const prefix='card.phases['+i+'].'+key;
      const fieldItems=counts.filter(item=>item.path===prefix||item.path.startsWith(prefix+'.')||item.path.startsWith(prefix+'['));
      if(value&&typeof value==='object'&&'v' in value){
        const row=el('div',null,d,'row'+(value.src==='suggested'||value.src==='prior'||value.conf==='low'?' sug':''));
        el('code',key,row,'key');el('span',String(value.v),row,'val');
        const source=el('div',null,row,'srcb');el('code',value.src,source);
        const meter=el('span',null,source,'confidence');
        for(let n=0;n<3;n++)el('i',null,meter,n<({low:1,med:2,high:3}[value.conf]||0)?'filled':'');
        el('small',value.ev,row,'ev');
        for(const item of fieldItems)targets.set(item.path,row);
        if(fieldItems.length){
          const item=fieldItems[0];
          const actions=el('div',null,row,'acts');
          if(item.level==='confirm')button(actions,t('accept'),gapAction(item,[doc],true),'btn sm');
          button(actions,t('change'),gapAction(item,[doc]),'btn sm');
        }else button(row,t('edit'),async()=>{const input=await askValue(p.id+'.'+key,shown(value.v),{detail:value.ev});if(input!==null)await api(base()+'/documents/'+encode(doc.ref.id)+'/proposals',{path:['phases',i,key,'v'],value:typeof value.v==='string'?input:loose(input)}).then(()=>proposals());},'btn sm');
      }else{
        const row=el('div',null,d,'row');
        el('code',key,row,'key');
        const val=el('div',null,row,'val chips');
        for(const item of Array.isArray(value)?value:[value]){
          el('span',typeof item==='object'&&item!==null?Object.entries(item).map(([k,v])=>k+': '+v).join(' · '):String(item??'—'),val,'pill mute');
        }
        el('span','—',row);el('span','—',row);
        for(const item of fieldItems)targets.set(item.path,row);
        button(row,t('edit'),async()=>{
          if(value===null||typeof value!=='object'){
            const input=await askValue(p.id+'.'+key,value===null?'':shown(value));
            if(input===null)return;
            const proposed=typeof value==='string'?input:loose(input);
            await api(base()+'/documents/'+encode(doc.ref.id)+'/proposals',{path:['phases',i,key],value:proposed}).then(proposals);
          }else{
            const instruction=await askValue(t('description'),'Edit '+p.id+' '+key,{area:true});
            if(instruction)await api(base()+'/documents/'+encode(doc.ref.id)+'/prompt',{instruction}).then(proposals);
          }
        },'btn sm');
      }
    }
    for(const item of counts.filter(item=>!targets.has(item.path)))targets.set(item.path,gap(d,item,[doc]));
  });
  return targets;
}
function sensorsPanel(parent,doc) {
  const table=el('table',null,card(parent,t('r_sen')));
  const head=el('tr',null,table);
  ['ch','dev','real','simc','state'].forEach(k=>el('th',t(k),head));
  doc.data.channels.forEach((channel,i)=>{
    const row=el('tr',null,table);el('td',channel.id,row);
    const device=el('td',channel.model||channel.device,row);
    if(!channel.model&&channel.real&&/rgb|camera|depth/i.test(channel.native||'')){
      for(const label of [...(channel.note?.match(/D405|D435i/g)||[]).map(model=>'RealSense '+model),t('other')])button(device,label,async()=>{
        const value=label===t('other')?await askValue(t('model')):label;if(!value)return;
        await api(base()+'/documents/'+encode(doc.ref.id)+'/proposals',{path:['channels',i,'model'],value});await proposals();
      },'chip');
    }
    const stream=el('td',channel.native,row);el('small',channel.depth?.has===true?t('depth')+' '+channel.depth.range_m.join('-')+' m':channel.depth?.has===false?t('no_depth'):t('not_declared'),stream);el('td',channel.sim_model,row);
    status(el('td',null,row),channel.status==='confirmed'?'passed':'needs_human');
  });
}
function reviewFirst(banner,sections) {
  const first=sections.find(v=>v.required)||sections.find(v=>v.confirm);
  if(first)button(banner,t('setup_review'),()=>{section=first.id;jump=0;setupMode='fill';return render();},'btn gate-action');
}
function setupHeading(main,s,lead) {
  const known=STRINGS.en[s.id+'_headline'];
  const actions=heading(main,known?s.id+' '+title(s)+t('colon')+t(s.id+'_headline'):title(s),known?t(s.id+'_lead'):lead);
  return {actions,sources:el('div',null,main,'analysis-sources')};
}
function setupSwitch(main,s,sources,annotation,values) {
  if(s.id!=='S0'&&['annotation','values'].includes(setupMode))setupMode='drawings';
  const tabs=el('div',null,main,'seg setup-switch');
  let annotationTab;
  const annotationTitle=doc=>t('setup_annotation')+' · '+doc.phases.filter(p=>p.confirmed).length+'/'+doc.phases.length;
  for(const mode of [...(annotation?['annotation']:[]),...(values?['values']:[]),'drawings','fill']){
    const b=button(tabs,mode==='annotation'?annotationTitle(annotation.annotation):t('setup_'+mode)+(mode==='values'?' · '+values.groups.flatMap(g=>g.rows).filter(r=>r.state==='differs').length:''),()=>{setupMode=mode;return render();},setupMode===mode?'on':'');
    if(mode==='annotation')annotationTab=b;
  }
  if(s.id==='S0'&&setupMode==='annotation'&&annotation){
    main.classList?.add('annotation-mode');
    const endpoint=base();
    const request=(suffix,body,method)=>api(endpoint+'/annotation'+suffix,body,method);
    request.media=(id,mid)=>'/api'+endpoint+'/episodes/'+encode(id)+'/media/'+encode(mid);
    annotate(el('section',null,main),annotation,request,id=>{query.set('episode',id);view='episodes';render();},doc=>{annotationTab.textContent=annotationTitle(doc);},proposals);
  }
  if(s.id==='S0'&&setupMode==='values'&&values){main.classList?.add('annotation-mode');physicalValues(el('section',null,main),values,(suffix,body)=>api(base()+'/values'+suffix,body),proposals);}
  const drawings=el('section',null,main,'setup-drawings');
  const answers=el('div',null,main,'setup-answers');
  drawings.hidden=setupMode!=='drawings';answers.hidden=setupMode!=='fill';
  if(setupMode==='drawings'){
    const epoch=generation,endpoint=base()+'/stages/'+encode(s.id)+'/analysis';
    api(endpoint).then(view=>{
      if(epoch===generation)renderSetup(drawings,view,id=>{section=id;setupMode='fill';return render();},'/api'+endpoint,sources);
    }).catch(e=>{
      if(epoch!==generation)return;
      // Without drawings the answers must stay reachable.
      answers.hidden=false;drawings.hidden=e.status===409;tabs.hidden=e.status===409;
      if(e.status!==409)el('p',t('error')+' '+e.message,drawings,'blocking-item');
    });
  }
  return answers;
}
async function intake(main,inspector,s,docs) {
  const {actions,sources}=setupHeading(main,s,s.gate);
  const next=task.stages[task.stages.indexOf(s)+1];
  const cont=button(actions,next?.id==='S1'?t('cont'):t('next'),()=>{stage=next.id;return render();},'btn pri');
  cont.disabled=true;
  let readiness;
  try{
    readiness=await api(base()+'/readiness');
  }catch(e){
    el('p',t('error')+' '+e.message,main,'blocking-item');
    button(main,t('retry'),()=>{readCache.clear();return render();});
    for(const doc of docs){
      documentPanel(main,doc);
      ask(inspector,base()+'/documents/'+encode(doc.ref.id));
    }
    return;
  }
  cont.disabled=!readiness.ready||s.status!=='passed'||!next;cont.title=t('g_rule');
  const banner=card(main,readiness.ready?(next?t('ready_for').replace('{stage}',next.id):t('ready')):(next?.id==='S1'?t('g_lock'):t('locked')));
  banner.classList.add('gate-banner',readiness.ready?'pass':'human');
  glyph(el('div',null,banner,'gate-tile'),readiness.ready?'checkc':'lock');
  if(!readiness.ready){
    el('p',readiness.required+' '+t('g_req')+', '+readiness.confirm+' '+t('g_sug'),banner);
    el('p',t('g_rule'),banner,'muted');
  }
  if(readiness.annotation_reason)el('p',localized(readiness.annotation_reason),banner,'blocking-item');
  const checked=docs.find(d=>d.ref.check);
  if(checked){const check=await api(base()+'/documents/'+encode(checked.ref.id)+'/check',{});el('span',check.errors.length+' '+t('errors')+', '+check.warnings.length+' '+t('warnings'),banner,'pill mute');}
  const tiles=el('div',null,main,'section-tiles');
  const sections=readiness.sections;
  reviewFirst(banner,sections);
  const visibleSections=sections.filter(v=>v.id!=='questions'||v.confirm||v.required);
  tiles.style.setProperty('--section-count',Math.max(1,visibleSections.length));
  if(!sections.some(v=>v.id===section))section=sections.find(v=>v.required)?.id||sections[0]?.id;
  for(const item of visibleSections) {
    const label=t(sectionNames[item.id]||item.title);
    const b=button(tiles,label,()=>{section=item.id;jump=0;setupMode='fill';return render();},item.id===section?'on':'',sectionIcons[item.id]||'file');
    if(item.confirm||item.required)b.classList.add('waiting');
    const counts=el('div',null,b,'tile-counts');
    if(item.required){const count=el('span',null,counts,'status human');glyph(count,'lock');count.append(String(item.required));}
    if(item.confirm)el('span',item.confirm+' '+t('setup_to_confirm'),counts,'status human');
    if(!item.required&&!item.confirm){
      el('span',t('complete'),counts,'status pass');
    }
  }
  const active=sections.find(v=>v.id===section);
  const page=main;
  let annotation,values;
  try{annotation=await api(base()+'/annotation');}catch(e){if(e.status!==409)el('p',e.message,main,'blocking-item');}
  try{values=await api(base()+'/values');}catch(e){if(e.status!==409)el('p',e.message,main,'blocking-item');}
  if(!values?.groups.length)values=null; // a new task has nothing to compare yet
  if(!annotation&&setupMode==='annotation'||!values&&setupMode==='values')setupMode='drawings';
  main=setupSwitch(main,s,sources,annotation,values);
  const mappingList=value=>Array.isArray(value)&&value.every(row=>row&&typeof row==='object'&&!Array.isArray(row));
  const phaseDoc=docs.find(d=>mappingList(d.data?.phases)), sensorDoc=docs.find(d=>mappingList(d.data?.channels));
  let phaseTargets;
  if(section==='phases'&&phaseDoc){
    phaseTargets=phasePanel(main,phaseDoc,active?.items||[]);
    const first=active?.items[0]?.path.match(/phases\[(\d+)\]/);
    if(first)main.querySelectorAll('details.phase')[Number(first[1])].open=true;
  }
  if(section==='sensors'&&sensorDoc)sensorsPanel(main,sensorDoc);
  if(section==='robot'){
    const robot=docs.find(d=>d.data?.arms);
    if(robot){
      const robotCard=card(main,t('r_emb'));
      for(const key of ['usd','urdf']){
        const row=el('div',null,robotCard,'embrow');el('b',key.toUpperCase(),row);
        el('code',robot.data[key]?.path||'null',row);
        if(key==='urdf'&&robot.data.usd?.path)el('span',t('optional_usd'),row,'pill mute');
      }
      for(const arm of robot.data.arms){
        const row=el('div',null,robotCard,'embrow');el('b',t('jl')+', '+arm.side,row);
        el('code',JSON.stringify(arm.joint_limits_rad),row);
      }
      const row=el('div',null,robotCard,'embrow');el('b',t('pose'),row);el('span',t('pose_p'),row);el('span',t('derived'),row,'pill mute');
    }
  }
  if(phaseDoc&&['objects','flow','success','budget'].includes(section)){
    const data=phaseDoc.data;
    const box=card(main,t(sectionNames[section]));
    const endpoint=base()+'/documents/'+encode(phaseDoc.ref.id);
    if(section==='objects')tree(box,data.task?.objects||[],['task','objects'],phaseDoc.help,endpoint);
    if(section==='flow')for(const [i,phase] of data.phases.entries()){
      const flow=el('details',null,box);el('summary',phase.id,flow);
      for(const key of ['start','end','post'])tree(flow,phase[key],['phases',i,key],phaseDoc.help,endpoint);
    }
    for(const key of section==='success'?['success','dr','fidelity_tiers','admission']:section==='budget'?['budget','exits']:[]){
      const details=el('details',null,box);el('summary',key,details);
      tree(details,data[key]||{},[key],phaseDoc.help,endpoint);
    }
  }
  acceptAll(main,active?.items||[],docs);
  const blockers=(active?.items||[]).map(item=>phaseTargets?.get(item.path)||gap(main,item,docs));
  const allItems=sections.flatMap(sec=>sec.items.map(item=>({section:sec.id,item})));
  const activeOffset=allItems.findIndex(entry=>entry.section===section);
  if(activeOffset>=0&&(jump<activeOffset||jump>=activeOffset+blockers.length))jump=activeOffset;
  if(!blockers.length)el('p',t('complete'),main,'status pass');
  if(section!=='phases')for(const doc of docs){
    const detail=el('details',null,main);el('summary',doc.ref.title,detail);
    documentPanel(detail,doc);
  }
  if(allItems.length){
    const bar=el('div',null,page,'jumpbar');
    const label=el('span',t('jump')+' '+(jump+1)+' / '+allItems.length,bar);
    const focus=()=>{
      label.textContent=t('jump')+' '+(jump+1)+' / '+allItems.length;
      const target=blockers[jump-activeOffset];
      if(target){
        for(let node=target.parentElement;node&&node!==main;node=node.parentElement)if(node.tagName==='DETAILS')node.open=true;
        target.scrollIntoView({block:'nearest'});
      }
    };
    async function move(delta){
      jump=(jump+delta+allItems.length)%allItems.length;
      const target=allItems[jump];
      if(section!==target.section||setupMode!=='fill'){section=target.section;setupMode='fill';await render();}else focus();
    }
    button(bar,'↑',()=>move(-1),'btn sm');
    button(bar,'↓',()=>move(1),'btn sm');
    if(blockers.length&&setupMode==='fill')page.addEventListener('screen-ready',focus,{once:true});
  }
  const tabs=el('div',null,inspector,'seg');
  const questions=card(inspector,t('t_q'));
  let help;
  button(tabs,t('t_q'),()=>{questions.hidden=false;if(help)help.hidden=true;},'');
  if(section==='sensors'&&sensorDoc?.data.channels.some(channel=>/D405|D435i/.test(channel.note||'')))button(tabs,t('t_help'),()=>{questions.hidden=true;if(help)help.hidden=false;},'');
  const items=sections.flatMap(v=>v.items).sort((a,b)=>Number(b.level==='required')-Number(a.level==='required'));
  const questionGap=item=>{
    const owner=sections.find(sec=>sec.items.includes(item));
    return gap(questions,item,docs,async()=>{
      if(setupMode==='drawings'||section!==owner.id){setupMode='fill';section=owner.id;await render();}
    });
  };
  if(!items.length)el('p',t('no_questions'),questions,'muted');
  items.slice(0,5).forEach(questionGap);
  if(items.length>5){const more=button(questions,t('showall'),()=>{more.hidden=true;items.slice(5).forEach(questionGap);});}
  if(section==='sensors'&&sensorDoc?.data.channels.some(channel=>/D405|D435i/.test(channel.note||''))){
    help=card(inspector,t('t_help'));questions.hidden=true;el('p',t('hw_t'),help);el('p',t('hw_p'),help);
    const table=el('table',null,help);
    for(const values of [[t('dev'),'D405','D435i'],[t('cmp_rng'),'7–50 cm','28 cm–3 m'],[t('cmp_imu'),t('no'),t('yes')],[t('cmp_pre'),t('valid'),t('tooclose')]]){
      const row=el('tr',null,table);values.forEach(v=>el('td',v,row));
    }
    el('p',t('hw_sim'),help,'blocking-item');el('small',t('hw_src'),help);
  }
  if(docs[0]){
    const askBox=el('div',null,inspector);
    ask(askBox,base()+'/documents/'+encode(docs[0].ref.id));
    const evidence=card(inspector,t('t_ev'));evidence.hidden=true;
    for(const entry of s.evidence)el('p',entry.label+', '+entry.path,evidence);
    button(tabs,t('t_ask'),()=>{questions.hidden=true;if(help)help.hidden=true;evidence.hidden=true;askBox.hidden=false;},'');
    button(tabs,t('t_ev'),()=>{questions.hidden=true;if(help)help.hidden=true;askBox.hidden=true;evidence.hidden=false;},'');
  }
  inspector.addEventListener('screen-ready',()=>{if(!inspector.scrollTop&&!questions.hidden)questions.querySelector('.blocking-item')?.scrollIntoView({block:'nearest'});},{once:true});
}
function wilson(parent,r) {
  if(!r.n){el('span','—',parent);return;}
  const p=r.k/r.n,z=1.96,den=1+z*z/r.n,centre=(p+z*z/(2*r.n))/den,half=z*Math.sqrt(p*(1-p)/r.n+z*z/(4*r.n*r.n))/den;
  const low=r.wilson_lb??centre-half, high=Math.min(1,centre+half);
  el('span',(100*p).toFixed(1)+'%, ['+(100*low).toFixed(1)+', '+(100*high).toFixed(1)+']',parent,'num');
  const bar=el('div',null,parent,'wilson');
  const band=el('span',null,bar,'interval');band.style.left=100*low+'%';band.style.width=100*(high-low)+'%';
  const dot=el('span',null,bar,'point');dot.style.left=100*p+'%';
  if(typeof r.gate==='number'){const marker=el('span',null,bar,'marker');marker.style.left=100*r.gate+'%';const color=low>=r.gate?'var(--pass)':'var(--fail)';band.style.background=color;dot.style.background=color;}
}
function results(parent,rows) {
  const box=card(parent,t('res'));
  if(!rows.length){empty(box);return;}
  const table=el('table',null,el('div',null,box,'results-scroll'),'results-table'),head=el('tr',null,table);
  ['h_run','h_seeds','h_kn','h_rate'].forEach(k=>el('th',t(k),head));
  rows.forEach(r=>{
    const row=el('tr',null,table);
    el('td',r.label,row);
    const ranges=[];
    if(Array.isArray(r.seeds)&&r.seeds.every(Number.isInteger)){
      for(const seed of r.seeds){
        const last=ranges.at(-1);
        if(last&&seed===last[1]+1)last[1]=seed;
        else ranges.push([seed,seed]);
      }
    }
    const seeds=ranges.length?ranges.map(([a,b])=>a===b?String(a):a+'–'+b).join(', '):String(r.seeds);
    const seedList=el('div',seeds,el('td',null,row),'results-seeds');
    seedList.title=String(r.seeds);
    el('td',r.k+'/'+r.n,row);
    wilson(el('td',null,row),r);
  });
}
async function live(parent,run,epoch) {
  const box=card(parent,t('live')+', '+run.label);
  const controls=el('div',null,box);
  const followBox=el('input',null,controls);followBox.type='checkbox';followBox.checked=follow;
  el('span',t('follow'),controls);
  const back=button(controls,t('back'),()=>{follow=true;followBox.checked=true;log.scrollTop=log.scrollHeight;back.hidden=true;});back.hidden=follow;
  const progress=el('progress',null,box);progress.max=run.total;progress.value=run.done;
  const phaseBand=el('div',null,box,'band');phaseBand.hidden=true;
  const phases=new Map();
  const log=el('div',null,box,'runlog');
  followBox.onchange=()=>{follow=followBox.checked;back.hidden=follow;if(follow)log.scrollTop=log.scrollHeight;};
  log.onscroll=()=>{if(log.scrollHeight-log.scrollTop-log.clientHeight>20){follow=false;followBox.checked=false;back.hidden=false;}};
  if(info.capabilities.stop&&run.state==='running')button(box,t('stop'),async()=>{await api('/runs/'+run.id+'/stop',{});await render();});
  let after=0;
  async function poll(){
    const events=await api('/runs/'+run.id+'/events?after='+after);
    if(epoch!==generation)return;
    for(const event of events){
      after=event.seq;
      const row=el('div',null,log,'log-row');el('code',event.t,row);
      if(event.data.phase){
        if(!phases.has(event.data.phase)){
          const index=phases.size%5+1;
          phases.set(event.data.phase,index);
          phaseBand.hidden=false;
          const block=el('div',event.data.phase,phaseBand,'p'+index);block.style.flex='1';
        }
        el('span',null,row,'pd p'+phases.get(event.data.phase));
      }else el('span',null,row,'pd');
      const text=el('span',null,row);const [first,...rest]=event.message.split(' ');el('b',first,text);text.append(' '+rest.join(' '));
      if(event.data.done)progress.value=event.data.done;
    }
    if(follow)log.lastElementChild?.scrollIntoView({block:'nearest'});
  }
  await poll();
  if(run.state==='running')timer=setInterval(()=>poll().catch(e=>el('p',e.message,log)),1000);
}
// The newest admission run, else the newest passed run, else the newest run: never the best one.
const latestResult=rows=>rows.filter(r=>r.split==='admission').at(-1)||rows.filter(r=>r.passed).at(-1)||rows.at(-1);
async function overview(main,inspector,epoch) {
  heading(main,t('ov_t'),info.title);
  const table=el('table',null,card(main)),header=el('tr',null,table);
  ['h_task','h_ck','h_life','h_succ','h_kn'].forEach(k=>el('th',t(k),header));
  const waiting=card(main,t('wait'));let running;
  for(const summary of tasks){
    let detail;
    try {
      detail=await api('/tasks/'+encode(summary.id));
    } catch(e) {
      const row=el('tr',null,table);
      const taskCell=el('td',null,row);
      button(taskCell,summary.id,()=>selectTask(summary.id,summary.current_stage),'btn ghost','box');
      el('small',summary.title,taskCell,'task-subtitle');
      const error=el('td',e.message,row,'blocking-item');error.colSpan=4;
      continue;
    }
    const rows=info.capabilities.results?await api('/tasks/'+encode(summary.id)+'/results'):[];
    const runs=await api('/tasks/'+encode(summary.id)+'/runs');
    const active=runs.find(r=>r.state==='running');
    // The newest admission run, else the newest run that met its gate; never the best one of all.
    const latest=latestResult(rows);
    const row=el('tr',null,table,active?'running-row':'');
    const taskCell=el('td',null,row);button(taskCell,summary.id,()=>selectTask(summary.id,detail.current_stage),'btn ghost','box');el('small',summary.title,taskCell,'task-subtitle');
    const resultCell=el('td',latest?.label||'—',row,'latest-result');if(latest?.split)el('small',latest.split,resultCell,'task-subtitle');
    const tiles=el('div',null,el('td',null,row),'tiles');
    detail.stages.forEach((s,i)=>{
      const tile=status(tiles,s.status,true);tile.title=title(s)+', '+tile.title;
      if(i&&s.group!==detail.stages[i-1].group)tile.classList.add('group-start');
    });
    const cell=el('td',null,row);if(latest)wilson(cell,latest);el('td',latest?latest.k+'/'+latest.n:'—',row);
    const human=detail.stages.find(s=>s.status==='needs_human');
    if(human){el('p',summary.title+', '+title(human)+', '+localized(human.summary),waiting);button(waiting,t('open_b'),()=>selectTask(summary.id,human.id),'btn sm');}
    if(active){running=active;const p=el('progress',null,cell);p.max=active.total;p.value=active.done;requestAnimationFrame(()=>row.scrollIntoView({block:'nearest'}));}
  }
  if(!waiting.querySelector('p'))el('p',t('wait_none'),waiting,'muted');
  const legend=el('div',null,main,'chips');for(const key of Object.keys(statusIcon)){const span=el('span',null,legend,'status '+key);glyph(span,statusIcon[key]);span.append(t(key));}
  if(running){$('screen').classList.remove('wide');await live(inspector,running,epoch);}
}
async function preflight(main, inspector, s, readiness) {
  const {actions,sources}=setupHeading(main,s);
  const cont=button(actions,t('next'),()=>{stage='S2';return render();},'btn pri');
  cont.disabled=s.status!=='passed';
  const banner=card(main,s.status==='locked'?t('s1_locked'):readiness.ready?t('ready'):t('human'));
  banner.classList.add('gate-banner',s.status==='passed'?'pass':'human');
  glyph(el('div',null,banner,'gate-tile'),s.status==='passed'?'checkc':'lock');
  if(readiness.missing){
    if(s.status==='locked'&&s.summary&&typeof s.summary==='object')el('p',s.summary[lang]??s.summary.en,banner,'blocking-item');
    el('p',t('s1_gate'),banner,'muted');
    if(s.status!=='locked')button(banner,t('s1_generate'),async()=>{await api(base()+'/stages/'+encode(s.id)+'/generate',{});await proposals();},'btn pri');
    return;
  }
  el('p',readiness.required+' '+t('g_req')+', '+readiness.confirm+' '+t('g_sug')+', '+readiness.todo+' '+t('s1_todo'),banner);
  el('p',t('s1_gate'),banner,'muted');
  const sections=readiness.sections, stale=new Set(readiness.stale);
  if(readiness.error)el('p',t('s1_error')+readiness.error,banner,'blocking-item');
  if(stale.size){
    el('p',t('s1_stale')+[...stale].map(id=>t('s1_'+id)).join(t('comma')),banner,'blocking-item');
    if(s.status!=='locked')button(banner,t('s1_refresh'),async()=>{await api(base()+'/stages/'+encode(s.id)+'/generate',{});await proposals();},'btn pri');
  }
  reviewFirst(banner,sections);
  const tiles=el('div',null,main,'section-tiles');
  tiles.style.setProperty('--section-count',Math.min(8,Math.max(1,sections.length)));
  if(!sections.some(v=>v.id===section)){section=sections.find(v=>v.required)?.id||sections[0]?.id;jump=0;}
  for(const item of sections){
    const b=button(tiles,t('s1_'+item.id),()=>{section=item.id;jump=0;setupMode='fill';return render();},item.id===section?'on':'',
      item.status==='pass'||item.status==='n/a'?'checkc':item.status==='fail'?'xc':checkIcons[item.id]||'clip');
    if(item.confirm||item.required)b.classList.add('waiting');
    const counts=el('div',null,b,'tile-counts');
    if(item.required){const count=el('span',null,counts,'status human');glyph(count,'lock');count.append(String(item.required));}
    if(item.confirm)el('span',item.confirm+' '+t('setup_to_confirm'),counts,'status human');
    if(stale.has(item.id))el('span',t('s1_outdated'),counts,'status human');
    else if(!item.confirm||item.status!=='todo')el('span',t(item.status==='todo'?'s1_pending':item.status==='n/a'?'s1_na':item.status),counts);
  }
  const page=main;
  main=setupSwitch(main,s,sources);
  const i=sections.findIndex(v=>v.id===section), active=sections[i], check=active.check;
  const box=card(main,t('s1_'+check.id)), endpoint=base()+'/documents/s1_preflight';
  const propose=async(path,value)=>{await api(endpoint+'/proposals',{path,value});await proposals();};
  const proposeObject=async(path,value)=>{
    await api(endpoint+'/proposals',{replace:{path,value}});await proposals();
  };
  const answerInput=(checkIndex,inputIndex)=>async()=>{
    const input=sections[checkIndex].check.inputs[inputIndex];
    const question=sections[checkIndex].items.find(item=>item.path===`checks[${checkIndex}].inputs[${inputIndex}]`)?.message||input.ask;
    const text=await askValue(question,'',{area:true,action:t('answer')});
    if(text===null)return;
    let v;try{v=JSON.parse(text);}catch{v=text;}
    await proposeObject(['checks',checkIndex,'inputs',inputIndex],{name:input.name,v,src:'human',conf:'high',ev:'Human answer'});
  };
  const answerThreshold=checkIndex=>async()=>{
    const v=await askValue(t('s1_'+sections[checkIndex].id)+t('colon')+t('s1_pass_if'),shown(sections[checkIndex].check.pass_if.v),{area:true,detail:t('s1_limit_hint'),check:text=>/\d/.test(text)?'':t('s1_limit_number')});
    if(v!==null)await proposeObject(['checks',checkIndex,'pass_if'],{v,src:'human',conf:'high',ev:'Human confirmed threshold'});
  };
  el('p',check.learned_from,box,'muted');
  const table=el('table',null,box,'preflight-inputs'), head=el('tr',null,table);
  for(const key of ['h_field','h_value','s1_from','h_src'])el('th',t(key),head);
  const targets=[];
  check.inputs.forEach((input,j)=>{
    const row=el('tr',null,table);el('td',input.name,row);
    const cell=el('td',null,row);if(input.v!==null)valueLines(cell,input.v);
    if(input.v===null){
      const slot=el('div',null,cell,'slot miss');el('p',input.need,slot);el('p',active.items.find(item=>item.path===`checks[${i}].inputs[${j}]`)?.message||input.ask,slot);
      button(slot,t('answer'),answerInput(i,j),'btn sm');
      targets.push(slot);
    }
    if(input.status==='n/a')el('p',t('s1_na')+' · '+input.reason,cell,'muted');
    const source=el('td',input.from?input.from.file.split('/').at(-1)+' > '+input.from.path:'—',row,'preflight-source');
    if(input.from)source.title=input.from.file+' > '+input.from.path;
    const badge=el('td',input.src?[input.src,input.conf].filter(Boolean).join(' / '):'—',row);if(input.ev)badge.title=input.ev;
  });
  el('h3',t('s1_method'),box);el('p',check.method,box);
  el('h3',t('s1_pass_if'),box);el('p',shown(check.pass_if.v),box);el('p',[check.pass_if.src,check.pass_if.conf,check.pass_if.ev].join(' · '),box,'muted');
  if(check.pass_if.src==='suggested')button(box,t('answer'),answerThreshold(i),'btn sm');
  el('h3',t('s1_result'),box);
  const states=[['todo',t('s1_pending')],['pass',t('pass')],['fail',t('fail')],['n/a',t('s1_na')]];
  const record=[['status',states.find(([key])=>key===check.status)[1]],['v',check.result.v],['evidence',check.result.evidence],['run',check.result.run],...(check.reason?[['reason',check.reason]]:[])];
  const names={status:t('state'),v:t('h_value'),evidence:t('h_ev'),run:t('s1_run'),reason:t('s1_reason')};
  for(const [key,value] of record){const row=el('div',null,box,'field');el('b',names[key],row);el('span',value==null?'—':shown(value),row);}
  button(box,t('s1_record'),async()=>{
    const text=value=>value==null?'':shown(value);
    const answer=await askFields(t('s1_'+check.id)+t('colon')+t('s1_record'),[
      {key:'status',label:names.status,value:check.status,choices:states},
      {key:'v',label:names.v,value:text(check.result.v)},{key:'evidence',label:names.evidence,value:text(check.result.evidence)},
      {key:'run',label:names.run,value:text(check.result.run)},{key:'reason',label:t('s1_reason_na'),value:check.reason||''}],{detail:t('s1_record_hint'),
      check:v=>['pass','n/a'].includes(v.status)&&!v.evidence?t('s1_need_evidence'):v.status==='n/a'&&!v.reason?t('s1_need_reason'):''});
    if(!answer)return;
    // Only the fields that changed, so that a limit approved in the meantime stays.
    const scalar=text=>{const v=text?loose(text):null;return v!==null&&typeof v==='object'?text:v;};
    const at=['checks',i],edits=[];
    if(answer.status!==check.status)edits.push({path:[...at,'status'],value:answer.status});
    for(const key of ['v','evidence','run'])if(answer[key]!==text(check.result[key]))
      edits.push({path:[...at,'result',key],value:key==='v'?scalar(answer.v):answer[key]||null});
    if(answer.reason!==(check.reason||''))edits.push({path:[...at,'reason'],value:answer.reason||null,...('reason' in check?{}:{add:true})});
    if(!edits.length)return;
    await api(endpoint+'/proposals',{edits});await proposals();
  },'btn sm');
  const gaps=sections.flatMap(sec=>sec.items.filter(item=>item.level==='required').map(item=>({section:sec.id,item})));
  if(gaps.length){
    const offset=gaps.findIndex(g=>g.section===section);
    if(offset>=0&&(jump<offset||jump>=offset+targets.length))jump=offset;
    const bar=el('div',null,page,'jumpbar');el('span',t('jump')+' '+(jump+1)+' / '+gaps.length,bar);
    const move=delta=>{jump=(jump+delta+gaps.length)%gaps.length;section=gaps[jump].section;setupMode='fill';return render();};
    button(bar,'↑',()=>move(-1),'btn sm');button(bar,'↓',()=>move(1),'btn sm');
    if(setupMode==='fill'||s.status==='locked')page.addEventListener('screen-ready',()=>targets[jump-offset]?.scrollIntoView({block:'nearest'}),{once:true});
  }
  const tabs=el('div',null,inspector,'seg');
  const questions=card(inspector,t('t_q'));
  const askBox=el('div',null,inspector);askBox.hidden=true;
  ask(askBox,endpoint);
  button(tabs,t('t_q'),()=>{questions.hidden=false;askBox.hidden=true;},'');
  button(tabs,t('t_ask'),()=>{questions.hidden=true;askBox.hidden=false;},'');
  const items=sections.flatMap((sec,checkIndex)=>sec.items.map(item=>({item,checkIndex})))
    .sort((a,b)=>Number(b.item.level==='required')-Number(a.item.level==='required'));
  if(!items.length)el('p',t('no_questions'),questions,'muted');
  for(const {item,checkIndex} of items){
    const row=el('div',null,questions,'blocking-item');
    el('code',item.path,row);el('p',item.message,row);el('small',reasonText(item.why),row);
    const action=item.level==='required'?answerInput(checkIndex,Number(item.path.match(/\[(\d+)\]$/)[1])):answerThreshold(checkIndex);
    button(row,t('answer'),async()=>{if(setupMode==='drawings'){setupMode='fill';section=sections[checkIndex].id;await render();}return action();},'btn sm');
  }
  inspector.addEventListener('screen-ready',()=>{if(!inspector.scrollTop)questions.querySelector('.blocking-item')?.scrollIntoView({block:'nearest'});},{once:true});
}

// A stage that a person judges: who signed, on which files, or the button to do so.
function signoffCard(s,suggest) {
  const {record,waits_for,changed}=s.signoff, signed=record&&!changed.length&&!waits_for;
  const banner=card(document.createElement('div'),t(signed?'so_done':waits_for?record?'so_held':'so_waits':changed.length?'so_changed':'so_open').replace('{n}',waits_for));
  banner.classList.add('gate-banner','signoff',signed?'pass':'human');
  glyph(el('div',null,banner,'gate-tile'),signed?'checkc':waits_for?'lock':'hand');
  if(record){
    el('p',record.by+t('comma')+new Date(record.time).toLocaleString(lang==='zh'?'zh-TW':'en-GB'),banner);
    if(record.note)el('p',record.note,banner);
    for(const {path} of record.evidence){const row=el('p',null,banner,changed.includes(path)?'blocking-item':'muted');el('code',path,row);if(changed.includes(path))row.append(' '+t('so_file_changed'));}
  }else el('p',t('so_hint'),banner,'muted');
  const actions=el('div',null,banner,'gate-action');
  const url=base()+'/stages/'+encode(s.id)+'/signoff';
  if(!waits_for&&!signed)button(actions,t(record?'so_again':'so_sign'),async()=>{
    let last={by:localStorage.getItem('studio-approver')||'',evidence:(record?.evidence||[]).map(e=>e.path).join('\n'),note:record?.note||''},detail=t('so_detail');
    for(;;){
      const answer=await askFields(s.id+' '+t('so_sign'),[
        {key:'evidence',label:t('so_evidence'),value:last.evidence,area:true,suggest},
        {key:'by',label:t('approver'),value:last.by},{key:'note',label:t('so_note'),value:last.note}],
        {detail,action:t('so_sign'),check:v=>!v.evidence?t('so_need_evidence'):!v.by?t('so_need_name'):''});
      if(!answer)return;
      last=answer;
      try{await api(url,{...answer,evidence:answer.evidence.split('\n').map(line=>line.trim()).filter(Boolean)});localStorage.setItem('studio-approver',answer.by);break;}
      catch(e){detail=e.message;}
    }
    await render();
  },'btn pri');
  if(record)button(actions,t('so_withdraw'),async()=>{
    if(!await askConfirm(t('so_withdraw_ask').replace('{n}',s.id),t('so_withdraw')))return;
    await api(url+'/withdraw',{by:localStorage.getItem('studio-approver')||record.by});await render();
  },'btn sm');
  return banner;
}

async function lifecycle(main,inspector,epoch) {
  const localized=v=>v&&typeof v==='object'?v[lang]??v.en:v;
  const s=task.stages.find(s=>s.id===stage);
  if(s.id==='S1'&&info.capabilities.readiness){
    try{const readiness=await api(base()+'/stages/'+encode(s.id)+'/readiness');return preflight(main,inspector,s,readiness);}
    catch(e){if(e.status===422)el('p',t('error')+' '+e.message,main,'blocking-item');else if(e.status!==409)throw e;}
  }
  const docs=await Promise.all(s.documents.map(ref=>api(base()+'/documents/'+encode(ref.id))));
  if(info.capabilities.readiness&&s===task.stages[0])return intake(main,inspector,s,docs);
  const endpoint=base()+'/stages/'+encode(s.id)+'/analysis';
  let hasAnalysis=false, analysisError, signoff=s.signoff&&signoffCard(s,docs.map(d=>d.ref.path));
  if(s.analysis!==false)try {
    const analysis=await api(endpoint);
    const section=el('section',null,main,'analysis-section');
    if(s.signoff)signoff=signoffCard(s,[...new Set(analysis.blocks.flatMap(b=>b.source.map(f=>f.file)).concat(docs.map(d=>d.ref.path)))].slice(0,8));
    const place=()=>{if(signoff)section.querySelector('.analysis-heading').after(signoff);};
    const select=async id=>{
      try {const next=await api(endpoint+'?item='+encode(id));if(epoch===generation){renderAnalysis(section,next,select,'/api'+endpoint,s.status,title(s),t(localized(s.gate)));place();discussion?.anchor(next.selected,t(localized(next.items?.find(i=>i.id===next.selected)?.label||next.selected)),Object.fromEntries(next.items.map(i=>[i.id,t(localized(i.label))])));}}
      catch(e){el('p',e.message,section,'blocking-item');}
    };
    analysisAnchor=[analysis.selected,t(localized(analysis.items?.find(i=>i.id===analysis.selected)?.label||analysis.selected)),Object.fromEntries((analysis.items||[]).map(i=>[i.id,t(localized(i.label))]))];
    renderAnalysis(section,analysis,select,'/api'+endpoint,s.status,title(s),t(localized(s.gate)));place();
    main.classList.add('analysis-main');hasAnalysis=true;
  } catch(e) {
    if([400,404,422].includes(e.status))analysisError=e.message;
    else if(e.status!==409)throw e;
  }
  if(!hasAnalysis){heading(main,/^S\d$/.test(s.id)?s.id+' '+title(s):title(s),t(localized(s.gate)));if(signoff)main.append(signoff);}
  if(analysisError){
    const panel=el('section',null,main,'analysis-section');
    el('h2',t('analysisNoData'),panel);
    el('p',analysisError,panel,'blocking-item');
  }
  docs.forEach(doc=>documentPanel(main,doc));
  if(!docs.length&&!hasAnalysis)empty(main);
  if(info.capabilities.results)results(main,await api(base()+'/results'));
  const details=hasAnalysis?el('section',null,main,'analysis-status'):inspector;
  const state=hasAnalysis?details:card(details,t('state'));
  if(hasAnalysis)el('h3',t('state'),state);
  status(state,s.status);el('p',localized(s.summary),state);
  s.evidence.forEach(e=>el('p',localized(e.label)+', '+e.path,state));
  if(docs[0])ask(details,base()+'/documents/'+encode(docs[0].ref.id));
  if(info.capabilities.launch&&s.status!=='locked'&&s===task.stages[1])button(main,t('launch'),async()=>{
    const raw=loose(await askValue(t('description'),'{}',{area:true})||'{}');const spec=raw&&typeof raw==='object'?raw:{};await api(base()+'/runs',{stage_id:stage,spec});await render();
  },'btn pri');
  const runs=(await api(base()+'/runs')).filter(r=>r.stage_id===stage);
  if(runs.length&&info.capabilities.live)await live(details,runs.at(-1),epoch);
}
async function render() {
  discussion?.stop();discussion=null;analysisAnchor=null;
  const epoch=++generation;readCache=new Map();clearInterval(timer);stopEpisode?.();stopEpisode=null;
  const oldMain=$('main'),oldInspector=$('inspector');
  oldMain.inert=oldInspector.inert=true; // no clicks on the old page while the new one loads
  const main=oldMain.cloneNode(false),inspector=oldInspector.cloneNode(false);
  main.inert=inspector.inert=false;
  main.classList.remove('episode-main','analysis-main','annotation-mode','comments-open');main.removeAttribute('tabindex');
  const oldScroll=oldInspector.scrollTop, mainScroll=oldMain.scrollTop;
  try{
    tasks=await api('/tasks');
    const select=$('task-select');
    const selected=tasks.some(row=>row.id===select.value)?select.value:tasks[0]?.id;
    select.replaceChildren();
    tasks.forEach(row=>{const option=el('option',row.title,select);option.value=row.id;});
    if(selected)select.value=selected;
    task=tasks.find(row=>row.id===selected);
    await shell();rail();
    if(task&&view==='lifecycle'){
      task=await api('/tasks/'+encode(selected));
      if(!task.stages.some(s=>s.id===stage))stage=task.current_stage||task.stages[0].id;
      $('crumb').textContent=info.title+' / '+task.id+' / '+title(task.stages.find(s=>s.id===stage));
    }
    rail();
    main.replaceChildren();$('screen').classList.toggle('wide',view!=='lifecycle');
    if(!task){empty(main);}
    else if(view==='episodes')await episodeViewer(main,inspector,epoch);
    else if(view==='overview')await overview(main,inspector,epoch);
    else if(view==='runs'){
      heading(main,t('n_runs'));
      const runs=(await Promise.all(tasks.map(s=>api('/tasks/'+encode(s.id)+'/runs')))).flat();
      if(!runs.length)empty(main);
      else await live(main,runs.find(r=>r.state==='running')||runs.at(-1),epoch);
    }else await lifecycle(main,inspector,epoch);
  }catch(e){main.replaceChildren();el('p',t('error')+' '+e.message,main,'blocking-item');button(main,t('retry'),()=>{readCache.clear();return render();});}
  if(epoch===generation){oldMain.replaceWith(main);oldInspector.replaceWith(inspector);inspector.scrollTop=oldScroll;main.scrollTop=mainScroll;if(task&&view==='lifecycle'){discussion=commentDrawer(main,task.id,stage,api,proposals);discussion.anchor(...(analysisAnchor||[null]));}
    main.dispatchEvent(new Event('screen-ready'));inspector.dispatchEvent(new Event('screen-ready'));}
}
// The open task comes first, so a stage or file name means the one on screen.
async function searchJump(text){
  const search=text.toLowerCase(),has=value=>String(value).toLowerCase().includes(search);
  const found=tasks.find(item=>has(item.id)||has(item.title));
  if(found)return selectTask(found.id);
  for(const item of [...tasks].sort((a,b)=>(b.id===task?.id)-(a.id===task?.id))){
    const detail=await api('/tasks/'+encode(item.id));
    const stage=detail.stages.find(s=>has(s.id)||has(title(s)))||detail.stages.find(s=>s.documents.some(d=>has(d.path.split('/').at(-1))));
    if(stage)return selectTask(item.id,stage.id);
  }
  notice(t('search_none').replace('{text}',text));
}
async function init(){
  $('main').replaceChildren();el('p',t('loading')+'…',$('main'),'muted');
  info=await api('/info');tasks=await api('/tasks');
  tasks.forEach(task=>{const option=el('option',task.title,$('task-select'));option.value=task.id;});
  $('task-select').onchange=()=>selectTask($('task-select').value);
  $('search').onkeydown=event=>{
    if(event.key==='Enter'){
      event.preventDefault(); // otherwise this key press also closes the notice
      const text=event.target.value.trim();
      if(text)searchJump(text).catch(e=>notice(e.message));
    }
  };
  document.addEventListener('keydown',event=>{if((event.ctrlKey||event.metaKey)&&event.key==='k'){event.preventDefault();$('search').focus();}});
  $('close').onclick=()=>$('drawer').close();
  if(location.hash==='#episode'){
    view='episodes';
    const select=$('task-select');
    if(!tasks.find(row=>row.id===select.value)?.has_episodes){
      const available=tasks.find(row=>row.has_episodes);
      if(available)select.value=available.id;
    }
  }
  if(['#intake','#sensors','#admit'].includes(location.hash)){
    view='lifecycle';stage=location.hash==='#admit'?'S7':'S0';section=location.hash==='#sensors'?'sensors':'phases';
  }
  await render();
}
init().catch(e=>{$('main').replaceChildren();el('p',t('error')+' '+e.message,$('main'));button($('main'),t('retry'),init);});

const name=part=>localized(part.display_label??part.label);
const episodeName=row=>row.label.replace(/^Episode /,t('episode_n'));
async function episodeViewer(main, inspector, epoch) {
  if(!task.has_episodes){el('p',t('no_episodes'),main,'muted');return;}
  $('screen').classList.remove('wide');
  main.classList.add('episode-main');
  const list=el('aside',null,main,'episode-list scroll');
  const content=el('div',null,main,'episode-content scroll');
  const endpoint=base()+'/episodes';
  heading(list,t('n_eps'));
  const search=el('input',null,list);search.placeholder=t('ep_filter');
  const filters=el('div',null,list,'chips');
  const taskFilters=el('div',null,list,'chips');
  const entries=el('div',null,list);
  let requested=typeof query==='undefined'?null:query.get('episode');
  let outcome='all', taskFilter='', selected, frame=0, playing=false, speed=1, animation, videos=[];
  let currentRequest=0, openRequest=0;
  function pause(){
    playing=false;cancelAnimationFrame(animation);videos.forEach(v=>v.pause());
  }
  stopEpisode=pause;
  async function refresh(){
    const request=++currentRequest;
    const rows=await api(endpoint+'?limit=10000&text='+encode(search.value)+'&outcome='+outcome+'&task='+encode(taskFilter));
    if(request!==currentRequest||epoch!==generation)return;
    [...filters.children].forEach((b,i)=>b.classList.toggle('on',['all','success','failure'][i]===outcome));
    [...taskFilters.children].forEach((b,i)=>b.classList.toggle('on',b.dataset.task===taskFilter));
    entries.replaceChildren();
    for(const row of rows){
      const b=button(entries,'',()=>open(row),'episode-choice'+(row.id===selected?' on':''));
      el('code',episodeName(row),b,'episode-index');
      const details=el('span',null,b,'episode-choice-detail');
      el('b',row.task_short||row.task,details).title=row.task;
      el('small',t('seed')+' '+(row.seed??'—')+' · '+(row.frames/row.fps).toFixed(1)+' s',details);
      if(row.attempts>1)el('span',row.attempts+'×',b,'pill human').title=t('attempts');
      status(b,row.success===true?'passed':row.success===false?'failed':'unknown',true);
      b.dataset.episode=row.id;
    }
    if(!rows.some(r=>r.id===selected)&&rows.length){await open(rows.find(r=>r.id===requested)||rows[0]);requested=null;}
    if(!rows.length){pause();selected=undefined;content.replaceChildren();inspector.replaceChildren();el('p',t(initial.length?'no_matching_episodes':'no_episodes'),content,'muted');}
  }
  for(const [id,label] of [['all','all'],['success','pass'],['failure','fail']])
    button(filters,t(label),()=>{outcome=id;return refresh();},'chip'+(id==='all'?' on':''));
  const initial=await api(endpoint+'?limit=10000');
  const taskNames=new Map(initial.map(row=>[row.task,row.task_short||row.task]));
  for(const [name,label] of [['',t('all')],...taskNames]){
    const chip=button(taskFilters,label,()=>{taskFilter=name;return refresh();},'chip'+(!name?' on':''));
    chip.dataset.task=name;
  }
  search.oninput=()=>refresh().catch(e=>notice(e.message));
  async function open(row){
    pause();selected=row.id;const request=++openRequest;
    const episode=await api(endpoint+'/'+encode(row.id));
    if(epoch!==generation||request!==openRequest||selected!==row.id)return;
    frame=0;content.replaceChildren();inspector.replaceChildren();
    entries.querySelectorAll('button').forEach(b=>b.classList.toggle('on',b.dataset.episode===row.id));
    requestAnimationFrame(()=>entries.querySelector('.on')?.scrollIntoView({block:'nearest'}));
    const actions=heading(content,episodeName(row)+t('comma')+t('seed')+' '+(row.seed??'—'),row.task);
    status(actions,row.success===true?'passed':row.success===false?'failed':'unknown');
    el('code',episode.meta.source,content);
    const cameras=el('div',null,content,'episode-cameras');
    videos=episode.cameras.map(camera=>{
      const tile=el('div',null,cameras,'camera-tile');
      const video=el('video',null,tile);
      const url='/api'+endpoint+'/'+encode(row.id)+'/media/'+encode(camera.media_id);
      const message=el('span',t('preparing_video'),tile,'camera-message');
      video.addEventListener('loadeddata',()=>{video.currentTime=frame/row.fps;message.hidden=true;},{once:true});
      const fail=error=>{message.hidden=false;message.textContent=error;message.classList.add('blocking-item');video.dataset.failed='true';};
      video.addEventListener('error',()=>fail(name(camera)+t('colon')+t('video_error')));
      fetch(url,{headers:{Range:'bytes=0-0'}}).then(async response=>{
        if(!response.ok)throw Error(errorMessage(await response.json(),response.status,response.statusText));
        if(epoch===generation&&request===openRequest&&selected===row.id)video.src=url;
      }).catch(error=>fail(error.message));
      video.muted=true;video.preload='auto';video.playsInline=true;
      el('span',name(camera),tile,'camera-label');el('code','0.00 s',tile,'camera-time');return video;
    });
    const transport=el('div',null,content,'transport');
    const readout=el('code',null,transport);
    button(transport,'◀',()=>seek(frame-1));const play=button(transport,'▶',toggle,'btn pri');
    button(transport,'▶|',()=>seek(frame+1));
    for(const rate of [.5,1,2])button(transport,rate+'x',()=>{speed=rate;videos.forEach(v=>v.playbackRate=rate);},'chip');
    const playbackMessage=el('span',null,transport,'muted');
    playbackMessage.setAttribute('role','status');
    const now=card(content,t('now'));
    const nowValue=el('div',null,now,'episode-now');
    const timeline=card(content,t('timeline'));
    const legend=el('div',null,timeline,'plot-legend');el('span',t('state_value'),legend,'state-key');el('span',t('action_value'),legend,'action-key');
    const signals=episode.signals;
    const select=el('select',null,timeline);
    for(const group of signals.groups){const option=el('option',name(group),select);option.value=group.id;}
    select.value=signals.default_group;
    const plot=el('div',null,timeline,'episode-plot');
    const values=el('div',null,card(inspector,t('values')));
    const eventCard=card(inspector,t('events'));
    const eventRows=episode.events.map(event=>{
      const b=button(eventCard,'',()=>seek(event.frame),'btn ghost event-row');
      el('span',null,b,'event-dot');
      const detail=el('span',null,b,'event-detail');
      el('b',event.node+' '+(event.outcome||''),detail);
      el('code',event.frame,b,'event-frame');
      for(const [key,value] of detailPairs(event.detail).slice(0,3)){
        const text=formatDetail(value);
        el('small',key+': '+text,detail);
      }
      return b;
    });
    const metadata=card(inspector,t('metadata'));
    for(const [key,val] of Object.entries({seed:row.seed,frames:row.frames,fps:row.fps,attempts:row.attempts,...episode.meta})){const field=el('div',null,metadata,'meta-row');el('span',t('meta_'+key)==='meta_'+key?key:t('meta_'+key),field);el('code',formatDetail(val),field);}
    let updates=[];
    const fraction=f=>100*f/Math.max(1,row.frames);
    const phaseColor=index=>'var(--ph'+(index%5+1)+')';
    function plotRow(label,cls){
      const line=el('div',null,plot,'plot-row');el('small',label,line);
      const axis=el('div',null,line,'plot-axis '+cls);
      const value=el('small',null,line,'num');
      const pointer=el('span',null,axis,'plot-head');
      updates.push(()=>pointer.style.left=fraction(frame)+'%');
      axis.onpointerdown=e=>{axis.setPointerCapture(e.pointerId);scrub(e);};
      axis.onpointermove=e=>{if(axis.hasPointerCapture(e.pointerId))scrub(e);};
      function scrub(e){const rect=axis.getBoundingClientRect();seek(Math.floor((e.clientX-rect.left)/rect.width*row.frames));}
      return [axis,value];
    }
    function detailPairs(detail,prefix=''){
      return Object.entries(detail||{}).flatMap(([key,value])=>{
        const name=prefix+key;
        return value&&typeof value==='object'&&!Array.isArray(value)?detailPairs(value,name+'.'):[[name,value]];
      });
    }
    function formatDetail(value){
      if(Array.isArray(value))return value.map(formatDetail).join(', ');
      if(value&&typeof value==='object')return detailPairs(value).map(([key,val])=>key+': '+formatDetail(val)).join(', ');
      if(typeof value==='number'&&!Number.isInteger(value))return formatNumber(value);
      return String(value??'—');
    }
    function formatNumber(value,digits=3){
      const rounded=value.toFixed(digits);
      return Number(rounded)===0?(0).toFixed(digits):rounded;
    }
    function draw(){
      plot.replaceChildren();values.replaceChildren();updates=[];
      const [ticks]=plotRow(t('events'),'event-tier');
      episode.events.forEach(e=>{const tick=el('span',null,ticks,'event-tick');tick.style.left=fraction(e.frame)+'%';tick.title=e.node;});
      for(const [i,tier] of episode.tiers.entries()){
        const [axis,badge]=plotRow(name(tier),i?'step-tier':'phase-tier');badge.textContent=localized(tier.display_source??tier.source);badge.classList.add('source-badge');
        for(const segment of tier.segments){
          const block=el('span',null,axis,'timeline-segment');
          block.style.left=fraction(segment.start)+'%';block.style.width=fraction(segment.end-segment.start)+'%';
          block.style.background=phaseColor(segment.phase_index);block.title=name(segment)+' · '+segment.rule;
          const label=el('span',name(segment),block);
          label.className='segment-label';
          updates.push(()=>block.classList.toggle('current',frame>=segment.start&&frame<segment.end));
        }
      }
      const [axisTicks]=plotRow('', 'frame-ticks');for(let i=0;i<=4;i++){const tick=el('span',Math.round(row.frames*i/4),axisTicks);tick.style.left=(i*25)+'%';}
      const group=signals.groups.find(g=>g.id===select.value);
      const table=el('table',null,values,'episode-values'), head=el('tr',null,table);
      for(const label of [t('signal'),t('state_value'),t('action_value'),'Δ'])el('th',label,head);
      for(const name of group.names){
        const index=signals.names.indexOf(name);
        const [axis,value]=plotRow(name,'strip');
        for(const segment of episode.tiers[0]?.segments||[]){
          const tint=el('span',null,axis,'phase-tint');tint.style.left=fraction(segment.start)+'%';
          tint.style.width=fraction(segment.end-segment.start)+'%';tint.style.background=phaseColor(segment.phase_index);
        }
        const a=signals.state.map(r=>r[index]),b=signals.action.map(r=>r[index]);
        const low=Math.min(...a,...b),high=Math.max(...a,...b);
        const points=arr=>arr.map((v,i)=>(i*signals.stride/row.frames*1000)+','+(38-36*(v-low)/(high-low||1))).join(' ');
        // SVG namespace inherited from parsed markup.
        axis.insertAdjacentHTML('beforeend','<svg viewBox="0 0 1000 40" preserveAspectRatio="none"><polyline class="state-line" points="'+points(a)+'"/><polyline class="action-line" points="'+points(b)+'"/></svg>');
        const tr=el('tr',null,table);el('td',name,tr).title=name;
        const cells=[el('td',null,tr),el('td',null,tr),el('td',null,tr)];
        updates.push(()=>{const i=Math.min(a.length-1,Math.floor(frame/signals.stride));
          value.textContent=formatNumber(a[i],2);[a[i],b[i],b[i]-a[i]].forEach((v,j)=>cells[j].textContent=formatNumber(v));});
      }
      update();
    }
    function update(){
      readout.textContent=frame+' / '+(row.frames-1)+'  '+(frame/row.fps).toFixed(2)+' s';
      cameras.querySelectorAll('.camera-time').forEach(node=>node.textContent=(frame/row.fps).toFixed(2)+' s');
      nowValue.replaceChildren();
      const phase=episode.tiers.find(tier=>tier.id==='phases')?.segments.find(s=>s.start<=frame&&frame<s.end);
      const step=episode.tiers.find(tier=>tier.id==='steps')?.segments.find(s=>s.start<=frame&&frame<s.end);
      el('b',[phase&&name(phase),step&&name(step)].filter(Boolean).join(' / ')||'—',nowValue);
      const slots=el('div',null,nowValue,'step-grid');
      for(const [key,label] of [['effector','s_eff'],['action','s_act'],['object','s_obj']]){
        const slot=el('div',null,slots,'step-slot');el('small',t(label),slot);el('span',localized(step?.display_slots?.[key])??step?.slots?.[key]??'—',slot);
      }
      updates.forEach(fn=>fn());
      const active=episode.events.findLastIndex(e=>e.frame<=frame);
      eventRows.forEach((r,i)=>r.classList.toggle('on',i===active));
    }
    function seek(value){
      frame=Math.max(0,Math.min(row.frames-1,value));videos.forEach(v=>{if(v.readyState)v.currentTime=frame/row.fps;});update();
    }
    function toggle(){
      if(playing){pause();play.textContent='▶';return;}
      const master=videos.find(v=>v.readyState&&!v.dataset.failed);
      if(videos.some(v=>!v.readyState&&!v.dataset.failed)){
        playbackMessage.textContent=t('preparing_video');return;
      }
      if(!master){playbackMessage.textContent=t('video_error');return;}
      playbackMessage.textContent='';
      playing=true;play.textContent='Ⅱ';
      videos.filter(v=>v.readyState&&!v.dataset.failed).forEach(v=>{v.currentTime=frame/row.fps;v.playbackRate=speed;v.play().catch(()=>{pause();play.textContent='▶';});});
      function tick(){
        if(!playing||epoch!==generation){pause();return;}
        const time=master.currentTime;
        frame=Math.min(row.frames-1,Math.floor(time*row.fps));
        videos.forEach(v=>{if(v!==master&&v.readyState&&!v.dataset.failed&&Math.abs(v.currentTime-time)>1/row.fps)v.currentTime=time;});
        update();if(frame===row.frames-1||master.ended){pause();play.textContent='▶';return;}
        animation=requestAnimationFrame(tick);
      }
      animation=requestAnimationFrame(tick);
    }
    main.onkeydown=e=>{if(['INPUT','SELECT','BUTTON'].includes(e.target.tagName))return;
      if(e.key==='ArrowLeft')seek(frame-1);else if(e.key==='ArrowRight')seek(frame+1);else if(e.code==='Space')toggle();else return;e.preventDefault();};
    main.tabIndex=0;select.onchange=draw;draw();
  }
  await refresh();
}
