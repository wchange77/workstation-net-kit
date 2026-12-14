// Rowan: a small Canvas player for the bundled Forge rig, not a general model loader.
// K2D1 and P2L layout: Live2D Forge (MIT, see assets/LICENSE-live2d-forge.txt).
(() => {
  "use strict";
  if (typeof WardMotion==="undefined" || typeof WardClips==="undefined" || !window.createImageBitmap) return;
  const root=document.documentElement, actor=document.getElementById("pilot-touch");
  const stage=actor?.querySelector("canvas"), brush=stage?.getContext("2d");
  const cover=actor?.closest(".cover"), message=document.getElementById("fleet-message");
  const pin=document.getElementById("pin-layer");
  if (!brush || !cover || !message || !window.IntersectionObserver) return;
  const clamp=(n,lo=-1,hi=1)=>Math.max(lo,Math.min(hi,n));
  const pixels=(w,h)=>{
    const c=document.createElement("canvas");
    c.width=w;c.height=h;
    return c;
  };
  function decode(text) {
    const binary=atob(text), bytes=new Uint8Array(binary.length);
    for(let i=0;i<binary.length;i++)bytes[i]=binary.charCodeAt(i);
    return bytes;
  }
  const mouthKeys=[0,.05,.12,.24,.42,.62,1];

  // Rasterize the four textured lip meshes at the seven authored opening keys.
  // Keep just the small results: no per-frame mesh decoding or image allocation.
  function mouths(spec,layers,origin) {
    const frames=mouthKeys.map(()=>pixels(260,230));
    for (const mesh of spec.meshes) {
      const texture=layers.find(l=>l.name===mesh.tex).bitmap;
      const w=texture.width, h=texture.height, source=pixels(w,h).getContext("2d");
      source.drawImage(texture,0,0);
      texture.close();
      const texels=new Uint32Array(source.getImageData(0,0,w,h).data.buffer);
      const uv=new Float32Array(decode(mesh.uv).buffer), rest=new Float32Array(decode(mesh.rest).buffer);
      const indices=new Uint16Array(decode(mesh.idx).buffer);
      const channel=mesh.opCh;
      for (const [key,open] of mouthKeys.entries()) {
        let j=1;
        while(j<channel.k.length-1 && channel.k[j]<open)j++;
        const t=(open-channel.k[j-1])/(channel.k[j]-channel.k[j-1]);
        const opacity=channel.v[j-1]*(1-t)+channel.v[j]*t;
        if(!opacity)continue;
        const cell=mesh.grid.cells.find(a=>a.c[0]===key && a.c[1]===1);
        const shift=new Int16Array(decode(cell.d).buffer);
        const pt=rest.map((value,i)=>value+shift[i]*spec.qScale-origin[i%2]);
        const ctx=frames[key].getContext("2d");
        const piece=pixels(260,230), pen=piece.getContext("2d");
        const surface=pen.createImageData(260,230), out=new Uint32Array(surface.data.buffer);
        for(let i=0;i<indices.length;i+=3){
          const a=indices[i]*2, b=indices[i+1]*2, c=indices[i+2]*2;
          const ax=pt[a],ay=pt[a+1], bx=pt[b],by=pt[b+1], cx=pt[c],cy=pt[c+1];
          const det=(bx-ax)*(cy-ay)-(by-ay)*(cx-ax);
          if(Math.abs(det)<.00001)continue;
          const right=Math.min(260,Math.ceil(Math.max(ax,bx,cx))), bottom=Math.min(230,Math.ceil(Math.max(ay,by,cy)));
          for(let y=Math.max(0,Math.floor(Math.min(ay,by,cy)));y<bottom;y++){
            for(let x=Math.max(0,Math.floor(Math.min(ax,bx,cx)));x<right;x++){
              const u=((x+.5-ax)*(cy-ay)-(y+.5-ay)*(cx-ax))/det;
              const v=((y+.5-ay)*(bx-ax)-(x+.5-ax)*(by-ay))/det, r=1-u-v;
              if(Math.min(u,v,r)<-1e-5)continue;
              const tx=clamp((uv[a]*r+uv[b]*u+uv[c]*v)*w|0,0,w-1);
              const ty=clamp((uv[a+1]*r+uv[b+1]*u+uv[c+1]*v)*h|0,0,h-1);
              out[y*260+x]=texels[ty*w+tx];
            }
          }
        }
        pen.putImageData(surface,0,0);
        ctx.globalAlpha=opacity;
        ctx.drawImage(piece,0,0);
      }
    }
    return frames;
  }

  async function load() {
    const carrier=document.getElementById("pilot-data");
    const bytes=carrier ? decode(carrier.textContent) :
      new Uint8Array(await (await fetch("/rowan.k2d",{cache:"force-cache"})).arrayBuffer());
    const view=new DataView(bytes.buffer), start=view.getUint32(4,true)+8;
    if(view.getUint32(0)!==0x4b324431 || start>340000 || bytes.length>6000000)throw Error();
    const art=JSON.parse(new TextDecoder().decode(bytes.subarray(8,start)));
    if(art.name!=="rowan" || art.layers.length>36 || art.head3dMode!=="true3d")throw Error();
    const mouth=art.curves.mouth, middle=(mouth.xa+mouth.xb)/2;
    // Reject the former front-facing bundle, even if it is still in a browser cache.
    if(!(middle>600 && middle<920))throw Error();
    art.origin=[Math.round(middle)-130,Math.round((Math.min(...mouth.Y)+Math.max(...mouth.Y))/2)-100];
    art.parts=Object.fromEntries(art.layers.map(l=>[l.name,l]));
    await Promise.all(art.layers.map(async l=>{
      if(l.off<0 || l.len<=0 || start+l.off+l.len>bytes.length || l.mime!=="image/webp")throw Error();
      const blob=new Blob([bytes.subarray(start+l.off,start+l.off+l.len)],{type:l.mime});
      const resize=l.w>290 && !l.hidden;
      l.bitmap=resize ? await createImageBitmap(blob,{resizeWidth:Math.ceil(l.w/2),resizeHeight:Math.ceil(l.h/2),
        resizeQuality:"high"}) : await createImageBitmap(blob);
    }));
    art.lips=mouths(art.p2lMouth,art.layers,art.origin);
    return art;
  }

  let model,loading,visible=true,frame=0,timer=0,glint,glintTimer;
  let targetX=0,targetY=0,x=0,y=0,interest=-5000,greeting=-5000,prev=0,drift=0;
  function pose(now,still=false){
    const age=(now-greeting)*.001;
    const a=still?{}:WardClips.at("idle",now*.001);
    const tap=!still && age>=0 && age<1.28?WardClips.at("pilot",age):{};
    const gaze=(!still && now-interest<1750);
    const k=still?1:1-Math.exp(-Math.min(110,Math.max(0,now-prev))/85);
    prev=now;
    x+=((gaze?targetX:0)-x)*k;
    y+=((gaze?targetY:0)-y)*k;
    const breath=(a.ParamBreath??.5)-.5;
    const tilt=(tap.ParamAngleZ||0)*.012+x*.024;
    // The art already looks toward the list. Gestures stay within this profile.
    const yaw=clamp(x*4+(a.ParamAngleX||0)*.4,-6,3)*Math.PI/180;
    const pitch=(y*4-(tap.ParamAngleY||0)*.34)*Math.PI/180;
    const depth=model.tune.depth, hx=model.curves.face.cx;
    drift+=((x*8+(a.ParamHairFront||0)*5+(tap.ParamHairFront||0)*8)-drift)*k*.65;
    if(still)drift=0;
    const layers=model.layers;
    const parts=model.parts;
    const ctx=brush;
    ctx.setTransform(1,0,0,1,0,0);
    ctx.clearRect(0,0,stage.width,stage.height);
    const scale=stage.width/1880;
    ctx.setTransform(scale,0,0,scale,stage.width/2,scale*20);
    ctx.translate(-model.view.cx,breath*12);
    function draw(l){ctx.drawImage(l.bitmap,l.x,l.y,l.w,l.h);}
    // Each plane projects around the same center; near features travel further
    // than the contour, ears and trailing locks. Positive Y points down.
    function plane(z,fn) {
      ctx.save();
      ctx.translate(hx+Math.sin(yaw)*z*depth,655+Math.sin(pitch)*z*depth);
      ctx.rotate(tilt);
      ctx.scale(Math.cos(yaw),Math.cos(pitch));
      ctx.translate(-hx,-655);
      fn();
      ctx.restore();
    }
    for (const part of layers) {
      if(part===parts["輪郭ベース"])break;
      const hair=model.hairClumps[part.name];
      if(hair || part.name==="後頭部" || part.name.startsWith("頭飾")){
        plane(-32,()=>{
          if(hair){
            const [rx,ry]=hair.strands[0].root;
            ctx.translate(rx,ry);ctx.rotate(drift*.002);ctx.translate(-rx,-ry);
          }
          draw(part);
        });
      } else if(part.name.endsWith("耳"))plane(5,()=>draw(part));
      else {ctx.save();ctx.translate(0,-breath*9);draw(part);ctx.restore();}
    }
    plane(110,()=>{draw(parts["輪郭ベース"]);draw(parts["頬"]);});
    plane(225,()=>draw(parts["鼻"]));
    plane(178,()=>{
      for (const side of ["R","L"]) {
        const eye=model.curves["eye"+side], open=Math.min(a["ParamEye"+side+"Open"]??1,tap["ParamEye"+side+"Open"]??1);
        const lid=eye.iris[1]+26;
        ctx.save();
        ctx.translate(0,lid);ctx.scale(1,.04+.96*open);ctx.translate(0,-lid);
        draw(parts["白目"+side]);
        ctx.save();
        ctx.beginPath();
        eye.U.forEach((v,j)=>ctx.lineTo(eye.xa+j,v));
        for(let j=eye.L.length-1;j>=0;j--)ctx.lineTo(eye.xa+j,eye.L[j]);
        ctx.closePath();ctx.clip();
        ctx.translate(clamp(x*4+(a.ParamEyeBallX||0)*6,-5,2),y*4-(a.ParamEyeBallY||0)*4);
        draw(parts["瞳ベース"+side]);ctx.restore();
        draw(parts["上まぶた肌"+side]);draw(parts["下まつ毛"+side]);ctx.restore();
        ctx.save();ctx.translate(0,lid);ctx.scale(1,.19+.81*open);ctx.translate(0,-lid);
        draw(parts["上まつ毛"+side]);ctx.restore();
      }
      const speaking=Math.max(0,(tap.ParamMouthForm||0)*(.37+.25*Math.sin(age*16)));
      const index=mouthKeys.findLastIndex(value=>value<=speaking);
      ctx.drawImage(model.lips[Math.max(0,index)],...model.origin);
      ctx.translate(0,-(tap.ParamMouthForm||0)*5+pitch*9);
      draw(parts["眉R"]);draw(parts["眉L"]);
    });
    plane(184,()=>{
      ctx.translate(-drift*.8,0);draw(parts["前髪"]);
      const [px,py]=model.rigidPins["頭飾"].anchor;
      ctx.translate(px,py);ctx.rotate(.009*drift);ctx.translate(-px,-py);draw(parts["頭飾"]);
    });
  }

  function stop() {
    cancelAnimationFrame(frame);clearTimeout(timer);frame=timer=0;
    actor.dataset.running="false";
  }
  function fallback() {
    stop();
    loading=model=null;
    actor.hidden=true;
    delete root.dataset.pilot;
  }
  function play(now){
    frame=0;
    if(actor.dataset.running!=="true")return;
    try {pose(now);} catch {fallback();return;}
    const active=now-interest<1400 || now-greeting<1400;
    timer=setTimeout(()=>{frame=requestAnimationFrame(play);},active?32:82);
  }
  function wake(){
    if(actor.dataset.running!=="true" || frame)return;
    clearTimeout(timer);frame=requestAnimationFrame(play);
  }
  function loadOnce() {
    if(!loading)loading=load().then(art=>{model=art;configure();}).catch(fallback);
    return loading;
  }
  function configure() {
    const on=root.dataset.screen==="fleet" && root.dataset.avatar==="operator" && root.dataset.looks!=="open";
    if(WardMotion.paused())glint?.remove();
    stop();
    actor.hidden=!on || !model;
    if(actor.hidden) {
      delete root.dataset.pilot;
      if(on && !document.hidden)loadOnce();
      return;
    }
    actor.dataset.layers=String(model.layers.length);
    root.dataset.pilot="on";
    actor.setAttribute("aria-label",root.lang==="en"?"Greet Rowan":"和巡线员打招呼");
    actor.disabled=WardMotion.paused();
    if(!visible || document.hidden)return;
    try {pose(actor.disabled?0:performance.now(),actor.disabled);} catch {fallback();return;}
    if(actor.disabled)return;
    actor.dataset.running="true";
    wake();
  }

  // The animated focus pin is the actual ornament cut out by Forge, not a font glyph.
  // It floats at the edge of the active control and never intercepts input or covers text.
  function sparkle(node,side) {
    const box=node.getBoundingClientRect();
    const ornament=model?.parts["頭飾"].bitmap || (pin?.naturalWidth ? pin:null);
    if(!box.width || !ornament || WardMotion.paused())return;
    if(!glint) {
      glint=pixels(48,48);glint.className="pin-spark";glint.dataset.layer="pin";
      glint.setAttribute("aria-hidden","true");
      glint.style.pointerEvents="none";
      glint.style.width=glint.style.height="24px";
      glint.getContext("2d").drawImage(ornament,4,0,40,48);
    }
    glint.remove();clearTimeout(glintTimer);
    const dialog=node.closest("dialog");
    const origin=dialog?.getBoundingClientRect() || {left:0,top:0};
    glint.style.position=dialog?"absolute":"fixed";
    glint.style.left=clamp((side<-.15?box.left:box.right)-origin.left-12,0,(dialog?.clientWidth||innerWidth)-25)+"px";
    glint.style.top=clamp(box.top-origin.top-10+(dialog?.scrollTop||0),0,(dialog?.scrollHeight||innerHeight)-25)+"px";
    (dialog||document.body).append(glint);
    glintTimer=setTimeout(()=>glint.remove(),420);
  }
  WardMotion.onInput((node,mode,side)=>{
    if(model && !actor.hidden) {
      const rect=node.getBoundingClientRect();
      targetX=clamp((rect.left+rect.width*.5-actor.getBoundingClientRect().left)/180);
      targetY=clamp((rect.top-90)/300);interest=performance.now();
      wake();
    }
    if(mode==="press"||mode==="pulse")sparkle(node,side);
  });
  actor.onpointermove=event=>{
    const box=actor.getBoundingClientRect();
    if(!box.width || !box.height)return;
    targetX=clamp(2*(event.clientX-box.left)/box.width-1);
    targetY=clamp(2*(event.clientY-box.top)/box.height-1);
    interest=performance.now();wake();
  };
  actor.onclick=()=>{greeting=performance.now();wake();};
  new MutationObserver(()=>{
    if(!actor.hidden && message.dataset.outcome==="verified"){
      greeting=performance.now();wake();
    }
  }).observe(message,{attributeFilter:["data-outcome"]});
  new IntersectionObserver(items=>{visible=items[items.length-1].isIntersecting;configure();}).observe(cover);
  new MutationObserver(configure).observe(root,{attributeFilter:["data-screen","data-looks","data-avatar","lang"]});
  WardMotion.watch(configure);
})();
