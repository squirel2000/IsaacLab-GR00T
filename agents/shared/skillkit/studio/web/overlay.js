import {t, lang} from './i18n.js';

// Outlines drawn over an image. Hidden layers are remembered, so a choice holds across stages and visits.
const KEY='studioOverlay';
const hidden=new Set((()=>{try{return JSON.parse(localStorage.getItem(KEY))||[];}catch{return [];}})());
const NS=['http:','','www.w3.org/2000/svg'].join('/');
const text=v=>typeof v==='object'?v[lang]:String(v);
const colour=tone=>`var(--${tone})`;
const node=(parent,tag,attrs={})=>{const n=document.createElementNS(NS,tag);for(const [k,v] of Object.entries(attrs))n.setAttribute(k,v);parent.append(n);return n;};
const html=(parent,tag,cls,content)=>{const n=document.createElement(tag);if(cls)n.className=cls;if(content!=null)n.textContent=content;parent.append(n);return n;};

function place(frame,overlay){
  const [x,y,w,h]=hidden.has('zoom')||!overlay.crop?[0,0,...overlay.size]:overlay.crop;
  frame.querySelector('svg').setAttribute('viewBox',[x,y,w,h].join(' '));
  for(const shape of frame.querySelectorAll('[data-layer]'))shape.style.display=hidden.has(shape.dataset.layer)?'none':'';
  const box=frame.getBoundingClientRect(), taken=[];
  for(const other of frame.parentElement?.querySelectorAll('.setup-image-tag')??[]){
    const r=other.getBoundingClientRect();
    taken.push({left:r.left-box.left+r.width/2,top:r.top-box.top+r.height/2,w:r.width,h:r.height});
  }
  for(const label of frame.querySelectorAll('b')){
    const u=(+label.dataset.x-x)/w, v=(+label.dataset.y-y)/h;
    label.hidden=hidden.has('labels')||hidden.has(label.dataset.of)||u<0||v<0||u>1||v>1;
    if(label.hidden||!box.width)continue;
    const bw=label.offsetWidth, bh=label.offsetHeight, clamp=(n,size,all)=>Math.min(Math.max(n,size/2+4),all-size/2-4);
    const left=clamp(u*box.width,bw,box.width);
    // On a small object the label would hide it: put it above the outline instead.
    const seen=overlay.shapes.filter(s=>s.layer===label.dataset.of&&s.style==='solid').flatMap(s=>s.points);
    const span=n=>Math.max(...seen.map(p=>p[n]))-Math.min(...seen.map(p=>p[n]));
    const small=seen.length&&(span(0)/w*box.width<bw*1.8||span(1)/h*box.height<bh*3);
    const start=small?(Math.min(...seen.map(p=>p[1]))-y)/h*box.height-bh/2-4:v*box.height;
    let top=clamp(start,bh,box.height);
    // Keep labels apart.
    for(const step of small?[0,-1,-2,1,2,3]:[0,1,-1,2,-2,3,-3]){
      const at=clamp(start+step*(bh+3),bh,box.height);
      if(!taken.some(o=>Math.abs(o.left-left)<(o.w+bw)/2+2&&Math.abs(o.top-at)<(o.h+bh)/2+2)){top=at;break;}
    }
    taken.push({left,top,w:bw,h:bh});
    label.style.left=left+'px';label.style.top=top+'px';
  }
}

export function drawOverlay(parent,overlay,src,name,failed){
  const frame=html(parent,'div','overlay-frame');
  frame.style.aspectRatio=overlay.size.join('/');
  const s=node(frame,'svg',{role:'img','aria-label':[name,...overlay.labels.map(l=>text(l.text))].join(', ')});
  const image=node(s,'image',{href:src,width:overlay.size[0],height:overlay.size[1]});
  image.addEventListener('error',()=>{frame.hidden=true;failed?.();});
  const tones=Object.fromEntries(overlay.layers.map(l=>[l.id,colour(l.tone)]));
  for(const shape of overlay.shapes){
    const attrs={points:shape.points.map(p=>p.join()).join(' '),fill:'none','data-layer':shape.layer,class:shape.style};
    for(const back of [true,false])node(s,shape.style==='open'?'polyline':'polygon',{...attrs,class:shape.style+(back?' back':''),
      stroke:back?'#0e1216':tones[shape.layer],...(shape.style==='solid'&&!back?{fill:tones[shape.layer]}:{})});
  }
  for(const l of overlay.labels){
    const label=html(frame,'b',null,text(l.text));
    label.dataset.of=l.layer;label.dataset.x=l.at[0];label.dataset.y=l.at[1];label.style.setProperty('--c',tones[l.layer]);
  }
  frame.redraw=()=>place(frame,overlay);
  place(frame,overlay);
  if(globalThis.ResizeObserver)new ResizeObserver(frame.redraw).observe(frame);
  return frame;
}

export function overlayBar(parent,overlays){
  const layers=new Map(overlays.flatMap(o=>o.layers).map(l=>[l.id,l]));
  const bar=html(parent,'div','overlay-bar');bar.setAttribute('role','group');bar.setAttribute('aria-label',t('overlayLayers'));
  const items=[...layers.values()].map(l=>[l.id,text(l.label),colour(l.tone)]);
  items.push(['labels',t('overlayLabels')]);
  if(overlays.some(o=>o.crop))items.push(['zoom',t('overlayZoom')]);
  for(const [id,name,tone] of items){
    const button=html(bar,'button');button.type='button';button.dataset.toggle=id;
    if(tone)html(button,'i').style.background=tone;
    html(button,'span',null,name);
    button.setAttribute('aria-pressed',String(!hidden.has(id)));
    button.onclick=()=>{
      hidden.has(id)?hidden.delete(id):hidden.add(id);
      try{localStorage.setItem(KEY,JSON.stringify([...hidden]));}catch{/* private window: the choice lasts for this page */}
      for(const other of document.querySelectorAll('.overlay-bar button'))other.setAttribute('aria-pressed',String(!hidden.has(other.dataset.toggle)));
      for(const frame of document.querySelectorAll('.overlay-frame'))frame.redraw?.();
    };
  }
  return bar;
}
