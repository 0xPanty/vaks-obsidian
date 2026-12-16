'use strict';
const $=id=>document.getElementById(id);
const routes=['search','marks','history'];
let token=sessionStorage.getItem('vaks') || '';
if (/^#[\w-]{40,55}$/.test(location.hash)) {
  token=location.hash.slice(1);
  sessionStorage.setItem('vaks',token);
  history.replaceState(null,'','/');
}
const roles={original:'原件线索',decision:'决定',transcript:'机器转录',note:'笔记',user:'自述',notice:'通知',work:'工作记录',review:'核对记录',index:'索引',archive:'归档',summary:'整理',draft:'草稿'};
const statuses={pending:'待核',confirmed:'已确认',retracted:'已撤回',unknown:'暂无记录',conflict:'有冲突'};
const caution={possible_limit:'有待核项',possible_supersession:'留意版本',self_report:'本人自述',transcription:'需回听',draft:'草稿或建议',dates_uncertain:'日期待核',expired:'已过期',retracted:'已撤回',superseded:'旧版',scheduled:'未生效'};
const memoryLabels={off:'未使用标记',unmatched:'没有匹配标记',suggested:'有相似位置待核',applied:'已参考标记'};
let info, timeout, searchCount=0, timelineCount=0, events=[], busy=false;
function el(tag,cls,...children){
  const node=document.createElement(tag);
  if(cls)node.className=cls;
  node.append(...children.filter(s=>s!==undefined&&s!==null));
  return node;
}
const row=(...v)=>el('div','row',...v);
const small=t=>el('p','meta',t);
const hint=(t,w=false)=>el('div','hint'+(w?' warn':''),t);
const chip=(t,c='')=>el('span','chip '+c,t);
const heading=(t,r)=>el('div','sectionhead',el('h2','',t),r);
const empty=t=>el('p','empty panel',t);
const dateText=d=>new Date(d).toLocaleString('zh-CN',{timeZone:'Asia/Shanghai',year:'numeric',month:'numeric',day:'numeric',hour:'2-digit',minute:'2-digit',hour12:false});
const dayNow=()=>new Date().toLocaleDateString('sv-SE',{timeZone:'Asia/Shanghai'});
function msg(text,bad=false){
  const d=bad&&$('dialog').open,n=$(d?'dStatus':'status');
  n.textContent=text;n.hidden=false;
  if(!d){
    n.className=bad?'error':'';
    clearTimeout(timeout);timeout=setTimeout(()=>n.hidden=true,bad?7500:4300);
  }
}
async function act(fn,b){
  if(b)b.disabled=true;
  $('dStatus').hidden=true;
  try{return await fn()}catch(e){msg(e.message||'操作未完成',true)}
  finally{if(b)b.disabled=false}
}
function button(text,fn,cls=''){
  const b=el('button',cls,text); b.type='button';
  b.addEventListener('click',()=>act(fn,b));return b;
}
function input(kind='text',value='',placeholder=''){
  const n=el('input');n.type=kind;n.value=value;n.placeholder=placeholder;
  return n;
}
function select(obj){
  const n=el('select');
  Object.entries(obj).forEach(([v,k])=>n.add(new Option(k,v)));
  return n;
}
const labelled=(name,n,cls='')=>el('label',cls,name,n);
function modal(title,...nodes){
  $('dTitle').textContent=title;$('detail').replaceChildren(...nodes);$('dStatus').hidden=true;
  if(!$('dialog').open)$('dialog').showModal();
  $('dialog').scrollTop=0;
}
function closeDialog(){$('dialog').close()}
$('dismiss').onclick=closeDialog;
async function api(op,args={}){
  if(!token)throw Error('会话已结束。请重新双击启动本机试用。');
  let res;
  try{
    res=await fetch('/api/'+op,{method:'POST',credentials:'omit',headers:{'Content-Type':'application/json','X-Vaks-Key':token},body:JSON.stringify(args)});
  }catch{throw Error('本机服务已关闭或连接中断。请重新双击启动。')}
  const data=await res.json();
  if(!res.ok)throw Error(data.error||'请求未完成');
  return data;
}
function paintLines(h,p){
  const text=(p?.question||'')+' '+(p?.diagnostics?.assistance?.terms||'');
  const words=new Set((text.toLowerCase().match(/[a-z][a-z0-9_-]{3,}|\d{2,}/g)||[]).filter(x=>!['this','that','what','have','does','just','which','from','were','will','with','when','about','english'].includes(x)));
  const body=h.text;
  for(const part of text.match(/[\u3400-\u9fff]{2,}/g)||[]){
    for(let i=0;i<part.length-1;i++){
      for(let n=Math.min(part.length-i,12);n>1;n--){
        const sub=part.slice(i,i+n);
        if(body.includes(sub)&&!['什么','怎么','这个','这样','哪些','帮我','一下','如何','有没有','可以','或者','还是','上面','提到','哪一'].includes(sub)){
          words.add(sub);i+=n-2;break;
        }
      }
      if(words.size>100)break;
    }
  }
  if(!words.size)return null;
  const safe=Array.from(words).sort((a,b)=>b.length-a.length).slice(0,100);
  return new RegExp('('+safe.join('|')+')','ig');
}
function lines(h,p){
  const box=el('div','lines'),rx=p?paintLines(h,p):null;
  box.tabIndex=0;
  let best=0,focus;
  h.text.split('\n').forEach((line,i)=>{
    const parts=rx?line.split(rx):[line],span=el('span');
    const score=new Set();
    parts.forEach((t,j)=>{
      if(j%2){span.append(el('mark','',t));score.add(t.toLowerCase())}
      else span.append(t);
    });
    const item=el('p','',el('small','',String(i+h.start)),span);
    const n=Array.from(score).reduce((a,v)=>a+Math.min(10,v.length),0);
    if(n>best){best=n;focus=item}
    box.append(item);
  });
  if(focus)requestAnimationFrame(()=>{
    if(box.isConnected&&focus.offsetTop>box.clientHeight*.85)box.scrollTop=Math.max(0,focus.offsetTop-box.clientHeight*.33);
  });
  return box;
}
function flags(h){
  let a=[...new Set([...(h.flags||[]),h.validity].filter(k=>caution[k]))];
  return row(el('span','number',h.ref),chip(roles[h.role_hint||h.role]||'资料','gray'),small('第 '+h.start+(h.end===h.start?'':'–'+h.end)+' 行'),
    h.review_status?chip(h.review_status==='confirmed'?'有已核对字段':statuses[h.review_status]||'已登记',h.review_status==='confirmed'?'':'warn'):
      h.review_origin?chip('原登记仅涉及第 '+h.review_origin.join('–')+' 行','gray'):null,
    h.supplement?chip(h.supplement==='marked'?'补读原标记':h.supplement==='linked'?'由 '+h.linked_from+' 链接补读':h.supplement==='cross'?'跨文件补读':'续读后文','gray'):null,
    h.memory_ids?.length?chip('有标记'):null,...a.map(k=>chip(caution[k],'warn')));
}
function transcriptInfo(h){
  const t=h.transcript_time;
  if(!t)return null;
  const section=el('details','meta space',el('summary','','转录定位 · '+t.intervals.length+' 处时间线索 · 尚未回听'));
  const audio=h.audio;
  if(audio?.status==='unchanged')section.append(small('本地 WAV 与首次绑定的文件指纹一致。'+(audio.duration_ms!=null?'时长 '+(audio.duration_ms/1000).toFixed(2)+' 秒。':'')));
  for(const warning of h.transcript_warnings||[])section.append(small(warning));
  for(const entry of t.intervals)section.append(small('第 '+entry.line+' 行 · '+(entry.speaker||'未标说话人')+' · '+(entry.stamp||'缺少时间码')));
  for(const part of t.overlaps)section.append(small('第 '+part.lines.join('、')+' 行重叠 · '+part.start_ms/1000+'–'+part.end_ms/1000+' 秒'));
  return section;
}
function loc(h){
  const shortTitle=h.title?.split('/').filter(Boolean).pop()||h.title;
  return el('div','',flags(h),el('h3','',shortTitle),el('p','path',h.relative_path),transcriptInfo(h));
}
function footerButtons(p,h){
  const one=()=>[{ref:h.ref}];
  return el('div','toolbar',button('展开前后文',()=>expand(p,h)),button('标记位置',()=>mark(p,one())),
    button('登记事项',()=>record(p,h)),button('摘录',()=>card(p,one())));
}
function renderHit(p,h){
  return el('article','panel',loc(h),lines(h,p),footerButtons(p,h));
}
function showColumn(p,caption,extra){
  const c=el('div','column'),isPlain=p.method==='bm25';
  const a=p.diagnostics.assistance;
  const count=new Set(p.hits.map(h=>h.doc_id)).size;
  const translated=a?.source==='local';
  const clock=(p.total_ms/1000).toFixed(2)+' 秒';
  c.append(heading(caption,small(count+' 篇 · '+p.hits.length+' 段 · '+clock)));
  if(isPlain)c.append(hint(extra+'。不参考标记和登记。'));
  else{
    const hasEntry=!!p.reviewed?.length;
    const markInfo=p.diagnostics.withheld_marks&&p.diagnostics.memory_state==='unmatched'?
      '旧标记本次未采用':memoryLabels[p.diagnostics.memory_state]||'未使用标记';
    c.append(row(chip(hasEntry?'核对登记':p.plan.mode_label),chip(markInfo,'gray'),translated?chip('已用本机译词'):null,p.diagnostics.reading?chip('按段细读'):null));
    const cross=p.diagnostics.cross_sources;
    if(cross){
      const kind=cross.added.length?' · 另读 '+cross.added.join('、'):' · 未找到合适的补充原文';
      c.append(small((cross.automatic?'已自动跨文件核对':'已跨文件核对')+kind+'。请检查原件、适用对象和例外，结果可能不全。'));
    }else if(p.diagnostics.cross_skipped)c.append(small('这次沿用原有查找顺序，请先核对范围、登记和已标记的依据。'));
    if(p.diagnostics.cross_assistance?.source==='local')c.append(small('跨文件补读使用了本机生成的英文词，仅供检索。'));
    const understanding=[...new Set([p.notice,...p.plan.warnings].filter(Boolean))];
    if(hasEntry&&understanding.length)c.append(el('details','meta space',el('summary','','登记日期和资料范围'),...understanding.map(w=>el('p','bodytext',w))));
    else for(const w of understanding)c.append(hint(w));
  }
  if(p.brief_applied){
    const remaining=el('details','meta space',el('summary','',p.next_documents.length+' 篇候选文件 · 还没读正文'));
    for(const d of p.next_documents)remaining.append(el('p','path',d.relative_path));
    c.append(el('div','hint',el('p','','只展示第一篇。多份资料、例外或更正可能还没看到。'),remaining,
      button('查全本次结果',async()=>{$('brief').checked=false;await search()})));
  }else if(p.brief_notice)c.append(small(p.brief_notice));
  if(a?.terms){
    const sub=translated?'本机补充的检索词 · '+(a.cached?'本次复用':(a.elapsed_ms/1000).toFixed(2)+' 秒'):'补充检索词';
    c.append(el('details','meta space',el('summary','',sub),el('p','bodytext',a.terms),small('只用来找原文，不作为事实依据。')));
  }
  const hidden=p.warnings.filter(w=>w.startsWith('本次已略过')||w.startsWith('旧标记涉及'));
  if(hidden.length>1)c.append(el('details','meta space',el('summary','','为什么部分旧资料和标记没出现？'),...hidden.map(w=>el('p','bodytext',w))));
  for(const w of p.warnings)if(hidden.length<=1||!hidden.includes(w))c.append(hint(w,true));
  for(const v of p.reviewed||[])c.append(hint(v.answer+' '+v.refs.map(x=>'['+x+']').join(' '),v.status!=='confirmed'||!!v.check_also?.length));
  if(p.diagnostics.supplement?.added&&p.question&&$('compare').checked)c.append(small('两栏阅读量不同。右栏没有使用左栏的额外补读。'));
  const page=p.diagnostics.supplement;
  if(page?.pages>1){
    c.append(el('div','hint',small('补读标记 · 第 '+page.page+' 批，共 '+page.pages+' 批。优先显示疑似更正或例外。翻批保留首批检索结果，替换补读原文，请用当页编号引用。'),
      el('div','toolbar',page.previous_page?button('上一批标记',()=>search(page.previous_page)):null,
                        page.next_page?button('下一批标记',()=>search(page.next_page)):null)));
  }
  for(const m of p.diagnostics.memory||[]){
    if(m.kind!=='prefer')continue;
    c.append(small('标过的 '+m.positions+' 处原文，本次完整显示 '+m.complete_positions+' 处。'));
    for(const x of [...m.coverage,...m.excluded_coverage]){
      if(x.shown!=='full')c.append(small('未完整显示 · '+(x.relative_path||x.doc_id)+' · 第 '+x.missing_lines.map(([a,b])=>a===b?a:a+'–'+b).join('、')+' 行'+(x.can_expand?' · 可在原篇继续阅读':' · 请按路径另查')));
    }
  }
  for(const s of p.diagnostics.suggested_marks||[]){
    c.append(el('div','hint',el('p','', '相似问题曾标记「'+s.positions[0].title+'」等 '+s.positions.length+' 处。未改变排序。'),
      button('查看旧出处',()=>suggestion(p,s))));
  }
  if(p.hits.length){
    const chosen=()=>Array.from(c.querySelectorAll('input:checked')).map(i=>({ref:i.value}));
    const tools=el('div','toolbar space',button('核对引文',()=>check(p)),button('摘录所选',()=>card(p,chosen())),
      button('打包标记',()=>mark(p,chosen())));
    c.append(tools);
    for(const h of p.hits){
      const article=renderHit(p,h),box=input('checkbox',h.ref);
      article.querySelector('.row').append(el('label','meta',box,' 选中'));
      c.append(article);
    }
  }else c.append(empty('没有找到合适的原文。可以补充文件名、日期或英文术语后重试。'));
  return c;
}
async function search(cursor){
  if(busy)return;
  const question=$('q').value.trim();
  if(!question){$('q').focus();return}
  const opts={question,mode:$('mode').value,method:$('method').value,use_memory:$('memory').checked,terms:$('terms').value.trim(),domain:$('domain').value};
  const compare=info.sample&&$('compare').checked, matched=$('match').checked;
  if(!compare&&$('brief').checked)opts.brief=true;
  if($('cross').value!=='auto')opts.cross_sources=$('cross').value==='on';
  if($('supplement').checked)opts.supplement=true;
  if(cursor){opts.mark_cursor=cursor;delete opts.brief;$('brief').checked=false}
  busy=true;
  const run=++searchCount,out=$('results');
  $('search').classList.add('populated');$('starters').hidden=true;$('guide').hidden=true;
  $('showExamples').hidden=!(info.sample||info.lesson);$('showExamples').textContent='再试一道';
  $('showExamples').setAttribute('aria-expanded','false');
  out.replaceChildren();$('loading').hidden=false;
  for(const f of $('query').elements)f.disabled=true;
  try{
    const p=await api('search',opts);
    if(run!==searchCount)return;
    const main=el('div',compare?'split':'single',showColumn(p,'VAKS'));
    out.append(main);
    if(compare){
      const temp=empty('正在用同一份资料运行普通检索…');main.append(temp);$('loading').hidden=true;
      try{
        const terms=matched?p.diagnostics.assistance.terms:'';
        const baseline=await api('search',{question,method:'bm25',mode:opts.mode,terms});
        temp.replaceWith(showColumn(baseline,'普通检索 · BM25',terms?'复用左侧检索词，用时不含生成译词':'仅使用原问题'));
      }catch(e){temp.replaceWith(hint(e.message,true))}
    }
  }catch(e){out.append(hint(e.message,true));$('guide').hidden=false}
  finally{busy=false;$('loading').hidden=true;for(const f of $('query').elements)f.disabled=false}
}
async function expand(p,h,direction='around'){
  const r=await api('expand',{packet_id:p.packet_id,ref:h.ref,direction,before:10,after:10});
  const fresh={...p,packet_id:r.packet_id,hits:[r.hit],checklist:r.checklist};
  const curr=r.hit;
  const bar=el('div','toolbar',r.more_before?button('← 上一段',()=>expand(fresh,curr,'previous')):null,
    r.more_after?button('下一段 →',()=>expand(fresh,curr,'next')):null,button('标记行号',()=>mark(fresh,[{ref:curr.ref}])),
    button('登记事项',()=>record(fresh,curr)),button('摘录这段',()=>card(fresh,[{ref:curr.ref}])));
  modal('原文和上下文',loc(curr),lines(curr,p),bar,small(r.message));
}
function chosenHits(p,sources){
  if(!sources.length)throw Error('请先勾选需要的原文。');
  if(sources.length>16)throw Error('一次最多选 16 段。');
  return sources.map(s=>p.hits.find(h=>h.ref===s.ref));
}
function range(h,parent){
  const a=input('number',String(h.start)),b=input('number',String(h.end));
  for(const n of [a,b]){n.min=h.start;n.max=h.end;n.required=true}
  parent.append(row(el('span','number',h.ref),el('h3','',h.title)),lines(h),
    el('div','row range',labelled('起始行 ',a),labelled('结束行 ',b)));
  return ()=>{
    if(!a.checkValidity()||!b.checkValidity()||a.valueAsNumber>b.valueAsNumber)throw Error('行号需在已展示的范围内。');
    return {ref:h.ref,start:a.valueAsNumber,end:b.valueAsNumber};
  };
}
async function card(p,sources){
  const box=el('div');
  const ranges=chosenHits(p,sources).map(h=>range(h,box));
  const prepare=async()=>{
    const r=await api('card',{packet_id:p.packet_id,sources:ranges.map(read=>read())});
    const dl=()=>{
      const blob=new Blob([r.markdown],{type:'text/markdown;charset=utf-8'}),url=URL.createObjectURL(blob),a=el('a');
      a.href=url;a.download='VAKS-摘录-'+dayNow()+'.md';a.click();setTimeout(()=>URL.revokeObjectURL(url),3000);
    };
    modal('预览 Markdown 摘录',hint('保存为待核摘录。不会自动加入 Obsidian。'),el('pre','preview',r.markdown),
        row(button('下载 Markdown',dl,'primary'),button('复制全文',async()=>{await navigator.clipboard.writeText(r.markdown);msg('已复制摘录');closeDialog()})));
  };
  modal('摘录哪些行',box,button('预览摘录',prepare,'primary'));
}
function mark(p,sources){
  const box=el('div');
  const ranges=chosenHits(p,sources).map(h=>range(h,box));
  const kind=select({prefer:'优先找这里',avoid:'降低优先级'});
  const ttl=select({none:'不过期',14:'14 天',90:'90 天',365:'365 天'});ttl.value='90';
  const renew=input('checkbox');
  const submit=async()=>{
    const data={packet_id:p.packet_id,sources:ranges.map(read=>read()),kind:kind.value,confirmed:true,
      ttl_days:ttl.value==='none'?null:Number(ttl.value),renew:renew.checked};
    await api('mark',data);
    closeDialog();
    $('memory').checked=true;
    msg('已保存。已勾选参考标记，重新查找时生效。');
  };
  modal('核对标记',small('问题'),el('h3','',p.question),hint('只记录问题、范围和原文位置。旧依据被替代或撤回后不会优先推荐。'),
     box,el('div','formgrid',labelled('下次遇到相同问题',kind),labelled('有效期',ttl)),
     el('label','meta',renew,' 重新启用曾撤销的标记或更新有效期'),
     el('div','space',button('确认保存标记',submit,'primary')));
}
async function suggestion(p,s){
  const r=await api('suggestion',{packet_id:p.packet_id,id:s.id,revision:s.revision});
  const box=el('div','',hint(r.notice,true));
  for(const h of r.hits)box.append(loc(h),lines(h));
  modal('相似问题的出处',box,button('本题也适用，去核对行号',()=>mark(r,r.hits.map(h=>({ref:h.ref}))),'primary'));
}


function check(p){
  const form=el('div','',hint('核对出处和数字、引语、版本等风险。系统不能判断一句话的全部意思是否成立。'));
  const claims=p.checklist.map(point=>{
    const text=el('textarea');text.rows=2;text.placeholder='写一句你准备引用的结论';text.maxLength=2500;
    const status=select({supported:'原文支持',partial:'只支持一部分',lead:'只有线索',missing:'材料未说明',conflict:'依据冲突'});
    const limit=input('text','','待核范围、缺少的条件或冲突');
    const options=p.hits.map(h=>input('checkbox',h.ref));
    form.append(el('div','rcard',el('h3','',point.item+' · '+point.request),
       small(point.candidate_refs.length?'词面接近 '+point.candidate_refs.join('、')+'，请核对后选择。':'请查阅相关原文。'),
       el('div','row space',...options.map((cb,i)=>{
         const label=el('label','meta',cb,cb.value);label.title=p.hits[i].title;
         cb.onchange=()=>body.replaceChildren(...p.hits.filter((h,j)=>options[j].checked).map(h=>el('div','',loc(h),lines(h))));
         return label}))));
    const body=el('div');
    form.append(body,text,el('div','formgrid',status,limit));
    return ()=>({item:point.item,status:status.value,text:text.value,limit:limit.value,sources:options.filter(c=>c.checked).map(c=>({ref:c.value}))});
  });
  const block=el('div');
  let revision=0;
  const invalidate=()=>{revision++;block.replaceChildren()};
  form.addEventListener('input',invalidate);
  form.addEventListener('change',invalidate);
  form.append(el('div','space',button('检查出处',async()=>{
    invalidate();const seen=revision;
    const r=await api('check',{packet_id:p.packet_id,claims:claims.map(fn=>fn())});
    if(seen!==revision)return;
    const labels={incomplete:'引文不完整',review:'仍有内容需要核对',positions_checked:'出处和位置已核对'};
    block.replaceChildren(hint(labels[r.citation_status]+'。'+r.notice,r.citation_status!=='positions_checked'));
    for(const a of r.items){
      for(const warning of [...a.errors,...a.review])block.append(small('第 '+a.item+' 项 · '+warning));
      for(const v of a.table_cells||[]){
        if(!v.line)continue;
        const cell=v.cell===null?'缺列':v.cell===''?'空白':v.cell;
        const match=v.status==='literal_match'?'数字字面一致':'请核对';
        block.append(small('第 '+a.item+' 项 · 原表第 '+v.line+' 行第 '+v.column+' 列「'+v.header+'」 · '+cell+' · '+match));
      }
    }
    block.scrollIntoView({block:'nearest'});
  },'primary')),block);
  modal('逐项核对引文',form);
}
async function record(p,h){
  const data=await api('entries');
  const box=el('div'),read=range(h,box);
  const fields={
    subject:input('text','','事项或项目名称'),field:input('text','','例，集合地点'),value:input('text','','从选中原文中逐字摘录'),
    role:select({note:'笔记 / 整理',original:'原件（请核对来源）',decision:'正式决定',transcript:'机器转录',user:'本人说明'}),
    status:select({pending:'只登记为待核',confirmed:'已核对，确认登记'}),
    valid_from:input('date',''),valid_to:input('date',''),recorded_at:input('date',dayNow())
  };
  const {subject,field,value,role,status,valid_from,valid_to,recorded_at}=fields;
  const change=select({new:'另记一条，不替代',replace:'按新依据更正',withdraw:'按正式通知撤回'});
  const targets=el('div','full'),targetRows=[];
  function update(){
    targets.replaceChildren();targetRows.length=0;targets.hidden=change.value==='new';
    if(targets.hidden)return;
    targets.append(small('选择被更正或撤回的登记。事项和字段须完全一致。'));
    for(const r of data.events.filter(e=>!e.replaced&&e.domain===p.plan.domain)){
      const cb=input('checkbox',r.id);targetRows.push(cb);
      const label=el('label','meta',cb,r.subject+' · '+r.field+' · '+(r.value||statuses[r.status])+' / '+r.valid_from+' 起 · 登记于 '+r.recorded_at+' · '+r.id);
      cb.onchange=()=>{if(cb.checked){subject.value=r.subject;field.value=r.field}};
      targets.append(el('p','',label));
    }
    if(!targetRows.length)targets.append(hint('当前没有可供替代的登记。',true));
  }
  change.onchange=update;update();
  const form=el('div','formgrid',labelled('登记方式',change),labelled('资料范围',el('p','bodytext',p.plan.domain)),
    targets,labelled('事项',subject),labelled('字段',field),labelled('值或撤回原句',value,'full'),
    labelled('来源性质',role),labelled('核实状态',status),labelled('生效日',valid_from),labelled('结束日（当天起不适用）',valid_to),
    labelled('登记日',recorded_at));
  const preview=async()=>{
    const edits={domain:p.plan.domain};
    for(const [k,n] of Object.entries(fields)){
      if(k==='valid_to'&&!n.value)continue;
      if(!n.value.trim())throw Error('请把除结束日以外的字段填写完整。');
      edits[k]=n.value.trim();
    }
    const replaces=targetRows.filter(n=>n.checked).map(n=>n.value);
    if(change.value!=='new'&&!replaces.length)throw Error('请勾选涉及的原登记。');
    const args={packet_id:p.packet_id,source:read(),edits,confirmed:true,replaces,withdraw:change.value==='withdraw'};
    const r=await api('preview',args),e=r.event;
    const selected=h.text.split('\n').slice(args.source.start-h.start,args.source.end-h.start+1).join('\n');
    const save=async()=>{
      await api('record',args);
      closeDialog();$('results').replaceChildren(hint('已登记。打开事项沿革核对新记录，或重新查找原文。'));
      msg('已保存到本机的事项沿革。');
    };
    const linked=r.linked_targets||[];
    const old=data.events.filter(v=>replaces.includes(v.id)||linked.includes(v.id)).map(v=>
      small((linked.includes(v.id)?'同源重复登记，将一并处理':'涉及原记录')+' · '+v.valid_from+' 起 · 登记于 '+v.recorded_at+' · '+(v.value||statuses[v.status])+' · '+v.id));
    modal('最后核对一次',hint('保存后会保留变更历史。登记只代表你在本机核对的依据。',true),
      el('h3','',e.subject+' · '+e.field+' · '+statuses[e.status]),el('p','bodytext',e.value||'正式撤回'),
      small([roles[e.role],e.valid_from+' 起',e.valid_to?'到 '+e.valid_to+' 前':'无结束日','登记于 '+e.recorded_at].join(' · ')),
      ...old,el('pre','preview',selected),row(button('返回修改',initial),button('确认写入沿革',save,'primary')));
  };
  function initial(){modal('登记一项有出处的记录',hint('先缩小到相关原文。转录、摘要和不确定的说法保留为待核。更正或撤回时请另外选择新依据。'),box,form,
    button('预览登记',preview,'primary'))}
  initial();
}
async function repair(m){
  const proof=await api('repair_preview',{id:m.id,revision:m.revision});
  const box=el('div','',el('h3','',m.cue),hint('旧段落在同一文档中只找到一处。请核对上下文，留意新增加的例外。确认后替换旧位置，原有效期不变。',true));
  proof.hits.forEach((h,i)=>{
    const ctx=proof.contexts[i];
    box.append(el('h3','',h.title),small('原位置 '+m.anchors[i].start+'–'+m.anchors[i].end+' 行 → 现在 '+h.start+'–'+h.end+' 行'));
    box.append(el("details","space",el("summary","","展开原来标记时的上下文"),lines(proof.previous[i])));
    const display=lines(ctx);
    Array.from(display.children).forEach((r,j)=>{if(j+ctx.start>=h.start&&j+ctx.start<=h.end)r.classList.add('relocated')});
    box.append(display);
  });
  box.append(button('核对无误，替换旧标记',async()=>{
    await api('repair_mark',{packet_id:proof.packet_id,confirmed:true});
    closeDialog();await showMarks();msg('标记位置已更新，未修改事项沿革。');
  },'primary'));
  modal('对照改稿后的位置',box);
}
async function showMarks(){
  const box=$('markList'),r=await api('marks');
  box.replaceChildren();
  for(const [k,title] of [['active','生效中'],['pending','需要复核']]){
    if(!r[k].length)continue;
    box.append(heading(title+' · '+r[k].length));
    for(const m of r[k]){
      const revoke=()=>modal('撤销这条标记',el('h3','',m.cue),hint('下次搜索不再参考这条标记。原文和登记的事项不受影响。'),
        button('确认撤销',async()=>{await api('revoke',{id:m.id,revision:m.revision,confirmed:true});closeDialog();await showMarks();msg('标记已撤销')},'danger'));
      const entry=el('article','panel record',row(chip(m.kind==='prefer'?'优先':'降权'),small(m.domain+' · '+dateText(m.created_at*1000)),
        small(m.ttl_days?m.ttl_days+' 天':'不过期')),el('h3','',m.cue));
      if(m.reason)entry.append(hint(m.reason,true));
      for(const a of m.anchors)entry.append(small((r.titles?.[a.doc_id]||a.doc_id)+' · 第 '+a.start+'–'+a.end+' 行'));
      const actions=row();
      if(k==='pending'&&m.reason?.includes('原文'))actions.append(button('核对新位置',()=>repair(m)));
      if(!m.query_key)actions.append(button('带标记重查',async()=>{
        $('q').value=m.cue;$('mode').value=m.mode;$('domain').value=m.domain;$('method').value='vaks';
        $('terms').value='';$('memory').checked=true;location.hash='search';await search();
      }));
      else actions.append(small('此标记限定了检索词或资料范围，请按原条件查找。'));
      actions.append(button('撤销',revoke,'danger'));entry.append(el('div','space',actions));box.append(entry);
    }
  }
  if(!box.childNodes.length)box.append(empty('还没有生效的标记。查找后，在需要保留的原文下选择“标记位置”。'));
  if(r.revoked.length)box.append(small('另有 '+r.revoked.length+' 条已撤销的标记。'));
}
async function lookup(){
  const args={domain:$('tdomain').value,subject:$('subject').value.trim(),field:$('field').value.trim()};
  if($('effective').value)args.effective_on=$('effective').value;
  if($('known').value)args.known_on=$('known').value;
  const ticket=++timelineCount;
  const r=await api('timeline',args);
  if(ticket!==timelineCount)return;
  const box=el('article','panel',chip(statuses[r.status]),el('p','bodytext',r.answer));
  for(const h of r.hits)box.append(loc(h),lines(h));
  if(r.omitted_anchors)box.append(hint('还有 '+r.omitted_anchors+' 处原文没有显示。',true));
  $('timeline').replaceChildren(box);box.scrollIntoView({block:'nearest'});
}
async function showHistory(){
  const box=$('entries');
  $('timeline').replaceChildren();
  events=(await api('entries')).events.reverse();
  box.replaceChildren(heading('全部登记',small('共 '+events.length+' 条')));
  if(!events.length){box.append(empty('从搜索结果里选择“登记事项”，就可以在这里按日期查看。'));return}
  const impact=await api('impact');
  if(impact.affected?.length)box.append(hint(impact.affected.length+' 个事项的依据需要复核。',true));
  const today=dayNow();
  for(const r of events){
    const availability=r.valid_from>today?'尚未生效':r.valid_to&&r.valid_to<=today?'已过期':'';
    const old=r.replaced||availability;
    const show=async()=>{
      $('subject').value=r.subject;$('field').value=r.field;$('tdomain').value=r.domain;
      await lookup();
    };
    box.append(el('article','panel record',row(chip(old&&r.status==='confirmed'?'当时已确认':statuses[r.status],old?'gray':''),
        r.replaced?chip('有后续变更','gray'):null,availability?chip(availability,'warn'):null,small(r.domain+' · '+roles[r.role])),
      el('h3','',r.subject+' · '+r.field),el('p','bodytext',r.value||'撤回'),
      small('生效 '+r.valid_from+(r.valid_to?' 至 '+r.valid_to+' 前':'')+' · 登记 '+r.recorded_at),
      el('div','space',button('按上方日期核对',show))));
  }
}
async function route(){
  const scope=routes.includes(location.hash.slice(1))?location.hash.slice(1):'search';
  for(const v of routes){
    $(v).hidden=v!==scope;
    const nav=document.querySelector('nav a[href="#'+v+'"]');
    if(scope===v)nav.setAttribute('aria-current','page');else nav.removeAttribute('aria-current');
  }
  window.scrollTo(0,0);
  if(scope==='marks')await showMarks();
  if(scope==='history')await showHistory();
}
$('exit').onclick=()=>act(async()=>{
  await api('quit');sessionStorage.removeItem('vaks');token='';
  document.body.replaceChildren(empty('VAKS 已在本机退出。可以关闭这个页面。'));
});
$('extra').onclick=()=>{
  const open=$('termBox').hidden;
  $('termBox').hidden=!open;$('extra').setAttribute('aria-expanded',String(open));
  $('extra').textContent=open?'− 收起关键词':'＋ 补充关键词';
  if(open)$('terms').focus();else if($('terms').value){$('terms').value='';promptSearch()}
};
$('compare').onchange=()=>{
  $('matchBox').hidden=!$('compare').checked;
  if($('compare').checked)$('brief').checked=false;
};
$('cross').onchange=()=>{
  if($('cross').value==='on'){$('supplement').checked=false;$('brief').checked=false}
};
$('supplement').onchange=()=>{
  if($('supplement').checked){$('brief').checked=false;if($('cross').value==='on')$('cross').value='auto'}
};
$('brief').onchange=()=>{
  if($('brief').checked){if($('cross').value==='on')$('cross').value='auto';$('supplement').checked=false;$('compare').checked=false;$('matchBox').hidden=true}
};
function resetLookup(){timelineCount++;$('timeline').replaceChildren()}
$('timelineForm').addEventListener('input',resetLookup);
$('timelineForm').addEventListener('change',resetLookup);
function promptSearch(){
  if(busy||!$('results').children.length)return;
  $('results').replaceChildren(hint('问题或条件已改动，请重新查找。'));
}
$('query').addEventListener('input',promptSearch);
$('query').onsubmit=e=>{e.preventDefault();act(search)};
$('q').onkeydown=e=>{
  if(e.key==='Enter'&&!e.shiftKey&&!e.isComposing){e.preventDefault();$('query').requestSubmit()}
};
$('timelineForm').onsubmit=e=>{e.preventDefault();act(lookup,e.submitter)};
$('showExamples').onclick=()=>{
  const show=$('starters').hidden;
  $('starters').hidden=!show;
  if(info.lesson)$('guide').hidden=!show;
  $('showExamples').setAttribute('aria-expanded',String(show));
  $('showExamples').textContent=show?'收起样本题':'再试一道';
  if(show)document.querySelector('.example')?.focus();
};
for(const b of document.querySelectorAll('.example'))b.onclick=()=>{$('q').value=b.lastChild.textContent;act(search)};
window.addEventListener('hashchange',()=>act(route));
$('submit').disabled=true;
act(async()=>{
  info=await api('health');
  $('cross').options[0].textContent=info.auto_cross?'自动补查 · 试用':'默认关闭';
  $('indicator').textContent='本机 · '+info.documents+' 篇';
  $('foot').textContent='VAKS '+info.revision+' · '+info.passages.toLocaleString()+' 个检索片段';
  $('vault').textContent=(info.sample?'PPRG 学习样本':info.space)+' / '+(info.source_kind==='frozen'?'冻结副本':'只读索引');
  $('version').textContent=(info.sample?'PPRG 学习样本':info.space)+
    (info.source_kind==='frozen'?' · 冻结副本，不随原库更新':' · 笔记变化后需手动同步')+' · 索引版本 '+info.generation+' · '+dateText(info.indexed_at);
  if(!info.sample)$('q').placeholder='输入想查的问题、术语或记得的部分原话';
  for(const d of info.domains)for(const id of ['domain','tdomain'])$(id).add(new Option(d,d));
  $('domainBox').hidden=info.domains.length<=1;
  $('starters').hidden=$('compareBox').hidden=!info.sample;
  if(!info.semantic)$('guide').prepend(hint('当前使用词法检索，语义索引不可用。',true));
  if(info.source_kind==='folder')$('guide').prepend(hint('新笔记或更正需先更新索引。本次资料以所示索引版本为准。',true));
  if(info.lesson)prepareLesson(info.lesson);
  $('submit').disabled=false;
  await route();
});

function prepareLesson(lesson){
  document.title='VAKS · 虚构社团演练';
  $('vault').textContent='社团演练 / 虚构资料';
  $('version').textContent='演练 · 临时笔记和记录在正常退出后清除';
  $('method').value='fast';
  $('memory').checked=true;
  $('starters').hidden=false;
  $('q').placeholder=lesson.questions[0][1];
  document.querySelector('#search h1').textContent='更正过的通知，该信哪一条？';
  document.querySelector('#search .subtitle').textContent='你曾标记旧通知，后来登记过更正。还有一张新公告没核对。点下面的问题，看看原文、登记和标记各自说明什么。';
  for(const [i,b] of [...document.querySelectorAll('.example')].entries()){
    const [name,q]=lesson.questions[i];
    b.replaceChildren(el('span','',name,' ',el('b','','↗')),q);
  }
  $('guide').replaceChildren(el('h2','','试着核对一次更正'),
    el('p','','按第一题查，旧标记应让位给更正。再看“05 天文社最新公告”，它尚未登记。点“登记事项”，选择“按新依据更正”，勾选南草坪那条记录，值填“西穹顶”，生效日用演练日期 2025-03-01，选原件及确认状态。预览后再保存。'),
    el('p','','或去“事项沿革”，依次点两个日期，看同一天的安排在补录前后有什么区别。'));
  function askAt(date){
    return async()=>{
      $('subject').value=lesson.subject;$('field').value=lesson.field;
      $('effective').value=lesson.before;$('known').value=date;
      await lookup();
    };
  }
  $('timelineForm').before(el('div','panel lesson',el('h2','','同一适用日，两次回看'),
    el('p','space','3 月 1 日生效的更正，4 月 2 日才登记。两次都问 2024 年 3 月 15 日去哪儿。'),
    row(button('补录前 · 3 月 20 日',askAt(lesson.known)),button('补录后 · 4 月 3 日',askAt(lesson.after)))));
  $('indicator').textContent='虚构演练 · 退出清除';
  $('foot').textContent='临时演练 · 已下载的摘录仍保留';
}
