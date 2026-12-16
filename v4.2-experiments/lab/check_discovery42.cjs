// Headless, isolated and offline. No existing browser sessions are used.
const { chromium } = require("playwright");
const assert = require('node:assert/strict');
const path = require("node:path");
const {pathToFileURL} = require("node:url");
const fs = require('node:fs');
const url = pathToFileURL(path.resolve(__dirname, '..', '试用自主发现.html')).href;
const chrome = '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome';
const sizes = [[1320,875],[820,1000],[390,844],[320,720]];
(async () => {
  const browser = await chromium.launch({headless:true,
    executablePath:fs.existsSync(chrome)?chrome:undefined,
    args:['--disable-background-networking','--no-first-run']});
  try {
    for(const [width,height] of sizes) {
      const context = await browser.newContext({viewport:{width,height},offline:true,locale:'zh-CN'});
      const page=await context.newPage();
      page.setDefaultTimeout(5000);
      const errors=[];
      page.on("pageerror",e=>errors.push(e.message));
      page.on("request",req=>{if(req.url()!==url)errors.push('unexpected request '+req.url())});
      page.on('console',m=>{if(m.type()==='error') errors.push(m.text())});
      const main=()=>page.locator("main").innerText();
      const by=k=>page.locator(k);
      const shot=async k=>{
        if(process.env.VAKS_QA_SHOTS)await page.screenshot({path:path.join(process.env.VAKS_QA_SHOTS,'ai3-'+width+'-'+k+'.png'),fullPage:true});
      };
      const click=(k,v)=>by('[data-'+k+'="'+v+'"]').first().click();
      const check=async label=>{
        const overflow=await page.evaluate(()=>{
          let bad=[];
          for(let el of document.querySelectorAll('h1,h2,button,.panel,select,.ratio,mark,nav,.grid,.step,.row,main')){
            const r=el.getBoundingClientRect();
            if(!r.width)continue;
            if(r.left < -1 || r.right > window.innerWidth+1||
               (el.tagName!=='SELECT'&&el.clientWidth>0&&el.scrollWidth>el.clientWidth+2))bad.push([el.tagName,el.className,r.left,r.right,el.scrollWidth,el.clientWidth]);
          }
          if(document.body.scrollWidth>window.innerWidth)bad.push('body');
          return bad;
        });
        assert.deepEqual(overflow,[],width+' '+label+' '+JSON.stringify(overflow));
        assert.deepEqual(errors,[]);
        assert.equal(await by('nav [aria-pressed="true"]').count(),1);
      };
      await page.goto(url);
      await check('home');
      await shot('home');
      assert.match(await main(),/边长 20 厘米/);
      await by('#next').click();
      assert.match(await main(),/体验组不用自备/);
      await check('exception');
      await by('#next').click();
      assert.match(await main(),/暂停沿用/);
      assert.doesNotMatch(await main(),/二十厘米|20 厘米/);
      for(let i=0;i<5;i++){
        await by('button.step[data-step="'+i+'"]').click();
        await check('step '+i);
      }
      await click('page',1);
      await check('compare');
      await shot('compare');
      await by('.wideAnswer summary').click();
      assert.match(await main(),/本次只调用一次模型/);
      await check('wide');
      await by('.wideAnswer summary').click();
      assert.equal(await by('select[data-option="case"]').inputValue(),'08');
      assert.match(await main(),/短拍/);
      assert.equal(await by('.twin section').count(),2);
      let cases=0;
      const order=await by('select[data-option="case"] option').evaluateAll(nodes=>nodes.map(n=>n.value));
      assert.equal(order.length,16);
      assert.deepEqual(order,[...order].sort());
      for(const key of order){
        await by('[data-option="case"]').selectOption(key);
        if(key==='04')assert.match(await main(),/更正/);
        if(key==='11')assert.match(await main(),/歧义/);
        if(Number(key)<=12){
          for(let m of ['near','ai2','basis','sketch']){
            await by('[data-option="method"]').selectOption(m);
            for(let cap of [2,3]){
              await click('slots',cap);
              assert.equal(await by('.twin .response').count(),2);
              assert.doesNotMatch(await main(), /undefined|NaN|\[object Object\]/);
              await check(key+' '+m+' '+cap);
              cases++;
            }
          }
        }else{
          await check('late '+key);
          cases++;
        }
      }
      await click('page',2);
      await check('batch');
      await shot('batch');
      for(let i=0;i<4;i++){
        await click('source',i);
        await check('batch '+i);
      }
      assert.match(await main(),/旧标签/);
      await by('summary').last().click();
      assert.match(await main(),/纸船活动成功/);
      await check('batch detail');
      await click('page',3);
      for(const key of ['loom','echo','false']){
        await click('bridge',key);
        assert.match(await main(),key==='false'?/未补入旧材料/:/多找到一份/);
        await check('bridge '+key);
        if(key==='loom')await shot('bridge');
      }
      await click('sample','mixed');
      assert.match(await main(),/多放 100 份通知/);
      assert.match(await main(),/41,469/);
      for(const story of ['loom','echo','false','line','place','same']){
        await by('select[data-option="scenario"]').selectOption(story);
        for(const route of ['direct','wide','late','context']){
          await by('select[data-option="route"]').selectOption(route);
          assert.equal(await by('section.twin h2,.twin section h2').count(),2);
          const actual=await by('.twin section').last().innerText();
          assert.match(actual,/入库时补查/);
          if(story==='same')assert.match(actual,/没有另加原文/);
          else if(story!=='false')assert.match(actual,/带回指定旧笔记/);
          await check(story+' '+route);
          if(story==='place'&&route==='context')await shot('noise');
        }
        await by('.twin details summary').last().click();
        assert.match(await main(),/开发评分理由/);
        await by('details summary').last().click();
        assert.match(await main(),/新增原文/);
        await check(story+' details');
      }
      await click('sample','small');
      assert.match(await main(),/早先存下的英文原文/);
      await click('page',4);
      await check('results');
      await shot('results');
      for(let group of ['main','valid'])for(let n of [2,3]){
        await click('group',group);
        await click('count',n);
        const rows=await by('.ratio').allInnerTexts();
        assert.equal(rows.length,6);
        assert.equal(rows[2],group==='valid'?(n===2?'6/11':'10/11'):(n===2?'7/12':'11/12'));
        assert.equal(rows[5],group==='valid'?'10/11':'10/12');
        await check('stats '+n);
      }
      await by('[data-example="08"]').click();
      assert.equal(await by('select[data-option="case"]').inputValue(),'08');
      assert.equal(await by('[data-slots="3"]').getAttribute('aria-pressed'),'true');
      await by('details summary').last().click();
      await check('details');
      await context.close();
      console.log(width+'px, '+cases+' 对照组合，5 步追踪，4 处来源，3 组跨语种，24 个混合资料对照，4 个统计视图通过');
    }
  }finally{await browser.close()}
})().catch(e=>{console.error(e);process.exitCode=1});
