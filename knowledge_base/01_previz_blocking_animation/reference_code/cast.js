// Rigid component groups are baked locally. All hinges remain live for posing.
((R)=>{
const {T,scene,V,X,Y,Z,PI,TAU,rad,sin,cos,sqrt,abs,max,min,atan2,hypot,clamp,mix,smooth,curve,rnd,sides,
    group,mesh,box,ball,cyl,disc,bar,beam,link,tube,ring,lathe,bake,surface,orb}=R;
const tire=56,seam=65,iron=93,metal=148,alloy=187,silver=222,ivory=231;
const arc=(n,fn)=>Array.from({length:n+1},(_,i)=>fn(i/n));
const oval=(p,c,x,y,z,w,h,d)=>mesh(p,orb,c,x,y,z,w,h,d);
const axle=1.276, radius=.354;
if(R.proxy)return R.proxy.build(axle,radius);
const car=group(scene), chassis=group(car),shell=group(chassis),wheels=[];
{
  // Continuous coachwork from longitudinal sections. The middle rows turn down
  // inside the cockpit and the outer skirts rise over each wheel opening.
  const width=curve([[-2.15,.41],[-2.07,.74],[-1.8,.917],[-1.28,.97],[0,.918],[1.32,.969],[1.91,.865],[2.13,.625],[2.17,.43]]);
  const crown=curve([[-2.15,.611],[-1.93,.773],[-1.37,.85],[-.8,.846],[.5,.881],[1.24,.829],[1.83,.745],[2.17,.603]]);
  const well=curve([[-2.15,0],[-1.16,0],[-1.13,.36],[-.965,.682],[-.68,.746],[.2,.755],[.436,.68],[.542,.4],[.56,0],[2.17,0]]);
  const axis=arc(124,u=>mix(-2.15,2.17,u));
  function section(z,s){
    const w=width(z),y=crown(z),r=well(z),a=abs(abs(z)-axle);
    const bottom=.329+sqrt(max(0,.422**2-a*a));
    const top=y+.083*Math.exp(-((a/.6)**2));
    return [[.58,bottom],[w-.046,bottom],[w,bottom+(top-bottom)*.29],[w+.003,top-.093],
      [w-.029,top-.035],[w-.103,top],[max(.78*w,r+.02),top-.004],[r+(w*.79-r)*.44,y+.016],[r,y],[r,.514]].map(([x,h])=>V(x*s,h,z));
  }
  // Smooth only across adjacent painted strips, leave the trim and lip crisp.
  for(const s of sides){
    let pos=[],index=[];
    for(let i=0;i<axis.length;i++){
      const row=section(axis[i],s);
      for(let j=0;j<10;j++){
        let v=row[j];pos.push(v.x,v.y,v.z);
        if(i&&j){let k=i*10+j;index.push(k-11,k-10,k,k-11,k,k-1)}
      }
    }
    const g=new T.BufferGeometry();g.setAttribute('position',new T.Float32BufferAttribute(pos,3));g.setIndex(index);g.computeVertexNormals();
    mesh(shell,g,214);
    tube(shell,silver,.024,axis.map(z=>section(z,s)[4]),76);
    tube(shell,iron,.019,axis.filter(z=>abs(z)<.85).map(z=>V((width(z)+.009)*s,.449,z)),12);
    tube(shell,iron,.035,axis.filter(z=>well(z)>.1).map(z=>V(s*well(z),crown(z),z)),46);
    bar(shell,105,.04,V(.936*s,.719,-.594),V(.932*s,.716,-.354));
    bar(shell,metal,.039,V(.77*s,.852,.456),V(.982*s,1.029,.467));
    ball(shell,silver,.987*s,1.051,.466,.186,.126,.121);
    for(const sign of sides){
      const z=sign*axle;
      tube(shell,iron,.031,arc(25,t=>V(s*width(z+.429*cos(PI*t)),.33+.429*sin(t*PI),z+.429*cos(PI*t))),26);
    }
    // Rounded fender crowns and headlamp bezels.
    ball(shell,217,.716*s,.689,1.501,.439,.432,1.103);
    for(const [c,w,z] of [[iron,.312,1.997],[silver,.285,2.023],[metal,.236,2.043],[ivory,.21,2.065]])
      disc(shell,c,.705*s,.675,z,w,.047,'z');
    ball(shell,ivory,.705*s,.675,2.091,.183,.188,.057);
    ball(shell,209,.72*s,.629,-1.825,.389,.405,.623);
    for(const [c,w,z] of [[silver,.26,-2.076],[seam,.205,-2.117],[133,.133,-2.143]])disc(shell,c,.699*s,.64,z,w,.059,'z');
    bar(shell,iron,.09,V(s*.61,.292,-1.876),V(s*.61,.279,-2.146));
    // Bucket seats
    ball(shell,69,.364*s,.704,-.375,.68,.222,.794);
    ball(shell,80,.367*s,.869,-.782,.636,.71,.277).rotation.x=-.2;
    ball(shell,iron,.367*s,.881,-.723,.505,.599,.228).rotation.x=-.2;
    // Two-piece folded top behind the headrests
    ball(shell,70,s*.39,.885,-1.163,.875,.207,.459);
  }
  box(shell,65,0,.394,0,1.51,.216,3.78);
  ball(shell,60,0,.575,-.221,1.784,.287,1.954);
  ball(shell,200,0,.494,-1.916,1.76,.401,.539);
  ball(shell,214,0,.482,1.887,1.775,.399,.594);
  for(const s of sides){
    tube(shell,metal,.064,[[-.875,.438,s*1.899],[-.696,.415,s*2.095],[0,.406,s*2.227],[.696,.415,s*2.095],[.875,.438,s*1.899]],32);
    tube(shell,silver,.028,[[-.815,.476,s*1.984],[-.63,.459,s*2.14],[0,.451,s*2.25],[.63,.459,s*2.14],[.815,.476,s*1.984]],28);
  }
  ball(shell,65,0,.568,2.129,1.185,.272,.168);
  for(let j=-1;j<=1;j++)ball(shell,metal,0,.564+j*.06,2.21,1.02-.1*abs(j),.022,.036);
  disc(shell,ivory,0,.568,2.24,.132,.037,'z');
  box(shell,67,0,.581,-2.19,.612,.201,.033);box(shell,200,0,.59,-2.209,.504,.134,.012);
  // Clear open windscreen frame, no alpha surfaces in either pass.
  tube(shell,metal,.037,[[-.8,.831,.467],[-.746,1.166,.323],[-.658,1.341,.225],[0,1.396,.306],[.658,1.341,.225],[.746,1.166,.323],[.8,.831,.467]],36);
  tube(shell,seam,.038,[[-.78,.892,.43],[0,.925,.595],[.78,.892,.43]],24);
  bar(shell,seam,.047,V(.34,.806,.382),V(.34,1.106,.084));
  ring(shell,seam,.34,1.11,.085,.202,.026).rotation.x=-.4;
  bake(shell);
  for(const s of sides)for(const dir of sides){
    const pivot=group(car,.862*s,radius,dir*axle),t=group(pivot);
    disc(t,tire,0,0,0,2*radius,.217);ring(t,tire,s*.086,0,0,.293,.061,'x');
    disc(t,221,s*.135,0,0,.529,.022);disc(t,seam,s*.151,0,0,.45,.019);
    disc(t,169,s*.157,0,0,.366,.022);
    for(let j=0;j<8;j++){
      const a=j*TAU/8;disc(t,76,s*.175,.147*sin(a),.147*cos(a),.056,.013);
    }
    ball(t,silver,s*.178,0,0,.129,.244,.244);
    for(let i=0;i<3;i++){
      let a=TAU*i/3;bar(t,metal,.036,V(s*.241,0,0),V(s*.193,.163*sin(a),.163*cos(a)));
    }
    bake(t);wheels.push({pivot,t,s,dir});
  }
}
const driver=group(chassis,.336,.773,-.431),head=group(driver,0,.639,0),robotArms=[];
{
  // Sailor cap, antenna, black scarf, grin and telescoping arms from ref_03.
  const body=group(driver);
  lathe(body,187,0,0,0,[[.16,0],[.246,.058],[.318,.467],[.325,.515],[.241,.574],[0,.574]]);
  ring(body,79,0,.578,0,.234,.077,'y');
  tube(body,58,.066,[[.21,.608,.025],[.33,.563,-.205],[.28,.464,-.55],[.37,.55,-.85],[.428,.497,-1.17]]);
  cyl(head,194,0,.202,0,.452,.445);
  ball(head,194,0,.417,0,.453,.333,.452);
  ball(head,metal,0,.25,.207,.555,.253,.276);
  ball(head,56,0,.249,.247,.495,.213,.241);
  for(const s of sides){
    ball(head,ivory,.094*s,.242,.338,.174,.166,.125);
    ball(head,56,.088*s,.246,.398,.06,.067,.023);
    bar(head,56,.031,V(.014*s,.281,.377),V(.148*s,.334,.372));
  }
  ball(head,63,0,.066,.196,.35,.129,.135);ball(head,227,0,.061,.218,.313,.099,.127);
  for(let i=-2;i<=2;i++)box(head,109,.045*i,.061,.281-.004*i*i,.008,.082,.012);
  cyl(head,60,0,.416,0,.492,.102);
  ball(head,230,0,.508,0,.612,.185,.579);
  bar(head,metal,.029,V(0,.55,0),V(0,.783,0));ball(head,204,0,.788,0,.089,.092,.089);
  for(const s of sides){
    let shoulder=V(.3*s,.48,.009);ball(body,metal,...shoulder.toArray(),.166,.17,.162);
    const links=[];
    for(let j=0;j<2;j++){
      const link=group(driver);
      cyl(link,65,0,.5,0,.098,1);
      for(let k=0;k<3;k++)cyl(link,198,0,(k+.5)/3,0,.125,.29);
      bake(link);links.push(link);
    }
    const palm=group(driver);
    ball(palm,176,0,0,0,.156,.16,.144);
    for(let j=-1;j<=1;j++)bar(palm,silver,.043,V(.042*j,.011,0),V(.081*j,.162,.013));
    bake(palm);robotArms.push({s,shoulder,links,palm});
  }
  bake(body);bake(head);
}
function pointLink(g,a,b){g.position.copy(a);let d=b.clone().sub(a);g.scale.y=d.length();g.quaternion.setFromUnitVectors(Y,d.normalize())}
function drive(f,wave,look,shock){
  head.rotation.set(-.066-.083*wave+.16*shock,look,.084*wave,'YXZ');driver.rotation.x=-.027+.15*shock+.021*sin(f*.28);
  for(const {s,shoulder,links,palm} of robotArms){
    const a=s===1?wave:0;
    const elbow=V(.371*s,.236,.259).lerp(V(.548,.786,.163),a);
    const hand=V(.186*s,.402,.526).lerp(V(.603+.155*sin(f*.55),1.212,.374),a);
    pointLink(links[0],shoulder,elbow);pointLink(links[1],elbow,hand);
    palm.position.copy(hand);palm.rotation.z=-a*.4*sin(f*.55);palm.rotation.x=(1-a)*1.73;
  }
}
// Crane walker. Position of the pelvis is the body pivot.
const mech=group(scene),body=group(mech),hull=group(body),pilot=group(body,0,1.06,.057),
      boom=group(body,-.33,.907,-.566), cable=group(boom,-.05,.936,-1.283);
const legs=[],arms=[];
{
  ball(hull,72,0,.051,0,1.476,.639,1.187);
  ball(hull,177,0,.565,-.162,1.87,1.509,1.579);
  ball(hull,197,0,.429,.321,1.426,1.607,1.135);
  ball(hull,140,0,.457,.562,1.109,1.319,.761);
  ball(hull,189,0,.34,.657,.992,1.174,.634);
  ball(hull,66,0,1.199,.064,1.19,.341,1.078);
  ball(hull,66,0,.939,.737,.812,.366,.217);
  for(let i=-3;i<=3;i++)bar(hull,metal,.036,V(i*.092,.792,.814),V(i*.092,1.066,.825));
  for(const y of [.328,.467])tube(hull,y<.4?iron:silver,.029,[[-.41,y,.815],[0,y,.976],[.41,y,.815]]);
  // Low sweeping roll hoop behind the seated operator and a lower front lip.
  tube(hull,iron,.046,[[-.55,1.109,.21],[-.535,1.49,-.127],[-.403,1.778,-.309],[0,1.896,-.384],[.403,1.778,-.309],[.535,1.49,-.127],[.55,1.109,.21]],29);
  tube(hull,metal,.037,[[-.53,1.31,-.27],[-.52,1.335,.351],[-.34,1.298,.622],[0,1.283,.68],[.34,1.298,.622],[.52,1.335,.351],[.53,1.31,-.27]]);
  for(const s of sides){
    disc(hull,iron,s*.464,.954,.648,.357,.221,'z');
    disc(hull,214,s*.464,.954,.765,.271,.075,'z');
    ball(hull,ivory,s*.464,.954,.815,.193,.193,.099);
    disc(hull,seam,s*.937,.669,-.02,.689,.358);
    disc(hull,metal,s*1.09,.669,-.02,.529,.14);
    ring(hull,iron,s*.783,.47,-.101,.478,.056,'x');
    ball(hull,iron,.58*s,.542,-.787,.43,.909,.433);
    disc(hull,alloy,.61*s,.6,-.914,.74,.185);
    tube(hull,66,.046,[[s*.424,.9,-.504],[s*.66,1.164,-.77],[s*.839,.757,-.887],[s*.878,.344,-.656]]);
    disc(hull,83,s*.61,0,.047,.531,.29);
  }
  disc(hull,seam,0,.475,-1.014,.72,.912);
  for(let i=-5;i<=5;i++)disc(hull,i===-5||i===5?189:121,.079*i,.475,-1.014,abs(i)===5?.873:.769,.055);
  bake(hull);
  // Sofia, swept hair, tied scarf, eye shield, earrings and two levers.
  ball(pilot,214,0,.349,0,.564,.664,.429);cyl(pilot,177,0,.633,.035,.218,.201);
  ball(pilot,60,0,.866,-.027,.542,.59,.525);
  ball(pilot,196,0,.809,.102,.419,.506,.408);
  ball(pilot,69,-.065,1.113,-.178,.371,.348,.33);
  ball(pilot,119,0,.985,-.085,.558,.145,.507).rotation.x=.39;
  for(let j=-1;j<=1;j++)ball(pilot,71,j*.131,1.029+.068*cos(j*2),.123,.217,.201,.238);
  ball(pilot,58,0,.838,.238,.455,.129,.178);
  ball(pilot,217,0,.774,.297,.061,.072,.078);
  ball(pilot,84,0,.694,.272,.128,.033,.033);
  for(const s of sides){
    ball(pilot,69,.207*s,.892,.062,.141,.308,.217);
    ball(pilot,ivory,.227*s,.735,.092,.079,.091,.079);
    ball(pilot,96,.099*s,.843,.299,.162,.082,.059);
    ball(pilot,224,s*.232,.467,.024,.212,.249,.237);
    bar(pilot,197,.135,V(s*.238,.448,.04),V(s*.336,.262,.237));
    bar(pilot,183,.103,V(s*.336,.262,.237),V(s*.28,.419,.468));
    bar(pilot,64,.038,V(s*.268,.156,.503),V(s*.28,.472,.456));
    ball(pilot,silver,s*.28,.415,.469,.133,.138,.135);
  }
  bake(pilot);
  // Curved counterbalanced boom with a rear winch and freely swinging eye.
  const spine=[[0,-.208,.047],[0,.274,.038],[0,.731,-.196],[0,.943,-.599],[-.05,.936,-1.283]];
  tube(boom,172,.137,spine,32);
  tube(boom,83,.035,spine.map(([x,y,z])=>[x+.137,y+.069,z-.036]),28);
  tube(boom,111,.048,[[0,.157,-.12],[0,.47,-.41],[0,.698,-.875],[0,.859,-1.27]]);
  disc(boom,iron,0,.26,0,.5,.474);
  disc(boom,alloy,0,.26,0,.343,.532);
  disc(boom,seam,-.05,.936,-1.283,.349,.318);
  disc(boom,silver,-.05,.936,-1.283,.248,.369);
  bake(boom);boom.add(cable);
  bar(cable,seam,.038,V(),V(0,-.435,0));ball(cable,metal,0,-.388,0,.182,.218,.174);
  ring(cable,iron,0,-.553,0,.102,.038,'x');bake(cable);
  for(const s of sides){
    const arm=group(body,1.035*s,.694,.012),elbow=group(arm,.173*s,-.716,-.201);
    const upper=group(arm);
    bar(upper,seam,.341,V(),V(.174*s,-.732,-.197));
    bar(upper,alloy,.243,V(.111*s,-.054,.12),V(.203*s,-.644,-.042));
    bar(upper,metal,.109,V(.151*s,-.02,-.205),V(.265*s,-.7,-.352));
    tube(upper,64,.044,[[0,.203,-.118],[.16*s,.102,-.425],[.274*s,-.51,-.431],[.212*s,-.75,-.201]]);
    disc(upper,seam,.173*s,-.716,-.201,.433,.441);disc(upper,185,.173*s,-.716,-.201,.298,.5);
    bake(upper);
    const lower=group(elbow);
    const section=(color,z0,z1,w)=>disc(lower,color,0,0,(z0+z1)/2,w,z1-z0,'z');
    section(iron,.01,.95,.279);section(200,.18,.68,.409);
    for(const z of [.189,.51,.663,.823])section(106,z,z+.068,.44);
    bar(lower,metal,.087,V(.18*s,.115,.084),V(.18*s,.124,.823));
    let saw;
    if(s===1){
      section(metal,.745,1.171,.187);
      saw=group(elbow,.123,0,1.26);
      disc(saw,iron,0,0,0,1.106,.082);disc(saw,158,0,0,0,1.016,.127);
      ring(saw,alloy,.066,0,0,.473,.021,'x');ring(saw,alloy,-.066,0,0,.473,.021,'x');
      for(let i=0;i<20;i++){
        const a=i*TAU/20;
        let tooth=box(saw,133,0,.538*cos(a),.538*sin(a),.082,.11,.081);tooth.rotation.x=a+.56;
        if(!(i%2))disc(saw,87,0,.318*cos(a),.318*sin(a),.087,.141);
      }
      disc(saw,70,0,0,0,.36,.198);disc(saw,silver,0,0,0,.184,.234);bake(saw);
    }else{
      section(alloy,.89,1.36,.219);section(76,1.3,1.41,.281);
      section(metal,1.409,1.83,.126);section(iron,1.79,1.968,.178);
      ring(lower,alloy,0,0,1.847,.094,.021);
    }
    bake(lower);arms.push({s,arm,elbow,saw});
    const foot=group(mech),knee=group(mech);
    disc(knee,iron,0,0,0,.471,.429);disc(knee,alloy,0,0,0,.334,.516);disc(knee,83,0,0,0,.147,.53);
    bake(knee);
    box(foot,63,0,.076,.056,.59,.144,.877);
    ball(foot,159,0,.193,.073,.632,.315,.934);disc(foot,80,0,.262,-.043,.375,.546);
    disc(foot,metal,0,.262,-.043,.216,.602);
    for(let j=-1;j<=1;j++){
      ball(foot,193,j*.201,.176,.39,.195,.233,.454);
      box(foot,85,j*.201,.071,.402,.181,.118,.391);
    }
    bake(foot);
    const bone=(c,d)=>cyl(mech,c,0,0,0,d,1);
    legs.push({s,foot,knee,thigh:bone(69,.364),case1:bone(163,.431),shin:bone(85,.293),case2:bone(187,.374),
      piston:bone(214,.092),sleeve:bone(108,.149),back:bone(135,.109)});
  }
}
Object.assign(R,{car,chassis,wheels,axle,radius,drive,mech,body,legs,arms,pilot,boom,cable});
})(window.Riviera);
