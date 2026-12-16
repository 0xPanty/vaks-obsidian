/*
 * Offline, disposable UI acceptance test, from the repository root:
 * NODE_PATH="$HOME/.cache/codex-runtimes/codex-primary-runtime/dependencies/node/node_modules" node tools/web_scenario.cjs
 * Append --reload-probe for nine additional fresh service launches and rapid exits.
 * Writes only screenshots and a run report in results/followup/ui-synthetic.
 * All documents, indexes, preferences, decisions, and downloads live in a temporary directory.
 */
'use strict';
const assert = require('node:assert/strict');
const {spawn,execFileSync} = require('node:child_process');
const crypto = require('node:crypto');
const {once} = require('node:events');
const fs = require('node:fs');
const os = require('node:os');
const path = require('node:path');
const {chromium} = require('playwright');
const root = path.resolve(__dirname,'..');
const rapid=process.argv.includes('--reload-probe');
const out = path.join(root,process.argv.includes('--release')?'results/release/ui-synthetic':'results/followup/ui-synthetic',rapid?'reload-probe':'');
const py = path.join(root,'.venv/bin/python');
const exe = '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome';
const dir = fs.mkdtempSync(path.join(os.tmpdir(),'vaks-ui-synthetic-'));
const notes = path.join(dir,'notes');
const args = ['-B','-m','vaks','--run',path.join(dir,'state')];
const env = {...process.env,PYTHONUNBUFFERED:'1',HF_HUB_OFFLINE:'1',TRANSFORMERS_OFFLINE:'1'};
const options = {cwd:root, env};
const subject = '春季花展', field = '集合地点';
const question = '春季花展南门花廊集合地点';
const original = '春季花展集合地点为南门花廊。';
const next = '春季花展集合地点改为竹林北厅。';
const withdrawn = '正式撤回春季花展集合地点的安排。';
const amount = '育苗温室共需花盆 24 个。';
const keyline = '园艺组专用绿色水壶请归还雨棚下木架。';
const files = {
  '花圃通知.md':['# 初次通知',original,'步行路线经过水池。'],
  '竹林公告.md':['# 竹林公告',next,'请从竹林入口入场。'],
  '撤回公函.md':['# 撤回公函',withdrawn,'其余环节另行通知。'],
  '温室清单.md':['# 温室清单',amount,'另备陶碟以便浇水。'],
  '花园日记.md':Array.from({length:118},(_,i)=>i===55?keyline:
    '花圃巡查记录第 '+(i+1)+' 项，早晨浇水后检查新芽生长情况，在傍晚补记气温以及土壤湿度。'),
};
const hash = v=>crypto.createHash('sha256').update(v).digest('hex');
const fingerprint=()=>Object.fromEntries(['index.html','style.css','ui.js'].map(f=>[f, hash(fs.readFileSync(path.join(root,'web',f)))]));
const redact = s=>String(s).replace(/#[\w-]{40,55}/g,'#…').replaceAll(dir,'<temporary>');
const report = {start:new Date().toISOString(),ui:fingerprint(),runs:0,
  tests:[],screens:[],exits:[],http:{},unexpectedRequests:[],errors:[],observations:[]};
let browser, svc, ctx, p;
const save = ()=>fs.writeFileSync(path.join(out,'run.json'),JSON.stringify(report,null,2)+'\n');
const step = async (label,fn)=>{
  const row={label,ok:false}; report.tests.push(row);
  try {row.detail=await fn();row.ok=true;console.log('PASS',label,row.detail||'')}
  catch(e){row.error=redact(e.message);throw e}
  finally {save()}
};
const loc = s=>p.locator(s);
const txt = s=>loc(s).innerText();
const btn = (name,region=p)=>region.getByRole('button',{name,exact:true});
const dialog = ()=>loc('#dialog');
const db = name=>btn(name,dialog());
const dialogTitle = title=>loc('#dTitle').getByText(title,{exact:true}).waitFor();
const clickIn = async (button,expectation)=>{
  await db(button).click();
  await Promise.race([expectation(),loc('#dStatus').waitFor().then(async()=>{throw Error(await txt('#dStatus'))})]);
};
async function shot(filename,full=false){
  await p.screenshot({path:path.join(out,filename+'.png'),fullPage:full,animations:'disabled'});
  report.screens.push(filename+'.png');
}
async function nav(which) {
  if(await loc('#'+which).isVisible())return;
  await loc('nav [href="#'+which+'"]').click();
  await loc('#'+which).waitFor();
  if(which==='history')await loc('#entries > *').first().waitFor();
  if(which==='marks')await loc('#markList > *').first().waitFor();
}
const api = async (op,action)=>{
  // Wait for the UI's own request; no direct API calls or session manipulation.
  const [response] = await Promise.all([
    p.waitForResponse(r=>new URL(r.url()).pathname==='/api/'+op),action()
  ]);
  if(!response.ok())throw Error(op+' '+response.status()+' '+redact(await response.text()));
  await response.finished();
  await p.evaluate(()=>new Promise(resolve=>requestAnimationFrame(()=>requestAnimationFrame(resolve))));
};
async function stop(graceful=false){
  if(!svc)return;
  const proc=svc;
  try{
    if(graceful){
      const anchor=new URL(p.url()).hash;
      await p.reload({waitUntil:rapid?'domcontentloaded':'load'});
      if(!rapid){
        await loc('#indicator').getByText(/本机 · 5 篇/).waitFor();
        if(anchor==='#history')await loc('#entries article').nth(2).waitFor();
      }
      const started=Date.now();
      await btn('退出').click();
      await p.getByText(/已在本机退出/).waitFor();
      const message=await p.locator('body').innerText();
      const messageMs=Date.now()-started;
      if(report.runs===3)await shot('17-exit');
      if(proc.exitCode===null && !proc.signalCode){
        const controller=new AbortController();
        const timer=setTimeout(()=>controller.abort(),5000);
        try{await once(proc,'exit',{signal:controller.signal})}finally{clearTimeout(timer)}
      }
      assert.equal(proc.exitCode,0,'The service should exit normally');
      report.exits.push({page:anchor||'/',refreshed:true,message,messageMs,exitMs:Date.now()-started,code:proc.exitCode});
    }
  }finally{
    if(proc.exitCode===null && !proc.signalCode){
      const exited=once(proc,'exit');proc.kill('SIGTERM');
      const timer=setTimeout(()=>proc.kill('SIGKILL'),3000);
      try{await exited}finally{clearTimeout(timer)}
    }
    svc=null;
    await ctx?.close();ctx=null;p=null;
  }
}
async function boot(){
  svc=spawn(py,[...args,'ui','--no-browser'],options);
  const endpoint=await new Promise((resolve,reject)=>{
    let raw='';
    const timer=setTimeout(()=>reject(Error('Startup timeout '+redact(raw))),20000);
    const collect=d=>{
      raw+=String(d);
      const url=raw.match(/http:\/\/127\.0\.0\.1:\d+\/#[\w-]{40,55}/)?.[0];
      if(url){clearTimeout(timer);resolve(url)}
    };
    svc.stdout.on('data',collect);svc.stderr.on('data',collect);
    svc.once('exit',code=>{clearTimeout(timer);reject(Error('Startup exit '+code+' '+redact(raw)))});
  });
  const local=new URL(endpoint).origin;
  ctx=await browser.newContext({viewport:{width:1366,height:960},locale:'zh-CN',timezoneId:'Asia/Shanghai',
    acceptDownloads:true,serviceWorkers:'block'});
  await ctx.route('**/*',route=>{
    const u=new URL(route.request().url());
    if(u.origin===local)return route.continue();
    report.unexpectedRequests.push(u.origin);return route.abort();
  });
  p=await ctx.newPage();
  p.setDefaultTimeout(7000);
  p.on('pageerror',e=>report.errors.push(redact(e.message)));
  p.on('response',r=>{
    const pathname=new URL(r.url()).pathname;
    if(pathname.startsWith('/api/')){
      const k=pathname.slice(5)+' '+r.status();
      report.http[k]=(report.http[k]||0)+1;
    }
  });
  await p.goto(endpoint);
  await loc('#indicator').getByText(/本机 · 5 篇/).waitFor();
  assert.match(await txt('#vault'),/园艺/);
  assert.equal(await loc('#starters').isVisible(),false);
  assert.equal(await loc('#compareBox').isVisible(),false);
  report.runs++;
  return await txt('#foot');
}
async function search(q,mode='quote',marked=false,method='fast'){
  await nav('search');
  await loc('#q').fill(q);
  await loc('#mode').selectOption(mode);
  await loc('#method').selectOption(method);
  await loc('#memory').setChecked(marked);
  await api('search',()=>loc('#q').press('Enter'));
  await loc('#results .column').first().waitFor();
}
function hit(line){return loc('#results article').filter({hasText:line}).first()}
async function range(a,b=a){
  await dialog().getByLabel('起始行').fill(String(a));
  await dialog().getByLabel('结束行').fill(String(b));
}
async function context(){
  await search('绿色水壶归还雨棚下木架');
  const article=hit(keyline);await article.waitFor();
  const bounds=async sel=>(await sel.locator('.lines small').allInnerTexts()).map(Number);
  const start=await bounds(article);
  await btn('展开前后文',article).click();await dialogTitle('原文和上下文');
  const opened=await bounds(dialog());
  const rows=async()=>{
    const ids=await bounds(dialog()),spans=await dialog().locator('.lines span').allTextContents();
    assert.deepEqual(spans,ids.map(n=>files['花园日记.md'][n-1]));
    assert.ok(ids.every((n,i)=>n===ids[0]+i),'Line numbers must be consecutive');
    return [ids[0],ids.at(-1)];
  };
  assert.ok(start.includes(56)&&opened.includes(56));
  const around=await rows();
  const focus=await dialog().locator('.lines span').filter({hasText:keyline}).evaluate(n=>{
    const parent=n.closest('.lines').getBoundingClientRect(),r=n.getBoundingClientRect();
    return {highlight:[...n.querySelectorAll('mark')].map(m=>m.textContent),inView:r.top>=parent.top&&r.bottom<=parent.bottom};
  });
  await shot('01-context');
  assert.ok(focus.highlight.length>0 && focus.inView,'展开后未定位到目标行');
  await api('expand',()=>db('下一段 →').click());
  await p.waitForFunction(n=>Number(document.querySelector('#detail .lines p:last-child small').textContent)>n,around[1]);
  const after=await rows();
  assert.ok(after[0]<=around[1]+1 && after[1]>around[1]);
  await api('expand',()=>db('← 上一段').click());
  await p.waitForFunction(n=>Number(document.querySelector('#detail .lines p:first-child small').textContent)<n,after[0]);
  const before=await rows();
  assert.ok(before[1]>=after[0]-1 && before[0]<after[0]);
  await loc('#dismiss').click();
  return {initial:[start[0],start.at(-1)],around,after,before,focus};
}
async function verifyQuote(){
  await search('育苗温室花盆');
  const article=hit(amount);await article.waitFor();
  const ref=await article.locator('.number').innerText();
  await btn('核对引文').click();await dialogTitle('逐项核对引文');
  assert.equal(await dialog().locator('textarea').count(),1);
  await dialog().locator('.rcard input[value="'+ref+'"]').check();
  await dialog().locator('textarea').fill(amount);
  await api('check',()=>db('检查出处').click());
  await dialog().getByText(/出处和位置已核对/).waitFor();
  await dialog().locator('textarea').fill(amount.replace('24','42'));
  await p.evaluate(()=>new Promise(resolve=>requestAnimationFrame(()=>requestAnimationFrame(resolve))));
  const staleCheck=await dialog().getByText(/出处和位置已核对/).isVisible();
  report.observations.push({case:'核对后把 24 改为 42，尚未再次按检查出处',staleCheck});
  await shot('13-edited-before-recheck');
  assert.equal(staleCheck,false,'编辑数字后遗留绿色通过状态');
  await api('check',()=>db('检查出处').click());
  await dialog().getByText(/仍有内容需要核对|引文不完整/).waitFor();
  const text=await txt('#detail');
  assert.match(text,/数字|数值|42/);
  await shot('02-check-warning');
  await loc('#dismiss').click();
  return {ref,correct:'出处和位置已核对',incorrect:text.split('检查出处').at(-1).trim()};
}
async function recheck(){
  await btn('核对引文').click();await dialogTitle('逐项核对引文');
  const ref=await hit(amount).locator('.number').innerText();
  const cb=dialog().locator('.rcard input[value="'+ref+'"]');
  const text=dialog().locator('textarea'), status=dialog().locator('select');
  const limit=dialog().getByPlaceholder('待核范围、缺少的条件或冲突');
  const ok=dialog().getByText(/出处和位置已核对/);
  async function prepare(){
    await cb.check();await text.fill(amount);await status.selectOption('supported');await limit.fill('');
  }
  const results=[];
  for(const [field,edit] of [['来源',()=>cb.uncheck()],['支持类型',()=>status.selectOption('missing')],['待核范围',()=>limit.fill('待核盆数')]]){
    await prepare();await api('check',()=>db('检查出处').click());await ok.waitFor();await edit();
    assert.equal(await ok.isVisible(),false,field+'更改后遗留通过状态');results.push(field);
  }
  // Pause a genuine request to the loopback service until the editor has changed.
  // No fabricated response, no alternate service and no alteration of requests.
  await prepare();
  const url=new URL('/api/check',p.url()).href;
  let release,held;
  const gate=new Promise(resolve=>release=resolve);
  const seen=new Promise(resolve=>held=resolve);
  const hold=async route=>{held();await gate;await route.continue()};
  await p.route(url,hold,{times:1});
  const inflight=api('check',()=>db('检查出处').click());
  try{
    await Promise.race([seen,inflight.then(()=>{throw Error('未截获本地请求')})]);
    if(await text.isEditable())await text.fill(amount.replace('24','42'));
  }finally{
    release();await inflight;
  }
  assert.equal(await text.inputValue(),amount.replace('24','42'));
  assert.equal(await ok.isVisible(),false,'较早发出的核对回包覆盖了新输入');
  await shot('16-late-result');await loc('#dismiss').click();
  return {cleared:results,delayedCheck:'迟到的原请求未覆盖新输入'};
}
async function excerpt(){
  await btn('摘录',hit(amount)).click();
  await dialogTitle('摘录哪些行');
  await range(3,2);
  await db('预览摘录').click();
  await loc('#dStatus').waitFor();
  assert.match(await txt('#dStatus'),/行号/);
  await range(2);
  await clickIn('预览摘录',()=>dialogTitle('预览 Markdown 摘录'));
  const preview=await loc('#detail pre').textContent();
  assert.ok(preview.includes(amount));assert.ok(preview.includes('温室清单.md'));
  assert.ok(!preview.includes('另备陶碟'));
  const [download]=await Promise.all([p.waitForEvent('download'),db('下载 Markdown').click()]);
  assert.match(download.suggestedFilename(),/\.md$/);
  const dest=path.join(dir,'excerpt.md');await download.saveAs(dest);
  assert.equal(fs.readFileSync(dest,'utf8'),preview);
  await loc('#detail pre').evaluate((box,line)=>{
    const start=box.textContent.indexOf(line), r=document.createRange();
    r.setStart(box.firstChild,start);r.setEnd(box.firstChild,start+line.length);
    box.scrollTop+=r.getBoundingClientRect().top-box.getBoundingClientRect().top-box.clientHeight/2;
  },amount);
  await shot('03-excerpt');await loc('#dismiss').click();
  return {line:2,bytes:Buffer.byteLength(preview),exactMatch:true};
}
async function mark(){
  await search(question);
  const article=hit(original);await article.waitFor();
  await btn('标记位置',article).click();await dialogTitle('核对标记');await range(2);
  await dialog().getByRole('combobox',{name:'有效期'}).selectOption('14');
  await clickIn('确认保存标记',()=>dialog().waitFor({state:'hidden'}));
  assert.ok(await loc('#memory').isChecked());
  await search(question,'quote',true);
  await loc('#results').getByText('已参考标记',{exact:true}).waitFor();
  assert.match(await txt('#results'),/标过的 1 处原文，本次完整显示 1 处/);
  await hit(original).getByText('有标记',{exact:true}).waitFor();
  report.observations.push({case:'明确选择快速查词时的提示',messages:await loc('#results .hint.warn').allInnerTexts()});
  await shot('04-marked');
  return '1/1';
}
async function revoke(){
  await nav('marks');
  await loc('#markList article').filter({hasText:question}).waitFor();
  assert.match(await txt('#markList'),/14 天/);
  assert.match(await txt('#markList'),/花圃通知/);
  assert.match(await txt('#markList'),/第 2–2 行/);
  await shot('05-marks');
  if(await btn('带标记重查').isVisible()){
    await api('search',()=>btn('带标记重查').click());
    await loc('#results').getByText('已参考标记',{exact:true}).waitFor();
    await nav('marks');
  }else{
    await search(question,'quote',true);
    await loc('#results').getByText('已参考标记',{exact:true}).waitFor();await nav('marks');
  }
  await btn('撤销',loc('#markList')).click();await dialogTitle('撤销这条标记');
  await db('确认撤销').click();
  await loc('#markList').getByText(/1 条已撤销/).waitFor();
  await search(question,'quote',true);assert.match(await txt('#results'),/没有匹配标记/);
  assert.equal(await loc('#results').getByText('有标记',{exact:true}).count(),0);
}
async function main(){
  fs.mkdirSync(out,{recursive:true});fs.mkdirSync(notes);
  const originals=Object.fromEntries(Object.entries(files).map(([file,body])=>[file,body.join('\n')+'\n']));
  for(const [file,body] of Object.entries(originals))fs.writeFileSync(path.join(notes,file),body);
  await step('仅索引临时园艺笔记',async()=>{
    const sync=JSON.parse(execFileSync(py,[...args,'index','--folder',notes,'--space','园艺'],{...options,encoding:'utf8'})).sync;
    assert.equal(sync.documents,5);return {space:sync.space,documents:sync.documents,generation:sync.generation};
  });
  browser=await chromium.launch({executablePath:exe,headless:true,args:['--disable-background-networking','--disable-component-update']});
  report.chrome=browser.version();
  if(rapid){
    for(let n=0;n<9;n++){
      const section=['search','marks','history'][n%3];
      await step('第 '+(n+1)+' 次，'+section+' 刷新至 DOM 就绪即退出',async()=>{
        await boot();
        await nav(section);
        await stop(true);
        return report.exits.at(-1);
      });
    }
    assert.deepEqual(report.unexpectedRequests,[]);
    assert.deepEqual(report.errors,[]);
    return;
  }
  await step('打开本机只读索引',boot);
  await step('查原文、展开、向后翻页、向前翻页并逐行比对',context);
  await step('正确的 24 通过，改成 42 提示核对',verifyQuote);
  await step('修改来源、支持类型、待核范围或请求过程中改字，旧结论不再显示',recheck);
  await step('拒绝倒置行号，摘录单行，下载与预览逐字相同',excerpt);
  await step('标记单行 14 天并重查',mark);
  await step('首次退出，重启服务并更换浏览器上下文',async()=>{await stop(true);return await boot()});
  await step('重启后确认标记仍生效，然后撤销并重查',revoke);
  await lifecycle();
  await step('刷新后退出服务，原文件与文件清单无变化',async()=>{
    await stop(true);
    assert.deepEqual(fs.readdirSync(notes).sort(),Object.keys(originals).sort());
    for(const [name,data] of Object.entries(originals))assert.equal(fs.readFileSync(path.join(notes,name),'utf8'),data);
    assert.deepEqual(report.unexpectedRequests,[]);
    assert.deepEqual(report.errors,[]);
  });
}
main().catch(async e=>{
  process.exitCode=1;
  report.failure=redact(e.stack);console.error(report.failure);
  if(p&&!p.isClosed()){
    report.visible=redact(await p.locator('body').innerText()).slice(-1800);
    console.error(report.visible);await shot('failure');
  }
}).finally(async()=>{
  await stop();await browser?.close();
  fs.rmSync(dir,{recursive:true,force:true});
  report.sourceUnchanged=JSON.stringify(report.ui)===JSON.stringify(fingerprint());
  report.tempRemoved=!fs.existsSync(dir);
  report.end=new Date().toISOString();save();
});
const records=[
  {op:'new',q:question,line:original,value:'南门花廊',date:'2024-03-01',wrote:'2024-03-01'},
  {op:'replace',q:'春季花展竹林北厅公告',line:next,value:'竹林北厅',date:'2024-03-10',wrote:'2024-03-12',old:'南门花廊'},
  {op:'withdraw',q:'撤回公函正式撤回春季花展集合地点',line:withdrawn,value:withdrawn,date:'2024-03-20',wrote:'2024-03-22',old:'竹林北厅'},
];
async function record(row){
  await search(row.q);
  const a=hit(row.line);await a.waitFor();
  await btn('登记事项',a).click();await dialogTitle('登记一项有出处的记录');
  await range(2);
  const byName=name=>dialog().getByLabel(name,{exact:true});
  const choose=(name,value)=>dialog().getByRole('combobox',{name}).selectOption(value);
  if(row.op!=='new'){
    await choose('登记方式',row.op);
    await dialog().getByRole('checkbox',{name:new RegExp(row.old)}).check();
    assert.equal(await byName('事项').inputValue(),subject);
    assert.equal(await byName('字段').inputValue(),field);
  }else{
    await byName('事项').fill(subject);await byName('字段').fill(field);
  }
  await byName('值或撤回原句').fill(row.value);
  await choose('来源性质','original');await choose('核实状态','confirmed');
  await byName('生效日').fill(row.date);await byName('登记日').fill(row.wrote);
  await clickIn('预览登记',()=>dialogTitle('最后核对一次'));
  assert.equal(await txt('#detail pre'),row.line);
  assert.ok((await txt('#detail')).includes(row.date));
  if(row.old)assert.ok((await txt('#detail')).includes(row.old));
  if(row.op==='new'){
    await db('返回修改').click();await dialogTitle('登记一项有出处的记录');
    assert.equal(await byName('事项').inputValue(),subject);assert.equal(await byName('值或撤回原句').inputValue(),row.value);
    await clickIn('预览登记',()=>dialogTitle('最后核对一次'));
  }
  await shot(({new:'06-new',replace:'07-replace',withdraw:'08-withdraw'})[row.op]);
  await clickIn('确认写入沿革',()=>dialog().waitFor({state:'hidden'}));
  assert.match(await txt('#results'),/已登记/);
  return {op:row.op,value:row.value,effective:row.date,recorded:row.wrote};
}
async function history(n){
  await nav('history');
  await loc('#entries article').nth(n-1).waitFor();
  assert.equal(await loc('#entries article').count(),n);
  await loc('#effective').fill('');await loc('#known').fill('');
  await api('timeline',()=>btn('按上方日期核对',loc('#entries')).first().click());
  await loc('#timeline article').waitFor();
  assert.equal(await loc('#subject').inputValue(),subject);assert.equal(await loc('#field').inputValue(),field);
  const summary=await txt('#timeline .bodytext');
  assert.ok(summary.includes(n===3?'撤回':records[n-1].value),summary);
  return summary;
}
async function asOf(date,wrote,expected){
  await loc('#effective').fill(date);await loc('#known').fill(wrote);
  await api('timeline',()=>btn('查当时的记录').click());
  const status=expected===-1?'暂无记录':expected===2?'已撤回':'已确认';
  const first=loc('#timeline .chip').first();await first.getByText(status,{exact:true}).waitFor();
  const answer=await txt('#timeline .bodytext');
  if(expected===-1)assert.equal(await loc('#timeline .lines').count(),0);
  else{
    assert.ok(answer.includes(expected===2?'撤回':records[expected].value),answer);
    assert.ok((await txt('#timeline')).includes(records[expected].line));
  }
  return {date,wrote,status,answer};
}
async function lifecycle(){
  for(let n=0;n<3;n++){
    await step(['登记最初地点并核对返回修改','用竹林公告更正旧地点','用正式撤回公函撤回更正后的地点'][n],()=>record(records[n]));
    await step('查看第 '+(n+1)+' 条登记后的现况',()=>history(n+1));
  }
  await step('再次退出，重启服务并更换浏览器上下文',async()=>{await stop(true);return await boot()});
  await step('撤销状态跨重启保留',async()=>{
    await nav('marks');assert.match(await txt('#markList'),/1 条已撤销/);assert.equal(await loc('#markList article').count(),0);
  });
  await step('重启后有三条沿革，目前为已撤回',async()=>{
    const summary=await history(3);await shot('09-current',true);return summary;
  });
  const checks=[
    ['2024-02-29','2024-03-31',-1],['2024-03-01','2024-03-01',0],
    ['2024-03-09','2024-03-31',0],['2024-03-10','2024-03-11',0],['2024-03-10','2024-03-12',1],
    ['2024-03-19','2024-03-31',1],['2024-03-20','2024-03-21',1],['2024-03-20','2024-03-22',2],
  ];
  for(const [date,wrote,want] of checks){
    await step('适用日 '+date+'，登记截至 '+wrote,()=>asOf(date,wrote,want));
    if(date==='2024-03-10')await shot((wrote.endsWith('11')?'10':'11')+'-known-'+wrote,true);
  }
  await step('修改登记截至后不显示旧沿革结论',async()=>{
    await loc('#known').fill('2024-03-21');
    assert.equal(await loc('#timeline article').count(),0);
    await asOf('2024-03-20','2024-03-22',2);
  });
  await step('按当前事项搜索，检查是否正确提示撤回',async()=>{
    await search('春季花展集合地点','current');
    const messages=await loc('#results .hint').allInnerTexts();
    await shot('14-current-search');
    assert.ok(messages.some(t=>t.includes('撤回')),messages.join(' '));
    assert.equal(await hit(original).count(),0,'原登记的过时依据再次出现');
    assert.equal(await hit(next).count(),0,'已撤回的旧依据再次出现');
    return messages;
  });
  await step('核对旧版仍可查到原始行',async()=>{
    await search('春季花展集合地点','history');
    assert.ok(await hit(original).isVisible());assert.ok(await hit(next).isVisible());
    await shot('15-history-search');
    await loc('#q').fill('春季花展新地址');
    assert.equal(await loc('#results article').count(),0,'修改查询后仍显示上一次结果');
    await nav('history');
    await loc('#entries article').nth(2).waitFor();
    await asOf('2024-03-20','2024-03-22',2);
  });
  await step('窄屏查看沿革，无横向溢出',async()=>{
    await p.setViewportSize({width:390,height:844});
    await shot('12-narrow',true);
    const extent=await p.evaluate(()=>[document.documentElement.scrollWidth,window.innerWidth]);
    assert.ok(extent[0]<=extent[1]);return extent;
  });
}
