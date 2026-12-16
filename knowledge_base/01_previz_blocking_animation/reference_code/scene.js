// Deterministic 24 Hz timeline. Host and renderer call the same frame function.
// No accumulated transforms, simulation clock, animated noise or pass-specific actors.
((R)=>{
const {T,scene,V,X,Y,Z,PI,TAU,rad,sin,cos,sqrt,abs,max,min,atan2,hypot,clamp,mix,smooth,curve,sides,
    bend,level,heading,slope,road,link,rampStart,rampEnd,rise,grade,car,chassis,wheels,axle,radius,drive,
    mech,body,legs,arms,pilot,boom,cable}=R;
const canvas=document.querySelector('canvas'),params=new URLSearchParams(location.search);
const renderer=new T.WebGLRenderer({canvas,antialias:true,preserveDrawingBuffer:true,alpha:false});
renderer.setSize(896,384,false);
const cam=new T.PerspectiveCamera(34,896/384,.08,310);
const sky=new T.Color(0xe7e7e7),black=new T.Color(0);
scene.fog=new T.FogExp2(0xdcdcdc,.015);
scene.add(new T.HemisphereLight(0xffffff,0xbcbcbc,1.62));
const key=new T.DirectionalLight(0xffffff,2.02);
scene.add(key,key.target);
const rim=new T.DirectionalLight(0xffffff,.64);rim.position.set(-6,5,-9);scene.add(rim);
key.castShadow=true;key.shadow.mapSize.set(1536,1536);
Object.assign(key.shadow.camera,{left:-17,right:17,bottom:-17,top:17,near:.5,far:68});
key.shadow.camera.updateProjectionMatrix();key.shadow.bias=-.00048;key.shadow.normalBias=.007;
renderer.shadowMap.type=T.PCFShadowMap;
// Unencoded channel values. Linear camera-space -Z with one normalization for the entire shot.
// Optional ?curve=reference reproduces the shifted reciprocal from Simple_Test/depth/depth.js.
const near=2.8,far=31;
const depthMat=new T.ShaderMaterial({
  side:T.DoubleSide, uniforms:{nearZ:{value:near},farZ:{value:far}},
  vertexShader:`varying float zView;
    void main(){
      vec4 vp=modelViewMatrix*vec4(position,1.0);
      zView=-vp.z; gl_Position=projectionMatrix*vp;
    }`,
  fragmentShader:`varying float zView; uniform float nearZ,farZ;
    void main(){
      float value=clamp(${params.get('curve')==='reference'?
        '(1.0/(zView+7.0)-1.0/97.0)/(1.0/9.0-1.0/97.0)':
        '(farZ-zView)/(farZ-nearZ)'},0.0,1.0);
      gl_FragColor=vec4(vec3(value),1.0);
    }`
});
const shot={car:[170,214],walker:[247,288]};
const sc=curve([[0,-68,.41],[45,-49.8],[84,-33.55],[127,-17.5],[156,-6.865,.452],[170,.776,.35],[214,15.77,.33],[235,22.3,.22],[271,28.6],[309,35.9,.19],[361,51.9,.35]]);
const sm=curve([[0,-75,.411],[45,-56.9],[84,-41.3],[127,-31.2],[156,-24.35],[177,-20.22],[201,-15.7],[235,-5.56,.415],[247,.51,.389],[288,16.46,.366],[292,17.38,.122],[295,17.72,.15],[300,19.13,.4],[307,22.24,.382],[361,42.24,.401]]);
const xc=curve([[0,-.68],[43,-1.25],[71,-.54],[106,.88],[143,0],[218,0],[249,-.96],[289,.75],[315,-1.22],[345,-1.05],[361,.22]]);
const xm=curve([[0,.85],[49,.356],[90,1.13],[151,-.35],[199,.45],[227,0],[294,0],[326,.55],[361,1.21]]);
function track(s,x){
  const p=road(s,x);
  if(s>rampStart && s<rampEnd+.18)p.y+=.019+grade*(s-rampStart);
  return p;
}
function pathLength(s,x){
  let a=[0],p=road(s(0),x(0));
  for(let i=1;i<=361;i++){const v=road(s(i),x(i));a.push(a[i-1]+v.distanceTo(p));p=v}
  return f=>mix(a[Math.floor(f)],a[min(361,Math.ceil(f))],f%1);
}
const carTravel=pathLength(sc,xc),walkerTravel=pathLength(sm,xm);
const lift=(t,d,h0,h1,g=9.81)=>mix(h0,h1,t/d)+.5*g*t*(d-t)/576;
const pulse=(f,a,b,c,d)=>smooth(a,b,f)-smooth(c,d,f);
const carPitch=curve([[170,16.1],[180,21.5],[191,9],[204,-6.5],[211,-10.7],[214,-7]]);
const dip=curve([[214,0],[217,-.116],[221,.069],[225,-.032],[230,.018],[235,0]]);
const nod=curve([[214,0],[217,-.05],[221,.055],[226,-.019],[232,0]]);
function driveCar(f){
  const s=sc(f),x=xc(f),[a,b]=shot.car;
  const p=road(s,x),q=heading(s),front=level(s+axle*cos(q)),rear=level(s-axle*cos(q));
  const h=z=>level(z)+max(0,z-rampStart)*grade;
  let pitch=atan2(front-rear,axle*2),air=0;
  p.y=(front+rear)*.5;
  if(f>=a&&f<=b){
    const u=(f-a)/(b-a);
    p.y=lift(f-a,b-a,rise+.019+axle*sin(rad*16.1),axle*sin(7*rad));
    pitch=rad*carPitch(f);air=sin(PI*u);
  }else if(f<a && s>-8.8){
    const d=axle/Math.sqrt(1+grade**2),A=h(s+d),B=h(s-d);
    p.y=(A+B)/2+smooth(-7,-5.6,s)*.019;pitch=atan2(A-B,2*d);
  }else if(f>b&&f<=217){
    pitch=-7*rad*(1-smooth(b,217,f));p.y=-axle*sin(pitch);
  }
  car.position.copy(p);
  const steer=atan2(xc(f+.5)-xc(f-.5),max(.12,sc(f+.5)-sc(f-.5)));
  car.rotation.set(-pitch,q+steer,.038*air,'YXZ');
  const osc=.014*sin(f*.446)*(1-air);
  chassis.position.y=osc+dip(f)+.038*air-.063*pulse(f,155,158,159,164);
  chassis.rotation.x=-nod(f)+.006*sin(f*.25);
  chassis.rotation.z=-.056*clamp((heading(s+1)-heading(s-1))*6,-1,1);
  for(const {pivot,t,dir} of wheels){
    pivot.position.y=radius-.018*air;
    pivot.rotation.y=dir>0?.96*(heading(s+1.4)-heading(s-1.4)):0;t.rotation.x=carTravel(f)/radius;
  }
  const look=pulse(f,27,48,64,85)+pulse(f,156,174,192,207)+pulse(f,306,328,345,361);
  drive(f,pulse(f,46,54,65,77)+pulse(f,163,173,194,203)+pulse(f,321,332,347,361),look*(f>300?-2.12:1.94),-dip(f)*8,air);
  return p;
}
const cycle=5.55,stance=.351;
const runY=curve([[0,0],[237,0],[242,-.267],[247,.113],[288,.018],[292,-.601],[295,-.574],[301,.131],[307,0]]);
const tilt=curve([[0,-.009],[233,0],[242,.116],[248,-.094],[263,-.154],[283,.035],[292,.26],[300,-.047],[308,0]]);
function stride(f){
  const s=sm(f),x=xm(f),[start,end]=shot.walker;
  const u=clamp((f-start)/(end-start)),air=sin(u*PI),tuck=air**1.25;
  const run=1-smooth(242,start,f)+smooth(end,305,f);
  const phase=f<start?stance+(walkerTravel(f)-walkerTravel(start))/cycle:
      f>end?.5+(walkerTravel(f)-walkerTravel(end))/cycle:mix(stance,.5,u);
  const phi=phase*TAU;
  const root=road(s,x);
  if(f>=start&&f<=end)root.y=lift(f-start,end-start,1.515,0,10.25);
  else if(f<start && s>rampStart)root.y=.019+grade*min(s-rampStart,rise/grade);
  mech.position.copy(root);mech.rotation.y=heading(s);
  body.position.set(.055*cos(phi)*run,1.477-.102*cos(2*(phi-PI*stance))*run+runY(f),0);
  body.rotation.set(.108+tilt(f)-.56*slope(s),.087*cos(phi)*run,.054*sin(phi)*run-.087*tuck,'YXZ');
  pilot.rotation.set(-.091+tilt(f)*.4,-.22+.163*sin(f*.084),.034*sin(phi));
  if(R.proxy){
    R.proxy.stride(s,phi,run,air,tuck,f,start,end);
    return root;
  }
  boom.rotation.set(.086*sin(phi)*run+.356*tuck-tilt(f)*.46,-.13+.244*tuck,.097*cos(phi)*run);
  cable.rotation.x=-boom.rotation.x-.27-.34*sin(f*.367);
  for(const {s:side,foot,knee,thigh,case1,shin,case2,piston,sleeve,back} of legs){
    const k=((phase+(side>0?0:.5))%1+1)%1;
    const v=clamp((k-stance)/(1-stance)),swing=sin(PI*v)**2;
    const reach=cycle*stance/2;
    let z=k<=stance?reach-cycle*k:mix(-reach,reach,smooth(0,1,v))-.337*sin(TAU*v);
    let h=.638*swing,ank=.47*sin(TAU*v);
    let pitch=slope(s+z);
    if(f<start && s+z>rampStart && s<1.1)pitch=Math.atan(grade);
    const ground=track(f<start?min(rampEnd,s+z*cos(heading(s))):s+z*cos(heading(s)),x+.49*side).y;
    if(f<start||f>end)h+=ground-root.y;
    if(f>=start&&f<=end){
      const leading=side<0;
      const z0=leading?.854:-reach, z1=leading?reach:-.63;
      z=mix(z0,z1,u)+(leading?.45:-.66)*air;
      h=mix(leading?.49:0,leading?0:.55,u)+(leading?.49:.146)*tuck;
      ank=mix(leading?-.441:-.28,leading?0:.46,u)+air*(leading?-.223:.62);
      pitch=0;
    }
    if(f>end&&f<=300&&side>0){
      // Trailing sole hits second, takes the weight, then crosses the planted foot.
      const release=smooth(295,300,f);
      z=mix(-.61-.395*smooth(292,296,f),z,release);
      h=mix(.55*(1-smooth(288,292,f))+.294*pulse(f,295,297,298,300),h,release);
      ank=mix(.46*(1-smooth(288,292,f)),ank,release);
    }
    foot.position.set(side*(.481+.19*tuck),h,z);foot.rotation.set(ank-pitch,.085*side,.084*tuck*side);
    const A=V(.552*side,0,.018).applyEuler(body.rotation).add(body.position);
    const B=V(0,.249,-.041).applyEuler(foot.rotation).add(foot.position);
    const distance=A.distanceTo(B),e=B.clone().sub(A);
    const bendDir=V(.109*side,e.z/max(.1,distance),-e.y/max(.1,distance)).normalize();
    // Splay the knee outwards at maximum compression. Preserve segment lengths
    // as the trailing shin folds and keep the knee above the road.
    const mid=A.clone().lerp(B,.5),r=sqrt(max(.013,.891**2-distance*distance/4));
    const low=mid.y+bendDir.y*r;
    if(low<h+.31){
      const amount=clamp((mid.y-h-.31)/max(.001,mid.y-low));
      bendDir.y*=amount;bendDir.z*=amount;
      bendDir.x=side*sqrt(max(.001,1-bendDir.y**2-bendDir.z**2));
    }
    const K=mid.addScaledVector(bendDir,r);
    knee.position.copy(K);
    link(thigh,A,K);link(case1,A.clone().lerp(K,.13),A.clone().lerp(K,.66));link(shin,K,B);link(case2,K.clone().lerp(B,.27),B.clone().lerp(K,.128));
    const d=V(.233*side,0,-.087),l=A.clone().add(d),m=K.clone().add(d);
    link(piston,l,m);link(sleeve,l,l.clone().lerp(m,.59));link(back,K.clone().add(V(.158*side,0,-.134)),B.clone().add(V(.155*side,0,-.159)));
  }
  for(const {s:side,arm,elbow,saw} of arms){
    const reach=side*cos(phi-stance*PI)*run;
    arm.rotation.set(.367*reach-.291-.314*side*tuck,-.081*side,.087*side+.427*side*air);
    elbow.rotation.x=.197+.266*reach+side*.27*tuck-.21*(1-run)-.25*pulse(f,287,292,294,301);
    if(saw)saw.rotation.x=f*-.591;
  }
  return root;
}
// Unwrapped world azimuth measured from +Z towards +X.
// Distance and the vertical extent at the aim point are independent dolly / lens controls.
const az=curve([[0,39,.236],[43,54],[87,73],[130,87],[174,97],[205,104],[235,108],[267,113],[286,132],[303,152],[323,180],[343,208],[361,231,1.1]]);
const elev=curve([[0,6.7],[32,8.3],[60,7.4],[87,13],[122,25,.16],[151,27,0],[174,18],[195,10],[214,12],[229,22],[243,19],[265,12],[284,10],[298,13],[313,25.5],[325,18],[343,12],[361,9]]);
const distance=curve([[0,10.4],[45,9.15],[78,10.5],[110,12.2],[138,14.3],[160,13.8],[191,12.3],[211,11],[229,16.16],[237,14.8],[250,13.1],[272,11.85],[291,10.1],[305,10.25],[322,12.9],[344,11.5],[361,10.35]]);
const span=curve([[0,7.76],[21,7.81],[46,6.62],[68,6.93],[84,7.83],[102,8.99],[117,9.32],[136,11.3],[157,10.95],[179,9.7],[193,8.63],[207,7.76],[211,7.74],[229,16.86],[235,15.16],[247,10.4],[266,10.96],[280,9.75],[294,6.73],[306,8.12],[317,9.61],[324,9.47],[344,8.8],[361,7.13]]);
const pan=curve([[0,-2.48],[43,-2.51],[70,-2.68],[85,-3.07],[103,-3.17],[122,2.16],[136,6.96],[150,7.51],[169,4.05],[186,.59],[203,-1.42],[211,-1.69],[225,-13.76],[235,-18.4],[244,-21.58],[251,-21.82],[262,-22.04],[266,-21.61],[286,-14.03],[306,-11.33],[326,-8.57],[343,-6.96],[361,-5.42]]);
const aimY=curve([[0,1.42],[22,1.71],[43,1.47],[72,1.17],[85,1.23],[106,1.6],[124,1.03],[146,.69],[156,.628],[169,1.8],[184,3.82],[192,4.06],[204,2.94],[215,1.17],[230,.895],[239,1.12],[248,2.57],[264,4.54],[278,3.64],[289,1.64],[295,1.49],[308,1.76],[316,1.38],[324,1.19],[345,1.375],[361,1.68]]);
function camera(f){
  const s=sc(f)+pan(f),x=mix(xm(f),xc(f),.5);
  const target=road(s,x,aimY(f));
  const a=az(f)*rad,e=elev(f)*rad,d=distance(f);
  cam.position.copy(target).add(V(d*sin(a)*cos(e),d*sin(e),d*cos(a)*cos(e)));
  cam.lookAt(target);
  cam.fov=2*atan2(span(f)/2,d)/rad;cam.updateProjectionMatrix();cam.updateMatrixWorld();
  key.target.position.copy(target);key.position.copy(target).add(V(11,24,13));
  return {yaw:az(f),elevation:elev(f),target:target.toArray(),eye:cam.position.toArray(),span:span(f)};
}
function pose(f){
  f=clamp(f,0,361);const c=driveCar(f),m=stride(f),view=camera(f);
  const project=p=>p.clone().project(cam).toArray();
  return {...view,frame:f,car:c.toArray(),mech:m.toArray(),carNDC:project(c),mechNDC:project(m),carTop:project(c.clone().add(V(0,2.31))),mechTop:project(m.clone().add(V(0,3.75)))};
}
function draw(pass){
  const depth=pass==='depth';
  scene.overrideMaterial=depth?depthMat:null;
  scene.background=depth?black:sky;
  renderer.shadowMap.enabled=!depth;
  renderer.render(scene,cam);
}
window.renderFrame=(f,pass=canvas.dataset.pass)=>{const info=pose(f);draw(pass);return info};
window.renderAt=t=>window.renderFrame(t*24);
window.renderPair=f=>{
  const info=pose(f);draw('gray');const gray=canvas.toDataURL('image/png').split(',')[1];
  draw('depth');const depth=canvas.toDataURL('image/png').split(',')[1];
  return {info,gray,depth};
};
// Offline checks. Project the actual vertices through the live lens, and test sight lines
// against the same terrain meshes that render the two passes.
window.inspectShot=(check=false)=>{
  const ray=new T.Raycaster(),M=new T.Matrix4(),mp=new T.Matrix4(),v=V();
  scene.updateMatrixWorld(true);
  function envelope(actor){
    let bounds=[1,1,-1,-1];
    actor.updateMatrixWorld(true);
    actor.traverse(o=>{
      if(!o.isMesh)return;
      const a=o.geometry.attributes.position;
      M.multiplyMatrices(mp,o.matrixWorld);
      for(let i=0;i<a.count;i++){
        v.fromBufferAttribute(a,i).applyMatrix4(M);
        bounds[0]=min(bounds[0],v.x);bounds[1]=min(bounds[1],v.y);
        bounds[2]=max(bounds[2],v.x);bounds[3]=max(bounds[3],v.y);
      }
    });
    return bounds.map(a=>Math.round(1000*a)/1000);
  }
  function blocked(point){
    const delta=point.clone().sub(cam.position);
    ray.far=delta.length()-.06;
    ray.set(cam.position,delta.normalize());
    return ray.intersectObject(R.land,true).length>0;
  }
  return Array.from({length:362},(_,f)=>{
    const info=pose(f);
    if(check){
      mp.multiplyMatrices(cam.projectionMatrix,cam.matrixWorldInverse);
      info.cBox=envelope(car);info.mBox=envelope(mech);
      info.cOccluded=blocked(car.localToWorld(V(0,.77,0)));
      info.mOccluded=blocked(body.localToWorld(V(0,.42,0)));
      info.pelvis=body.getWorldPosition(V()).toArray();
      info.soles=legs.map(l=>l.foot.getWorldPosition(V()).toArray());
    }
    return info;
  });
};
window.renderFrame(Number(params.get('f')||0));
if(params.has('play')){
  const start=performance.now();
  function play(t){window.renderFrame(Math.floor((t-start)*.024)%362);requestAnimationFrame(play)}
  requestAnimationFrame(play);
}
})(window.Riviera);
