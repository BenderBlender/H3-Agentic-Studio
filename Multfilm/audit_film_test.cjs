const {chromium}=require('playwright'), path=require('path'),{pathToFileURL}=require('url'),assert=require('assert');
(async()=>{
 const br=await chromium.launch({headless:true,chromiumSandbox:true,executablePath:'C:\\Program Files\\Google\\Chrome\\Application\\chrome.exe',args:['--disable-background-networking','--disable-sync','--no-first-run','--disable-component-update','--disable-gpu','--disable-breakpad']});
 try{
 const p=await br.newPage({viewport:{width:1440,height:946}}),errors=[];
 p.on('pageerror',e=>errors.push(e.message));await p.goto(pathToFileURL(path.join(process.argv[2],'Review.html')).href);
 const ready=async (id)=>p.waitForFunction(sel=>{const a=document.querySelector(sel);return a.readyState>=2&&!a.seeking},id,{timeout:5000});
 await ready('#ab');assert.equal(await p.locator('#ab').evaluate(v=>v.duration),10.5);
 await p.locator('#ab').evaluate(v=>v.currentTime=7.35);await ready('#ab');
 await p.screenshot({path:path.join(process.env.TEMP,'ReviewTop.jpg'),quality:85});
 for(let name of ['Porch','Town']){
  await p.locator('[data-scene="'+name+'"]').click();await ready('#ab');await p.click('#play');await p.waitForTimeout(280);await p.click('#play');await ready('#ab');
  assert(await p.locator('#ab').evaluate(v=>v.currentTime>.05&&v.paused));for(let n of ['a','b','both']){await p.locator('[data-view="'+n+'"]').click()}
  await p.click('#next');await p.click('#back');await p.selectOption('#rate','0.5');
 }
 await p.locator('#i1').scrollIntoViewIfNeeded();await p.locator('#i1').screenshot({path:path.join(process.env.TEMP,'ReviewCard.jpg'),quality:85});
 for(let n=0;n<20;n++){const f=p.locator('[data-f]').nth(n);let num=Number(await f.getAttribute('data-f'));await f.click();await ready('#src');
  assert.equal(Math.floor(await p.locator('#src').evaluate(v=>v.currentTime*24)),num);
  if(n===0){await p.click('#piece');await p.waitForTimeout(320);assert(await p.locator('#src').evaluate(v=>!v.paused));await p.click('#vnext');await p.click('#reset');await ready('#src')}
  await p.click('#close')
 }
 await p.setViewportSize({width:390,height:850});await p.reload();await ready('#ab');assert(await p.evaluate(()=>document.body.scrollWidth<=innerWidth));assert.deepEqual(errors,[]);console.log("Both tests loaded, A/B switches, all 20 still links at target frames, segment controls and mobile width OK")
 }finally{await br.close()}
})().catch(e=>{console.error(e);process.exitCode=1})