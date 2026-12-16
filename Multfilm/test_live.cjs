const {chromium}=require('playwright'),path=require('path'), assert=require('node:assert'), {pathToFileURL}=require('url');
(async()=>{
 const tmp=process.env.TEMP, root=process.argv[2];
 const browser=await chromium.launch({headless:true,chromiumSandbox:true,executablePath:'C:\\Program Files\\Google\\Chrome\\Application\\chrome.exe',args:['--disable-background-networking','--disable-sync','--no-first-run','--disable-component-update','--disable-gpu','--disable-breakpad']});
 try{
 const page=await browser.newPage({viewport:{width:1440,height:900}});
 let errors=[];page.on('pageerror',e=>errors.push(e.message));await page.goto(pathToFileURL(path.join(root,'InProgress.html')).href);
 await page.waitForSelector('.thumb',{timeout:5000});
 await page.waitForFunction(()=>document.querySelector('audio').readyState>=2,null,{timeout:6000});
 console.log('audio seconds',await page.locator('audio').evaluate(e=>e.duration));
 await page.locator('.thumb').nth(4).click();await page.waitForSelector('#motion.show',{timeout:4000});console.log('active',await page.innerText('#label'),await page.innerText('#mode'));await page.screenshot({path:path.join(tmp,'liveui.png'),fullPage:true});
 await page.click('#play');await page.waitForTimeout(450);await page.click('#play');assert(await page.locator('audio').evaluate(e=>e.currentTime>.05&&e.paused));
 for(let i=0;i<20;i++){await page.locator('.thumb').nth(i).click();let text=await page.innerText('#section');assert(text.startsWith('S'+String(i+1).padStart(2,'0')),text);await page.click('#details');assert((await page.innerText('pre')).includes('non_diegetic_music:'));await page.click('#close')}
 await page.click('#sub');await page.click('#prev');await page.click('#repeat');await page.waitForTimeout(350);await page.click('#repeat');await page.click('#play');assert((await page.innerText('#cc')).includes('полностью'));
 for(let id of ['model','crit','master','notes']){await page.click('#'+id);await page.click('#close')}
 await page.setViewportSize({width:390,height:844});await page.locator('.thumb').nth(4).click();
 assert(await page.evaluate(()=>document.body.scrollWidth<=innerWidth));console.log('controls ok',errors);assert.equal(errors.length,0)
 }finally{await browser.close()}
})().catch(e=>{console.error(e);process.exitCode=1});