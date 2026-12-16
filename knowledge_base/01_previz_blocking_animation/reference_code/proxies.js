// Only the five solid meshes below participate in a block cast. All path, camera,
// suspension, stride and jump curves still run in scene.js, in both modes.
((R)=>{
const mode=new URLSearchParams(location.search).get('cast');
if(mode!=='cubes' && mode!=='marked' && mode!=='cubes_color')return;
const {T,V,scene,group,box,sin,cos,smooth,mix,slope,rampStart,rampEnd,grade}=R;
const paint=mode==='marked'
  ? window.chaseMarkers.materials(R)
  : mode==='cubes_color'
    ? {
        actor(id){
          const col=window.chaseMarkers.palette[id];
          return [.92,.86,1,.86,1,.87].map(s=>{
            const m=new T.MeshBasicMaterial({color:col,fog:false,toneMapped:false,side:T.DoubleSide});
            m.color.multiplyScalar(s);
            return m;
          });
        },
        lip(){}, pit(){}, ramp(){},
      }
    : null;
const tones={CAR:200,P1:122,P2:226,P3:162,arm:180};
function solid(parent,id,w,h=w,d=w){
  const m=box(parent,paint?paint.actor(id,w,h,d):tones[id],0,0,0,w,h,d);
  m.name=id;
  return m;
}

// A long solid has overhangs beyond the wheelbase or the planted foot.
// Clip the actual pavement and deck triangles to its four side planes in
// local space. Stop the lower face at the highest remaining point, keeping
// the chassis / pelvis pivot and the passenger on the original trajectory.
const triangles=[];
function collect(m){
  const {position:p,normal:n}=m.geometry.attributes,idx=m.geometry.index;
  for(let i=0;i<(idx?idx.count:p.count);i+=3){
    const a=idx?idx.getX(i):i;
    if(Math.abs(n.getY(a))<.8)continue;
    const points=[0,1,2].map(j=>V().fromBufferAttribute(p,idx?idx.getX(i+j):i+j));
    const zs=points.map(v=>v.z);
    triangles.push({lo:Math.min(...zs),hi:Math.max(...zs),points});
  }
}
function clip(points,axis,sign,limit){
  const out=[];
  let a=points.at(-1);
  for(const b of points){
    const u=a[axis]*sign-limit,v=b[axis]*sign-limit;
    if((u>0)!==(v>0))out.push(a.clone().lerp(b,u/(u-v)));
    if(v<=0)out.push(b);
    a=b;
  }
  return out;
}
function ground(m,top,freeBottom,air){
  const parent=m.parent;
  parent.updateWorldMatrix(true,false);
  const inv=parent.matrixWorld.clone().invert(),z=parent.matrixWorld.elements[14];
  const w=m.scale.x/2,d=m.scale.z/2;
  let base=-Infinity;
  // Always test the edges at takeoff and touchdown, even on an airborne frame.
  if(air<.32){
    for(const tri of triangles){
      if(tri.lo>z+4||tri.hi<z-4)continue;
      let p=tri.points.map(v=>v.clone().applyMatrix4(inv));
      for(const sign of [-1,1]){
        p=clip(p,'x',sign,w);
        p=clip(p,'z',sign,d);
      }
      for(const v of p)base=Math.max(base,v.y);
    }
  }
  if(air>1e-6)base=Math.max(freeBottom,base);
  if(!Number.isFinite(base))base=freeBottom;
  m.scale.y=top-base;
  m.position.y=(top+base)*.5;
}

function build(axle,radius){
  const car=group(scene),chassis=group(car),mech=group(scene),body=group(mech);
  // Measured bumper, mirror and windscreen bounds. The exposed part of the
  // driver extends from the screen crown to the top of the antenna.
  const hood=1.4334,convertible=solid(chassis,'CAR',2.159,hood,4.577);
  const driver=group(chassis,.336,hood,-.431),p3=solid(driver,'P3',.81);
  p3.position.y=.405;
  const shoulder=group(driver,.407,.31,.366),arm=solid(shoulder,'arm',.14,.89,.14);
  arm.position.y=.445;
  function drive(f,wave,look,shock,air){
    ground(convertible,hood,0,air);
    // One fixed-length bar. The same raised-hand envelope and wrist phase
    // as the detailed driver, including the two later gestures.
    shoulder.rotation.set(mix(1.84,.31+.36*sin(f*.55),wave),0,-.22-.23*wave,'ZXY');
  }

  // Full outboard elbow span and fore/aft reach, centered on the hips.
  const seat=1.36,walker=solid(body,'P1',3.1016,1.477+seat,3.86);
  const pilot=group(body,0,seat,.057),p2=solid(pilot,'P2',.96);
  p2.position.y=.48;
  function stride(s,phi,run,air,tuck,f,start,end){
    const ramp=smooth(rampStart-1.8,rampStart+1.8,s)*(1-smooth(rampEnd-1.2,rampEnd+1,s));
    const gradeX=-mix(slope(s),Math.atan(grade),ramp);
    // The solid sole follows the grade while in stance. Blend back to the
    // free pelvis rotation at takeoff and keep the pilot seated on the lid.
    const free=smooth(start-4,start,f)*(1-smooth(end-4,end+4,f));
    body.rotation.x=mix(gradeX,body.rotation.x,mix(.31,1,free));
    body.rotation.z*=mix(.54,1,free);
    body.position.z=.081*sin(2*phi)*run;
    pilot.rotation.x=pilot.rotation.z=0;
    ground(walker,seat,-body.position.y+.146*tuck,air);
  }
  Object.assign(R,{car,chassis,axle,radius,wheels:[],drive,mech,body,pilot,legs:[],arms:[]});
  R.proxy.stride=stride;
}
R.proxy={mode,build,pavement:collect,
  lip(m,edge){collect(m);paint?.lip(m,edge)},
  pit(m){paint?.pit(m)},
  ramp(m){collect(m);paint?.ramp(m)}};
})(window.Riviera);
