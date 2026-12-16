// Shared sRGB swatches for the face stencils, road markers and printable key.
window.chaseMarkers=(()=>{
const palette={P1:'#22C55E',P2:'#EF4444',P3:'#2563EB',CAR:'#C026D3',RAMP:'#F97316',GAP:'#FACC15',ink:'#111111',arm:'#3B82F6'};
function materials(R){
  const {T,rampStart,rampEnd,rise,grade}=R;
  const {ink}=palette;
  const basic=(props)=>new T.MeshBasicMaterial({fog:false,toneMapped:false,side:T.DoubleSide,...props});
  function texture(w,h,draw){
    const canvas=document.createElement('canvas');
    canvas.width=w;canvas.height=h;
    draw(canvas.getContext('2d'),w,h);
    const map=new T.CanvasTexture(canvas);
    map.colorSpace=T.SRGBColorSpace;
    map.anisotropy=8;
    return map;
  }
  // Fit to the actual ink extents, including the overshoot of round letters.
  function stencil(c,id,x,y,w,h){
    c.font='900 256px "Arial Black", Arial, sans-serif';
    const metrics=c.measureText(id);
    const k=Math.min(w/(metrics.actualBoundingBoxLeft+metrics.actualBoundingBoxRight),
                     h/(metrics.actualBoundingBoxAscent+metrics.actualBoundingBoxDescent));
    c.save();
    c.translate(x,y);c.scale(k,k);
    const u=(metrics.actualBoundingBoxLeft-metrics.actualBoundingBoxRight)/2;
    const v=(metrics.actualBoundingBoxAscent-metrics.actualBoundingBoxDescent)/2;
    c.lineJoin='round';c.lineWidth=10;c.strokeStyle='rgba(0,0,0,.42)';
    c.strokeText(id,u,v);c.fillStyle='#FFFFFF';c.fillText(id,u,v);
    c.restore();
  }
  function panel(id,a,b,front){
    const ratio=a/b, w=Math.round(1024*Math.min(1,ratio)),h=Math.round(1024*Math.min(1,1/ratio));
    return texture(w,h,c=>{
      const line=Math.min(w,h)*.024;
      c.fillStyle=ink;c.fillRect(0,0,w,h);
      c.fillStyle=palette[id];c.fillRect(line,line,w-2*line,h-2*line);
      if(front){
        c.fillStyle=ink;c.fillRect(0,.797*h,w,.151*h);
        c.fillStyle='white';c.fillRect(line,.834*h,w-2*line,.076*h);
      }
      stencil(c,id,w/2,h*(front?.419:.5),w*.78,h*(front?.50:.62));
    });
  }
  function actor(id,w,h,d){
    if(id==='arm')return basic({color:palette.arm});
    const side=panel(id,d,h,false),top=panel(id,w,d,false),front=panel(id,w,h,true);
    const back=w===d?side:panel(id,w,h,false);
    // BoxGeometry groups are +X, -X, +Y, -Y, +Z (forward), -Z.
    return [side,side,top,null,front,back].map((map,i)=>{
      const m=map?basic({map}):basic({color:palette[id]});
      m.color.multiplyScalar([.92,.86,1,.86,1,.87][i]);return m;
    });
  }

  function chevrons(c,x,y,size,dir){
    c.save();c.translate(x,y);c.scale(dir*size,size);
    c.fillStyle=ink;
    for(let i=-1;i<=1;i++){
      const a=.54*i;
      c.beginPath();
      for(const [u,v] of [[-.37,-.5],[-.01,-.5],[.34,0],[-.01,.5],[-.37,.5],[-.02,0]])c.lineTo(a+u,v);
      c.closePath();c.fill();
    }
    c.restore();
  }
  function deckMap(dir,rail){
    return texture(2048,rail?168:1344,(c,w,h)=>{
      c.fillStyle=palette.RAMP;c.fillRect(0,0,w,h);
      if(rail){
        stencil(c,'RAMP',w*.5,h*.49,w*.36,h*.86);
        for(const offset of [-.32,.32])chevrons(c,w*(.5+dir*offset),h/2,h*.82,dir);
      }else{
        c.fillStyle=ink;
        for(const y of [.072,.91])c.fillRect(.025*w,y*h,.95*w,.018*h);
        c.save();c.translate(0,h/2);c.scale(1,1.36);
        stencil(c,'RAMP',w*(.5-dir*.155),0,w*.55,h*.46);
        c.restore();
        chevrons(c,w*(.5+dir*.305),h/2,h*.247,dir);
      }
    });
  }
  function ramp(m){
    // Project onto the original slats and both outboard stringers. The gaps,
    // trestle, fasteners and shadow silhouette retain their actual geometry.
    const g=m.geometry,{position:p,normal:n}=g.attributes;
    const a=Math.atan(grade),C=Math.cos(a),S=Math.sin(a),L=Math.hypot(rampEnd-rampStart,rise);
    const uv=new T.BufferAttribute(new Float32Array(2*p.count),2);
    const groups=new Uint8Array(p.count);
    for(let i=0;i<p.count;i++){
      const x=p.getX(i),y=p.getY(i)-.016,z=p.getZ(i)-rampStart;
      const t=(C*z+S*y)/L,v=C*y-S*z;
      if(Math.abs(v-.004)<.001 && n.getY(i)>.9){
        groups[i]=1;uv.setXY(i,1-t,.5-x/3.6);
      }else if(Math.abs(x)>1.74 && Math.abs(n.getX(i))>.9999 &&
               [-.31,-.134,-.07,-.0005,.004,.1045].some(k=>Math.abs(v-k)<.0001)){
        groups[i]=x>0?2:3;uv.setXY(i,x>0?1-t:t,(v+.31)/.415);
      }else if(v<-.31)groups[i]=4;
    }
    g.setAttribute('uv',uv);
    g.clearGroups();
    const idx=g.index;
    for(let i=0;i<idx.count;i+=3){
      const type=groups[idx.getX(i)];
      const last=g.groups.at(-1);
      if(last && last.materialIndex===type)last.count+=3;
      else g.addGroup(i,3,type);
    }
    m.material=[basic({color:palette.RAMP}),basic({map:deckMap(-1,false)}),
      basic({map:deckMap(-1,true)}),basic({map:deckMap(1,true)}),
      basic({color:palette.RAMP})];
    m.material[4].color.multiplyScalar(.86);
  }
  const dark=basic({color:0x0d0d0d});
  function pit(m){m.material=dark}
  function lip(m,edge){
    // A signed coordinate on the original broken cap and wall keeps the
    // hazard band continuous around every fracture. No overlay polygons.
    const g=m.geometry,p=g.attributes.position;
    const rim=new Float32Array(p.count);
    for(let i=0;i<p.count;i++){
      rim[i]=p.getY(i)<-.001?p.getY(i):Math.abs(p.getZ(i)-edge(p.getX(i)));
    }
    g.setAttribute('rim',new T.BufferAttribute(rim,1));
    const mat=m.material.clone();
    mat.onBeforeCompile=shader=>{
      shader.vertexShader='attribute float rim; varying vec2 stripe;\n'+shader.vertexShader
        .replace('#include <begin_vertex>','#include <begin_vertex>\n stripe=vec2(position.x,rim);');
      shader.fragmentShader='varying vec2 stripe;\n'+shader.fragmentShader
        .replace('#include <dithering_fragment>',`
          float d = stripe.y;
          float s = (stripe.x + 0.74*d) / 0.68;
          float aa = clamp(fwidth(s)*0.48,0.001,0.24);
          float band = smoothstep(0.25-aa,0.25+aa,abs(fract(s)-0.5));
          vec3 hazard = mix(vec3(17.0),vec3(250.0,204.0,21.0),band)/255.0;
          if (d < -0.45) gl_FragColor.rgb=vec3(13.0/255.0);
          else if (d < 0.53) gl_FragColor.rgb=hazard;
        `);
    };
    m.material=mat;
  }
  return {actor,ramp,lip,pit};
}
return {palette,materials};
})();
