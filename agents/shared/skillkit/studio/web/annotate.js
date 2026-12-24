import {askConfirm} from './dialog.js';
import {t,lang} from './i18n.js';
import {renderSetup,svg} from './analysis.js';
import {icon} from './icons.js';
const label=v=>typeof v==='object'&&v!==null?(v[lang]??v.en??''):v??'';
const phaseLabel=p=>p.display_label&&[p.display_label.en,p.id].some(v=>v?.toLowerCase()===p.label.toLowerCase())?label(p.display_label):p.label;
const stepLabel=s=>label(s.display_label)||s.label;
const eventLabel=s=>label(s.display_event)||s.event;
const anchorLabel=a=>label(a.display_name)||a.name;
const digits=(v,unit)=>unit==='rad/s'||unit==='rad'?(Math.abs(v)<.005?0:v).toFixed(2):Number(v.toFixed(1)).toString();
const VAGUE=/\b(nicely|properly|carefully|good)\b|放好|好好|小心|適當|正確/i;
function el(tag,parent,text,cls){
  const n=document.createElement(tag);
  if(text!=null)n.textContent=text;
  if(cls)n.className=cls;
  parent?.append(n);return n;
}
function glyph(parent,name){parent.insertAdjacentHTML('beforeend',icon(name));}
function btn(parent,text,action,name,cls='btn sm'){
  const b=el('button',parent,null,cls);b.type='button';
  if(name)glyph(b,name);
  if(text)el('span',b,text);
  b.onclick=action;return b;
}
function input(parent,value,change,type='text'){
  const n=el('input',parent);n.type=type;n.value=value??'';n.oninput=()=>change(n.value);return n;
}
function select(parent,choices,value,change){
  const n=el('select',parent);
  for(const [id,name] of choices){const o=el('option',n,name);o.value=id;}
  n.value=value??'';n.onchange=()=>change(n.value);return n;
}
function frameCard(parent,title,subtitle,cls=''){
  const box=el('section',parent,null,'card framed '+cls),head=el('div',box,null,'ch');
  const name=el('h2',head,title),sub=el('span',head,subtitle,'sub'),actions=el('div',head,null,'r');
  return {box,name,sub,actions,body:el('div',box)};
}

const HAND={event:'Set by the operator',display_event:{en:'Set by the operator',zh:'由操作者設定'}};
export function moveBoundary(doc,phaseIndex,stepIndex,frame,frames){
  const phase=doc.phases[phaseIndex],step=phase.steps[stepIndex];
  const phaseBoundary=stepIndex===phase.steps.length-1;
  const previous=stepIndex?phase.steps[stepIndex-1].end:(phaseIndex?doc.phases[phaseIndex-1].end:0);
  const following=phaseBoundary?(doc.phases[phaseIndex+1]?.steps[0].end??frames+1):phase.steps[stepIndex+1].end;
  const end=Math.max(previous+1,Math.min(following-1,Math.round(frame)));
  if(end!==step.end){
    step.end=end;phase.confirmed=false;
    if(phaseBoundary){phase.end=end;if(doc.phases[phaseIndex+1])doc.phases[phaseIndex+1].confirmed=false;}
  }
  return end;
}

export function splitAt(doc,phaseIndex,stepIndex,frame,phaseSplit){
  const p=doc.phases[phaseIndex],s=p.steps[stepIndex];
  const start=stepIndex?p.steps[stepIndex-1].end:(phaseIndex?doc.phases[phaseIndex-1].end:0);
  if(!s||frame<=start||frame>=s.end)return false;
  const newStep={...s,id:s.id+'-'+frame,end:s.end};
  Object.assign(s,HAND,{end:frame});p.steps.splice(stepIndex+1,0,newStep);
  if(phaseSplit){
    const next={...structuredClone(p),id:p.id+'-'+frame,label:p.label+' 2',steps:p.steps.splice(stepIndex+1),confirmed:false};
    if(p.display_label&&p.display_label.en===p.label)next.display_label={en:p.display_label.en+' 2',zh:p.display_label.zh+' 2'};else delete next.display_label;
    p.end=frame;p.event=HAND.event;doc.phases.splice(phaseIndex+1,0,next);
  }
  p.confirmed=false;return true;
}

export function mergeNext(doc,phaseIndex,stepIndex,phaseMerge){
  const p=doc.phases[phaseIndex];
  if(phaseMerge){
    const next=doc.phases[phaseIndex+1];if(!next)return false;
    p.steps.push(...next.steps.map(s=>({...s,id:next.id+'-'+s.id})));p.end=next.end;p.event=next.event;
    if(next.text!==p.text)p.text+='; '+next.text;
    doc.phases.splice(phaseIndex+1,1);
  }else{
    const next=p.steps[stepIndex+1];if(!next)return false;
    const step=p.steps[stepIndex];step.end=next.end;step.event=next.event;
    if(next.display_event)step.display_event=next.display_event;else delete step.display_event;
    p.steps.splice(stepIndex+1,1);
  }
  p.confirmed=false;return true;
}


export function annotate(root,view,request,openEpisode,onUpdate=()=>{},onProposal=()=>{}){
  let doc=structuredClone(view.annotation),selected=Math.max(0,doc.phases.findIndex(p=>!p.confirmed)),frame=0,playing=false,timer,saveTimer,queue=Promise.resolve(),dirty=false,revision=0;
  let undo=[],redo=[],undoKey=null,openStep=-1,pickedAnchor=null;
  const fps=view.demo.fps;
  const seconds=f=>(f/fps).toFixed(1);
  const percent=f=>f/view.demo.frames*100+'%';
  const start=i=>i?doc.phases[i-1].end:0;
  const metricOf=p=>view.metrics.find(m=>m.id===p?.condition?.metric);
  const failing=(p,m)=>m.values.map((v,i)=>[v,m.episode_ids[i]]).filter(([v])=>v===null||(m.op==='le'?v>p.condition.limit:v<p.condition.limit));
  const usable=p=>metricOf(p)&&Number.isFinite(p.condition.limit)&&(!VAGUE.test(p.text)||p.condition_selected);
  // One undo entry per gesture: typing in one field or dragging one handle counts once.
  const remember=key=>{if(key&&key===undoKey)return;undoKey=key??null;undo.push(structuredClone(doc));redo=[];updateUndo();};
  const mark=()=>{revision++;dirty=true;say('an_saving');clearTimeout(saveTimer);saveTimer=setTimeout(save,350);};
  const say=(key,extra)=>{state.textContent=t(key)+(extra?' '+extra:'');};

  const strip=el('div',root,null,'annotation-strip');
  const stripIcon=el('span',strip,null,'annotation-strip-icon');
  const stripText=el('div',strip);const stripTitle=el('b',stripText),stripNote=el('span',stripText);
  const stripActions=el('div',strip,null,'annotation-actions');
  const state=el('span',stripActions,t('an_saved'),'annotation-state');state.setAttribute('role','status');
  const proposeButton=btn(stripActions,t('an_propose'),()=>action('/propose'),'file','btn pri');

  const layout=el('div',root,null,'annotation-layout');
  const player=frameCard(layout,t('an_demo'),t('an_simulation'),'annotation-player');
  select(player.actions,view.demo.episodes.map(x=>[x.id,x.label]),doc.episode,async function(id){
    if(!await askConfirm(t('an_change_demo'))){player.actions.querySelector('select').value=doc.episode;return;}
    await save();if(dirty)return;
    try{view=await request('',{...doc,episode:id},'PUT');doc=view.annotation;selected=0;frame=0;undo=[];redo=[];draw();}
    catch(e){fail(e);}
  }).setAttribute('aria-label',t('an_demo'));
  const cameras=el('div',player.body,null,'annotation-cameras');
  const controls=el('div',player.box,null,'annotation-controls');
  const editorCard=frameCard(layout,'','','annotation-editor-card');
  const editor=el('div',editorCard.body,null,'annotation-editor');
  const line=frameCard(root,t('an_timeline'),t('an_timeline_help'),'annotation-timeline-card');
  const timeline=el('div',line.body,null,'annotation-timeline');
  const table=frameCard(root,t('an_conditions'),t('an_limits'),'annotation-results-card');
  const results=el('div',table.body,null,'annotation-results');
  let videos=[],result,timing,confirmButton;

  function fail(e){state.textContent=t('error')+' '+e.message;state.classList.add('bad');}
  const save=()=>{
    clearTimeout(saveTimer);
    if(!dirty)return queue;
    queue=queue.then(async()=>{
      if(!dirty)return;
      dirty=false;
      const sent=revision;
      try{
        const saved=await request('',structuredClone(doc),'PUT');
        view=saved;doc.version=saved.annotation.version;state.classList.remove('bad');
        if(revision===sent){
          let rebuilt=false;
          for(const p of doc.phases){
            const fresh=saved.annotation.phases.find(q=>q.id===p.id);
            if(!fresh)continue;
            if(p===doc.phases[selected]&&(p.condition?.metric!==fresh.condition?.metric||p.author!==fresh.author))rebuilt=true;
            p.confirmed=fresh.confirmed;p.author=fresh.author;p.condition=fresh.condition;p.condition_selected=fresh.condition_selected;
          }
          doc.proposal=saved.annotation.proposal;
          if(rebuilt)keepFocus(edit);
          const limit=editor.querySelector('.annotation-metric');
          if(limit&&document.activeElement!==limit)limit.value=doc.phases[selected]?.condition?.limit??'';
        }
        say(dirty?'an_saving':'an_saved');onUpdate(doc);summary();showResult();
      }catch(e){
        dirty=true;state.classList.add('bad');
        state.textContent=e.status===409?t('an_conflict'):t('an_not_saved')+' '+e.message;
        if(e.status===409&&!stripActions.querySelector('.annotation-reload')){
          const reload=btn(stripActions,t('an_reload'),async()=>{view=await request('');doc=view.annotation;dirty=false;state.classList.remove('bad');say('an_saved');undo=[];redo=[];selected=Math.min(selected,doc.phases.length-1);reload.remove();draw();});
          reload.classList.add('annotation-reload');
        }
      }
    });return queue;
  };
  // Rebuilding the editor must never lose the caret or typed text.
  function keepFocus(build){
    const active=document.activeElement,index=[...editor.querySelectorAll('textarea,input,select')].indexOf(active);
    const range=index>=0&&active.selectionStart!=null?[active.selectionStart,active.selectionEnd]:null;
    build();
    if(index<0)return;
    const field=active.tagName==='TEXTAREA'?editor.querySelector('textarea'):editor.querySelectorAll('textarea,input,select')[index];
    field?.focus();if(range&&field?.setSelectionRange)field.setSelectionRange(...range);
  }
  const action=async(suffix,body={})=>{
    await save();
    if(dirty)return;
    try{
      const reply=await request(suffix,{...body,version:doc.version});
      state.classList.remove('bad');
      if(reply.annotation){
        view=reply;doc=reply.annotation;
        if(suffix.endsWith('/confirm')){const next=doc.phases.findIndex(p=>!p.confirmed);if(next>=0){selected=next;openStep=-1;frame=start(next);}}
        say('an_saved');onUpdate(doc);draw();
      }else{view.proposal_status=reply.status;doc.proposal=reply.id;summary();say('an_saved');await onProposal(reply.id);}
    }catch(e){fail(e);}
  };
  const step=(from,to)=>{
    if(!from.length)return;
    to.push(structuredClone(doc));const version=doc.version;doc=from.pop();doc.version=version;undoKey=null;
    selected=Math.min(selected,doc.phases.length-1);openStep=-1;pickedAnchor=null;mark();draw();
  };
  const undoButton=btn(line.actions,t('an_undo'),()=>step(undo,redo),null,'btn sm ghost');
  const redoButton=btn(line.actions,t('an_redo'),()=>step(redo,undo),null,'btn sm ghost');
  btn(line.actions,t('an_restart'),async()=>{if(await askConfirm(t('an_restart_ask'),t('an_restart'))){undo=[];redo=[];selected=0;openStep=-1;pickedAnchor=null;action('/redraft');}},null,'btn sm ghost');
  function updateUndo(){undoButton.disabled=!undo.length;redoButton.disabled=!redo.length;}

  function summary(){
    const left=doc.phases.filter(p=>!p.confirmed).length;
    const written=doc.proposal?view.proposal_status:null;
    strip.classList.toggle('done',!left);
    stripIcon.replaceChildren();glyph(stripIcon,left?'lock':'checkc');
    stripTitle.textContent=left?t('an_left').replace('{n}',left).replace('{m}',doc.phases.length):t('an_all_confirmed');
    stripNote.textContent=t(left?'an_left_note':written==='applied'?'an_applied':written==='pending'?'an_proposed':'an_ready_note');
    proposeButton.disabled=Boolean(left)||written==='applied';
    proposeButton.lastChild.textContent=t(written==='pending'?'an_review':'an_propose');
  }

  const back=btn(controls,'',()=>{pause();seek(frame-1);},'stepb');back.setAttribute('aria-label',t('an_back'));
  const play=btn(controls,t('an_play'),()=>{
    if(playing){pause();return;}
    if(frame>=view.demo.frames-1)seek(0);
    playing=true;playFace();
    const ready=videos.filter(v=>v.readyState>=2),master=ready[0];
    for(const v of ready){v.currentTime=frame/fps;v.play().catch(()=>pause());}
    timer=setInterval(()=>{
      if(!root.isConnected||frame>=view.demo.frames-1||master?.ended){pause();return;}
      seek(master?Math.round(master.currentTime*fps):frame+1,true);
    },1000/fps);
  },'play');
  const forward=btn(controls,'',()=>{pause();seek(frame+1);},'stepf');forward.setAttribute('aria-label',t('an_forward'));
  const time=el('span',controls,null,'annotation-time');
  const edits=el('div',controls,null,'annotation-actions');
  btn(edits,t('an_anchor'),()=>{remember();const a={frame,name:t('an_new_anchor')};doc.anchors.push(a);pickedAnchor=a;mark();drawTimeline();timeline.querySelector('.annotation-anchor-form input')?.select();},'bookmark');
  btn(edits,t('an_split_step'),()=>split(false));
  btn(edits,t('an_split_phase'),()=>split(true));
  function playFace(){play.replaceChildren();glyph(play,playing?'pause':'play');el('span',play,t(playing?'an_pause':'an_play'));}
  function pause(){if(!playing)return;playing=false;clearInterval(timer);videos.forEach(v=>v.pause());playFace();}
  function seek(f,running=false){
    frame=Math.max(0,Math.min(view.demo.frames-1,Math.round(f)));
    time.textContent=seconds(frame)+' / '+seconds(view.demo.frames)+' s';
    if(!running)for(const v of videos)if(v.readyState&&Math.abs(v.currentTime-frame/fps)>.5/fps)v.currentTime=(frame+.5)/fps;
    timeline.style.setProperty('--annotation-playhead',frame/view.demo.frames);
    readout();
  }
  function readout(){
    if(!now)return;
    const at=doc.phases.findIndex(p=>frame<p.end),p=doc.phases[at],s=p?.steps.find(s=>frame<s.end);
    now.title.textContent=p?phaseLabel(p):t('an_after');now.title.style.color=p?'var(--ph'+(at%5+1)+')':'';
    now.step.textContent=s?stepLabel(s):'';
    view.signals.forEach((sig,i)=>{now.values[i].textContent=label(sig.label)+' '+digits(sig.values[Math.min(sig.values.length-1,frame)],sig.unit)+' '+sig.unit;});
  }
  let now;

  function split(phaseSplit){
    const at=doc.phases.findIndex(p=>frame<p.end);
    if(at<0)return;
    const index=doc.phases[at].steps.findIndex(s=>frame<s.end),next=structuredClone(doc);
    if(splitAt(next,at,index,frame,phaseSplit)){remember();doc=next;selected=phaseSplit?at+1:at;openStep=phaseSplit?0:index+1;mark();draw();}
    else say('an_split_here');
  }
  function merge(phaseIndex,stepIndex,phaseMerge){
    const next=structuredClone(doc);
    if(mergeNext(next,phaseIndex,stepIndex,phaseMerge)){remember();doc=next;selected=Math.min(phaseIndex,doc.phases.length-1);openStep=-1;mark();draw();}
  }
  const choice=(list,value)=>{const row=(list??[]).find(o=>typeof o==='object'&&o.id===value);return row?label(row.label):value;};

  function edit(){
    editor.replaceChildren();const p=doc.phases[selected],i=selected;
    if(!p)return;
    editorCard.name.textContent=phaseLabel(p);editorCard.sub.textContent=seconds(start(i))+'–'+seconds(p.end)+' s';
    editorCard.actions.replaceChildren();
    el('span',editorCard.actions,t(p.author==='ai'?'an_ai_author':p.author==='human'?'an_human_author':'an_signal_author'),'pill mute');
    const field=(name,parent=editor)=>{const box=el('div',parent,null,'annotation-field');el('label',box,name);return box;};

    const wordsBox=field(t('an_words')),words=el('textarea',wordsBox);words.value=p.text;words.setAttribute('aria-label',t('an_words'));
    words.oninput=()=>{
      remember('text'+p.id);p.text=words.value;p.confirmed=false;delete p.condition_selected;
      if(p.condition&&VAGUE.test(p.text)){p.condition=null;keepFocus(edit);}
      mark();showResult();
    };
    const drafts=el('div',wordsBox,null,'annotation-actions');
    btn(drafts,t('an_ai'),()=>action('/suggest',{phase:p.id,instruction:p.text}),'sparkle');
    btn(drafts,t('an_redraft'),()=>action('/redraft',{phase:p.id}));

    const stepsBox=field(t('an_steps'));
    for(const [j,s] of p.steps.entries()){
      const from=j?p.steps[j-1].end:start(i),row=el('div',stepsBox,null,'annotation-step'+(openStep===j?' open':''));
      const head=el('button',row,null,'annotation-step-head');head.type='button';head.setAttribute('aria-expanded',String(openStep===j));
      el('span',head,seconds(from)+'–'+seconds(s.end)+' s','annotation-step-time');
      el('span',head,(stepLabel(s)||t('an_undescribed'))+(s.display_label?'':' · '+choice(view.objects,s.object)));
      el('span',head,choice(view.effectors,s.effector),'annotation-effector');glyph(head,'chevd');
      head.onclick=()=>{openStep=openStep===j?-1:j;pause();seek(from);edit();};
      if(openStep!==j)continue;
      const form=el('div',row,null,'annotation-step-form');
      const changed=()=>{delete s.display_label;p.confirmed=false;mark();showResult();};
      for(const [key,list] of [['effector',view.effectors],['action'],['object',view.objects]]){
        const box=field(t('an_'+key),form),edited=input(box,s[key],v=>{remember(key+p.id+s.id);s[key]=v;if(key==='action'){s.label=v;s.text=v;}changed();});
        edited.setAttribute('aria-label',t('an_'+key));
        if(!list)continue;
        const data=el('datalist',box);data.id='annotation-'+key+'-choices';edited.setAttribute('list',data.id);
        for(const c of list){const o=el('option',data);o.value=typeof c==='string'?c:c.id;if(typeof c!=='string')o.label=label(c.label);}
      }
      el('p',form,t('an_ends_at')+t('colon')+eventLabel(s),'annotation-hint');
      if(j<p.steps.length-1)btn(form,t('an_merge_step'),()=>merge(i,j,false));
    }

    const box=field(t('an_condition')),condition=el('div',box,null,'annotation-condition');
    const m=metricOf(p);
    select(condition,[['',t('an_choose')],...view.metrics.map(m=>[m.id,label(m.label)])],p.condition?.metric,id=>choose(p,id)).setAttribute('aria-label',t('an_condition'));
    if(m){
      el('b',condition,m.op==='ge'?'≥':'≤');
      const limit=input(condition,p.condition.limit,v=>{remember('limit'+p.id);p.condition.limit=v===''?null:Number(v);p.condition_selected=true;p.confirmed=false;mark();showResult();},'number');
      limit.className='annotation-limit annotation-metric';limit.step='any';limit.setAttribute('aria-label',t('an_limit'));
      el('span',condition,m.unit);
      el('p',box,t('an_measured_at')+t('colon')+label(m.event),'annotation-hint');
    }
    const timeBox=field(t('an_timeout')),time=el('div',timeBox,null,'annotation-condition');
    const timeout=input(time,p.timeout_s??'',v=>{remember('timeout'+p.id);p.timeout_s=v===''?null:Number(v);p.confirmed=false;mark();showResult();},'number');
    timeout.className='annotation-limit';timeout.min=0;timeout.step='any';timeout.setAttribute('aria-label',t('an_timeout'));
    el('span',time,'s');
    timing=el('div',timeBox,null,'annotation-result');
    result=el('div',box,null,'annotation-result');
    const foot=el('div',editor,null,'annotation-foot');
    const more=el('details',foot,null,'annotation-more');el('summary',more,t('an_phase_options'));
    const options=el('div',more,null,'annotation-actions');
    const name=input(options,phaseLabel(p),v=>{remember('name'+p.id);p.label=v;delete p.display_label;p.confirmed=false;editorCard.name.textContent=v;mark();drawTimeline();});name.setAttribute('aria-label',t('an_phase_name'));
    if(i<doc.phases.length-1)btn(options,t('an_merge_phase'),()=>merge(i,0,true));
    confirmButton=btn(foot,t(p.confirmed?'an_confirmed':'an_confirm'),()=>action('/phases/'+encodeURIComponent(p.id)+'/confirm'),'check','btn pri');
    showResult();
  }
  function choose(p,id){
    remember();const m=view.metrics.find(m=>m.id===id);
    p.condition=m?{metric:m.id,op:m.op,limit:m.limit}:null;p.condition_selected=Boolean(m);p.confirmed=false;mark();edit();
  }
  function notice(parent,name,cls){const row=el('div',parent,null,'annotation-notice '+cls);glyph(row,name);return el('div',row);}
  function showResult(){
    const p=doc.phases[selected];
    if(!result||!p)return;
    result.replaceChildren();timing.replaceChildren();
    const hold=view.holds[p.id]??{},same=view.annotation.phases.find(q=>q.id===p.id)?.text===p.text;
    const ready=Number.isFinite(p.timeout_s)&&p.timeout_s>0&&usable(p)&&p.steps.some(s=>s.effector.trim()&&s.action.trim()&&s.object.trim());
    confirmButton.disabled=!ready||p.confirmed;
    if(!usable(p)){
      const word=p.text.match(VAGUE)?.[0],box=notice(result,'alert','caution');
      el('b',box,word?t('an_vague').replace('{word}',word):t('an_choose'));
      el('span',box,' '+t('an_which'));
      const offered=el('div',box,null,'annotation-actions');
      for(const m of view.metrics.filter(m=>(hold.offered??[]).includes(m.id)))btn(offered,label(m.label),()=>choose(p,m.id));
    }else{
      const m=metricOf(p),failed=failing(p,m),total=m.values.length;
      if(!failed.length)el('b',notice(result,'checkc','ok'),t('an_all_hold').replace('{n}',total));
      else{
        const box=notice(result,'alert','bad');
        el('b',box,t('an_some_hold').replace('{n}',total-failed.length).replace('{m}',total));
        el('span',box,' '+t('an_strict'));
        const links=el('div',box,null,'annotation-actions');
        for(const [v,id] of failed.slice(0,8)){
          const ep=view.demo.episodes.find(e=>e.id===id),text=(ep?.label??id)+' · '+(v===null?t('an_unmeasurable'):digits(v,m.unit));
          const link=btn(links,text,()=>openEpisode(ep?.viewer_id??id),null,'btn sm annotation-episode');link.disabled=ep?.viewer_id===null;
        }
        if(failed.length>8)el('span',links,'+'+(failed.length-8));
      }
    }
    if(same)for(const ignored of hold.ignored??[])notice(result,'alert','caution').append(t('an_ignored')+' '+ignored);
    if(same)for(const claim of hold.uncovered??[])notice(result,'alert','caution').append(t('an_uncovered')+' '+label(claim));
    const i=selected,original=view.phases??[],j=original.findIndex(q=>q.id===p.id);
    const sameSource=doc.phases.filter(q=>(q.source_phase??q.id)===p.id).length===1;
    const nextSource=!original[j+1]||doc.phases.slice(i+1).some(q=>(q.source_phase??q.id)===original[j+1].id);
    const samples=j>=0&&sameSource&&nextSource
      ?(view.durations?.[p.id]??[]).filter(Number.isFinite):[];
    const duration=seconds(p.end-start(i)),slowest=samples.length?Math.max(...samples):null;
    el('p',timing,t(slowest===null?'an_demo_time':'an_slowest').replace('{demo}',duration).replace('{n}',samples.length).replace('{slow}',slowest?.toFixed(1)),'annotation-hint');
    if(slowest!==null&&p.timeout_s!==null&&p.timeout_s<slowest){
      const warning=notice(timing,'alert','caution');
      el('b',warning,t('an_short_timeout'));
      btn(warning,t('an_extend_timeout'),()=>{remember();p.timeout_s=Math.ceil(1.5*slowest);p.confirmed=false;mark();edit();});
    }
    drawTable();
  }
  function drawTable(){
    results.replaceChildren();
    const tbl=el('table',results,null,'tbl annotation-condition-table'),header=el('tr',el('thead',tbl));
    for(const key of ['an_phase','an_ends_at','an_condition','an_distribution','an_holds'])el('th',header,t(key));
    const body=el('tbody',tbl);
    for(const [i,ph] of doc.phases.entries()){
      const row=el('tr',body,null,i===selected?'on':'');row.onclick=()=>pick(i);
      const name=el('button',el('td',row),phaseLabel(ph),'annotation-phase-link');name.type='button';name.style.color='var(--ph'+(i%5+1)+')';
      el('td',row,eventLabel(ph.steps.at(-1)));
      const metric=metricOf(ph);
      if(!usable(ph)){el('td',row,t('an_choose'),'caution');el('td',row,'—');el('td',row,'—');continue;}
      const limit=ph.condition.limit,failed=new Set(failing(ph,metric).map(([,id])=>id)),vals=metric.values.filter(Number.isFinite);
      const min=Math.min(...vals,limit),max=Math.max(...vals,limit),at=v=>2+(v-min)/(max-min||1)*96+'%';
      el('td',row,label(metric.label)+' '+(metric.op==='ge'?'≥':'≤')+' '+limit+' '+metric.unit);
      const dots=el('div',el('td',row),null,'annotation-dots');
      metric.values.forEach((v,j)=>{if(v===null)return;const dot=el('i',dots);dot.style.left=at(v);if(failed.has(metric.episode_ids[j]))dot.className='bad';});
      el('em',dots).style.left=at(limit);
      const missing=metric.values.filter(v=>v===null).length;
      el('td',row,(metric.values.length-failed.size)+'/'+metric.values.length+(missing?' · '+missing+' '+t('an_unmeasurable'):''),failed.size?'bad':'ok');
    }
    const sources=el('details',results,null,'annotation-sources');el('summary',sources,t('an_sources').replace('{n}',view.demo.episodes.length));
    for(const source of [...new Set((view.sources??[]).map(s=>s.replace(/[^/]+$/,'')))])el('p',sources,source);
    if(view.missing?.length){sources.open=true;for(const file of view.missing)el('p',sources,t('an_missing')+' '+file,'bad');}
  }
  function pick(i,at){selected=i;openStep=-1;pause();seek(at??start(i));edit();mark_selected();}
  function mark_selected(){timeline.querySelectorAll('[data-phase]').forEach(b=>b.classList.toggle('on',Number(b.dataset.phase)===selected));}

  function boundary(track,index,stepIndex,phaseBoundary){
    const s=doc.phases[index].steps[stepIndex],h=el('button',track,null,'annotation-handle'+(phaseBoundary?'':' minor')+(doc.phases[index].confirmed?' set':''));h.type='button';
    h.setAttribute('role','slider');h.setAttribute('aria-label',t('an_boundary')+' '+phaseLabel(doc.phases[index])+' '+stepLabel(s));
    h.setAttribute('aria-valuemin',0);h.setAttribute('aria-valuemax',seconds(view.demo.frames));h.dataset.boundary=index+'-'+stepIndex;
    const place=()=>{h.style.left=percent(s.end);h.setAttribute('aria-valuenow',seconds(s.end));};place();
    const move=f=>{
      const before=s.end,end=moveBoundary(doc,index,stepIndex,f,view.demo.frames);
      if(end!==before){Object.assign(s,HAND);if(phaseBoundary)doc.phases[index].event=s.event;}
      place();seek(end);return end!==before;
    };
    let moved=false;
    h.onpointerdown=e=>{e.preventDefault();pause();h.focus();moved=false;h.setPointerCapture(e.pointerId);};
    h.onpointermove=e=>{
      if(!h.hasPointerCapture(e.pointerId))return;
      const r=track.getBoundingClientRect(),f=Math.round((e.clientX-r.left)/r.width*view.demo.frames);
      if(f===s.end)return;
      if(!moved){remember();moved=true;}
      move(f);bars();
    };
    h.onpointerup=()=>{if(!moved)return;selected=index;mark();drawTimeline();edit();summary();};
    h.onkeydown=e=>{
      const by={ArrowLeft:-1,ArrowRight:1}[e.key];if(!by)return;
      e.preventDefault();pause();remember('key'+h.dataset.boundary);
      if(move(s.end+by*(e.shiftKey?10:1))){selected=index;mark();drawTimeline();edit();summary();timeline.querySelector('[data-boundary="'+h.dataset.boundary+'"].'+(phaseBoundary?'major':'minor'))?.focus();}
    };
    h.classList.add(phaseBoundary?'major':'minor');
  }
  let bars=()=>{};
  function drawTimeline(){
    timeline.replaceChildren();
    const lane=(name,cls)=>{const row=el('div',timeline,null,'annotation-lane '+cls);el('span',row,name,'annotation-lane-name');return el('div',row,null,'annotation-track');};
    const total=view.demo.frames/fps,every=[1,2,5,10,20,30,60].find(v=>total/v<=12)??120;
    const ticks=lane(t('an_seconds'),'ticks');
    for(let s=0;s<=total;s+=every){const tick=el('span',ticks,String(s));tick.style.left=s/total*100+'%';}
    const seekable=track=>{track.addEventListener('click',e=>{if(e.target.closest('.annotation-handle,.annotation-bar'))return;const r=track.getBoundingClientRect();pause();seek((e.clientX-r.left)/r.width*view.demo.frames);});return track;};
    const placed=[];
    for(const phaseRow of [true,false]){
      const track=seekable(lane(t(phaseRow?'an_phase':'an_step'),phaseRow?'phases':'steps'));
      const marks=phaseRow?doc.draft_boundaries:doc.draft_steps??[],ends=new Set(doc.phases.flatMap(p=>phaseRow?[p.end]:p.steps.map(s=>s.end)));
      for(const f of marks)if(!ends.has(f)){const marker=el('span',track,null,'annotation-draft-marker');marker.style.left=percent(f);marker.title=t('an_was');}
      for(const [i,p] of doc.phases.entries())for(const [j,s] of (phaseRow?[p]:p.steps).entries()){
        const from=()=>phaseRow?start(i):j?p.steps[j-1].end:start(i),name=phaseRow?phaseLabel(p):stepLabel(s)||t('an_undescribed');
        const b=btn(track,null,e=>{const r=track.getBoundingClientRect(),at=e.detail?(e.clientX-r.left)/r.width*view.demo.frames:from();if(!phaseRow)openStep=j;const open=openStep;pick(i,at);if(!phaseRow){openStep=open;edit();}},null,'annotation-bar'+(i===selected?' on':''));
        if(phaseRow&&p.confirmed)glyph(b,'check');
        el('span',b,name);b.title=name+' '+seconds(from())+'–'+seconds(s.end)+' s';b.setAttribute('aria-label',b.title);
        b.dataset.phase=i;b.style.setProperty('--phase','var(--ph'+(i%5+1)+')');
        placed.push(()=>{b.style.left=percent(from());b.style.width='calc('+percent(s.end-from())+' - 2px)';});
      }
      for(const [i,p] of doc.phases.entries()){
        if(phaseRow)boundary(track,i,p.steps.length-1,true);
        else for(let j=0;j<p.steps.length-1;j++)boundary(track,i,j,false);
      }
    }
    bars=()=>placed.forEach(f=>f());bars();
    const anchors=lane(t('an_anchors'),'anchors');let ends=[-1,-1];
    const width=anchors.clientWidth||900;
    for(const a of [...doc.anchors].sort((x,y)=>x.frame-y.frame)){
      const b=btn(anchors,null,()=>{pickedAnchor=a;pause();seek(a.frame);drawTimeline();},null,'annotation-anchor'+(a===pickedAnchor?' on':''));
      el('span',b,anchorLabel(a));b.style.left=percent(a.frame);
      // Two rows of labels, so anchors close together stay readable.
      const x=a.frame/view.demo.frames*width,half=b.offsetWidth/2||40,row=x-half>ends[0]?0:x-half>ends[1]?1:ends[0]<=ends[1]?0:1;
      ends[row]=x+half+6;if(row)b.classList.add('low');
      if(x-half<-104)b.style.setProperty('--shift','0');
    }
    if(pickedAnchor&&doc.anchors.includes(pickedAnchor)){
      const a=pickedAnchor,form=el('div',timeline,null,'annotation-anchor-form');
      input(form,anchorLabel(a),v=>{remember('anchor'+a.frame);a.name=v;delete a.display_name;mark();const b=timeline.querySelector('.annotation-anchor.on span');if(b)b.textContent=v;}).setAttribute('aria-label',t('an_anchor_name'));
      const at=input(form,seconds(a.frame),v=>{const f=Math.round(Number(v)*fps);if(v===''||!Number.isFinite(f)||f<0||f>=view.demo.frames)return;remember('anchorat');a.frame=f;mark();seek(f);const b=timeline.querySelector('.annotation-anchor.on');if(b)b.style.left=percent(f);},'number');at.step=.1;at.setAttribute('aria-label',t('an_seconds'));
      el('span',form,'s');
      btn(form,t('an_here'),()=>{remember();a.frame=frame;mark();drawTimeline();});
      btn(form,t('an_delete'),()=>{remember();doc.anchors.splice(doc.anchors.indexOf(a),1);pickedAnchor=null;mark();drawTimeline();},null,'btn sm danger');
      btn(form,t('close'),()=>{pickedAnchor=null;drawTimeline();},null,'btn sm ghost');
    }
    for(const sig of view.signals){
      const track=seekable(lane(label(sig.label),'signal'));
      track.parentElement.firstChild.title=sig.unit;
      const n=sig.values.length,min=Math.min(...sig.values),max=Math.max(...sig.values),each=Math.max(1,Math.floor(n/700));
      const chart=svg(track,'svg',{viewBox:'0 0 '+(n-1)+' 100',preserveAspectRatio:'none'});
      svg(chart,'polyline',{points:sig.values.map((v,i)=>i%each&&i!==n-1?'':i+','+(96-(v-min)/(max-min||1)*92).toFixed(1)).filter(Boolean).join(' ')});
      el('small',track,digits(max,sig.unit)+' '+sig.unit);
    }
    el('div',timeline,null,'annotation-playhead');
    const legend=el('div',line.body.querySelector('.annotation-legend')??el('div',line.body,null,'annotation-legend'));legend.parentElement.replaceChildren(legend);
    for(const [cls,key] of [['draft','an_legend_draft'],['set','an_confirmed'],['was','an_was']]){const row=el('span',legend);el('i',row,null,cls);el('span',row,t(key));}
    el('span',legend,t('an_event_note'));
    updateUndo();seek(frame);
  }
  function draw(){
    pause();cameras.replaceChildren();videos=[];
    const shown=[...view.demo.media].sort((a,b)=>Number(/head|main|front/i.test(b.id))-Number(/head|main|front/i.test(a.id)));
    const side=el('div',null,null,'annotation-camera-side');
    shown.forEach((m,i)=>{
      const box=el('figure',i?side:cameras,null,'annotation-camera'),v=el('video',box);
      v.muted=true;v.playsInline=true;v.preload='auto';v.src=request.media(view.demo.viewer_id??doc.episode,m.id);v.onloadedmetadata=()=>seek(frame);
      el('figcaption',box,label(m.label));videos.push(v);
    });
    if(!shown.length)el('p',cameras,t('an_no_video'),'annotation-hint');
    cameras.append(side);
    const box=el('div',cameras,null,'annotation-now');
    const place=el('div',box);now={title:el('b',place),step:el('span',place),values:view.signals.map(()=>el('small',box))};
    drawTimeline();edit();summary();
  }
  if(!frame)frame=start(selected);
  draw();
}

export function physicalValues(root,view,request,onProposal=()=>{}){
  const ids=new Set(),real={};
  const rows=view.groups.flatMap(g=>g.rows),count=s=>rows.filter(r=>r.state===s).length;
  const writable=r=>r.simulator!==null&&r.accept!==false&&(r.path||r.card_path)&&['differs','empty'].includes(r.state);
  const matched=!count('differs')&&!count('empty')&&!count('could_not_read');
  const strip=el('div',root,null,'annotation-strip'+(matched?' done':''));
  const mark=el('span',strip,null,'annotation-strip-icon');glyph(mark,matched?'check':'alert');
  const text=el('div',strip);
  el('b',text,matched?t('va_matched'):t('va_summary').replace('{n}',count('differs')).replace('{m}',count('empty')));el('span',text,t('va_note'));
  const actions=el('div',strip,null,'annotation-actions'),state=el('span',actions,'','annotation-state');state.setAttribute('role','status');
  const boxes=[],all=btn(actions,t('va_all'),()=>{for(const [box,row] of boxes){box.checked=true;ids.add(row.id);}update();});
  const propose=btn(actions,t('va_propose'),async()=>{
    try{const made=await request('/propose',{rows:[...ids],real});state.className='annotation-state';state.textContent=t('an_proposed');await onProposal(made.id);}
    catch(e){state.className='annotation-state bad';state.textContent=t('error')+' '+e.message;}
  },'file','btn pri');
  const update=()=>{propose.disabled=!ids.size&&!Object.keys(real).length;state.textContent=ids.size?t('va_chosen').replace('{n}',ids.size):'';};
  const layout=el('div',root,null,'annotation-values-layout');
  if(view.drawing)renderSetup(el('div',layout,null,'annotation-drawing'),{blocks:[view.drawing]},()=>{},'');
  const values=frameCard(layout,t('va_title'),t('va_sub'));
  const scroll=el('div',values.body,null,'annotation-values'),table=el('table',scroll,null,'tbl annotation-value-table'),head=el('tr',el('thead',table));
  for(const key of ['','va_quantity','va_card','va_sim','va_real','va_state'])el('th',head,key?t(key):'');
  const body=el('tbody',table);
  const tone={differs:'human',same:'pass',empty:'mute',compare_by_hand:'mute',could_not_read:'fail',no_effect:'mute',info:'mute'};
  for(const group of view.groups){
    if(view.groups.length>1){const row=el('tr',body,null,'annotation-value-group');el('td',row,label(group.label)).colSpan=6;}
    for(const row of group.rows){
      const line=el('tr',body),first=el('td',line);
      if(writable(row)){
        const box=el('input',first);box.type='checkbox';box.setAttribute('aria-label',t('va_use')+' '+label(row.label));
        box.onchange=()=>{box.checked?ids.add(row.id):ids.delete(row.id);update();};boxes.push([box,row]);
      }
      el('td',line,label(row.label));
      const card=el('td',line,row.card===null?t('an_empty'):label(row.card_text??row.card),row.card===null?'muted':'');if(row.card_path)card.title=row.card_path.join('.');
      const sim=el('td',line);el('b',sim,row.simulator===null&&!row.simulator_text?'—':label(row.simulator_text)||[row.simulator].flat().join(' × ')+' '+row.unit);
      if(label(row.note))el('small',sim,label(row.note));
      const source=el('small',sim,row.source.split('/').at(-1));source.title=row.source;
      const cell=el('td',line);
      if(row.real!==null&&row.real!==undefined)el('b',cell,label(row.real_text)||[row.real].flat().join(' × ')+' '+row.unit);
      else if(!row.path||!row.unit||row.measurable===false){el('span',cell,t('an_measure'),'caution');el('small',cell,label(row.measure));}
      else{
        const add=btn(cell,t('va_enter'),()=>{
          add.remove();hint.remove();
          const parts=row.real_parts??1,measured=v=>Number((Number(v)*(row.entry?.scale??1)).toPrecision(9)),typed=Array(parts).fill(''),form=el('div',cell,null,'annotation-real');
          const collect=()=>{
            if(typed.some(v=>v===''||!Number.isFinite(Number(v))))delete real[row.id];
            else real[row.id]={value:parts>1?typed.map(measured):measured(typed[0]),unit:row.unit,evidence:proof.value.trim()};
            update();
          };
          for(let i=0;i<parts;i++){if(i)el('span',form,'×');input(form,'',v=>{typed[i]=v;collect();},'number').step='any';}
          el('span',form,row.entry?.unit||row.unit);
          const proof=input(form,'',collect);proof.placeholder=t('va_how');proof.className='annotation-proof';
          form.querySelector('input').focus();
        });
        const hint=el('small',cell,label(row.measure));
      }
      el('span',el('td',line),t('an_state_'+row.state),'pill '+(tone[row.state]??'mute'));
    }
  }
  all.hidden=!boxes.length;
  update();
}
