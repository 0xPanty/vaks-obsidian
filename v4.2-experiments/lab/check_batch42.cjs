// Offline development walkthrough. No browser profile or owner data is used.
const { chromium } = require('playwright');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const {pathToFileURL} = require('node:url');
const file = pathToFileURL(path.resolve(__dirname, '..','试用批量联想.html')).href;
const chrome='/Applications/Google Chrome.app/Contents/MacOS/Google Chrome';
const output=process.env.VAKS_QA_SHOTS;
async function test() {
 const browser=await chromium.launch({
   headless:true,executablePath:fs.existsSync(chrome)?chrome:undefined,
   args:['--disable-background-networking','--no-first-run']
 });
 try{
  for(const [width,height] of [[1300,920],[390,844],[320,720],[790,910]]){
   const ctx=await browser.newContext({viewport:{width,height},offline:true,locale:'zh-CN',deviceScaleFactor:1});
   const page=await ctx.newPage();
   page.setDefaultTimeout(5000);
   const errors=[];
   page.on('pageerror',e=>errors.push(String(e)));
   page.on('console',msg=>{if(msg.type()==='error')errors.push(msg.text())});
   await page.route('**/*',route=>{
     if(route.request().url()===file)return route.continue();
     errors.push(route.request().url());return route.abort();
   });
   const text=sel=>page.locator(sel).first().innerText();
   const click=(k,i)=>page.locator('[data-'+k+'="'+i+'"]').first().click();
   const check=async name=>{
    assert.deepEqual(errors,[]);
    const w=await page.evaluate(()=>document.documentElement.scrollWidth);
    assert.ok(w<=width+1,name+' overflows '+w+' > '+width);
    assert.equal(await page.locator('nav [aria-pressed="true"]').count(),1);
   };
   const shot=async name=>{
    if(output)await page.screenshot({path:path.join(output,'batch-'+width+'-'+name+'.png'),fullPage:true});
   };
   await page.goto(file);
   await check('first');
   await shot('studio');
   assert.match(await text('.idea'),/X27/);
   assert.match(await text('.strip'),/5,131/);
   for(let i=0;i<4;i++){
     await click('ref',i);
     const selected=await text('.evidence[aria-pressed=true] b');
     assert.ok((await text('#explanation h4')).includes(selected.split(' · ')[1]));
     await check('studio ref');
   }
   await click('step',0);
   assert.equal(await page.locator('main details').count(),2);
   assert.match(await text('.duo'),/检修/);
   await page.locator('main summary').first().click();
   assert.match(await text('main details[open]'),/取消当天全部预约/);
   await shot('ambiguous');
   await check('ambiguous');
   await click('step',2);
   assert.match(await text('main'),/两份通知补了哪些信息/);
   await check('before after');
   await click('example',0);
   await shot('lamps');
   assert.match(await text('.idea'),/十四个/);
   assert.match(await text('#explanation'),/M79/);
   for(const k of [0,1,2]){
    await click('example',k);
    assert.equal(await page.locator('.evidence').count(),k===1?5:4);
    if(k===2){
      assert.match(await text('.idea'),/只挪停顿/);
      await shot('radio');
    }
    for(let i=0;i<(k===1?5:4);i++){
     await click('ref',i);
     const selected=await text('.evidence[aria-pressed=true] b');
     assert.ok((await text('#explanation h4')).includes(selected.split(' · ')[1]));
     await check('ref');
    }
    await click('step',0);
    assert.equal(await page.locator('main details').count(),2);
    await page.locator('main summary').first().click();
    await check('initial');
    if(!k)assert.match(await text('.duo'),/缺口尚不能确定/);
    await click('step',2);
    if(k===2){
      assert.match(await text('main'),/尚未执行/);
      assert.match(await text('main'),/3,393/);
      assert.match(await text('main'),/6,523/);
      await shot('transfer');
    }else if(k){
      assert.match(await text('.answer'),/已暂停/);
      assert.match(await text('main'),/单独注销/);
      assert.match(await text('main'),/无关/);
      await shot('update');
    }else{
      assert.equal(await page.locator('main details').count(),7);
      assert.match(await text('details[open]'),/YW8/);
      await page.locator('main summary').first().click();
      await shot('exclusions');
    }
    await check('last');
    await click('step',1);
    assert.equal(await page.locator('.stopped').count(),0);
   }
   await click('go',1);
   assert.equal(await page.locator('#pick option').count(),21);
   for(let i=0;i<21;i++){
     await page.selectOption('#pick',String(i));
     for(let m=0;m<3;m++){
      await click('method',m);
      assert.equal(await page.locator('#pick').inputValue(),String(i));
      await check('compare '+i+'/'+m);
      const value=await text('.answer');
      if(i<6&&m>0)assert.match(value,/指定依据已引齐/);
      if(i===0&&m===0)assert.match(value,/漏引/);
      if(i===6&&m>0)assert.match(value,/指出分歧/);
      if(i===8)assert.match(value,/暂不判断/);
      if(i>=9&&m===1&&i!==19)assert.match(value,/指定依据已引齐/);
      if(i===19){
        assert.match(value,/漏引 1 份/);
        assert.match(await text('.reason'),/没有引到的原文[\s\S]*松门借长卷纸/);
      }
      if(i===0&&m===2)await shot('compare');
      if(i===6&&m===1)await shot('conflict');
     }
   }
   await click('nav',2);
   await check('metrics');
   assert.match(await text('.metrics'),/26,701/);
   assert.match(await text('main'),/15,621/);
   assert.match(await text('main'),/44 \/ 48/);
   assert.match(await text('main'),/48 \/ 48/);
   await page.locator('main summary').first().click();
   await shot('results');
   await click('miss',1);
   await check('retained miss');
   assert.equal(await page.locator('#pick').inputValue(),'19');
   assert.match(await text('.answer'),/八段/);
   assert.match(await text('.reason'),/松门借长卷纸/);
   await page.locator('.reason summary').click();
   assert.match(await text('.reason'),/16,013/);
   assert.match(await text('.reason'),/东坪长廊/);
   await check('recovery');
   await shot('miss');
   await click('nav',2);
   await click('go',0);
   await check('restore');
   assert.deepEqual(errors,[]);
   console.log(width+'px 通过。四个完整案例、17 条可点依据、63 种对照、借纸追查及成本，无越界或外部请求。');
   await ctx.close();
  }
 }finally{await browser.close();}
}
test().catch(e=>{ console.error(e); process.exitCode=1; });
