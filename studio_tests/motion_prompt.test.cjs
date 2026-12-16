const fs = require('node:fs');
const vm = require('node:vm');
const assert = require('node:assert/strict');
const path = require('node:path');
const source = fs.readFileSync(path.join(__dirname,'../studio/static/index.html'),'utf8');
const getFunction = name => {
  const start = source.search(new RegExp('(?:async )?function ' + name + '\\('));
  assert(start !== -1);
  return source.slice(start, source.indexOf('\n}', start) + 2);
};
const lists = {bVidMultiList:{}, pVidMultiList:{}};
const controls = [{},{}];
const video = {submode:'multiref', pipeline:'standard', prompt:'In the cockpit', multiItems:[]};
let lastRequest;
const scope = vm.createContext({
  state:{video}, mode:'basic', esc: s=>s, thumbAttrs:()=>'', updateStepSummaries(){},
  document:{getElementById:id=>lists[id],querySelectorAll:sel=>sel==='[data-motion-only]' ? controls : []},
  apiJson:async (url,options)=>{lastRequest={url,...JSON.parse(options.body)};return {prompt:'output'}},
  syncVidField(){}, captureDraftPrompt(){}, toast(){},
});
vm.runInContext(['setMotionOnlyVideo','renderVidMultiList','aiVideoPrompt'].map(getFunction).join('\n'),scope);
(async()=>{
  const {setMotionOnlyVideo,renderVidMultiList,aiVideoPrompt}=scope;
  renderVidMultiList();
  assert.doesNotMatch(lists.bVidMultiList.innerHTML,/data-motion-only/);
  video.multiItems.push({media_type:'image',path:'ref.png'}, {media_type:'video'}, {media_type:'video'});
  renderVidMultiList();
  assert.match(lists.pVidMultiList.innerHTML,/data-motion-only/);
  await aiVideoPrompt();
  assert.equal(lastRequest.motion_only_video,false);
  setMotionOnlyVideo(true);
  assert(controls.every(x=>x.checked));
  renderVidMultiList();
  assert.match(lists.bVidMultiList.innerHTML,/data-motion-only checked/);
  assert.equal(lists.bVidMultiList.innerHTML,lists.pVidMultiList.innerHTML);
  await aiVideoPrompt();
  assert.equal(lastRequest.url,'/api/ai-write-prompt');
  assert.equal(lastRequest.motion_only_video,true);
  assert.deepEqual(lastRequest.other_refs,['<Video 1>','<Video 2>']);
  video.multiItems.shift();
  scope.mode='pro';
  await aiVideoPrompt();
  assert.equal(lastRequest.url,'/api/polish-prompt');
  assert.equal(lastRequest.motion_only_video,true);
  video.pipeline='open_h3_regenerate';
  await aiVideoPrompt();
  assert.equal(lastRequest.motion_only_video,false);
  video.pipeline='standard';
  video.multiItems.shift();
  await aiVideoPrompt();
  assert.equal(lastRequest.motion_only_video,false);
  console.log('Studio motion prompt UI OK');
})().catch(e=>{console.error(e);process.exitCode=1});
