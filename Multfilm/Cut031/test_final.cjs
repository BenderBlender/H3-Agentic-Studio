const {chromium}=require('playwright'),path=require('node:path'),fs=require('node:fs'),assert=require('node:assert'),{pathToFileURL}=require('node:url');
(async()=>{
 const tmp=process.env.TEMP, root=process.argv[2];
 const browser=await chromium.launch({headless:true,chromiumSandbox:true,executablePath:'C:\\Program Files\\Google\\Chrome\\Application\\chrome.exe',args:['--disable-background-networking','--disable-sync','--no-first-run','--disable-component-update','--disable-gpu','--disable-breakpad']});
 try{
 const page=await browser.newPage({viewport:{width:1440,height:900}});
 const log=[];page.on('pageerror',e=>log.push(e.message));page.on('requestfailed',r=>{if(!r.url().endsWith('.mp4'))log.push(r.url())});
 await page.goto(pathToFileURL(path.join(root,'FILM.html')).href);
 await page.waitForFunction(()=>document.querySelector('video').readyState>=2,null,{timeout:7000});
 await page.waitForSelector('#cards button',{timeout:4000});
 await page.screenshot({path:path.join(tmp,'after.png')});
 let rows=JSON.parse(fs.readFileSync(path.join(root,'Review','FinalTimeline.json'),'utf8'));
 assert.equal(await page.locator('#cards button').count(),64);
 assert.equal(await page.evaluate(()=>Array.from(document.querySelectorAll('#cards img')).filter(i=>i.naturalWidth===400).length),64);
 assert(Math.abs(await page.locator('video').evaluate(v=>v.duration)-69.375)<.03);
 await page.click('summary');
 for(let i=0;i<rows.length;i++){
 let row=rows[i];await page.locator('#cards button').nth(i).click();
 let [id,title,time,txt]=await page.evaluate(()=>['kind','title','v','text'].map(id=>id==='v'?document.getElementById(id).currentTime:document.getElementById(id).textContent));assert(id.includes(row.id)&&id.includes(row.key),id);assert.equal(title,row.title);assert(Math.abs(24*time-row.start)<.01,time);
 assert(row.kind==='photo'?txt.includes('вставка'):txt.includes('non_diegetic_music:'),txt.slice(0,64));
 assert.equal(await page.locator('#refs img').count(),row.refs.length);
 }
 console.log('Verified all 64 board items, prompts, seeks and reference counts.');
 await page.click('summary');
 await page.selectOption('#jump','15');
 await page.waitForFunction(()=>!document.querySelector('video').seeking);
 const t=await page.locator('video').evaluate(v=>v.currentTime);
 await page.click('#switch');await page.waitForFunction(()=>{const v=document.querySelector('video');return v.src.includes('Animatic')&&v.readyState>=2&&!v.seeking});
 assert(Math.abs(await page.locator('video').evaluate(v=>v.currentTime)-t)<.015)
 await page.click('#switch');await page.waitForFunction(()=>{const v=document.querySelector('video');return !v.src.includes('Animatic')&&v.readyState>=2&&!v.seeking});
 assert(Math.abs(await page.locator('video').evaluate(v=>v.currentTime)-t)<.015)
 console.log('Comparison position',t)
 await page.click('#back');await page.click('#next');
 await page.selectOption('#jump','25');await page.click('#one');await page.waitForTimeout(1130);assert(await page.locator('video').evaluate(v=>v.paused));assert((await page.innerText('#kind')).includes('C26'));
 await page.click('#loop');await page.waitForTimeout(1070);assert((await page.innerText('#kind')).includes('C26'));await page.click('#loop');
 await page.click('#all');await page.waitForTimeout(1050);assert(!(await page.innerText('#kind')).includes('C26'));
 for(const k of ['new','reuse','photo','all']){await page.click('[data-k='+k+']');assert.equal(await page.locator('#cards button:visible').count(),rows.filter(r=>r.kind===k||k==='all').length)}
 await page.setViewportSize({width:390,height:844});await page.locator('#cards button').nth(5).click();await page.click('summary');
 assert(await page.evaluate(()=>document.body.scrollWidth<=innerWidth),await page.evaluate(()=>document.body.scrollWidth));
 console.log('Player, loop, step, filters and mobile layout checked.',log);assert.equal(log.length,0)
 }finally{await browser.close()}
})().catch(e=>{console.error(e.message,e.stack);process.exitCode=1});