// Run from Node 24. node render.mjs --test 0 90 175 ... for paired stills on V:
// node render.mjs                  -> original detailed gray and depth
// node render.mjs --variants cubes,marked -> block gray / depth and marked RGB only
import {createRequire} from 'node:module';
import {fileURLToPath,pathToFileURL} from 'node:url';
import {spawn,execFileSync} from 'node:child_process';
import {parseArgs} from 'node:util';
import {once} from 'node:events';
import fs from 'node:fs';
import path from 'node:path';
const root=fileURLToPath(new URL('.',import.meta.url));
process.chdir(root);
const temp='V:/Tela_Cache/tmp';
process.env.TMP=process.env.TEMP=process.env.TMPDIR=temp;
const require=createRequire(import.meta.url);
const puppeteer=require('V:/Tela_Output/Monociclo_Compare/Blocking_H3_5s/work/node_modules/puppeteer-core');
const args=['--no-sandbox','--no-proxy-server','--disable-extensions','--disable-background-networking','--disable-sync','--use-angle=swiftshader','--enable-unsafe-swiftshader','--no-first-run'];
const {values,positionals}=parseArgs({options:{
  variants:{type:'string'},test:{type:'boolean'},sheets:{type:'boolean'}
},allowPositionals:true});
const test=values.test;
const variants=values.variants===undefined?['detailed']:values.variants.split(',');
if(values.variants!==undefined && variants.some(v=>!['cubes','marked','cubes_color'].includes(v)))
  throw Error('Expected --variants cubes,marked,cubes_color or a single block cast');
const pick=positionals.map(Number);
if((!test && pick.length) || (test && values.sheets) || pick.some(f=>!Number.isInteger(f)||f<0||f>361))
  throw Error('Use --test followed by frame numbers 0 through 361');
const keyframes=[0,45,90,135,175,200,245,285,350];
const frames=test?(pick.length?pick:keyframes):Array.from({length:362},(_,i)=>i);
const passes={detailed:['gray','depth'],cubes:['cubes_gray','cubes_depth'],marked:['marked'],cubes_color:['cubes_color']};
const movie=p=>'previz_chase_'+p+'_362.mp4',sheet=p=>'chase_'+p+'_sheet.jpg';
// Keep the original filenames for a fresh detailed render. If the master
// set already exists, never pass one of its paths as an FFmpeg destination.
const preserve=!test && variants[0]==='detailed' &&
  passes.detailed.some(p=>fs.existsSync(movie(p))||fs.existsSync(sheet(p)));
const dest=preserve?'detailed_rerender':'.';
if(preserve){
  fs.mkdirSync(dest,{recursive:true});
  console.log('Keeping detailed masters. New output in',path.resolve(dest));
}
const files=p=>path.join(values.sheets?'.':dest,movie(p));
function encoder(p){
  const proc=spawn('ffmpeg',['-hide_banner','-loglevel','error','-y','-f','image2pipe','-framerate','24','-vcodec','png','-i','pipe:0','-an','-vf','scale=in_range=full:out_range=tv,format=yuv420p','-c:v','libx264','-preset','fast','-crf',p.endsWith('depth')?'0':'10','-pix_fmt','yuv420p','-movflags','+faststart',files(p)],{stdio:['pipe','ignore','inherit'],windowsHide:true});
  const done=once(proc,'close').then(([code])=>{if(code)throw Error(p+' ffmpeg '+code)});
  return {proc,done};
}
function deliver(p){
  const info=execFileSync('ffprobe',['-v','error','-select_streams','v:0','-show_entries','stream=width,height,pix_fmt,r_frame_rate,nb_frames','-of','default=nw=1',files(p)],{encoding:'utf8',windowsHide:true});
  console.log(files(p)+'\n'+info);
  for(const s of ['width=896','height=384','pix_fmt=yuv420p','r_frame_rate=24/1','nb_frames=362'])if(!info.includes(s))throw Error('Verify '+s);
  const select=keyframes.map(i=>'eq(n,'+i+')').join('+');
  const vf="drawtext=fontfile='C\\:/Windows/Fonts/consolab.ttf':text='f%{n}':fontcolor=white:fontsize=24:x=16:y=14:box=1:boxcolor=black@0.72:boxborderw=6,select='"+select+"',tile=3x3:padding=4:margin=4:color=0x191919";
  execFileSync('ffmpeg',['-v','error','-y','-i',files(p),'-vf',vf,'-frames:v','1','-q:v','2','-update','1',path.join(dest,sheet(p))],{stdio:'inherit',windowsHide:true});
}
if(values.sheets){for(const v of variants)passes[v].forEach(deliver);process.exit(0)}

async function render(browser,cast){
  const outputs=passes[cast],streams={};
  const dir=path.join(temp,'chase15_preflight',cast==='detailed'?'':cast);
  const page=await browser.newPage();
  const errors=[];
  page.on('console',m=>{if(['warn','error'].includes(m.type()))console.log('chrome',m.text())});
  page.on('pageerror',e=>{errors.push(e);console.error(e)});
  try{
    const url=pathToFileURL(path.join(root,'gray.html'));
    if(cast!=='detailed')url.searchParams.set('cast',cast);
    await page.goto(url.href,{waitUntil:'load',timeout:100000});
    if(errors.length)throw errors[0];
    const engine=await page.evaluate(()=>{
      const gl=document.querySelector('canvas').getContext('webgl2');
      const ext=gl.getExtension('WEBGL_debug_renderer_info');
      return {cast:window.Riviera.proxy?.mode||'detailed',gpu:gl.getParameter(ext.UNMASKED_RENDERER_WEBGL)};
    });
    console.log(cast,engine.gpu);
    if(engine.cast!==cast || !engine.gpu.includes('SwiftShader'))throw Error('Unexpected renderer or cast');
    if(test){
      fs.mkdirSync(dir,{recursive:true});
      const data=await page.evaluate(()=>window.inspectShot(true));
      fs.writeFileSync(path.join(dir,'shot.json'),JSON.stringify(data));
    }else for(const pass of outputs)streams[pass]=encoder(pass);
    const start=Date.now();
    for(const f of frames){
      const data=await page.evaluate((f,marked)=>{
        if(marked){
          window.renderFrame(f,'gray');
          return [document.querySelector('canvas').toDataURL('image/png').split(',')[1]];
        }
        const {gray,depth}=window.renderPair(f);
        return [gray,depth];
      },f,cast==='marked'||cast==='cubes_color');
      if(errors.length)throw errors[0];
      for(const [i,p] of outputs.entries()){
        const bytes=Buffer.from(data[i],'base64');
        if(bytes.length<1000)throw Error('Empty frame '+p+f);
        if(test)fs.writeFileSync(path.join(dir,p+f+'.png'),bytes);
        else if(!streams[p].proc.stdin.write(bytes))await once(streams[p].proc.stdin,'drain');
      }
      if(test||f%24===0||f===361)console.log(cast,'f'+f,((Date.now()-start)/1000).toFixed(1)+'s');
    }
    if(cast==='marked'&&!test){
      await page.goto(pathToFileURL(path.join(root,'legend.html')).href);
      if(errors.length)throw errors[0];
      const png=await page.evaluate(()=>document.querySelector('canvas').toDataURL('image/png').split(',')[1]);
      fs.writeFileSync('markers_legend.png',Buffer.from(png,'base64'));
    }
  }finally{
    for(const {proc} of Object.values(streams))proc.stdin.end();
    await page.close();
    await Promise.all(Object.values(streams).map(s=>s.done));
  }
  if(!test)outputs.forEach(deliver);
}

// A private directory per invocation also isolates concurrent test renders.
const scratch=fs.mkdtempSync(temp+'/chrome_chase_15s_'+variants.join('_')+'_');
process.env.TMP=process.env.TEMP=process.env.TMPDIR=scratch;
args.push('--disable-breakpad','--disable-crash-reporter','--disk-cache-dir='+scratch+'/cache','--crash-dumps-dir='+scratch+'/dumps');
let browser;
try{
  browser=await puppeteer.launch({headless:true,executablePath:'C:/Program Files/Google/Chrome/Application/chrome.exe',
    userDataDir:scratch+'/profile',args,env:{...process.env},defaultViewport:{width:896,height:384,deviceScaleFactor:1}});
  for(const cast of new Set(variants))await render(browser,cast);
}finally{
  await browser?.close();
  if(path.dirname(path.resolve(scratch))===path.resolve(temp) && path.basename(scratch).startsWith('chrome_chase_15s_'))
    fs.rmSync(scratch,{recursive:true,force:true,maxRetries:5,retryDelay:400});
}
