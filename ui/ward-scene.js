// A single clock drives the face, secondary motion, light and input response.
// A missing image, unavailable renderer or reduced-motion preference leaves the print intact.
(() => {
  "use strict";
  if (typeof WardMesh==="undefined" || typeof WardPaint==="undefined" || typeof WardMotion==="undefined") return;
  const byId=id=>document.getElementById(id), root=document.documentElement;
  const image=byId("scene-image"), stage=byId("ward-rig"), widget=byId("ward-widget");
  const touch=byId("scene-touch"), cover=touch?.closest(".cover");
  if(!image || !stage || !widget || !cover || typeof WardClips==="undefined" ||
     typeof WardControls==="undefined" || !window.IntersectionObserver)return;
  const messages=[
    ["耳朵收到啦。岬灯猫在值班。","Ears up. Beacon is on watch."],
    ["收到！我在海岸这边。","Copy that. I’m on the coast."],
    ["灯塔亮了，海面传来回声。","The lighthouse answers across the water."],
    ["嘘，一起看一会儿流星。","Shh… watch the shooting stars."],
  ];
  const actions=[
    ["轻触岬灯猫，拖动可转头","Pet Beacon or drag to turn"],
    ["向巡线员问好，拖动可转头","Greet the pilot or drag to turn"],
    ["点亮灯塔，拖动可改变风向","Light the beacon or drag to change the wind"],
    ["轻触岬灯猫看流星，拖动可转头","Pet Beacon for a shooting star, or drag to turn"],
  ];
  const text=values=>values[root.lang==="en"?1:0];
  let scene=-1, mesh, draw, visible=true, ready=false, running=false;
  const rigs=new Map();
  function rig(id) {
    if(!rigs.has(id)) rigs.set(id,WardMesh.create(id));
    return rigs.get(id);
  }
  // Reuse the main pose for the guide; other visible portraits have their own
  // eye and cloth timing. No miniature loops while the picker is closed.
  const portraits=[...document.querySelectorAll(".actor-print,.editions i,#reading-portrait")].map(node=>{
    const canvas=document.createElement("canvas");
    canvas.hidden=true;
    canvas.setAttribute("aria-hidden","true");
    node.append(canvas);
    const preset=node.closest("[data-preset]")?.dataset.preset.split(" ");
    return {node,canvas,preset,avatar:node.closest("[data-choice]")?.dataset.choice};
  });
  let lastPortrait=-1000;
  function paintPortraits(now){
    if(now-lastPortrait<150) return;
    lastPortrait=now;
    const sampled=new Set([scene]);
    for(const item of portraits){
      if(!item.node.offsetWidth)continue;
      const id=item.preset?WardMesh.scene({layout:item.preset[0],theme:item.preset[1],avatar:item.preset[2]})
        :item.avatar?WardMesh.scene({...root.dataset,avatar:item.avatar}):scene;
      const miniature=rig(id);
      if(!sampled.has(id)){
        miniature.pose(WardMesh.sample(id,now*.001,{x,y}));
        sampled.add(id);
      }
      try {
        if(!item.draw)item.draw=WardPaint.software(item.canvas,image,144);
        item.draw(miniature,id);
        item.canvas.hidden=false;
      } catch {
        // A browser may allow local GPU display but not pixel reads in a sandbox.
        item.canvas.hidden=true;
        item.draw=null;
      }
    }
  }
  let frame=0, timer=0, last=0, tap=-2000, activity=-2000, glance=-4000;
  let pressed=false, drag=null, dragged=false;
  let x=0,y=0,toX=0,toY=0,press=0,alert=0;
  const limit=v=>Math.max(-1,Math.min(1,v));
  function cancelFrame(){
    cancelAnimationFrame(frame);
    clearTimeout(timer);
    frame=timer=0;
  }
  function request() {
    if (!running || frame) return;
    clearTimeout(timer);
    frame=requestAnimationFrame(paint);
  }
  function paint(now) {
    frame=0;
    if (!running) return;
    try {
      if (!draw) draw=WardPaint.attach(stage,image);
      const dt=Math.min(.08,Math.max(.001,(now-last)/1000));
      last=now;
      const ease=1-Math.exp(-dt*10);
      const away=!drag && now-glance>2200;
      x+=((away?0:toX)-x)*ease;
      y+=((away?0:toY)-y)*ease;
      press+=((pressed?1:0)-press)*ease;
      alert+=((widget.dataset.state==="alert"?1:0)-alert)*ease;
      const age=Math.max(0,now-tap)/1000, clip=WardClips.reactions[scene];
      const greeting=age<WardClips.clips[clip].Meta.Duration;
      const reaction=greeting?WardClips.at(clip,age):{};
      const pet=reaction.ParamMouthForm ?? reaction.ParamBeaconLight ?? 0;
      const pose=WardMesh.sample(scene,now*.001,{x,y,pet,alert,press,reaction});
      mesh.pose(pose);
      draw(mesh,scene);
      paintPortraits(now);
      stage.hidden=false;
      stage.style.setProperty("--light",(.35+.45*pose.shine+.55*pet).toFixed(2));
      stage.style.setProperty("--wind",(pose.wave*5+x*10).toFixed(2)+"deg");
      if (!greeting) delete stage.dataset.welcome;
      // Idle pace is slower than direct manipulation. Eyelids still get an
      // extra frame near closure, even on the software path.
      const active=drag || greeting || now-activity<980 || pose.blink>.04;
      const delay=active ? (stage.dataset.renderer==="webgl"?18:34) : 78;
      timer=setTimeout(request,delay);
    } catch {
      ready=false;
      configure();
    }
  }
  function finish(){
    pressed=false;
    const current=drag;
    drag=null;
    if (current && touch.hasPointerCapture(current.id)) touch.releasePointerCapture(current.id);
    delete stage.dataset.gesture;
  }
  function configure(){
    const next=WardMesh.scene(root.dataset);
    if (next!==scene) {
      scene=next;
      stage.dataset.scene=String(scene);
      mesh=null;
      stage.hidden=true;
      tap=-2000;
      finish();
    }
    touch.title=text(actions[scene]);
    touch.setAttribute("aria-label",touch.title);
    touch.hidden=!ready;
    running=ready && visible && !WardMotion.paused() && root.dataset.pilot!=="on";
    stage.dataset.running=String(running);
    if (!running) {
      finish();
      cancelFrame();
      stage.hidden=true;
      for(const item of portraits)item.canvas.hidden=true;
      return;
    }
    if (!mesh) mesh=rig(scene);
    request();
  }
  function loaded(){
    ready=image.naturalWidth===1536 && image.naturalHeight===1024;
    configure();
  }
  const observer=new IntersectionObserver(entries=>{
    visible=entries[entries.length-1].isIntersecting;
    configure();
  });
  observer.observe(cover);
  image.addEventListener("load",loaded);
  image.addEventListener("error",loaded);
  new MutationObserver(configure).observe(root,{
    attributes:true,attributeFilter:["data-layout","data-avatar","data-theme","data-pilot","lang"],
  });
  WardMotion.watch(configure);
  if(image.complete)loaded();

  function follow(event){
    if(!running || event.isPrimary===false)return;
    if(drag){
      if(event.pointerId!==drag.id)return;
      const dx=event.clientX-drag.x,dy=event.clientY-drag.y;
      if(Math.hypot(dx,dy)>5)dragged=true;
      if(dragged){
        stage.dataset.gesture="turn";
        toX=limit(dx/65);
        toY=limit(dy/52);
      }
    } else {
      const box=cover.getBoundingClientRect();
      if(!box.width || !box.height)return;
      toX=limit((event.clientX-box.left)/box.width*2-1);
      toY=limit((event.clientY-box.top)/box.height*1.6-.55);
    }
    activity=glance=performance.now();
    request();
  }
  document.addEventListener("pointermove",follow,{passive:true});
  touch.onpointerdown=event=>{
    if(!running || drag || event.button!==0 || !event.isPrimary)return;
    touch.setPointerCapture(event.pointerId);
    drag={x:event.clientX,y:event.clientY,id:event.pointerId};
    dragged=false;
    stage.dataset.gesture="touch";
  };
  document.addEventListener("pointerdown",event=>{
    if(event.button!==0 || !event.isPrimary || !running)return;
    pressed=true;
    follow(event);
  },true);
  for(const type of ["pointerup","pointercancel","lostpointercapture"]) {
    document.addEventListener(type,event=>{
      if(!drag || drag.id===event.pointerId)finish();
    },true);
  }
  window.addEventListener("blur",finish);
  touch.onclick=event=>{
    if(dragged && event.detail){ dragged=false;return; }
    WardControls.notify(text(messages[scene]));
    if(!running)return;
    activity=tap=performance.now();
    stage.dataset.welcome="true";
    request();
  };
  document.addEventListener("focusin",event=>{
    if(!running || !event.target.matches?.(":focus-visible"))return;
    const rect=event.target.getBoundingClientRect();
    if(rect.width)follow({clientX:rect.left+rect.width/2,clientY:rect.top+rect.height/2});
  });
})();
