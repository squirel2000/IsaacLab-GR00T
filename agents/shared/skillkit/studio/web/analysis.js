import {t, lang} from './i18n.js';
import {iconPath} from './icons.js';
import {drawOverlay, overlayBar} from './overlay.js';

const value = v => v == null ? t('analysisNoData') : Array.isArray(v) ? v.map(value).join(', ') : typeof v === 'object'
  ? (v[lang] ?? JSON.stringify(v)) : String(v);
function el(parent, tag, text, cls) {
  const node = document.createElement(tag);
  if (text != null) node.textContent = value(text);
  if (cls) node.className = cls;
  parent.append(node);
  return node;
}
export function svg(parent, tag, attrs, text) {
  const node = document.createElementNS(['http:', '', 'www.w3.org/2000/svg'].join('/'), tag);
  for (const [k,v] of Object.entries(attrs)) node.setAttribute(k,v);
  if (text != null) node.textContent = value(text);
  parent.append(node);
  return node;
}
function glyph(parent, name) {
  const node=svg(parent,'svg',{viewBox:'0 0 24 24',class:'i s','aria-hidden':'true'});
  svg(node,'path',{d:iconPath[name],fill:'none',stroke:'currentColor','stroke-width':1.7,'stroke-linecap':'round','stroke-linejoin':'round'});
  return node;
}
function cardHead(parent, title, subtitle) {
  const head=el(parent,'div',null,'ch');
  const name=el(head,'h2',title);
  if(subtitle)el(head,'span',subtitle,'sub');
  return {name,actions:el(head,'div',null,'r')};
}
function fileChips(parent, files) {
  for(const file of files){
    const chip=el(parent,'span',null,'analysis-source');chip.title=file;
    glyph(chip,'file');
    const base=file.split('/').at(-1);
    el(chip,'span',files.filter(f=>f.endsWith('/'+base)).length>1?file.split('/').slice(-2).join('/'):base);
  }
}
function chart(parent, b, w, h) {
  return svg(el(parent,'div',null,'analysis-scroll'),'svg',{viewBox:`0 0 ${w} ${h}`,width:'100%',role:'img','aria-label':value(b.title)});
}
function table(parent, columns, rows, setup=false) {
  const tb=el(parent,'table',null,'tbl');
  const head=el(tb,'tr');
  columns.forEach(c=>el(head,'th',c.label,c.numeric?'numeric':''));
  rows.forEach(r=>{
    const tr=el(tb,'tr',null,r.status);
    r.values.forEach((v,i)=>{
      const cell=el(tr,'td',setup&&typeof v==='number'&&!Number.isInteger(v)?Number(v.toPrecision(5)):value(v),columns[i]?.numeric?'numeric':'');
      if(typeof v==='number')cell.title=String(v);
      if(setup&&r.warning_cells?.includes(i))cell.classList?.add('setup-warning-value');
    });
  });
}
function fold(parent, columns, rows) {
  const d=el(parent,'details');el(d,'summary',t('analysisTable'));table(d,columns,rows);
}
const renderers={
  matrix(p,b){
    const grid=el(p,'table',null,'tbl analysis-matrix');
    const head=el(grid,'tr');
    for(const name of [t(b.check_matrix?'analysisCheck':'analysisFault'),...b.columns,...(b.check_matrix?[]:[t('analysisRecoveredBy')])])el(head,'th',name);
    for(const r of b.rows){
      const line=el(grid,'tr');el(line,'td',r.label);
      for(const c of r.cells){const state=t('analysisState_'+c.state),shown=b.check_matrix?value(c.display):'';const cell=el(line,'td',b.check_matrix?(shown===state?state:state+' · '+shown):c.state==='not_run'?t('analysisState_not_run'):`${c.k}/${c.n}`,'matrix-'+c.state);if(b.check_matrix)cell.title=value(c.value);}
      if(!b.check_matrix)el(line,'td',r.note);
    }
  },
  items(p,b){
    for(const i of b.items){
      const row=el(p,'div',null,'analysis-direction');
      el(row,'b',i.title);el(row,'p',i.text);el(row,'small',t('comment_'+i.author)+' · '+t('comment_'+i.status));
    }
  },
  signatures(p,b,select){
    for(const g of b.groups){
      const row=el(p,'button',null,'analysis-item');
      el(row,'b',g.title);el(row,'small',g.seeds.map(s=>String(s.seed)+(s.success?' ✓':' ×')).join(', '));
      el(row,'small',g.root);row.setAttribute('aria-pressed',String(g.selected));row.onclick=()=>select(g.id);
    }
  },
  trace(p,b){
    const strip=el(p,'div',null,'analysis-trace');
    for(const [i,e] of b.entries.entries()){if(i)el(strip,'small','→');el(strip,'span',e.node+': '+e.outcome,e.failed?'bad':'');}
    el(p,'small',t('commentSteps')+' '+b.steps);
  },
  axes(p,b){
    el(p,'small',t('analysisAxisCaption'));
    for(const r of b.rows){
      const line=el(p,'div',null,'analysis-axis');
      el(line,'b',r.label).title=r.raw_id||value(r.label);
      const bar=el(line,'span',null,'analysis-bar');
      const mark=el(bar,'i',null,r.significant?'significant':'');
      mark.style.left=(50+Math.min(0,r.effect)*50)+'%';mark.style.width=Math.abs(r.effect)*50+'%';
      el(line,'span',r.effect.toFixed(3)+' · p '+r.p+' · '+r.terciles.join(' / '));
    }
  },
  intervals(p,b){
    if(!b.rows.length)return;
    const min=Math.max(0,Math.floor(Math.min(...b.rows.map(r=>r.lower))*10)/10);
    const pos=x=>100*(x-min)/(1-min||1);
    const ranges=seeds=>{
      if(!Array.isArray(seeds))return value(seeds);
      const result=[];
      for(const seed of [...new Set(seeds)].sort((a,b)=>a-b)){
        const last=result.at(-1);
        if(last&&last[1]+1===seed)last[1]=seed;else result.push([seed,seed]);
      }
      return result.map(([a,b])=>a===b?String(a):a+'–'+b).join(', ');
    };
    el(p,'small',t('analysisIntervalLegend'));
    const tickRow=el(p,'div',null,'analysis-interval tick-row');
    const ticks=el(tickRow,'div',null,'analysis-interval-ticks');
    for(let i=Math.round(min*10);i<=10;i++)el(ticks,'span',i*10+'%');
    for(const r of b.rows){
      const line=el(p,'div',null,'analysis-interval');
      const name=el(line,'div');el(name,'b',r.label).title=r.run_id||value(r.label);el(name,'small',ranges(r.seeds));if(r.gate===null&&r.gate_text)el(name,'small',r.gate_text);
      el(line,'b',r.k+'/'+r.n);
      const bar=el(line,'span',null,'analysis-bar');
      const interval=el(bar,'i');interval.style.left=pos(r.lower)+'%';interval.style.width=(pos(r.upper)-pos(r.lower))+'%';
      const observed=el(bar,'em',null,'interval-rate');observed.style.left=pos(r.k/r.n)+'%';
      if(r.gate!==null&&r.gate>=min){const gate=el(bar,'em',null,'interval-gate');gate.style.left=pos(r.gate)+'%';}
      el(line,'small',(r.lower*100).toFixed(1)+'%');
    }
  },
  text(p,b){
    let list;
    for(const line of value(b.text).split(/\n+/).filter(Boolean)){
      if(line.startsWith('- ')){if(!list)list=el(p,'ul');el(list,'li',line.slice(2));}
      else {list=null;el(p,'p',line,'analysis-text');}
    }
  },
  kv(p,b){if(b.tiles){const grid=el(p,'div',null,'analysis-tiles');for(const r of b.rows){const tile=el(grid,'div');el(tile,'small',r.label).title=r.raw_id||value(r.label);el(tile,'b',r.value);}return;}table(p,[{label:t('h_field')},{label:t('h_value')}],b.rows.map(r=>({values:[r.label,r.value],status:r.status})));},
  table(p,b){table(p,b.columns,b.rows);},
  image(p,b,select,url){
    if(b.media_id){
      const src=url+'/media/'+encodeURIComponent(b.media_id);
      const shown=b.overlay?drawOverlay(p,b.overlay,src,value(b.caption),()=>el(p,'p',t('setup_frame_error'))):el(p,'img');
      if(!b.overlay){shown.src=src;shown.alt=value(b.caption);}
      if(b.diagnosis_group)shown.title=b.tag;else el(p,'small',b.tag);
    }
    if(b.diagnosis_group||value(b.caption)!==value(b.title))el(p,'p',b.caption);
    if(b.episode_id!=null){const link=el(p,'a',t('commentEpisode'));link.href='?episode='+encodeURIComponent(b.episode_id)+'#episode';}
  },
  checklist(p,b){for(const r of b.items){const line=el(p,'div',null,'analysis-check');el(line,'b',r.label);el(line,'span',t('analysisState_'+r.state));if(r.note&&value(r.note)!==value(r.label))el(line,'small',r.note);}},
  flow(p,b){const strip=el(p,'div',null,'analysis-flow');for(const step of b.steps){const cell=el(strip,'div');el(cell,'b',step.label);el(cell,'p',step.detail);if(step.state)el(cell,'small',t('analysisState_'+step.state));}},
  motion_path(p,b){
    const pts=b.points.filter(v=>Number.isFinite(v.height_m));
    if(!pts.length)return el(p,'p',t('analysisNoData'));
    const max=Math.max(...pts.map(v=>Math.abs(v.height_m)),0.001);
    const s=chart(p,b,Math.max(500,pts.length*160),210);
    const coords=pts.map((v,i)=>[80+i*160,100-v.height_m/max*65]);
    for(const r of b.reference_lines){const y=100-r.height_m/max*65;svg(s,'line',{x1:25,x2:Math.max(500,pts.length*160)-25,y1:y,y2:y,stroke:'var(--line2)','stroke-dasharray':'4 3'});svg(s,'text',{x:25,y:y+17},r.label);}
    svg(s,'polyline',{points:coords.map(c=>c.join(',')).join(' '),fill:'none',stroke:'var(--accent)','stroke-width':2});
    pts.forEach((v,i)=>{const [x,y]=coords[i];svg(s,'circle',{cx:x,cy:y,r:5,fill:'var(--accent)'});svg(s,'text',{x,y:y-12,'text-anchor':'middle'},(v.height_m*100).toFixed(1)+' '+t('analysisCm'));svg(s,'text',{x,y:195,'text-anchor':'middle'},v.label);});
    fold(p,[{label:t('h_field')},{label:t('h_value')}],pts.map(v=>({values:[v.label,v.height_m]})));
  },
  distribution(p,b){
    const all=b.rows.flatMap(r=>r.values).filter(v=>Number.isFinite(v.value));
    const threshold=b.threshold.value;
    const lo=Math.min(threshold,...all.map(v=>v.value)),hi=Math.max(threshold,...all.map(v=>v.value),lo+1);
    const raw=(hi-lo)/5, power=10**Math.floor(Math.log10(raw));
    const step=[1,2,5,10].map(n=>n*power).find(n=>n>=raw);
    const min=Math.floor(lo/step)*step,max=Math.ceil(hi/step)*step;
    const x=v=>170+(v-min)/(max-min)*580;
    const s=chart(p,b,790,65+b.rows.length*46);
    b.rows.forEach((row,i)=>{
      const y=40+i*46;
      svg(s,'text',{x:155,y:y+4,'text-anchor':'end'},row.label);
      svg(s,'line',{x1:170,x2:750,y1:y,y2:y,stroke:'var(--line)'});
      row.values.filter(v=>Number.isFinite(v.value)).forEach((v,j)=>{
        const bad=b.threshold.direction==='le'?v.value<=threshold:v.value>threshold;
        const dot=svg(s,'circle',{cx:x(v.value),cy:y+(j%7-3)*2,r:v.highlight?5:3,fill:bad?'var(--fail)':'var(--accent)',stroke:v.highlight?'currentColor':'none',tabindex:0,'aria-label':v.id+': '+v.value+' '+b.unit});
        svg(dot,'title',{},v.id+': '+v.value+' '+b.unit);
      });
    });
    svg(s,'line',{x1:x(threshold),x2:x(threshold),y1:20,y2:45+b.rows.length*46,stroke:'var(--fail)','stroke-dasharray':'4 3'});
    svg(s,'text',{x:x(threshold),y:15},threshold+' '+b.unit);
    for(let tick=min;tick<=max+step/100;tick+=step)svg(s,'text',{x:x(tick),y:57+b.rows.length*46,'text-anchor':'middle'},Number(tick.toPrecision(6))+' '+b.unit);
    if(!all.length)el(p,'p',t('analysisNoData'));
    fold(p,[{label:t('h_field')},{label:t('analysisId')},{label:t('h_value')}],b.rows.flatMap(r=>r.values.map(v=>({values:[r.label,v.id,v.value]}))));
  },
  graph(p,b,select,url,selected){
    const pos=new Map(), nodes=new Map(b.nodes.map(n=>[n.id,n]));
    if(b.total_episodes!=null)el(p,'p',t('analysisEpisodes')+' '+b.total_episodes);
    const terminal=id=>nodes.get(id)?.result==='failure';
    const pitch=Math.max(135,...b.edges.filter(e=>terminal(e.dst)).map(e=>(value(e.on).length+String(e.count??'').length+2)*8+24));
    let next=b.nodes.find(n=>n.role==='start')?.id, i=0;
    while(next&&!pos.has(next)){
      pos.set(next,[70+i++*pitch,80]);
      next=b.edges.find(e=>e.src===next&&!pos.has(e.dst)&&nodes.has(e.dst)&&nodes.get(e.dst).role!=='recovery'&&!terminal(e.dst))?.dst;
    }
    for(const n of b.nodes.filter(n=>!pos.has(n.id)&&!terminal(n.id))){
      const src=b.edges.find(e=>e.dst===n.id&&pos.has(e.src));
      let x=src?pos.get(src.src)[0]:70+i++*pitch,y=215;
      while([...pos.values()].some(v=>v[0]===x&&v[1]===y))x+=pitch;
      pos.set(n.id,[x,y]);
    }
    const w=Math.max(500,...[...pos.values()].map(v=>v[0]+80));
    const buses=new Map();
    for(const e of b.edges){
      if(!pos.has(e.src)||!pos.has(e.dst))continue;
      const [x,y]=pos.get(e.src),[a,z]=pos.get(e.dst);
      if(a<x && z<=y){
        if(!buses.has(e.dst))buses.set(e.dst,[]);
        buses.get(e.dst).push(e);
      }
    }
    const exits=b.edges.filter(e=>pos.has(e.src)&&terminal(e.dst));
    const exitStart=307+buses.size*20;
    const exitRows=new Map();
    const exitCounts=new Map();
    const exitGroups=new Map();
    for(const e of exits){
      if(!exitGroups.has(e.src))exitGroups.set(e.src,[]);
      exitGroups.get(e.src).push(e);
    }
    for(const [src,group] of exitGroups){
      const x=pos.get(src)[0];
      exitCounts.set(x,(exitCounts.get(x)||0)+group.length+1);
    }
    const s=chart(p,b,w,exitStart+Math.max(0,...exitCounts.values())*18+28);
    s.classList.add('analysis-graph');
    const defs=svg(s,'defs',{});
    for(const [id,color] of [['analysisArrow','var(--ink3)'],['analysisRecoveryArrow','var(--human)']]){
      const marker=svg(defs,'marker',{id,viewBox:'0 0 8 8',refX:7,refY:4,markerWidth:7,markerHeight:7,markerUnits:'userSpaceOnUse',orient:'auto'});
      svg(marker,'path',{d:'M0 0 L8 4 L0 8 Z',fill:color});
    }
    const line=(d,e,arrow=true)=>svg(s,'path',{d,stroke:e.recovery?'var(--human)':'var(--ink3)',fill:'none',
      'stroke-width':1.2+Math.min(3,3*(e.count||0)/Math.max(1,b.total_episodes||1)),
      ...(arrow?{'marker-end':e.recovery?'url(#analysisRecoveryArrow)':'url(#analysisArrow)'}:{})});
    const caption=(x,y,txt,anchor='middle')=>svg(s,'text',{x,y,'text-anchor':anchor,class:'analysis-halo'},txt);

    for(const e of b.edges){
      if(!pos.has(e.src))continue;
      const [x,y]=pos.get(e.src);
      if(terminal(e.dst))continue;
      if(!pos.has(e.dst)||buses.get(e.dst)?.includes(e))continue;
      const [a,z]=pos.get(e.dst);
      if(y===z&&a>x){
        line(`M${x+56} ${y} H${a-56}`,e);
        caption((x+a)/2,y-28,e.on);
        if(e.count!=null)caption((x+a)/2,y+33,e.count);
      }else if(x===a&&z>y){
        line(`M${x} ${y+20} V${z-20}`,e);
        caption(x+8,(y+z)/2,e.on+(e.count==null?'':' · '+e.count),'start');
      }else{
        line(`M${x+56} ${y} H${a} V${z+20}`,e);
        caption((x+a)/2,y-8,e.on+(e.count==null?'':' · '+e.count));
      }
    }
    let bus=300;
    for(const [dst,edges] of buses){
      const [x,y]=pos.get(dst);
      const starts=edges.map(e=>pos.get(e.src)[0]-42);
      edges.forEach((e,j)=>line(`M${starts[j]} ${pos.get(e.src)[1]+20} V${bus}`,e,false));
      const count=edges.every(e=>e.count==null)?null:edges.reduce((n,e)=>n+(e.count||0),0);
      line(`M${Math.max(...starts)} ${bus} H${x} V${y+20}`,{recovery:true,count});
      caption(x+8,bus-6,[...new Set(edges.map(e=>e.on))].join(', ')+(count==null?'':' · '+count),'start');
      bus+=20;
    }
    for(const [src,group] of exitGroups){
      const x=pos.get(src)[0];
      let row=exitRows.get(x)||0;
      caption(x,exitStart+row++*18+12,nodes.get(src).label);
      for(const e of group){
        const badge=caption(x,exitStart+row++*18+12,e.on+(e.count==null?'':' '+e.count));
        svg(badge,'title',{},e.src+' → '+e.dst);
        badge.setAttribute('role','button');badge.setAttribute('tabindex',0);badge.onclick=()=>select(e.dst);
        badge.onkeydown=event=>{if(event.key==='Enter'||event.key===' '){event.preventDefault();select(e.dst);}};
      }
      exitRows.set(x,row);
    }
    for(const n of b.nodes.filter(n=>pos.has(n.id))){
      const [x,y]=pos.get(n.id);
      const g=svg(s,'g',{role:'button',tabindex:0,'aria-label':value(n.label),'aria-pressed':n.id===selected});
      svg(g,'rect',{x:x-56,y:y-20,width:112,height:40,rx:9,
        fill:n.id===selected?'var(--accent-soft)':n.role==='recovery'?'var(--human-soft)':n.role==='end'?'var(--pass-soft)':'var(--raised)',
        stroke:n.id===selected?'var(--accent)':n.role==='recovery'?'var(--human)':n.role==='end'?'var(--pass)':'var(--line2)'});
      svg(g,'text',{x,y:y+5,'text-anchor':'middle'},n.label);
      g.onclick=()=>select(n.id);g.onkeydown=e=>{if(e.key==='Enter'||e.key===' '){e.preventDefault();select(n.id);}};
    }
    fold(p,[{label:t('analysisFrom')},{label:t('analysisOutcome')},{label:t('analysisTo')},{label:t('analysisCount')}],b.edges.map(e=>({values:[e.src,e.on,e.dst,e.count]})));
  }
};
export function renderAnalysis(parent, view, select, url, status, stageTitle, gate){
  parent.replaceChildren();
  const head=el(parent,'header',null,'analysis-heading');
  const heading=el(head,'div',null,'analysis-heading-content');
  const titleRow=el(heading,'div',null,'analysis-title-row');
  const viewTitle=value(view.title);
  const normalize=text=>text.trim().toLowerCase();
  const number=/^S\d+$/.test(view.stage_id)?view.stage_id+' ':'';
  el(titleRow,'h1',stageTitle?number+(normalize(stageTitle)===normalize(viewTitle)?stageTitle:stageTitle+t('colon')+viewTitle):view.title);
  if(gate)el(heading,'p',gate);
  if(status)el(titleRow,'span',t(({passed:'pass',failed:'fail',needs_human:'human',in_progress:'run',running:'run',locked:'locked'})[status]||'none'),'pill mute');
  if(view.summary)el(parent,'p',view.summary);
  const sources=el(parent,'div',null,'analysis-sources');
  const files=[...new Set(view.blocks.flatMap(b=>b.source.map(s=>s.file)))];
  fileChips(sources,files);
  const showList=view.items.length>1&&!view.blocks.some(b=>b.type==='graph');
  const grid=el(parent,'div',null,showList?'analysis-grid':'');
  if(showList){
    const list=el(grid,'aside',null,'card analysis-list');
    for(const group of new Set(view.items.map(i=>i.group))){
      if(group)el(list,'h3',view.items.find(i=>i.group===group)?.group_label||group).title=group;
      for(const item of view.items.filter(i=>i.group===group)){
        const button=el(list,'button',null,'analysis-item');
        button.title=item.raw_id||value(item.label);
        el(button,'b',item.label);
        if(item.status)el(button,'small',item.status,'pill');
        if(item.note)el(button,'small',item.note);
        button.setAttribute('aria-pressed',String(item.id===view.selected));button.onclick=()=>select(item.id);
      }
    }
  }
  const content=el(grid,'div',null,'analysis-blocks');
  const drawn=view.blocks.filter(b=>b.type==='image'&&b.media_id&&b.overlay);
  const compact=b=>b?.type==='image'?'image':b?.compact?'compact':null;
  let paired=false;
  let seedGroup, seedBody;
  for(const [i,b] of view.blocks.entries()){
    if(b.type==='signatures'&&showList)continue;
    if(b===drawn[0])overlayBar(content,drawn.map(d=>d.overlay));
    // An unpaired recorded image keeps its column: full width only enlarges its pixels.
    const half=compact(b)&&(paired||(b.type==='image'&&b.media_id)||compact(b)===compact(view.blocks[i+1]));
    paired=half&&!paired;
    if(b.diagnosis_group&&b.diagnosis_group!==seedGroup){
      seedGroup=b.diagnosis_group;
      const seedCard=el(content,b.collapsed_seed?'details':'section',null,'card diagnosis-seed');
      el(seedCard,b.collapsed_seed?'summary':'h2',b.seed_title||b.title);
      seedBody=el(seedCard,'div',null,'diagnosis-seed-body');
    }
    const framed=!b.diagnosis_group&&!b.collapsed;
    const box=el(b.diagnosis_group?seedBody:content,'section',null,(b.diagnosis_group?'':framed?'card framed ':'card ')+'analysis-card analysis-type-'+b.type+(half?' analysis-compact':''));
    const state=b.status==='not_run'?t('analysisState_not_run'):b.status==='no_data'?t('analysisNoData'):null;
    let body;
    if(framed){
      const {actions}=cardHead(box,b.title,b.audience==='auditor'?t('analysisAuditor'):null);
      if(state)el(actions,'span',state,'pill mute');
      body=el(box,'div',null,'body');
    }else{
      body=b.collapsed?el(box,'details'):box;
      if(!(b.diagnosis_group&&['image','trace'].includes(b.type)))el(body,b.collapsed?'summary':'h2',b.title);
      if(state)el(body,'small',state);
      if(b.audience==='auditor')el(body,'small',t('analysisAuditor'));
    }
    renderers[b.type](body,b,select,url,view.selected);
    if(b.note)el(body,'p',b.note);
  }
}

const setupTone = tone => ({neutral:'--ink3',accent:'--accent',info:'--accent',warning:'--human',pass:'--pass',fail:'--fail',phase1:'--ph1',phase2:'--ph2',phase3:'--ph3',phase4:'--ph4',phase5:'--ph5'})[tone]||'--ink3';
function color(tone){return 'var('+setupTone(tone)+')';}
const textWidth=text=>[...value(text)].reduce((n,c)=>n+(c.charCodeAt(0)>255?12.5:6.7),0);
function responsive(parent, minimum, draw) {
  const surface=el(parent,'div',null,'setup-drawing-surface');
  const paint=()=>{surface.replaceChildren();draw(surface,Math.max(minimum,surface.clientWidth||minimum));};
  paint();
  if(typeof ResizeObserver!=='undefined'){
    let width=surface.clientWidth;
    const observer=new ResizeObserver(()=>{if(!surface.isConnected){observer.disconnect();return;}if(surface.clientWidth!==width){width=surface.clientWidth;paint();}});
    observer.observe(surface);
  }
}
Object.assign(renderers,{
  drawing(p,b){
    responsive(p,440,(surface,w)=>{
      const [[xmin,xmax],[ymin,ymax]]=b.bounds;
      const pad=10, footer=b.scale_bar?22:0;
      const scale=Math.min((w-2*pad)/(xmax-xmin),(b.height||430)/(ymax-ymin));
      const plotH=(ymax-ymin)*scale, h=plotH+2*pad+footer;
      const left=(w-(xmax-xmin)*scale)/2;
      const x=v=>left+(v-xmin)*scale, y=v=>pad+(ymax-v)*scale;
      const s=svg(surface,'svg',{viewBox:`0 0 ${w} ${h}`,width:'100%',role:'img','aria-label':value(b.title),class:'setup-figure'});
      const plot=svg(s,'svg',{x:0,y:pad,width:w,height:plotH,viewBox:`0 ${pad} ${w} ${plotH}`,overflow:'hidden'});
      for(const a of b.shapes){
        const c=color(a.tone), pts=a.points;
        const paint={stroke:a.stroke===false?'none':c,fill:a.opaque?'var(--raised)':a.tint===0?'none':c,'fill-opacity':a.opaque?1:a.tint??.1,'stroke-width':a.weight??1.75,'stroke-dasharray':a.dashed?'5 4':'none','stroke-linejoin':'round','stroke-linecap':'round'};
        const parent=a.kind==='marker'||a.arrow?s:plot;
        let node;
        if(a.kind==='rect'){
          const [u,v]=pts[0],[q,r]=pts[1];
          node=svg(parent,'rect',{x:x(Math.min(u,q)),y:y(Math.max(v,r)),width:Math.abs(u-q)*scale,height:Math.abs(v-r)*scale,rx:(a.radius||0)*scale,...paint});
        }else if(a.kind==='polygon'||a.kind==='line'){
          node=svg(parent,a.kind==='polygon'?'polygon':'polyline',{points:pts.map(([u,v])=>x(u)+','+y(v)).join(' '),...paint,...(a.kind==='line'?{fill:'none'}:{})});
          if(a.arrow){
            const [u,v]=pts.at(-1),[q,r]=pts.at(-2);
            const dx=x(u)-x(q),dy=y(v)-y(r),len=Math.hypot(dx,dy)||1,m=dx/len,n=dy/len;
            svg(s,'path',{d:`M${x(u)+4*m} ${y(v)+4*n} L${x(u)-9*m+6*n} ${y(v)-9*n-6*m} L${x(u)-9*m-6*n} ${y(v)-9*n+6*m} Z`,fill:c});
          }
        }else if(a.kind==='marker'){
          const [u,v]=pts[0];
          if(a.facing==='right')node=svg(s,'path',{d:`M${x(u)-7} ${y(v)-8} L${x(u)+9} ${y(v)} L${x(u)-7} ${y(v)+8} Z`,fill:c});
          else{
            node=svg(s,'circle',{cx:x(u),cy:y(v),r:a.ring?a.ring_size||12:7,fill:a.ring?a.ring==='open'?'none':'var(--panel)':c,stroke:a.ring?c:'none','stroke-width':a.ring==='open'?3:2});
            if(a.ring==='open')svg(s,'circle',{cx:x(u),cy:y(v),r:3.5,fill:c});
          }
        }else if(a.kind==='points')for(const [u,v] of pts)svg(plot,'circle',{cx:x(u),cy:y(v),r:2.2,fill:c,opacity:.55});
        if(node&&(a.label||a.hint))svg(node,'title',{},a.hint||a.label);
      }
      for(const a of b.shapes)if(a.anchor&&a.label){
        const lines=[a.label,a.detail].filter(Boolean);
        const align=a.align||'start', size=Math.max(...lines.map(textWidth));
        let tx=x(a.anchor[0])+(a.dx||0);
        const start=align==='middle'?tx-size/2:align==='end'?tx-size:tx;
        tx+=Math.max(0,4-start)-Math.max(0,start+size-w+4);
        lines.forEach((line,i)=>svg(s,'text',{x:tx,y:y(a.anchor[1])+(a.dy||0)+i*17,'text-anchor':align,
          class:'setup-label'+((a.strong==='detail'?i===1:a.strong&&i===0)?' strong':''),style:'fill:'+(a.quiet?'var(--ink2)':a.strong?'var(--ink)':color(a.tone))},line));
      }
      if(b.scale_bar){
        svg(s,'path',{d:`M${left+14} ${h-10} h32 M${left+14} ${h-10} v-32`,stroke:'var(--ink3)','stroke-width':1.5,fill:'none'});
        svg(s,'text',{x:left+51,y:h-6,class:'setup-axis'},'+'+b.axes[0]);svg(s,'text',{x:left+6,y:h-48,class:'setup-axis'},'+'+b.axes[1]);
        const len=b.scale_bar*scale, right=left+(xmax-xmin)*scale-14;
        svg(s,'path',{d:`M${right-len} ${h-10} h${len}`,stroke:'var(--ink2)','stroke-width':2});
        svg(s,'text',{x:right-len/2,y:h-16,'text-anchor':'middle',class:'setup-axis'},b.unit==='m'&&b.scale_bar<1?Math.round(b.scale_bar*1000)+' mm':b.scale_bar+' '+b.unit);
      }
    });
  },
  ranges(p,b){
    const grid=el(p,'div',null,'setup-range-grid');
    for(const group of new Set(b.rows.map(r=>r.group))){
      const box=el(grid,'div');el(box,'h3',b.rows.find(r=>r.group===group)?.group_label||group);
      for(const r of b.rows.filter(r=>r.group===group)){
        const row=el(box,'div',null,'setup-range');
        el(row,'code',r.label);const bar=el(row,'span',null,'setup-range-bar');
        const fmt=v=>v==null?'—':v.toFixed(0);
        const known=r.used_lower!=null&&r.used_upper!=null;
        const beyond=known&&Math.max(r.lower-r.used_lower,r.used_upper-r.upper)>=.5;
        if(known){
          const pos=n=>Math.max(0,Math.min(100,(n-r.lower)/(r.upper-r.lower||1)*100));
          const mark=el(bar,'i');mark.style.left=pos(r.used_lower)+'%';mark.style.width=Math.max(1,pos(r.used_upper)-pos(r.used_lower))+'%';
          for(const side of ['lower','upper'])if(r.near.includes(side)||(side==='lower'?r.used_lower<r.lower:r.used_upper>r.upper)){
            const tick=el(bar,'em',null,beyond?'beyond':'');tick.style[side==='lower'?'left':'right']='0';
          }
        }
        const used=el(row,'span',fmt(r.used_lower)+' … '+fmt(r.used_upper)+b.unit,beyond?'beyond':known&&(r.near.length||r.used_lower<r.lower||r.used_upper>r.upper)?'near':'');
        if(known)used.title=r.used_lower.toFixed(2)+' … '+r.used_upper.toFixed(2)+b.unit;
        el(row,'small','['+fmt(r.lower)+', '+fmt(r.upper)+']');
      }
    }
  },
  timeline(p,b){
    const raw=b.end/6, power=10**Math.floor(Math.log10(raw));
    const step=[1,2,5,10].map(n=>n*power).find(n=>n>=raw-1e-9), end=Math.ceil(b.end/step-1e-9)*step;
    responsive(p,560,(surface,w)=>{
      const gutter=Math.min(150,24+Math.max(...b.lanes.map(l=>textWidth(l.label)))), right=34;
      const top=b.reference_lines.length?26:8, pitch=b.deadlines?31:44, h=top+b.lanes.length*pitch+26;
      const x=v=>gutter+v/end*(w-gutter-right);
      const s=svg(surface,'svg',{viewBox:`0 0 ${w} ${h}`,width:'100%',role:'img','aria-label':value(b.title),class:'setup-figure'});
      const text=(tx,ty,label,attrs={})=>svg(s,'text',{x:tx,y:ty,class:'setup-label',...attrs},label);
      const time=v=>Number(v.toFixed(2))+' '+b.unit;
      b.lanes.forEach((lane,i)=>{
        const y=top+i*pitch;
        text(gutter-12,y+17,lane.label,{'text-anchor':'end',style:'fill:var(--ink)'});
        svg(s,'path',{d:`M${x(0)} ${y+13} H${x(end)}`,stroke:'var(--line)','stroke-width':2});
        for(const seg of lane.segments){
          const width=x(seg.end)-x(seg.start);
          const bar=svg(s,'rect',{x:x(seg.start),y:y+1,width:Math.max(2,width-(b.deadlines?0:2)),height:24,rx:3,fill:color(seg.tone),'fill-opacity':b.deadlines?.45:1});
          svg(bar,'title',{},value(seg.label)+' · '+time(seg.start)+' – '+time(seg.end)+(seg.condition?' · '+value(seg.condition):''));
          const length=Number((seg.end-seg.start).toFixed(2));
          if(b.deadlines){
            svg(s,'path',{d:`M${x(seg.end)} ${y-2} v30`,stroke:color(seg.tone),'stroke-width':3});
            const note=t('setup_by')+' '+time(seg.end), fits=x(seg.end)+9+textWidth(note)<w-4;
            text(fits?x(seg.end)+9:x(seg.start)-9,y+17,note,{'text-anchor':fits?'start':'end'});
          }else if(width>textWidth(length)+10)text(x(seg.start)+width/2-1,y+17.5,length,{'text-anchor':'middle',class:'setup-bar-value'});
        }
        lane.points.forEach((pt,j)=>{
          const over=pt.tone==='warning'||pt.tone==='fail';
          const dot=svg(s,'circle',{cx:x(pt.time),cy:y+13+(j*37)%19-9,r:over?3.5:2.4,fill:over?'var(--fail)':'var(--ink2)',opacity:over?1:.5});
          svg(dot,'title',{},pt.label);
          if(over)text(x(pt.time),y-5,time(pt.time),{'text-anchor':'middle',style:'fill:var(--fail)'});
        });
        for(const pt of lane.markers){const mark=svg(s,'path',{d:`M${x(pt.time)} ${y-2} v30`,stroke:color(pt.tone),'stroke-width':3});svg(mark,'title',{},value(pt.label)+' '+time(pt.time));}
        if(lane.note&&lane.segments.length){
          const at=x(lane.segments.at(-1).end), size=textWidth(lane.note)+12;
          const crossed=at+size>w||b.reference_lines.some(ref=>x(ref.time)>=at&&x(ref.time)<=at+size);
          text(crossed?at:at+8,crossed?y+40:y+17,lane.note,crossed?{'text-anchor':'end'}:{});
        }
      });
      for(const ref of b.reference_lines){
        svg(s,'path',{d:`M${x(ref.time)} 16 V${h-24}`,stroke:'var(--fail)','stroke-width':1.5,'stroke-dasharray':'5 4'});
        const label=value(ref.label)+' '+time(ref.time), fits=x(ref.time)+6+textWidth(label)<w;
        text(x(ref.time)+(fits?6:-6),13,label,{'text-anchor':fits?'start':'end',style:'fill:var(--fail)'});
      }
      for(let i=0;i*step<=end+step/100;i++)svg(s,'text',{x:x(i*step),y:h-6,'text-anchor':'middle',class:'setup-axis'},Number((i*step).toPrecision(6))+((i+1)*step>end+step/100?' '+b.unit:''));
    });
  },
  media_cards(p,b,select,url){
    const flow=b.layout==='flow';
    const drawn=b.cards.filter(c=>c.media_id&&c.overlay).map(c=>c.overlay);
    if(drawn.length)overlayBar(p,drawn);
    const grid=el(p,'div',null,flow?'setup-flow-grid':b.group&&b.cards.length<2?'':'setup-media-grid');
    for(const c of b.cards){
      const box=el(grid,'article',null,flow?'setup-flow-card':'setup-shot');
      const frame=el(box,'div',null,'setup-media-frame');
      const failed=()=>el(frame,'div',t('setup_frame_error'),'setup-frame-empty');
      if(c.media_id&&c.overlay)drawOverlay(frame,c.overlay,url+'/media/'+encodeURIComponent(c.media_id),value(c.title),failed);
      else if(c.media_id){
        const img=el(frame,'img');img.src=url+'/media/'+encodeURIComponent(c.media_id);img.alt=value(c.title);
        img.onerror=()=>{img.hidden=true;failed();};
      }else el(frame,'div',c.caption,'setup-frame-empty');
      const tag=el(frame,'span',null,'setup-image-tag');glyph(tag,'camera');el(tag,'span',c.tag);
      const info=el(box,'div',null,'setup-shot-text');
      const name=el(info,'h3',null);if(c.tone)el(name,'i').style.background=color(c.tone);el(name,'span',c.title);
      if(c.timing)el(info,'small',c.timing);
      if(c.media_id&&c.caption)el(info,'p',c.caption);
      if(flow&&c.lines.length){const list=el(info,'ol');for(const line of c.lines)el(list,'li',line);}
      if(c.rows.length){
        const kv=el(info,'div',null,flow?'setup-flow-condition':'setup-kv');
        for(const r of c.rows){el(kv,'small',r.label);const cell=el(kv,'p',typeof r.value==='number'?Number(r.value.toPrecision(5)):r.value??t('analysisNoData'));if(r.detail||typeof r.value==='number')cell.title=r.detail||String(r.value);}
      }
      if(!flow&&c.lines.length){const list=el(info,'ol');for(const line of c.lines)el(list,'li',line);}
      if(c.pending)el(info,'span',t('setup_confirm'),'pill human');
    }
  },
  findings(p,b){
    const row=(parent,item)=>{
      const box=el(parent,'div',null,'setup-finding'+(item.severe?' severe':item.manual?' manual':''));
      glyph(box,item.manual?'eye':'alert');
      const text=el(box,'span');el(text,'b',item.title);if(value(item.text))el(text,'p',item.text);if(item.tag)el(text,'code',item.tag);
    };
    const open=b.items.filter(item=>!item.manual), manual=b.items.filter(item=>item.manual);
    const grid=el(p,'div',null,'setup-findings-grid');
    for(const item of open)row(grid,item);
    if(manual.length){
      const fold=el(p,'details',null,'setup-manual');el(fold,'summary',t('setup_manual')+' ('+manual.length+')');
      const more=el(fold,'div',null,'setup-findings-grid');for(const item of manual)row(more,item);
    }
  },
  check(p,b,select,files){
    if(value(b.readout.text)){const line=el(p,'div',null,'setup-readout '+b.readout.tone);glyph(line,b.readout.tone==='warning'?'alert':'eye');el(line,'span',b.readout.text);}
    const fold=el(p,'details',null,'setup-how');el(fold,'summary',t('setup_how'));
    const kv=el(fold,'div',null,'setup-kv');
    for(const [key,v] of [['s1_method',b.method],['s1_pass_if',b.pass_if],['setup_learned',b.learned_from],['setup_sources',files.map(f=>f.split('/').at(-1)).join(', ')]]){el(kv,'small',t(key));el(kv,'p',v).title=key==='setup_sources'?files.join('\n'):'';}
  }
});
export function renderSetup(parent,view,select,url,sources){
  parent.replaceChildren();
  if(sources){sources.replaceChildren();fileChips(sources,[...new Set(view.blocks.flatMap(b=>b.source.map(s=>s.file)))].filter(f=>!/\.(npz|mp4|jpg|png)$/.test(f)));}
  const grid=el(parent,'div',null,'analysis-blocks setup-blocks');
  const fileList=blocks=>[...new Set(blocks.flatMap(b=>b.source.map(s=>s.file)))];
  const draw=(body,b)=>{
    if(b.setup_findings)renderers.findings(body,b);
    else if(b.type==='table')table(body,b.columns,b.rows,true);
    else renderers[b.type](body,b,select,url);
    if(b.note&&value(b.note))el(body,'p',b.note,'setup-note');
  };
  for(const b of view.blocks){
    if(b.type!=='check'&&b.group)continue;
    const box=el(grid,'section',null,'card framed analysis-card setup-block'+(b.compact?' analysis-compact':''));
    const figures=b.type==='check'?view.blocks.filter(f=>f.group===b.check_id):[b];
    const {name,actions}=cardHead(box,b.title,b.subtitle);
    name.title=[b.check_id,...fileList([b,...figures])].filter(Boolean).join('\n');
    if(b.type!=='check'){
      if(b.setup_findings){const n=b.items.filter(i=>!i.manual&&i.tag).length;if(n)el(actions,'span',n,'pill human');}
      draw(el(box,'div',null,b.setup_findings||b.layout==='flow'?'body flush':'body'),b);
      continue;
    }
    el(actions,'span',t(b.state==='n/a'?'s1_na':'analysisState_'+b.state),'pill '+(b.state==='passed'?'pass':b.state==='failed'?'fail':'mute'));
    const button=el(actions,'button',t('setup_inputs'),'btn sm');button.onclick=()=>select(b.check_id);
    const body=el(box,'div',null,'body');
    const pair=figures.some(f=>f.type==='table')&&figures.some(f=>f.type==='media_cards'&&f.cards.length<2);
    const area=pair?el(body,'div',null,'setup-pair'):body;
    for(const f of figures)draw(el(area,'div',null,'setup-part'),f);
    renderers.check(body,b,select,fileList([b,...figures]));
  }
}
