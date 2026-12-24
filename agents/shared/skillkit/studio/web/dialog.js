import {t} from './i18n.js';
// `check` returns the reason an answer cannot be used; the dialog then stays open with the text in it.
function open(build,cancelled) {
  return new Promise(resolve=>{
    const box=document.createElement('dialog');box.className='ask-box';
    const form=document.createElement('form');form.method='dialog';box.append(form);
    let result=cancelled;
    const add=(tag,text,cls)=>{const node=document.createElement(tag);if(text!=null)node.textContent=text;if(cls)node.className=cls;form.append(node);return node;};
    const foot=document.createElement('div');foot.className='ask-foot';
    const error=document.createElement('p');error.className='ask-error';error.setAttribute('role','alert');error.hidden=true;
    const button=(text,cls,value,check)=>{const b=document.createElement('button');b.type='button';b.textContent=text;b.className=cls;b.onclick=()=>{
      const next=value(),message=check?.(next);
      if(message){error.textContent=message;error.hidden=false;return;}
      result=next;box.close();};foot.append(b);return b;};
    form.onsubmit=event=>{event.preventDefault();foot.lastElementChild.click();};
    build(add,button);form.append(error,foot);
    box.onclose=()=>{box.remove();resolve(result);};
    document.body.append(box);box.showModal();
    (form.querySelector('input,textarea,select')||foot.lastElementChild).focus();
  });
}
// Resolves to the text, or null when cancelled.
export const askValue=(label,value='',{choices,area,detail,action,check}={})=>open((add,button)=>{
  const id='ask-value';
  add('label',label).htmlFor=id;
  if(detail)add('p',detail,'muted');
  const input=add(choices?'select':area||String(value).includes('\n')?'textarea':'input');input.id=id;
  for(const [key,text] of choices||[]){const option=document.createElement('option');option.value=key;option.textContent=text;input.append(option);}
  input.value=value;
  if(input.select)input.select();
  button(t('cancel'),'btn',()=>null);
  button(action||t('dialog_ok'),'btn pri',()=>input.value,check);
},null);
// Resolves to {key: text}, or null when cancelled; a field with choices is a select.
export const askFields=(title,fields,{detail,action,check}={})=>open((add,button)=>{
  add('b',title);
  if(detail)add('p',detail,'muted');
  const inputs=fields.map(({key,label,value='',choices,area,suggest})=>{
    const id='ask-'+key;add('label',label).htmlFor=id;
    const input=add(choices?'select':area||String(value).includes('\n')?'textarea':'input');input.id=id;
    for(const [option,text] of choices||[]){const node=document.createElement('option');node.value=option;node.textContent=text;input.append(node);}
    input.value=value;
    // Paths that the page already shows, one click each.
    if(suggest?.length){const row=add('div',null,'ask-suggest');for(const text of suggest){const b=document.createElement('button');b.type='button';b.className='btn sm';b.textContent=text.split('/').at(-1);b.title=text;
      b.onclick=()=>{const lines=input.value.split('\n').filter(line=>line.trim());if(!lines.includes(text))input.value=[...lines,text].join('\n');};row.append(b);}}
    return [key,input];
  });
  button(t('cancel'),'btn',()=>null);
  button(action||t('dialog_ok'),'btn pri',()=>Object.fromEntries(inputs.map(([key,input])=>[key,input.value.trim()])),check);
},null);
export const askConfirm=(text,action)=>open((add,button)=>{add('p',text);button(t('cancel'),'btn',()=>false);button(action||t('dialog_ok'),'btn pri',()=>true);},false);
export const notice=text=>open((add,button)=>{add('p',text);button(t('close'),'btn pri',()=>undefined);});
