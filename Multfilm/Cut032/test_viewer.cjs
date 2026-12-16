const {chromium}=require('playwright'),path=require('node:path'),fs=require('node:fs'),assert=require('node:assert'),{pathToFileURL}=require('node:url');
(async()=>{
const root=process.argv[2],tmp=process.env.TEMP;
const browser=await chromium.launch({headless:true,chromiumSandbox:true,executablePath:'C:\\Program Files\\Google\\Chrome\\Application\\chrome.exe',args:['--disable-background-networking','--disable-sync','--no-first-run','--disable-component-update','--disable-gpu','--disable-breakpad','--mute-audio']});
try{
 const page=await browser.newPage({viewport:{width:1440,height:960}});
 const errors=[];
 page.on('pageerror',e=>errors.push(e.message));
 page.on('requestfailed',r=>{if(!r.url().endsWith('.wav')&&!r.url().endsWith('.mp4'))errors.push(r.url())});
 await page.goto(pathToFileURL(path.join(root,'Watch.html')).href);
 await page.waitForFunction(()=>[...document.querySelectorAll('video')].every(e=>e.readyState>=2),null,{timeout:10000});
 await page.waitForSelector('#list button',{timeout:3000});
 const marks=await page.locator('#list button').count();assert(marks==24,marks);
 await page.click('[data-view="50"]');
 for(let i=0;i<marks;i++) {
  await page.locator('#list button').nth(i).click();
  await page.waitForFunction(()=>!v.seeking&&!old.seeking);
  assert(await page.evaluate(i=>{const t=(marks[i][3]??marks[i][0]);return Math.abs(v.currentTime*24-t)<.1&&Math.abs(v.currentTime-old.currentTime)<.01&&$('details').innerText.includes(cuts.find(q=>q.end>t).id)},i))
 }
 await page.locator('#list button').nth(19).click();await page.waitForFunction(()=>!v.seeking&&!old.seeking);
 await page.screenshot({path:path.join(tmp,'engine32.png')});
 await page.click('#prev');await page.click('#next');await page.waitForFunction(()=>!v.seeking&&!old.seeking);
 assert(await page.evaluate(()=>frame===1310));
 await page.selectOption('#speed','.5');
 await page.click('#play');
 for(const key of ['only','before','softer','after']){
  await page.click('[data-snd="'+key+'"]');
  await page.waitForFunction(k=>playing&&!v.paused&&!old.paused&&all.every(el=>el.id===k?(!el.paused&&!el.muted):el.muted),key,{timeout:7000});
  await page.waitForTimeout(400);
  assert(await page.evaluate(()=>Math.abs(snd.currentTime-v.currentTime)<.1));
 }
 await page.click('#play');assert(await page.evaluate(()=>v.paused));
 await page.selectOption('#speed','1');
 await page.locator('#list button').nth(5).click();await page.click('#repeat');await page.waitForTimeout(1920);
 assert(await page.evaluate(()=>playing&&(frame>=441&&frame<473)));
 await page.click('#play');await page.click('#repeat');
 await page.setViewportSize({width:390,height:844});
 await page.click('[data-view="0"]');assert(await page.evaluate(()=>document.body.scrollWidth<=innerWidth));
 await page.click('[data-view="100"]');assert(await page.evaluate(()=>mode===100));
 assert.equal(errors.length,0,errors);
 console.log('24 markers, step, timing, 4 sound options, slider, loop, mobile layout OK');
}finally{await browser.close()}
})().catch(e=>{console.error(e.message,e.stack);process.exitCode=1})