// Riviera viaduct, fault, hillside and bay. Seeded, static, geometric in both passes.
((R)=>{
const {T,scene,V,PI,TAU,rad,sin,cos,sqrt,abs,max,min,atan2,hypot,clamp,mix,smooth,curve,rnd,sides,
    bend,level,heading,slope,road,place,group,mesh,box,ball,cyl,disc,bar,beam,link,tube,ring,lathe,bake,surface,
    orb,rock,stone,rampStart,rampEnd,rise,grade}=R;
const land=group(scene),W=4.5;R.land=land;
const tile=(p,c,x,y,z,w,h,d)=>mesh(p,rock,c,x,y,z,w,h,d);
function tree(p,x,y,z,h,pine=false){
  const g=group(p,x,y,z);
  g.scale.setScalar(h);g.rotation.y=rnd(0,TAU);
  let col=rnd(65,97);
  if(!pine){
    mesh(g,new T.CylinderGeometry(.021,.039,.36,6),78,0,.18,0);
    const t=lathe(g,col,0,0,0,[[.01,.16],[.075,.22],[.107,.37],[.093,.64],[.066,.84],[.025,.968],[.005,1]],8);
    t.rotation.z=rnd(-.07,.07);
    for(let i=0;i<4;i++)mesh(g,stone,col+rnd(-7,6),rnd(-.052,.052),rnd(.38,.6),rnd(-.05,.05),.149,rnd(.32,.58),.155);
  }else{
    const a=rnd(-.12,.12),b=rnd(-.09,.09);
    mesh(g,new T.CylinderGeometry(.021,.038,.61,7),78,a/2,.3,b/2).rotation.set(b*1.6,0,-a*1.6);
    for(let i=0;i<5;i++){
      const q=TAU*i/5,r=rnd(.19,.32),u=a+cos(q)*r,v=b+sin(q)*r,f=rnd(.65,.81);
      const m=bar(g,76,.032,V(a*.68,.42,b*.68),V(u,f,v));
      mesh(g,orb,col+rnd(-10,10),u,f,v,rnd(.38,.55),rnd(.25,.34),rnd(.37,.52));
      tile(g,col+6,u+.06,f+.03,v-.05,.4,.29,.43);
    }
    mesh(g,orb,col+9,a,.827,b,.71,.35,.69);
    for(let j=0;j<9;j++){
      const y=.837+.061*sin(j*2.52),u=a+.348*cos(j*TAU/9),v=b+.343*sin(j*TAU/9);
      mesh(g,orb,col+9*cos(j*3),u,y,v,.32,.155,.291);
    }
  }
}
function villa(p,x,y,z,h,w,d,tower=false){
  const g=group(p,x,y,z),color=rnd(149,202);
  box(g,color,0,.38*h,0,w,1.24*h,d);
  box(g,color-27,0,h-.18,0,w+.18,.22,d+.18);
  if(tower){
    box(g,179,0,h+.73,0,w*.92,1.5,d*.92);
    box(g,205,0,h+1.49,0,w+.14,.16,d+.14);
    mesh(g,new T.ConeGeometry(w*.74,2.55,4),105,0,h+2.8,0).rotation.y=.7854;
    for(const s of sides)ball(g,61,w*.47*s,h+.76,0,.1,1.14,.61);
  }else{
    const roof=surface(g),a=w*.55,b=d*.56,k=min(w,d)*.22;
    const pts=[V(-a,h,b),V(a,h,b),V(a,h,-b),V(-a,h,-b)];
    let m=V(0,h+k,b*.54),n=V(0,h+k,-b*.54);
    roof.tri(pts[0],pts[1],m,94);roof.tri(pts[2],pts[3],n,111);
    roof.quad(pts[1],pts[2],n,m,111);roof.quad(pts[3],pts[0],m,n,115);roof.finish();
    box(g,157,w*.19,h+.63,-d*.33,.44,1.5,.48);
  }
  for(let yy=h-1.3;yy>.6;yy-=2.45)for(const t of sides){
    for(let i=-d/2+1;i<d/2-.3;i+=1.7)box(g,70,t*w*.5,yy,i,.06,1.1,.68);
    for(let j=-w/2+.85;j<w/2-.24;j+=1.65)box(g,79,j,yy,t*d*.5,.63,1.07,.06);
  }
}
// Distant promontories with broken ridgelines and a narrow strip of glitter on the water.
const bay=group(land);
box(bay,156,0,-17.35,0,460,.32,460);
for(let i=0;i<370;i++)box(bay,rnd(163,201),rnd(-89,-19),-17.18,rnd(-144,144),rnd(.06,.24),.01,rnd(.8,7));
for(let k=0;k<3;k++){
  const ridge=surface(bay);let prev;
  for(let i=0;i<=154;i++){
    const a=TAU*i/154,d=65+28*k+12*sin(5*a)+6*cos(a*9+2*k),x=cos(a),z=sin(a)*1.58;
    let h=6+k*8+8*cos(6*a+1.3*k)+6*sin(a*11+k)+rnd(-3,3);
    if(k===0)h-=22*max(0,-x)**4;
    const pts=[V((d-22)*x,-18,(d-22)*z),V((d-16)*x,-9+.31*h,(d-16)*z),
      V((d-8)*x,-3+.68*h,(d-8)*z),V(d*x,h,d*z),V((d+14)*x,-17,(d+14)*z)];
    if(prev)for(let j=0;j<4;j++)ridge.quad(prev[j],pts[j],pts[j+1],prev[j+1],rnd(81,122));
    prev=pts;
  }
  ridge.finish(false);
}
for(const [x,z,h,d] of [[-33,49,23,48],[-33,-51,20,39],[-30,99,34,42],[-34,-105,30,32],[-60,21,14,41]]){
  for(let i=0;i<12;i++){
    const u=rnd(-.46,.46),w=rnd(.55,1.03)*(1-2*u*u);
    tile(bay,rnd(72,122),x+rnd(-8,5),-16,z+u*d,rnd(14,29),h*2*w,d*.64).rotation.y=rnd(-.7,.7);
  }
}
for(const [x,z,r] of [[-28,2,1.5],[-38,16,1],[-27,-18,.86],[-51,-8,1.19],[-29,34,.7]]){
  const g=group(bay,x,-17.12,z);g.scale.setScalar(r);g.rotation.y=rnd(-1,1);
  mesh(g,orb,80,0,.16,0,.96,.62,3.8);
  cyl(g,135,0,2.45,0,.065,5);
  const cloth=surface(g);cloth.tri(V(0,.6,.03),V(.18,.6,1.48),V(0,4.88,.03),228);
  cloth.tri(V(0,.64,-.13),V(.07,.64,-1.58),V(0,4.18,-.13),204);cloth.finish(false);
}
bake(bay,false);
const edge=[[],[]];
for(let k=0;k<2;k++){
  for(let j=0;j<=30;j++){
    const offset=(j-15)*.3;
    edge[k].push((k===0?.14:10.14)+rnd(-.32,.32)+(abs(offset)>1.86?rnd(-.43,.59):0));
  }
}
function lip(k,x){
  const f=clamp((x+W)/.3,0,29.9999),i=Math.floor(f);
  return mix(edge[k][i],edge[k][i+1],f-i);
}
// Two disjoint road meshes, no unbroken underlay. Each lip has an irregular asphalt cap,
// a fractured stone corbel, a recessed face and a dark bottom more than 14 m below.
for(let k=0;k<=1;k++){
  const dir=k===0?-1:1, a=k===0?-1.4:11.6;
  const cliff=surface(land), chunks=group(land);
  let prev;
  for(let j=0;j<=30;j++){
    const x=-W+.3*j, z=edge[k][j], p=road(z,x);
    const pts=[road(a,x),p,V(x,-rnd(.18,.39),z+dir*rnd(-.11,.09)),
      V(x+rnd(-.11,.11),-rnd(.6,1.3),z+dir*rnd(.14,.87)),
      V(x+rnd(-.12,.12),-rnd(2.35,4.4),z+dir*rnd(-.18,.98)),
      V(x+rnd(-.1,.1),-rnd(6,9),z+dir*rnd(-.6,1.7)),V(x,-15,z-dir*rnd(.3,2.2))];
    if(prev){
      const colors=[115,rnd(120,153),rnd(71,97),rnd(76,98),rnd(59,77),56];
      for(let i=0;i<6;i++)cliff.quad(prev[i],pts[i],pts[i+1],prev[i+1],colors[i],i>2?56:colors[i]);
    }
    if(j%3===0){
      const cracks=surface(chunks),r=dir*rnd(.7,1.8);
      const b=V(x+rnd(-.35,.35),.011,z+r*.45);
      cracks.quad(V(x-.05,.011,z),V(x+.05,.011,z),b.clone().add(V(.035)),b,57);
      cracks.tri(b,b.clone().add(V(.035)),V(x+rnd(-.5,.5),.012,z+r),58);cracks.finish();
    }
    prev=pts;
  }
  for(const side of sides){
    const x=W*side,z=lip(k,x);
    cliff.quad(V(x,0,a),V(x,0,z),V(x,-15,z),V(x,-15,a),85,56);
    for(let j=0;j<36;j++){
      const u=rnd(2.34,4.35)*side,d=rnd(.19,.96),h=d*rnd(.27,.91);
      const g=mesh(chunks,j%3?stone:rock,rnd(71,145),u,h*.21,lip(k,u)+dir*rnd(.21,3.6),d,h,d*rnd(.71,1.4));
      g.rotation.set(rnd(-.52,.52),rnd(-2,2),rnd(-.4,.4));
    }
  }
  const lipMesh=cliff.finish();bake(chunks);
  R.proxy?.lip(lipMesh,x=>lip(k,x));
}
const pitFloor=box(land,56,.1,-15.3,5,15,.6,14);
R.proxy?.pit(pitFloor);
{
  const recess=surface(land);let prev;
  for(let j=0;j<=26;j++){
    const z=-1.4+j*.5,h=-3.5-2.1*sin(j*PI/26)+rnd(-.6,.5);
    const pts=[V(-4.49,-15,z),V(-5.58+rnd(-.5,.5),-9,z),V(-5.9+rnd(-.25,.25),h,z),V(-7.4,h-.7,z),V(-10,-18,z)];
    if(prev) for(let i=0;i<4;i++)recess.quad(prev[i],pts[i],pts[i+1],prev[i+1],[56,64,97,79][i]);
    prev=pts;
  }
  const recessMesh=recess.finish();
  R.proxy?.pit(recessMesh);
}
// The retaining wall continues across the inland edge of the ravine only.
{
  const s=surface(land);let p;
  for(let i=0;i<=22;i++){
    const z=-1.4+13*i/22;
    const r=[V(4.64+rnd(-.14,.39),rnd(0,.45),z),V(5.02+rnd(-.4,.4),-2.7,z),V(5.5+rnd(-.55,.55),-8,z),V(4.9,-15,z)];
    if(p)for(let k=0;k<3;k++)s.quad(p[k],r[k],r[k+1],p[k+1],k===0?94:68,56);
    p=r;
  }
  const retaining=s.finish();
  R.proxy?.pit(retaining);
}
const baluster=new T.LatheGeometry([[.086,0],[.086,.072],[.056,.094],[.09,.18],[.088,.23],[.05,.345],[.043,.43],[.07,.49]].map(([x,y])=>new T.Vector2(x,y)),7);
function parapet(p,z0,z1){
  const a=road(z0,-4.26),b=road(z1,-4.26),d=a.distanceTo(b);
  for(const [y,w,h,c] of [[.08,.4,.16,137],[.694,.37,.122,182],[.781,.42,.06,203]]){
    const A=a.clone().add(V(0,y)),B=b.clone().add(V(0,y));
    const m=box(p,c,0,0,0,w,h,d+.035);m.position.lerpVectors(A,B,.5);m.quaternion.setFromUnitVectors(R.Z,B.sub(A).normalize());
  }
  for(let i=1;i<=6;i++){
    const u=i/7,P=a.clone().lerp(b,u);
    mesh(p,baluster,158,P.x,P.y+.149,P.z);
  }
  const post=group(p,a.x,a.y,a.z);post.rotation.y=heading(z0);
  box(post,148,0,.398,0,.45,.8,.37);box(post,181,0,.806,0,.49,.125,.487);
}
const mask=(s)=>s<=-1.4||s>=11.6;
for(const [start,end] of [[-128,-1.4],[11.6,125]]){
  const N=Math.ceil((end-start)/.5), asphalt=surface(land);
  for(let j=0;j<N;j++){
    const a=mix(start,end,j/N),b=mix(start,end,(j+1)/N);
    function strip(x,w,y,c){asphalt.quad(road(a,x-w/2,y),road(b,x-w/2,y),road(b,x+w/2,y),road(a,x+w/2,y),c)}
    strip(0,9,0,115);
    for(const s of sides){strip(4.17*s,.65,.01,102);strip(3.79*s,.111,.016,193)}
    if(j%10<5 && (a<-6.5||a>11.6))strip(0,.139,.015,200);
    for(const s of sides){
      asphalt.quad(road(a,s*W),road(b,s*W),road(b,s*W,-15),road(a,s*W,-15),102,56);
    }
  }
  const pavement=asphalt.finish(false,true);
  R.proxy?.pavement(pavement);
  let count=Math.round((end-start)/2.35);
  for(let i=0;i<count;i+=5){
    let p=group(land);
    for(let j=i;j<min(i+5,count);j++)parapet(p,mix(start,end,j/count),mix(start,end,(j+1)/count));
    bake(p);
  }
  // Vineyard terraces and stone retaining walls below the seaward balustrade.
  const g=surface(land);let prev;
  for(let j=0;j<=N;j++){
    const z=mix(start,end,j/N),x=bend(z),y=level(z),b=x-7.8+.65*sin(.23*z),v=x-14+sin(.117*z);
    const pts=[road(z,-4.47,-.09),V(x-5.7,y-2.7,z),V(b,y-2.95,z),V(b-.4,y-5.9,z),V(x-11.6,y-6.35,z),
      V(x-12.1,y-9.7,z),V(v,y-9.95,z),V(v-1,y-12.8,z),V(v-3.3,y-13.1,z),V(v-rnd(6.2,9.1),-18,z)];
    if(prev)for(let m=0;m<9;m++)g.quad(prev[m],pts[m],pts[m+1],prev[m+1],[93,109,130,86,134,94,112,99,88][m]+rnd(-4,4));
    if(j===0||j===N)for(let m=0;m<9;m++)g.quad(pts[m],pts[m+1],V(pts[m+1].x,-18,z),V(pts[m].x,-18,z),82,56);
    prev=pts;
  }
  g.finish(false,true);
  for(let z=start+1;z<end-1;z+=10){
    const p=group(land);
    for(let i=0;i<6;i++){
      const s=z+rnd(0,8);
      if(s>=end-.45)continue;
      const x=bend(s),y=level(s),k=i%3;
      tree(p,x-7.69-k*3.57,y-3.58-3.5*k-(s>18&&s<50?5:0),s,rnd(2.5,6),i%4!==0);
      tile(p,rnd(72,109),x-rnd(16,21),-15.63,s,rnd(4,9),rnd(5,11),rnd(4,8)).rotation.x=rnd(-.45,.45);
    }
    if(z<end-7 && rnd()>.26) villa(p,bend(z)-14,level(z)-10,z+3,rnd(4.5,8)*(z>8&&z<20?.56:1),4,rnd(4,6));
    bake(p,false,true);
  }
}
// Inland rock benches. The first shelf recedes at the camera's high crossing.
const wall=surface(land);let prev;
for(let i=0;i<=278;i++){
  const z=-139+i,y=level(z),x=bend(z),u=.5+.5*sin(.17*z),v=.5+.5*cos(.31*z);
  const h=.22+.06*sin(.3*z),setback=9.8*(1-smooth(16,29,z));
  const q=[road(z,4.42,-.05),road(z,5.03,.22),V(x+5.65+rnd(0,.28),y+h,z),V(x+8.6+setback,y+h+.15,z),
    V(x+10+setback+rnd(-.53,.53),y+2.4+2*u,z),V(x+12+setback,y+2.7+2*u,z),
    V(x+15+setback+rnd(-1,1),y+6+2*v,z),V(x+19+setback,y+6.5+2*v,z),
    V(x+22+setback+rnd(-1,1),y+11+6*u,z),V(x+26+setback,y+11+6*u,z),V(x+34+setback,y+19+9*v,z)];
  if(prev)for(let j=0;j<q.length-1;j++)wall.quad(prev[j],q[j],q[j+1],prev[j+1],(j%2?110:85)+rnd(-11,10));
  prev=q;
}
wall.finish(false,true);
for(let z=-125;z<121;z+=7){
  const p=group(land),x=bend(z),y=level(z);
  for(let k=0;k<4;k++){
    const s=z+rnd(-3,3);
    const col=rnd(81,126),h=rnd(5,10);
    tile(p,col,x+rnd(13,17)+(z<21?10:0),y+3,s,rnd(3,6),h,rnd(3,7)).rotation.z=rnd(-.7,.1);
    tile(p,col,x+rnd(21,24)+(z<21?10:0),y+9,s,7,rnd(8,18),9).rotation.z=rnd(-.6,.2);
  }
  if(z>17||z<-92){
    for(let j=0;j<5;j++){
      const q=z+rnd(-3,3),p0=road(q,rnd(6.7,8.1)+(z<26?4:0),1.4);
      tile(p,rnd(76,115),p0.x,p0.y,p0.z,rnd(2.4,4),rnd(3,7),rnd(2.6,6)).rotation.z=rnd(-.52,.1);
    }
  }
  if(z>24||z<-90)tree(p,x+5.55,y,z,rnd(3,6.5),rnd()>.52);
  if(z>17&&z<75)villa(p,x+12,y+5,z,6,4.6,6.5,z===43);
  bake(p,false,true);
}
for(const [z,h,pine] of [[-88,6,1],[-72,4,0],[-70,5,0],[-62,6.5,1],[-49,5,1],[-42,5,0],[-40,4,0],[-30,5,1],[-23,4,0],[-21.6,5.2,0],[-14,4,1],[-8,4.9,0],[16.7,3.05,0],[18,4.25,0],[19.9,3.8,1],[58,5.6,0],[63,4.5,0],[54,5.3,1],[60,6,0],[66,6,0]]){
  const p=group(land),pos=road(z,-5.34,-1.62);
  tree(p,pos.x,pos.y,pos.z,h+1.4,pine);bake(p);
}
// Inclined timber deck and exposed triangulated trestle. All slats are solid.
{
  const ramp=group(land),angle=Math.atan(grade),L=hypot(rampEnd-rampStart,rise);
  const plank=group(ramp,0,.016,rampStart);plank.rotation.x=-angle;
  for(let i=0;i<22;i++){
    const z=(i+.5)*L/22;
    box(plank,[173,157,166,182,151][i%5],0,-.065,z,3.55+rnd(-.05,.05),.138,L/22-.023);
    for(const side of sides)disc(plank,84,side*1.56,.007,z,.049,.017,'x').rotation.z=0;
  }
  for(const side of sides){
    const x=side*1.694;
    box(plank,114,x,-.19,L/2,.24,.24,L);
    box(plank,190,x,.052,L/2,.128,.105,L);
    box(ramp,109,x,.08,-2.71,.23,.16,4.57);
    for(let i=0;i<4;i++){
      const z=rampEnd-.14-i*1.1,h=rise+grade*(z-rampEnd)-.184;
      box(ramp,136,x,h/2,z,.218,h,.22);
      if(i<3)beam(ramp,166,.13,.135,V(x+.09*side,.1,z-1.15),V(x+.09*side,h-.016,z));
      disc(ramp,72,x+.134*side,h-.017,z,.105,.05);
    }
    beam(ramp,126,.18,.174,V(0,.1,-.64),V(x,1.29,-.64));
  }
  box(plank,87,0,-.205,L/2,.24,.24,L);
  const deck=bake(ramp);
  R.proxy?.ramp(deck);
}
// Distant headlands frame a break in the ridge at the bay.
for(const [x,z,s] of [[-21.7,-30,1],[-20.9,-64,-1],[-24,44,1]]){
  const p=group(land);
  for(let i=0;i<13;i++){
    const t=i/12,h=3.7+3.1*sin(t*PI)+1.3*cos(t*3*PI)+rnd(-.7,.7);
    const xx=x-3*cos(t*PI),zz=z+s*(t-.5)*24;
    tile(p,106,xx,h-11.8,zz,rnd(9,15),22,rnd(6,10)).rotation.y=rnd(-.41,.61);
    box(p,101,xx,h-3.65,zz,4.6,4.9,3.6);
    if(i%2) villa(p,xx+1,h-1.42,zz,rnd(2.9,5),3.1,3.5,i===7);
    else tree(p,xx+1,h-1.65,zz,rnd(3,4.4),i%4===0);
  }
  bake(p,false);
}
})(window.Riviera);
