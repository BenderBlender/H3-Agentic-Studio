const {chromium}=require('playwright'),path=require('path'),assert=require('node:assert'),{pathToFileURL}=require('url');
(async()=>{
 const tmp=process.env.TEMP,root=process.argv[2];
 const browser=await chromium.launch({headless:true,chromiumSandbox:true,executablePath:'C:\\Program Files\\Google\\Chrome\\Application\\chrome.exe',args:['--disable-background-networking','--disable-sync','--no-first-run','--disable-component-update','--disable-gpu','--disable-breakpad']});
 try{
 const page=await browser.newPage({viewport:{width:1440,height:900}});
 const errors=[];page.on('pageerror',e=>errors.push(e.message));await page.goto(pathToFileURL(path.join(root,'Watch.html')).href);
 const sound=page.locator('video'),wait=()=>page.waitForFunction(()=>{const v=document.querySelector('video');return !v.seeking&&v.readyState>=2},null,{timeout:5500});
 await wait();assert.equal(await sound.evaluate(v=>v.duration),69.375);
 const getTime=()=>sound.evaluate(v=>v.currentTime);
 for(let i=0;i<20;i++){
   await page.locator('.thumb').nth(i).click();await wait();
   let text=await page.innerText('#section');assert(text.startsWith('S'+String(i+1).padStart(2,'0')),text);
   await page.click('#details');assert((await page.innerText('pre')).includes('non_diegetic_music:'));await page.click('#close')
 }
 await page.click('#sub');await page.click('#prev');await page.click('#repeat');await page.waitForTimeout(320);await page.click('#repeat');await page.click('#play');assert((await page.innerText('#cc')).includes('полностью'));
 for(let id of ['model','crit','master','notes']){await page.click('#'+id);await page.click('#close')}
 await page.locator('.thumb').nth(4).click();await wait();let t=await getTime();assert(Math.abs(t-454/24)<.003);
 for(let i of [1,2,0]){
  await page.locator('[data-mix]').nth(i).click();await wait();assert(Math.abs((await getTime())-t)<.009);assert(await sound.evaluate(v=>v.paused));assert((await sound.evaluate(v=>v.src)).endsWith([root.includes('listen_test')?'Timing.mp4':'FromTheDeep_v02.mp4','Lower.mp4','Voice.mp4'][i]));
 }
 await page.keyboard.press('Period');await wait();assert(Math.abs((await getTime())-t-1/24)<.002);
 await page.click('#play');await page.waitForTimeout(500);await page.keyboard.press('2');await wait();await page.waitForTimeout(330);
 assert(await sound.evaluate(v=>!v.paused));assert(await getTime()>t+.35);await page.click('#play');await page.locator('[data-mix]').nth(0).click();await wait();
 await page.evaluate(()=>scrollTo(0,0));await page.screenshot({path:path.join(tmp,'listen.png'),fullPage:true});
 await page.locator('.thumb').nth(8).click();await page.click('#repeat');await page.waitForTimeout(1420);assert((await page.innerText('#section')).startsWith('S09'));await page.click('#repeat');await page.click('#play');
 await page.setViewportSize({width:390,height:844});await page.locator('.thumb').nth(4).click();
 assert(await page.evaluate(()=>document.body.scrollWidth<=innerWidth));console.log('20 shots, player, switches, loop, mobile layout ok',errors);assert.equal(errors.length,0)
 }finally{await browser.close()}
})().catch(e=>{console.error(e);process.exitCode=1});