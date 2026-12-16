// Offline Playwright exercise. Run from the repository root:
// NODE_PATH="$HOME/.cache/codex-runtimes/codex-primary-runtime/dependencies/node/node_modules" node extensions/collect/ui_check.cjs
'use strict';
const fs = require('node:fs');
const path = require('node:path');
const os = require('node:os');
const {spawn,execFileSync} = require('node:child_process');
const {createHash} = require('node:crypto');
const assert = require('node:assert/strict');
const {chromium} = require('playwright');

const root=path.resolve(__dirname,'../..'), out=path.join(root,'results/collect-ui');
const py=path.join(root,'.venv/bin/python'), app=path.join(root,'extensions/补记原文.command');
const env={...process.env,PYTHONUNBUFFERED:'1',HF_HUB_OFFLINE:'1',TRANSFORMERS_OFFLINE:'1',PYTHONDONTWRITEBYTECODE:'1'};
const opts={cwd:root,env};
const files={
  '南园集合.md':['# 南园春游','出发前整理行装。','南园春游在蓝花门集合。','入园请出示蓝色腕带。','散场时回收桌椅。'],
  '南园雨备.md':['# 南园雨备','晴天在室外写生。','小雨时自行携伞。','南园春游如遇大雨，集合地点改在松石厅。','活动结束带走物品。']
};
const names=Object.keys(files), question='南园春游在哪里集合，下大雨怎么办？';
const digest=()=>Object.fromEntries(['app.py','index.html','style.css','ui.js'].map(file=>
  [file,createHash('sha256').update(fs.readFileSync(path.join(__dirname,file))).digest('hex')]));
const report={start:new Date().toISOString(),source:digest(),tests:[],exits:[],screens:[],unexpected:[],errors:[]};
fs.mkdirSync(out,{recursive:true});
const tmp=fs.mkdtempSync(path.join(os.tmpdir(),'collect-vaks-ui-'));
const clean=s=>String(s).replace(/#[\w-]{40,55}/g,'#…').replaceAll(tmp,'<temp>');
let browser,ctx,page,proc,exited,device,marks;
const loc=s=>page.locator(s);
const click=s=>device==='mobile'?loc(s).tap():loc(s).click();
const fill=(s,v)=>loc(s).fill(String(v));
async function check(label,fn){
  const row={device,label,ok:false};report.tests.push(row);
  row.detail=await fn();row.ok=true;console.log('PASS',device,label);
}
async function shot(label){
  const file=device+'-'+label+'.png';
  await page.screenshot({path:path.join(out,file),animations:'disabled',fullPage:label!=='preview'});
  report.screens.push(file);
  assert.ok(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth),'水平溢出 '+file);
}
async function api(name,action){
  const [resp]=await Promise.all([page.waitForResponse(r=>new URL(r.url()).pathname==='/api/'+name),action()]);
  const body=await resp.json();
  assert.ok(resp.ok(),name+' '+resp.status()+' '+(body.error||''));
  return body;
}
async function boot(run,collect,mobile){
  proc=collect?spawn(app,['--no-browser','--run',run],opts):
    spawn(py,['-B','-m','vaks','--run',run,'ui','--no-browser'],opts);
  exited=new Promise(resolve=>proc.once('close',resolve));
  const endpoint=await new Promise((resolve,reject)=>{
    let log='';
    const timer=setTimeout(()=>reject(Error('启动超时 '+clean(log))),20000);
    function read(data){
      log+=String(data);
      const url=log.match(/http:\/\/127\.0\.0\.1:\d+\/#[\w-]{40,55}/)?.[0];
      if(url){clearTimeout(timer);resolve(url)}
    }
    proc.stdout.on('data',read);proc.stderr.on('data',read);
    proc.once('error',err=>{clearTimeout(timer);reject(err)});
    exited.then(code=>{clearTimeout(timer);reject(Error('提前退出 '+code+' '+clean(log)))});
  });
  const origin=new URL(endpoint).origin;
  ctx=await browser.newContext({viewport:mobile?{width:390,height:844}:{width:1366,height:960},
    locale:'zh-CN',isMobile:mobile,hasTouch:mobile,serviceWorkers:'block'});
  await ctx.route('**/*',r=>{
    const target=new URL(r.request().url()).origin;
    if(target===origin)return r.continue();
    report.unexpected.push(target);return r.abort();
  });
  page=await ctx.newPage();
  page.setDefaultTimeout(5500);
  page.on('pageerror',err=>report.errors.push(clean(err.message)));
  page.on('request',r=>{if(new URL(r.url()).pathname==='/api/mark')marks++});
  await api('health',()=>page.goto(endpoint));
  await loc(collect?'#space':'#indicator').getByText(/2 篇/).waitFor();
}
async function stop(graceful=false){
  try{
    if(graceful){
      await api('quit',()=>page.getByRole('button',{name:'退出',exact:true}).click());
      await page.getByText(/已退出补记页|已在本机退出/).waitFor();
      const timer=setTimeout(()=>proc.kill('SIGTERM'),5000);
      try{
        const code=await exited;
        report.exits.push({device,code});assert.equal(code,0);
      }finally{clearTimeout(timer)}
    }
  }finally{
    if(proc&&proc.exitCode===null&&!proc.signalCode){
      proc.kill('SIGTERM');
      const timer=setTimeout(()=>proc.kill('SIGKILL'),2500);
      try{await exited}finally{clearTimeout(timer)}
    }
    proc=null;await ctx?.close();ctx=page=null;
  }
}
async function pick(k){
  await fill('#filter',k?'雨备':'');
  await loc('#file').selectOption({label:names[k]});
  await fill('#needle',k?'松石厅':'蓝花门');
  const h=await api('search',()=>click('#search'));
  const row=k?4:3;
  assert.equal(h.match,row);assert.equal(h.path,names[k]);
  await loc('#result').waitFor();
  assert.equal(await loc('#from').inputValue(),String(row));
  assert.equal(await loc('#lines [data-line="'+row+'"] span').textContent(),files[names[k]][row-1]);
  await click('#lines [data-line="'+row+'"] button');
  if(!k){await fill('#from',3);await fill('#to',4)}
  await click('#add');
  assert.equal(await loc('#list article').count(),k+1);
  assert.ok((await loc('#list').innerText()).includes(names[k]));
}
async function scenario(mobile){
  device=mobile?'mobile':'desktop';marks=0;
  const notes=path.join(tmp,device,'notes'),run=path.join(tmp,device,'state');
  fs.mkdirSync(notes,{recursive:true});
  const content=file=>files[file].join('\n')+'\n';
  for(const file of names)fs.writeFileSync(path.join(notes,file),content(file));
  await check('临时索引及启动补记页',async()=>{
    const data=JSON.parse(execFileSync(py,['-B','-m','vaks','--run',run,'index','--folder',notes,'--space','园艺'],opts));
    assert.equal(data.sync.documents,2);
    await boot(run,true,mobile);return page.viewportSize();
  });
  await check('改原问题清空清单、旧选段及预览资格',async()=>{
    await fill('#question','南园春游在哪里集合？');await pick(0);
    // Let the actual preview request complete after the edit. Never change its content.
    let resume,seen;
    const gate=new Promise(resolve=>resume=resolve),held=new Promise(resolve=>seen=resolve);
    await page.route(new URL('/api/preview',page.url()).href,async route=>{
      seen();await gate;await route.continue();
    },{times:1});
    const pending=api('preview',()=>click('#preview'));
    try{
      await Promise.race([held,pending.then(()=>{throw Error('未等到预览请求')})]);
      await fill('#question',question);
    }finally{resume();await pending}
    await page.evaluate(()=>new Promise(done=>requestAnimationFrame(()=>requestAnimationFrame(done))));
    assert.equal(await loc('#review').isVisible(),false);
    assert.equal(await loc('#list article').count(),0);
    assert.equal(await loc('#result').isVisible(),false);
    assert.equal(await loc('#preview').isDisabled(),true);
    assert.equal(marks,0);
  });
  await check('篇内搜索、手选两行、换篇选单行',async()=>{
    await pick(0);await pick(1);assert.equal(marks,0);
    await shot('list');
  });
  await check('核对原问题和两段逐行原文，返回修改未保存',async()=>{
    const preview=await api('preview',()=>click('#preview'));
    await loc('#review').waitFor();
    assert.equal(await loc('#original').innerText(),question);
    assert.deepEqual(await loc('#hits h3').allTextContents(),[names[0]+' · 第 3–4 行',names[1]+' · 第 4 行']);
    assert.deepEqual(await loc('#hits small').allTextContents(),['3','4','4']);
    assert.deepEqual(await loc('#hits span').allTextContents(),[...files[names[0]].slice(2,4),files[names[1]][3]]);
    await shot('preview');
    await click('#back');await loc('#review').waitFor({state:'hidden'});
    assert.equal(marks,0);
    return preview.hits.map(({path,start,end})=>({path,start,end}));
  });
  await check('再次预览、确认后仅保存一次',async()=>{
    await api('preview',()=>click('#preview'));assert.equal(marks,0);
    assert.equal((await api('mark',()=>click('#confirm'))).saved,true);
    await loc('#success').waitFor();assert.equal(marks,1);
    assert.equal(await loc('#list article').count(),0);
    await shot('saved');
  });
  await check('退出补记页并重开主程序',async()=>{await stop(true);await boot(run,false,mobile)});
  await check('主程序原句自动场景启用标记后两处均完整命中',async()=>{
    assert.equal(await loc('#mode').inputValue(),'auto');
    assert.equal(await loc('#terms').inputValue(),'');
    await fill('#q',question);await loc('#memory').check();
    await api('search',()=>click('#submit'));
    await loc('#results').getByText('已参考标记',{exact:true}).waitFor();
    assert.match(await loc('#results').innerText(),/标过的 2 处原文，本次完整显示 2 处/);
    for(const line of [...files[names[0]].slice(2,4),files[names[1]][3]]){
      await loc('#results article').filter({hasText:line}).getByText('有标记',{exact:true}).first().waitFor();
    }
    await shot('reuse');return '2/2';
  });
  await check('我的标记仅一条，保存位置、90 天期限正确',async()=>{
    await api('marks',()=>click('nav [href="#marks"]'));
    await loc('#markList article').first().waitFor();
    assert.equal(await loc('#markList article').count(),1);
    const text=await loc('#markList article').innerText();
    for(const part of [question,'90 天','南园集合 · 第 3–4 行','南园雨备 · 第 4–4 行'])assert.ok(text.includes(part),text);
  });
  await check('退出主程序，核对两份临时原稿未变',async()=>{
    await stop(true);
    assert.deepEqual(fs.readdirSync(notes).sort(),[...names].sort());
    for(const f of names)assert.equal(fs.readFileSync(path.join(notes,f),'utf8'),content(f));
  });
}
async function main(){
  browser=await chromium.launch({executablePath:'/Applications/Google Chrome.app/Contents/MacOS/Google Chrome',
    headless:true,args:['--disable-background-networking','--disable-component-update','--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE 127.0.0.1']});
  report.browser=browser.version();
  await scenario(false);await scenario(true);
  assert.deepEqual(report.unexpected,[]);assert.deepEqual(report.errors,[]);
  assert.deepEqual(digest(),report.source,'运行时前端版本有变化，请重跑');
}
main().catch(async e=>{
  process.exitCode=1;report.failure=clean(e.stack);console.error(report.failure);
  if(page&&!page.isClosed()){
    console.error(clean(await loc('body').innerText()).slice(-1300));
    await page.screenshot({path:path.join(out,'failure.png'),fullPage:true});
  }
}).finally(async()=>{
  await stop();await browser?.close();
  fs.rmSync(tmp,{recursive:true,force:true});report.tempRemoved=!fs.existsSync(tmp);
  report.end=new Date().toISOString();
  fs.writeFileSync(path.join(out,'run.json'),JSON.stringify(report,null,2)+'\n');
});
