// Shared geometry and coordinates. +Z is forward, +X inland, Y is up. Units are metres.
window.Riviera = (() => {
  const T = window.exports, scene = new T.Scene(), V = (x=0,y=0,z=0)=>new T.Vector3(x,y,z);
  const {sin,cos,PI,sqrt,abs,max,min,atan2,hypot}=Math, TAU=2*PI, rad=PI/180;
  const clamp=(x,a=0,b=1)=>min(b,max(a,x)), mix=(a,b,u)=>a+(b-a)*u;
  function smooth(a,b,t) {const u=clamp((t-a)/(b-a));return u*u*(3-2*u)}
  // Cubic Hermite interpolation, optional explicit tangent on a knot.
  function curve(keys){
    const slopes=keys.map(([t,p,m],i)=>{
      if (m!==undefined) return m;
      const a=keys[max(i-1,0)], b=keys[min(i+1,keys.length-1)];
      if(i && i<keys.length-1 && (b[1]-p)*(p-a[1])<=0) return 0;
      return (b[1]-a[1])/(b[0]-a[0]);
    });
    return t=>{
      let i=0; while(i<keys.length-2 && keys[i+1][0]<t) i++;
      const [a,p]=keys[i],[b,q]=keys[i+1], dt=b-a,u=clamp((t-a)/dt);
      return mix(p,q,u*u*(3-2*u))+dt*u*(1-u)*((1-u)*slopes[i]-u*slopes[i+1]);
    };
  }
  let seed=14521;
  function rnd(a=0,b=1){seed=(Math.imul(seed,1664525)+1013904223)>>>0;return mix(a,b,seed/4294967296)}
  const sides=[-1,1], X=V(1),Y=V(0,1),Z=V(0,0,1);
  const bend=curve([[-135,-6],[-110,9],[-91,-1],[-75,5],[-54,-3.2],[-34,4.6],[-12,0,0],[14,0,0],[28,4.5],[47,-3.6],[67,5.8],[88,-1],[111,8],[140,0]]);
  const level=curve([[-135,5],[-107,1],[-88,4],[-70,1.9,-.16],[-57,-.65],[-38,2.15],[-21,-.5],[-10,0,0],[17.9,0,0],[28,-1.45],[44,1.35],[63,-1.6],[84,3],[104,1],[140,6]]);
  const heading=s=>Math.atan((bend(s+.04)-bend(s-.04))/.08);
  const slope=s=>Math.atan((level(s+.04)-level(s-.04))/.08*cos(heading(s)));
  function road(s,x=0,h=0){const a=heading(s); return V(bend(s)+x*cos(a),level(s)+h,s-x*sin(a))}
  function place(p,s,x=0,h=0){
    const o=group(p);o.position.copy(road(s,x,h));o.rotation.set(-slope(s),heading(s),0,'YXZ');return o;
  }
  function put(p,m,x=0,y=0,z=0){p.add(m);m.position.set(x,y,z);return m}
  const group=(p,...a)=>put(p,new T.Group(),...a);
  const materials=new Map();
  function gray(n){
    n=Math.round(clamp(n,56,232));
    if(!materials.has(n)) materials.set(n,new T.MeshLambertMaterial({color:n*0x10101,side:T.DoubleSide}));
    return materials.get(n);
  }
  const cube=new T.BoxGeometry(), round=new T.SphereGeometry(.5,24,15),
        orb=new T.SphereGeometry(.5,12,8), drum=new T.CylinderGeometry(.5,.5,1,20),
        rock=new T.DodecahedronGeometry(.5,0),stone=new T.IcosahedronGeometry(.5,0);
  function mesh(p,g,c,x=0,y=0,z=0,w=1,h=1,d=1){
    const m=put(p,new T.Mesh(g,typeof c==='number'?gray(c):c),x,y,z);
    m.scale.set(w,h,d);m.receiveShadow=m.castShadow=true;return m;
  }
  const box=(p,c,...a)=>mesh(p,cube,c,...a), ball=(p,c,...a)=>mesh(p,round,c,...a);
  const cyl=(p,c,x,y,z,w,h,d=w)=>mesh(p,drum,c,x,y,z,w,h,d);
  function disc(p,c,x,y,z,w,h,axis='x'){
    const m=cyl(p,c,x,y,z,w,h); if(axis==='x')m.rotation.z=PI/2;else m.rotation.x=PI/2;return m;
  }
  function link(m,a,b){
    const v=b.clone().sub(a);m.position.lerpVectors(a,b,.5);
    m.scale.y=v.length();m.quaternion.setFromUnitVectors(Y,v.normalize());return m;
  }
  function bar(p,c,w,a,b){return link(cyl(p,c,0,0,0,w,1),a,b)}
  function beam(p,c,w,d,a,b){return link(box(p,c,0,0,0,w,1,d),a,b)}
  function tube(p,c,r,arr,n=20,loop=false,k=10){
    const path=new T.CatmullRomCurve3(arr.map(a=>Array.isArray(a)?V(...a):a),loop);
    return mesh(p,new T.TubeGeometry(path,n,r,k,loop),c);
  }
  function ring(p,c,x,y,z,r,t,axis='z'){
    const m=mesh(p,new T.TorusGeometry(r,t,8,36),c,x,y,z);
    if(axis==='x')m.rotation.y=PI/2;else if(axis==='y')m.rotation.x=PI/2;return m;
  }
  function lathe(p,c,x,y,z,profile,n=24){
    return mesh(p,new T.LatheGeometry(profile.map(([r,y])=>new T.Vector2(r,y)),n),c,x,y,z);
  }
  // Merge only rigid surfaces. Keep articulated pieces and their pivots independent.
  const packed=new T.MeshLambertMaterial({vertexColors:true,side:T.DoubleSide});
  function bake(p,shadow=true,receive=shadow){
    let xyz=[],nor=[],rgb=[],ids=[];
    p.updateWorldMatrix(true,true);
    const inv=p.matrixWorld.clone().invert(), mat=new T.Matrix4(), normal=new T.Matrix3(), v=V();
    p.traverse(o=>{
      if(!o.isMesh)return;
      mat.multiplyMatrices(inv,o.matrixWorld);normal.getNormalMatrix(mat);
      const g=o.geometry,{position:A,normal:B,color:C}=g.attributes,offset=xyz.length/3,clr=o.material.color;
      for(let i=0;i<A.count;i++){
        v.fromBufferAttribute(A,i).applyMatrix4(mat);xyz.push(v.x,v.y,v.z);
        v.fromBufferAttribute(B,i).applyNormalMatrix(normal);nor.push(v.x,v.y,v.z);
        if(C)rgb.push(C.getX(i),C.getY(i),C.getZ(i));else rgb.push(clr.r,clr.g,clr.b);
      }
      if(g.index)for(let i of g.index.array)ids.push(i+offset);
      else for(let i=0;i<A.count;i++)ids.push(offset+i);
    });
    p.clear(); if(!xyz.length)return;
    let g=new T.BufferGeometry();
    for(const [k,a] of Object.entries({position:xyz,normal:nor,color:rgb}))g.setAttribute(k,new T.Float32BufferAttribute(a,3));
    g.setIndex(ids);g.computeBoundingSphere();
    let m=mesh(p,g,packed);m.castShadow=shadow;m.receiveShadow=receive;return m;
  }
  // Triangulated flat facets. Per-vertex grey permits gradients down the broken faces.
  function surface(p){
    const xyz=[],rgb=[],cache=new Map();
    function tri(a,b,c,n,n2=n,n3=n){
      for(const pt of [a,b,c])xyz.push(pt.x,pt.y,pt.z);
      for(const value of [n,n2,n3]){
        const i=Math.round(value);if(!cache.has(i))cache.set(i,gray(i).color.r);
        const x=cache.get(i);rgb.push(x,x,x);
      }
    }
    function quad(a,b,c,d,v,w=v){tri(a,b,c,v,v,w);tri(a,c,d,v,w,w)}
    function finish(shadow=true,receive=shadow){
      const g=new T.BufferGeometry();
      g.setAttribute('position',new T.Float32BufferAttribute(xyz,3));g.computeVertexNormals();
      g.setAttribute('color',new T.Float32BufferAttribute(rgb,3));
      let m=mesh(p,g,packed);m.castShadow=shadow;m.receiveShadow=receive;return m;
    }
    return {tri,quad,finish};
  }
  const rampStart=-5.65,rampEnd=-.45,rise=1.5,grade=rise/(rampEnd-rampStart);
  return {T,scene,V,X,Y,Z,PI,TAU,rad,sin,cos,sqrt,abs,max,min,atan2,hypot,clamp,mix,smooth,curve,rnd,sides,
    bend,level,heading,slope,road,place,group,mesh,box,ball,cyl,disc,bar,beam,link,tube,ring,lathe,bake,surface,
    orb,rock,stone,rampStart,rampEnd,rise,grade};
})();
