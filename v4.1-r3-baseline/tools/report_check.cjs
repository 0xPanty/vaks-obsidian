'use strict';
const {chromium}=require('playwright'),fs=require('node:fs'),path=require('node:path'),assert=require('node:assert/strict');
const {pathToFileURL}=require('node:url');
const root=path.resolve(__dirname,'..'),results=path.join(root,'results/followup');
const preview=process.argv.includes('--preview');
const input=preview?path.join(results,'验收预览.html'):path.join(root,'验收台.html');
const output=path.join(results,preview?'preview-check':'report-check');
fs.mkdirSync(output,{recursive:true,mode:0o700});
async function main(){
 const browser=await chromium.launch({executablePath:'/Applications/Google Chrome.app/Contents/MacOS/Google Chrome',headless:true,args:['--disable-background-networking','--disable-component-update']});
 const errors=[],captures=[],rounds=[];
 try{
 const page=await browser.newPage({viewport:{width:1320,height:930},reducedMotion:'reduce',offline:true});
 page.setDefaultTimeout(6000);
 page.on('pageerror',e=>errors.push(e.message));
 page.on('request',r=>{if(!r.url().startsWith('file:'))errors.push('unexpected request')});
 await page.goto(pathToFileURL(input).href);
 async function capture(name){
   const size=await page.evaluate(()=>[document.documentElement.scrollWidth,window.innerWidth]);
   captures.push({name,size});
   await page.screenshot({path:path.join(output,name+'.png')});
   assert(size[0]<=size[1]+1,'overflow '+name);
 }
 assert.deepEqual(errors,[]);
 await capture('home');
 const total=await page.locator('#tabs button').count();
 if(!preview)assert.equal(total,5);
 for(let i=0;i<total;i++){
   await page.locator('#tabs button').nth(i).click();
   const count=await page.locator('#pick option').count();
   assert.equal(count,[48,32,32,12,12][i]);
   const n=await page.locator('#left option').count();
   const ids=await page.locator('#left option').evaluateAll(l=>l.map(w=>w.value));
   assert.equal(n,[6,5,4,2,3][i]);
   const checked=await page.evaluate(ids=>{
     const sel=document.querySelector('#right'),p=document.querySelector('#pick');
     let inspected=0;
     for(const id of ids){
       sel.value=id;sel.dispatchEvent(new Event('change'));
       for(let i=0;i<p.options.length;i++){
         p.selectedIndex=i;p.dispatchEvent(new Event('change'));
         const art=document.querySelectorAll('#answers article')[1];
         if(!art.querySelector('.answer').textContent.trim()||!document.querySelector('#question').textContent.includes(p.value)||!document.querySelector('#key pre'))throw Error('bad row');
         inspected++;
       }
     }
     return inspected;
   },ids);
   assert.equal(checked,n*count);rounds.push({n,count,checked});
 }
 await page.locator('#tabs button').nth(1).click();
 await page.selectOption('#outcome','lose');
 assert.equal(await page.locator('#pick').inputValue(),'N18');
 assert.equal(await page.locator('#pick option').count(),1);
 await page.locator('#question').scrollIntoViewIfNeeded();
 await page.locator('#answers article:nth-child(1) summary').nth(1).click();
 await page.locator('#key summary').click();
 await capture('miss');
 await page.setViewportSize({width:390,height:844});
 await page.locator('#question').scrollIntoViewIfNeeded();
 await capture('mobile');
 await page.fill('#term','empty-999999');
 assert.equal(await page.locator('#pick option').count(),0);
 await page.locator('#selected button').click();
 assert.equal(await page.locator('#pick option').count(),32);
 await page.locator('#memory summary').first().click();
 assert.equal(await page.locator('#life option').count(),65);
 await page.selectOption('#life',{index:62});
 await capture('story');
 assert.deepEqual(errors,[]);
 console.log('Report UI verified',JSON.stringify({rounds,captures,errors}));
 } finally {await browser.close()}
}
main().catch(e=>{console.error(e);process.exitCode=1});
