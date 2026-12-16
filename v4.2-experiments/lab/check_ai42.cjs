// Exercise the generated offline application with a disposable browser context.
const {chromium} = require('playwright');
const assert = require('node:assert/strict');
const {pathToFileURL} = require('node:url');
const path = require('node:path');
const fs = require('node:fs');
const file = pathToFileURL(path.resolve(__dirname, '..', '试用主动联想.html')).href;
const localChrome = '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome';
const output = process.env.VAKS_QA_SHOTS;
async function run(){
  const browser = await chromium.launch({
    executablePath: fs.existsSync(localChrome) ? localChrome : undefined,
    args: ['--disable-background-networking','--no-first-run'],headless:true});
  try {
    for(const [width,height] of [[1300,910],[390,844],[320,720],[790,910]]){
      const ctx = await browser.newContext({viewport:{width,height},offline:true,locale:'zh-CN',deviceScaleFactor:1});
      const page=await ctx.newPage();
      page.setDefaultTimeout(4000);
      const errors=[];
      page.on('pageerror',err=>errors.push(String(err)));
      page.on('console',msg=>{if(msg.type()==='error')errors.push(msg.text())});
      await page.route('**/*',r=>{
        if(r.request().url()===file)return r.continue();
        errors.push(r.request().url());
        return r.abort();
      });
      await page.goto(file);
      assert.deepEqual(errors,[]);
      const $=sel=>page.locator(sel);
      const text=async sel=>(await $(sel).innerText()).replace(/\s+/g,'');
      const click=async sel=>$(sel).click();
      const pick=async k=>$('#pick').selectOption(k);
      const fit=async()=>assert(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1),'overflow at '+width);
      async function shot(name){
        if(output)await page.screenshot({path:path.join(output, name+'-'+width+'.png'),fullPage:true});
      }
      await fit();
      assert.match(await text('h1'),/末班船/);
      assert.match(await text('#decision'),/至少错过/);
      await shot('boat');
      await click('.flow details summary >> nth=0');
      assert.match(await text('.flow details[open]'),/arrival.md/);
      await click('button[data-event="0"]');
      assert.match(await text('#outcome'),/二十二点十分/);
      assert.match(await text('#decision'),/已暂停/);
      assert.match(await text('.flow.changed'),/停止检票/);
      await shot('delay');
      await click('button[data-event="1"]');
      assert.match(await text('#outcome'),/仍待核实/);
      assert.equal(await $('.flow.changed').count(),0);
      await click('button[data-event="-1"]');
      assert.equal(await $('#outcome').count(),0);
      await click('[data-move="1"]');
      assert.equal(await $('#pick').inputValue(),'R03');
      await click('[data-move="-1"]');
      assert.equal(await $('#pick').inputValue(),'R02');
      const db=await page.evaluate(()=>JSON.parse(document.querySelector('#data').textContent));
      let checks=0;
      if(width===1300||width===390){
        for (const [k,c] of Object.entries(db.items).filter(([k])=>k[0]==='R')){
          await pick(k);
          for (const mode of ['compact','active','mixed_reserve']){
            await click('[data-mode="'+mode+'"]');
            await fit();
            const choice=c.versions[mode].output;
            assert((await $('#decision').innerText()).includes(choice.idea||choice.reason));
            assert.equal(await $('[data-event]:not([hidden])').count(),c.changes[mode].length);
            for (const [i,change] of c.changes[mode].entries()){
              await click('[data-event="'+i+'"]');
              assert((await $('#outcome').innerText()).includes(change.reason));
              assert.equal(await $('.flow.changed').count(),change.affected.filter(x=>x!=='D').length);
              assert.equal((await text('#outcome')).includes('与预先判据不符'),change.verdict!==change.expected);
              await fit(); checks++;
            }
          }
        }
        assert.equal(checks,48);
      }
      await pick('R08');
      await click('[data-event="0"]');
      assert.match(await text('#outcome'),/漏停/);
      await shot('gap');
      await click('[data-go="compare"]');
      assert.equal(await $('#pick').inputValue(),'R08');
      await click('[data-example="F03"]');
      assert.match(await text('main'),/三叶结/);
      await shot('compare');
      await fit();
      assert.equal(await $('#pick option').count(),22);
      for(const [k,c] of Object.entries(db.items)){
        await pick(k);
        assert.equal(await $('h1').innerText(),c.title);
        assert.equal(await $('.compare').count(),2);
        await fit();
      }
      await pick('F09');
      assert.match(await text('main'),/步数作废/);
      assert.match(await text('main'),/读到但未引用/);
      assert.match(await text('main'),/当时没有读到/);
      await pick('F10');
      assert.match(await text('main'),/减半/);
      await pick('R11');
      assert.match(await text('main'),/漏看冲突/);
      await click('[data-tab="extra"]');
      await fit();
      assert.match(await text('#live-result'),/十二人/);
      assert.equal(await $('.slot.out').count(),1);
      assert.equal(await $('.slot i:not(.free)').count(),13);
      await shot('names');
      await click('#toggleExtra');
      await fit();
      assert.match(await text('#live-result'),/原建议已暂停/);
      assert.match(await text('.flow.changed'),/总长十六秒/);
      assert.equal(await $('.slot.out').count(),0);
      assert.equal(await $('.slot i.free').count(),2);
      await shot('extended');
      await click('#toggleExtra');
      assert.equal(await $('.flow.changed').count(),0);
      await click('[data-tab="report"]');
      assert.equal(await $('tbody tr').count(),9);
      assert.match(await text('main'),/3\/6→4\/6/);
      await click('summary >> nth=0');
      assert.match(await text('main'),/41次/);
      await shot('cost');
      await fit();
      await click('[data-go="story"]');
      assert.equal(await $('#pick').inputValue(),'R08');
      assert.equal(await $('#outcome').count(),0);
      await page.goto(file+'#live');
      await page.reload();
      assert.match(await text('#live-result'),/须多留四秒/);
      assert.deepEqual(errors,[]);
      await ctx.close();
      console.log(width+'px 通过。更新交互 '+checks+' 次，查法对照 22 例，无外部请求和脚本错误。');
    }
  }finally{await browser.close()}
}
run().catch(error=>{console.error(error);process.exitCode=1});
