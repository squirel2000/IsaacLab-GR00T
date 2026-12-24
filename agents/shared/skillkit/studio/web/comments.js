import {t, lang} from './i18n.js';

export function commentDrawer(main, task, stage, api, openProposal){
  const element=(parent,tag,text,cls)=>{
    const n=document.createElement(tag);
    if(text!=null)n.textContent=text;
    if(cls)n.className=cls;
    parent.append(n);return n;
  };
  const button=(parent,text,fn)=>{
    const b=element(parent,'button',text,'btn sm');b.onclick=fn;return b;
  };
  const header=()=>main.querySelector('.analysis-heading,.head')||main;
  const toggle=button(header(),t('comments'),()=>setOpen(drawer.hidden));
  const drawer=element(main,'aside',null,'comment-drawer');
  const top=element(drawer,'header',t('comments'));
  button(top,'×',()=>setOpen(false));
  const anchor=element(drawer,'div',null,'comment-anchor');
  const list=element(drawer,'div',null,'comment-list');
  const compose=element(drawer,'div',null,'comment-compose');
  const kind={value:'comment'};
  const segments=element(compose,'div',null,'comment-segments');
  const segmentButtons=['comment','direction'].map(k=>button(segments,t('comment_'+k),()=>{kind.value=k;updateHint();}));
  const input=element(compose,'textarea');input.maxLength=4000;
  const hint=element(compose,'small');
  const path='/tasks/'+encodeURIComponent(task)+'/comments';
  let current=null, currentLabel=null, snapshot='', timer, hintTimer;
  const shortTime=time=>new Date(time).toLocaleString(lang==='zh'?'zh-TW':'en',{month:'short',day:'numeric',hour:'2-digit',minute:'2-digit'});
  const author=name=>name==='human'?t('commentYou'):name;
  let itemLabels={};
  const showReasons=reasons=>reasons.map(r=>t('comment_'+r.reason)+' ('+r.text+')').join(', ');
  const updateHint=()=>{
    clearTimeout(hintTimer);
    segmentButtons.forEach((b,i)=>b.setAttribute('aria-pressed',String(kind.value===['comment','direction'][i])));
    input.placeholder=t(kind.value==='direction'?'directionExample':'commentExample');
    asComment.hidden=true;send.disabled=!input.value.trim()||kind.value==='direction';
    hint.textContent=kind.value==='direction'?t('commentFilter'):'';
    if(kind.value==='direction'&&input.value.trim()){
      const text=input.value;
      hintTimer=setTimeout(async()=>{
        try{
          const result=await api(path+'/check',{text});
          if(kind.value==='direction'&&input.value===text){const held=result.reasons.length>0;send.disabled=held;asComment.hidden=!held;if(held)hint.textContent=t('commentHeld')+' '+showReasons(result.reasons)+'. '+t('commentFilter');}
        }catch(e){hint.textContent=e.message;}
      },250);
    }
  };
  input.oninput=updateHint;
  async function refresh(force=false){
    try{
      const threads=await api(path+'?stage='+encodeURIComponent(stage));
      toggle.textContent=t('comments')+' · '+threads.filter(x=>x.status!=='resolved').length;
      if(drawer.hidden||JSON.stringify([threads,itemLabels])===snapshot||(!force&&list.contains(document.activeElement)))return;
      snapshot=JSON.stringify([threads,itemLabels]);list.replaceChildren();
      if(!threads.length)element(list,'p',t('commentEmpty'));
      for(const thread of threads){
        const box=element(list,'section',null,'comment-thread');
        const meta=element(box,'div',null,'comment-meta');element(meta,'b',author(thread.author));element(meta,'span',t('comment_'+thread.kind),'pill');element(meta,'span',t('comment_'+thread.status),'pill');
        element(box,'small',shortTime(thread.time)+' · '+(thread.item_label||itemLabels[thread.item]||stage));
        element(box,'p',thread.text);
        for(const message of thread.messages){
          if(message.text){element(box,'small',author(message.author)+' · '+shortTime(message.time));element(box,'p',message.text);}else element(box,'small',t('comment_'+message.event)+' · '+author(message.author)+' · '+shortTime(message.time));
        }
        for(const id of thread.proposal_ids)button(box,id,()=>openProposal(id));
        const error=element(box,'small');
        const replyBox=element(box,'div');replyBox.hidden=true;
        const reply=element(replyBox,'textarea');reply.maxLength=4000;reply.placeholder=t('commentReply');
        button(box,t('commentReply'),()=>{replyBox.hidden=!replyBox.hidden;if(!replyBox.hidden)reply.focus();});
        button(replyBox,t('commentSend'),async()=>{
          try{await api('/comments/'+thread.id+'/reply',{text:reply.value});reply.value='';replyBox.hidden=true;error.textContent='';snapshot='';await refresh(true);}
          catch(e){error.textContent=e.message;}
        });
        button(box,t(thread.status==='resolved'?'commentReopen':'commentResolve'),async()=>{
          try{await api('/comments/'+thread.id+'/'+(thread.status==='resolved'?'reopen':'resolve'),{});snapshot='';await refresh(true);}
          catch(e){error.textContent=e.message;}
        });
      }
    }catch(e){if(!drawer.hidden)list.textContent=e.message;}
  }
  const send=button(compose,t('commentSend'),async()=>{
    try{
      await api(path,{stage_id:stage,item:current,item_label:currentLabel,kind:kind.value,text:input.value});
      input.value='';snapshot='';updateHint();await refresh();
    }catch(e){
      hint.textContent=e.reasons?showReasons(e.reasons):e.message;
      if(e.reasons){asComment.hidden=false;send.disabled=true;hint.textContent+=' · '+t('commentFilter');}
    }
  });
  const asComment=button(compose,t('commentAsComment'),()=>{kind.value='comment';updateHint();});
  updateHint();
  function setOpen(open,focus=true){
    drawer.hidden=!open;main.classList.toggle('comments-open',open);
    localStorage.setItem('studio-comments-open',String(open));
    clearInterval(timer);
    if(open){drawer.style.top=Math.max(0,document.querySelector('#rail')?.getBoundingClientRect().bottom||100)+'px';refresh();timer=setInterval(refresh,5000);if(focus)input.focus();}
    else toggle.focus();
  }
  main.addEventListener('keydown',e=>{if(e.key==='Escape'&&!drawer.hidden)setOpen(false);});
  drawer.hidden=true;
  if(localStorage.getItem('studio-comments-open')==='true')setOpen(true,false);
  refresh();
  return {anchor(item,label,labels={}){header().append(toggle);current=item;currentLabel=label||null;itemLabels=labels;refresh();anchor.replaceChildren();element(anchor,'span',stage,'pill');if(currentLabel)element(anchor,'span',currentLabel,'pill');},stop(){clearInterval(timer);clearTimeout(hintTimer);}};
}
