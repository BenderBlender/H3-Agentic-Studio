// Verify cadence, decoded levels and temporal registration. Optional --compare checks
// the exact YUV values against fresh --test stills at the nine sheet frames.
import {execFileSync} from 'node:child_process';
import {fileURLToPath} from 'node:url';
import assert from 'node:assert/strict';
process.chdir(fileURLToPath(new URL('.',import.meta.url)));
const scratch='V:/Tela_Cache/tmp';
process.env.TMP=process.env.TEMP=process.env.TMPDIR=scratch;
const width=896,height=384,frames=362,size=width*height;
const run=(cmd,args)=>execFileSync(cmd,['-v','error',...args],{windowsHide:true,maxBuffer:150*1024*1024});
function check(pass){
  const file='previz_chase_'+pass+'_362.mp4';
  const data=JSON.parse(run('ffprobe',['-select_streams','v:0','-show_entries','stream=width,height,pix_fmt,r_frame_rate,nb_frames,time_base:frame=best_effort_timestamp','-of','json',file]));
  const stream=data.streams[0];
  const [num,den]=stream.time_base.split('/').map(Number);
  assert.deepEqual([stream.width,stream.height,stream.pix_fmt,stream.r_frame_rate,stream.nb_frames],[width,height,'yuv420p','24/1','362']);
  assert.equal(data.frames.length,frames);
  data.frames.forEach((o,i)=>assert.equal(o.best_effort_timestamp*num*24,i*den));
  console.log(pass,frames,'consecutive presentation timestamps at 24 Hz');
  const y=run('ffmpeg',['-threads','4','-i',file,'-vf','extractplanes=y','-pix_fmt','gray','-f','rawvideo','pipe:1']);
  assert.equal(y.length,size*frames);
  for(let i=1;i<frames;i++)assert(!y.subarray(i*size,(i+1)*size).equals(y.subarray((i-1)*size,i*size)),'Duplicate at '+i);
  if(process.argv.includes('--compare')){
    let maxError=0,total=0;
    const shots=[0,45,90,135,175,200,245,285,350];
    for(const f of shots){
      const original=run('ffmpeg',['-i',scratch+'/chase15_preflight/'+pass+f+'.png','-vf',
        'scale=in_range=full:out_range=tv,format=yuv420p,extractplanes=y','-pix_fmt','gray','-f','rawvideo','pipe:1']);
      assert.equal(original.length,size);
      for(let j=0;j<size;j++){
        const d=Math.abs(y[f*size+j]-original[j]);
        maxError=Math.max(maxError,d);total+=d;
      }
    }
    const mae=total/(size*shots.length);
    console.log(pass,'nine source stills, decoded Y mean absolute error',mae.toFixed(4),'max',maxError);
    if(pass==='depth')assert.equal(maxError,0);else assert(mae<2);
  }
  return y;
}
const gray=check('gray'),depth=check('depth');
let low=255,high=0,levels=new Set();
for(let i=0;i<depth.length;i+=19){let y=depth[i];low=Math.min(low,y);high=Math.max(high,y);levels.add(y)}
assert.equal(low,16);assert(high<=235&&levels.size>140);
console.log('Depth Y (video range)',low,high,'distinct samples',levels.size);
// Walk strong depth discontinuities. Compare visible gray edges at the same
// coordinates with the previous, current and following gray frames.
const votes=[0,0,0];let n=0;
function gradient(y,i){
  return Math.max(Math.abs(y[i-1]-y[i+1]),Math.abs(y[i-width]-y[i+width]));
}
for(let f=1;f<frames-1;f++){
  for(let j=2;j<height-2;j+=2){
    for(let x=2;x<width-2;x+=2){
      const i=f*size+j*width+x;
      if(gradient(depth,i)<32)continue;
      n++;
      for(let k=-1;k<=1;k++)if(gradient(gray,i+k*size)>=10)votes[k+1]++;
    }
  }
}
const score=votes.map(a=>Number((100*a/n).toFixed(2)));
console.log('Gray edge overlap (%) at offsets -1 / 0 / +1',score,'over',n,'depth edge samples');
assert(score[1]>score[0]&&score[1]>score[2]);
console.log('Passed');
