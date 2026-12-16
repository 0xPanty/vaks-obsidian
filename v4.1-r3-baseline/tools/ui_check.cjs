'use strict';
const {chromium}=require('playwright');
const {spawn}=require('child_process');
const fs=require('fs'),path=require('path'),assert=require('node:assert/strict');
const root=path.resolve(__dirname,'..');
const demo=process.argv.includes('--demo');
const base=path.join(root,process.argv.includes('--release')?'results/release':'results/followup',demo?'lesson-check':'ui-check');
fs.mkdirSync(base,{recursive:true,mode:0o700});
const local=spawn(path.join(root,demo?'演练更正与记忆.command':'打开 VAKS.command'),['--no-browser','--idle','200'],{cwd:require('node:os').tmpdir()});
let errors=[];
local.stderr.on('data',c=>process.stderr.write(c));
const origin=new Promise((resolve,reject)=>{
  let text='';
  local.stdout.on('data',c=>{text+=c.toString();const m=text.match(/http:\/\/127\.0\.0\.1:\d+\/#[\w-]{40,55}/);if(m)resolve(m[0])});
  local.on('error',reject);local.once('exit',code=>reject(Error('service exit '+code)));
  setTimeout(()=>reject(Error('service timeout')),100000).unref();
});
async function run(){
  let browser;
  const captures=[];
  try {
    const url=await origin;
    browser=await chromium.launch({executablePath:'/Applications/Google Chrome.app/Contents/MacOS/Google Chrome',headless:true,args:['--disable-background-networking','--disable-component-update']});
    const context=await browser.newContext({viewport:{width:1360,height:935},locale:'zh-CN'});
    const page=await context.newPage();
    page.setDefaultTimeout(demo?9000:90000);
    page.on('pageerror',e=>errors.push(e.message));
    page.on('requestfailed',r=>console.log('failed',new URL(r.url()).pathname,r.failure().errorText));
    page.on('response',r=>{if(new URL(r.url()).pathname.startsWith('/api/'))console.log(r.status(),new URL(r.url()).pathname)});
    page.on('request',r=>{if(!r.url().startsWith(new URL(url).origin+'/')&&!r.url().startsWith('blob:'))errors.push('unexpected request')});
    const capture=async name=>{
      const size=await page.evaluate(()=>({vw:innerWidth,scrollWidth:document.documentElement.scrollWidth}));
      captures.push({name,...size});
      await page.screenshot({path:path.join(base,name+'.png')});
      assert(size.scrollWidth<=size.vw+1,'overflow: '+name);
    };
    await page.goto(url);
    await page.waitForSelector('#starters:visible',{timeout:12000});
    assert.equal(new URL(page.url()).hash,'');
    await capture('home');
    await page.setViewportSize({width:390,height:844});
    await capture('mobile');
    await page.setViewportSize({width:1360,height:935});
    if(demo){
      const btn=(label,scope=page)=>scope.getByRole('button',{name:label,exact:true});
      const wait=(where,text)=>page.locator(where).filter({hasText:text}).first().waitFor({timeout:9000});
      assert(await page.isChecked('#memory'));
      await page.locator('.example').first().click();
      await wait('#results .hint','变更线索');await wait('#results .hint','有记录支持，南草坪');
      await capture('new-lead');
      const notice=page.locator('#results article').filter({hasText:'西穹顶'}).first();
      await btn('登记事项',notice).click();
      const d=page.locator('dialog[open]');
      const field=name=>d.getByLabel(name,{exact:true});
      await d.getByRole('combobox',{name:'登记方式'}).selectOption('replace');
      await d.getByRole('checkbox',{name:/南草坪/}).check();
      await field('值或撤回原句').fill('西穹顶');
      await d.getByRole('combobox',{name:'来源性质'}).selectOption('original');await d.getByRole('combobox',{name:'核实状态'}).selectOption('confirmed');
      await field('生效日').fill('2025-03-01');
      await btn('预览登记',d).click();
      await btn('确认写入沿革',d).click();
      await wait('#results','已登记');
      await page.locator('#submit').click();
      await wait('#results .hint','有记录支持，西穹顶');
      await capture('changed');
      await page.locator('#showExamples').click();await page.locator('.example').nth(1).click();
      await wait('#results .hint','对应多个对象');
      await page.locator('#showExamples').click();await page.locator('.example').nth(2).click();
      await wait('#results article','志愿者可免预约回执');
      await page.locator('nav a[href="#history"]').click();
      await page.waitForSelector('#entries .record');
      await btn('补录前 · 3 月 20 日').click();
      await wait('#timeline','北观星台');
      await btn('补录后 · 4 月 3 日').click();
      await wait('#timeline','南草坪');
      await page.setViewportSize({width:390,height:844});await page.waitForSelector('#status',{state:'hidden'});
      await page.locator('#timeline').scrollIntoViewIfNeeded();await capture('history-mobile');
    }else{
    await page.check('#compare');
    await page.locator('.example').first().click();
    await page.waitForSelector('.split .column:nth-child(2) article');
    await capture('compare');
    assert((await page.locator('#version').innerText()).includes('冻结副本'));
    await page.locator('#showExamples').click();
    await page.waitForSelector('#starters:visible',{timeout:12000});
    await page.locator('#showExamples').click();
    await page.waitForSelector('#starters',{state:'hidden'});
    const first=page.locator('.column').first();
    await first.locator('article').first().getByText('展开前后文').click();
    await page.waitForSelector('dialog[open] .lines');
    await capture('context');
    await page.locator('#dismiss').click();
    await first.locator('article').first().locator('input').check();
    await first.getByText('摘录所选').click();await page.getByText('预览摘录').click();
    await page.getByText('下载 Markdown').waitFor();await page.locator('#dismiss').click();
    await first.getByText('核对引文').click();await page.waitForSelector('dialog[open] textarea');
    await page.locator('#dismiss').click();
    await page.setViewportSize({width:390,height:844});
    await capture('results-mobile');
    await page.check('#brief');
    assert(!(await page.isChecked('#compare')));
    await page.locator('#submit').click();
    const full=page.getByRole('button',{name:'查全本次结果'});
    await full.waitFor();
    assert((await page.locator('#results article').count())<=2);
    await capture('brief-mobile');
    await full.click();
    await page.waitForSelector('#results article:nth-of-type(3)');
    assert(!(await page.isChecked('#brief')));
    await page.locator('nav a[href="#marks"]').click();await page.waitForSelector('#markList > *');
    await page.locator('nav a[href="#history"]').click();await page.waitForSelector('#entries > *');
    await capture('history-mobile');
    }
    await page.reload();await page.waitForSelector('#entries > *');
    await page.locator('#exit').click();
    try{await page.getByText('VAKS 已在本机退出',{exact:false}).waitFor({timeout:7000})}
    catch(e){console.log((await page.locator('body').innerText()).slice(-170));throw e}
    if(local.exitCode===null)await new Promise((resolve,reject)=>{
      local.once('exit',resolve);setTimeout(()=>reject(Error('service did not exit')),9000).unref()
    });
    assert.equal(local.exitCode,0);
    assert.deepEqual(errors,[]);
    console.log('UI OK',captures);
  }catch(e){console.log('UI test failed',e.message.slice(0,240));if(demo)console.log(await browser.contexts()[0].pages()[0].locator('dialog').innerText({timeout:900}));throw e}finally{
    fs.writeFileSync(path.join(base,'summary.json'),JSON.stringify({errors,captures},null,2));
    if(browser)await browser.close();
    if(local.exitCode===null)local.kill('SIGINT');
  }
}
run().catch(e=>{console.error(e);process.exitCode=1});
