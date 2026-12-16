'use strict';
const $=id=>document.getElementById(id);
let token=sessionStorage.getItem('vaks') || '';
if (/^#[\w-]{40,55}$/.test(location.hash)) {
  token=location.hash.slice(1);
  sessionStorage.setItem('vaks',token);
  history.replaceState(null,'','/');
}
async function api(op,data={}){
  if(!token)throw Error('请从本机启动入口重新打开补记页。');
  let res;
  try{
    res=await fetch('/api/'+op,{method:'POST',credentials:'omit',headers:{'Content-Type':'application/json','X-Vaks-Key':token},body:JSON.stringify(data)});
  }catch{throw Error('本机服务连接中断，请检查服务是否仍在运行。')}
  const body=await res.json();
  if(!res.ok||body.error)throw Error(body.error||'请求未完成');
  return body;
}
function el(tag,text){
  const node=document.createElement(tag);
  node.textContent=text;
  return node;
}
let timer;
function say(text){
  clearTimeout(timer);
  $('notice').textContent=text;
  $('notice').hidden=false;
  timer=setTimeout(()=>$('notice').hidden=true,5000);
}
let files=[],items=[],current=null,version=0,revision=0,previewId=null,saving=false;
function reset(){
  version++;
  current=null;
  $('result').hidden=true;
  $('resultStatus').textContent='';
  $('search').disabled=!$('file').value;
}
function choose(){
  reset();
  const f=files.find(x=>x.doc_id===$('file').value);
  $('fileInfo').textContent=f?f.path+' · 正文第 '+f.first+'–'+f.last+' 行':'没有匹配文件';
  Object.assign($('start'),{min:f?.first||1,max:f?.last||'',value:f?.first||''});
}
function filter(){
  const old=$('file').value;
  const term=$('filter').value.trim().toLowerCase();
  const options=files.filter(f=>f.path.toLowerCase().includes(term));
  $('file').replaceChildren(...options.map(f=>new Option(f.path,f.doc_id,false,f.doc_id===old)));
  choose();
}
$('filter').oninput=filter;
$('file').onchange=choose;
$('needle').oninput=$('start').oninput=reset;
$('question').oninput=()=>{
  reset();
  $('success').hidden=true;
  if(items.length)say('原问题已修改，本次清单已清空。');
  items=[];
  render();
};
const range=h=>h.start===h.end?'第 '+h.start+' 行':'第 '+h.start+'–'+h.end+' 行';
function highlight(){
  const a=+$('from').value,b=+$('to').value;
  for(const row of $('lines').children){
    const n=+row.dataset.line;
    row.classList.toggle('selected',n>=a&&n<=b);
  }
}
$('from').oninput=$('to').oninput=highlight;
function paint(h,box,interactive=false){
  box.replaceChildren();
  h.text.split('\n').slice(0,h.end-h.start+1).forEach((line,i)=>{
    const n=h.start+i;
    const row=el('div',''),num=el(interactive?'button':'small',n);
    row.dataset.line=n;
    if(interactive){
      num.setAttribute('aria-label','选第 '+n+' 行');
      num.onclick=()=>{
        $('from').value=$('to').value=n;
        highlight();
      };
    }
    row.append(num,el('span',line));
    box.append(row);
  });
}
async function locate(start){
  const question=$('question').value.trim();
  if(!question){$('question').focus();say('请先填写原问题。');return}
  reset();
  const id=version;
  const needle=$('needle').value.trim();
  $('search').disabled=true;
  $('resultStatus').textContent='正在查找…';
  try{
    const h=await api('search',{question,doc_id:$('file').value,start,needle});
    if(version!==id)return;
    current=h;
    $('resultStatus').textContent=h.path+' · '+range(h)+(h.match?' · 命中第 '+h.match+' 行':'');
    paint(h,$('lines'),true);
    for(const k of ['from','to']){
      Object.assign($(k),{min:h.start,max:h.end,value:h.match??(k==='from'?h.start:h.end)});
    }
    highlight();
    const next=(h.match??h.end)+1;
    $('next').textContent=needle?'下一处':'下一段';
    $('next').disabled=next>h.last;
    $('next').onclick=()=>{$('start').value=next;locate(next)};
    $('result').hidden=false;
    const line=$('lines').querySelector('.selected');
    $('lines').scrollTop=line?line.offsetTop-$('lines').clientHeight/3:0;
  }catch(e){if(version===id)$('resultStatus').textContent=e.message}
  finally{if(version===id)$('search').disabled=false}
}
$('locator').onsubmit=e=>{e.preventDefault();locate(+$('start').value||+$('start').min)};
function render(){
  revision++;
  previewId=null;
  $('preview').disabled=!items.length;
  $('add').disabled=items.length>=16;
  $('count').textContent=items.length+' / 16';
  $('empty').hidden=items.length>0;
  $('list').replaceChildren();
  items.forEach(({path,source},i)=>{
    const block=el('article',''),bar=el('div',''),remove=el('button','移除');
    bar.className='bar';
    remove.onclick=()=>{items.splice(i,1);render()};
    bar.append(el('strong',range(source)),remove);
    block.append(el('p',path),bar);
    $('list').append(block);
  });
}
$('selection').onsubmit=e=>{
  e.preventDefault();
  if(!current||items.length>=16)return;
  const {packet_id,ref,path}=current,start=+$('from').value,end=+$('to').value;
  if(start>end)return say('结束行不能早于起始行。');
  if(!current.text.split('\n').slice(start-current.start,end-current.start+1).join('\n').trim())return say('请选择有文字的行。');
  if(items.some(x=>x.path===path&&x.source.start===start&&x.source.end===end))return say('清单中已有这一段。');
  items.push({path,source:{packet_id,ref,start,end}});
  render();
  say('已加入 '+range({start,end})+'，清单共 '+items.length+' 段，尚未保存。');
};
$('preview').onclick=async()=>{
  const id=revision;
  $('preview').disabled=true;
  try{
    const p=await api('preview',{sources:items.map(x=>x.source)});
    if(id!==revision)return;
    if(!p.packet_id||!p.hits.length||p.question.trim()!==$('question').value.trim())throw Error('无法核对原问题或出处，请重新查找。');
    $('original').textContent=p.question;
    $('hits').replaceChildren();
    for(const hit of p.hits){
      const box=el('div','');
      box.className='lines';
      paint(hit,box);
      $('hits').append(el('h3',hit.path+' · '+range(hit)),box);
    }
    previewId=p.packet_id;
    $('notice').hidden=true;
    $('error').textContent='';
    $('review').showModal();
    $('review').scrollTop=0;
  }catch(e){if(id===revision)say(e.message)}
  finally{if(id===revision)$('preview').disabled=false}
};
$('back').onclick=()=>$('review').close();
$('review').oncancel=e=>{if(saving)e.preventDefault()};
$('review').onclose=()=>{previewId=null};
$('confirm').onclick=async()=>{
  if(!previewId||saving||!$('review').open)return;
  saving=$('confirm').disabled=$('back').disabled=true;
  try{
    const p=await api('mark',{packet_id:previewId,confirmed:true});
    if(!p.saved)throw Error('未能确认保存结果，请在主程序核对。');
    $('review').close();
    items=[];
    render();
    reset();
    $('success').hidden=false;
    $('success').scrollIntoView({block:'center'});
  }catch(e){$('error').textContent=e.message}
  finally{saving=$('confirm').disabled=$('back').disabled=false}
};
$('quit').onclick=async()=>{
  if(items.length&&!window.confirm('清单尚未保存，确定退出吗？'))return;
  $('quit').disabled=true;
  try{
    await api('quit');
    sessionStorage.removeItem('vaks');
    token='';
    $('notice').hidden=true;
    $('space').textContent='已退出';
    document.querySelector('main').replaceChildren(el('h1','已退出补记页，可以关闭此窗口。'));
  }catch(e){say(e.message);$('quit').disabled=false}
};
api('health').then(data=>{
  files=data.files;
  $('space').textContent=data.space+' · 本机 '+files.length+' 篇';
  filter();
}).catch(e=>{$('space').textContent='未连接';$('resultStatus').textContent=e.message});
