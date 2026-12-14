// One input spring loop per document. It handles dynamic controls as well as
// the initial markup, without replacing native buttons, focus or form behavior.
const WardMotion = (() => {
  "use strict";
  const root=document.documentElement;
  const system=matchMedia("(prefers-reduced-motion:reduce), (forced-colors:active)");
  const springs=new Map(), listeners=new Set();
  const gestures=new Set();
  let frame=0, last=0, down=null;
  const limited=()=>system.matches || root.dataset.boardMotion==="still";
  const paused=()=>document.hidden || limited() || root.dataset.motion==="still";
  function control(target) {
    const node=target?.closest?.("button,summary,select,input,textarea");
    if (!node || node.matches(":disabled,#scene-touch,#pilot-touch") || node.closest("[inert]")) return null;
    return node.closest(".hud-row") || node;
  }
  function release(node) {
    node.style.borderRadius=springs.get(node).originalRadius;
    springs.delete(node);
    delete node.dataset.kinetic;
    for (const key of ["scale","translate","rotate","--touch-x","--press-pitch","--press-yaw"]) node.style.removeProperty(key);
  }
  function stop() {
    cancelAnimationFrame(frame);
    frame=0;
    down=null;
    for(const node of springs.keys()) release(node);
  }
  function respond(node,mode,event) {
    if (!node || paused()) return;
    let s=springs.get(node);
    if (!s) {
      if (mode==="rest") return;
      const radius=getComputedStyle(node).borderTopLeftRadius;
      const corner=radius.endsWith("%") ? node.offsetHeight/2 : parseFloat(radius);
      s={value:0,speed:0,side:0,vertical:0,corner,originalRadius:node.style.borderRadius};
      springs.set(node,s);
    }
    if (event && event.pointerType!=="touch" && Number.isFinite(event.clientX)) {
      const rect=node.getBoundingClientRect();
      s.side=Math.max(-1,Math.min(1,2*(event.clientX-rect.left)/Math.max(1,rect.width)-1));
      s.vertical=Math.max(-1,Math.min(1,2*(event.clientY-rect.top)/Math.max(1,rect.height)-1));
      node.style.setProperty("--touch-x",50+s.side*50+"%");
    }
    if(s.mode!==mode || mode==="pulse") {
      s.born=performance.now();
      s.start=s.value;
      if(mode!=="rest")for(const fn of gestures) {
        try { fn(node,mode,s.side); } catch { gestures.delete(fn); }
      }
    }
    s.mode=mode;
    s.goal=mode==="press" ? -1 : mode==="hover" ? .46 : 0;
    node.dataset.kinetic=mode;
    if(!frame) { last=performance.now(); frame=requestAnimationFrame(step); }
  }
  function step(clock) {
    frame=0;
    const dt=Math.max(.25,Math.min(1.45,(clock-last)/16.67));
    last=clock;
    let moving=false;
    for (const [node,s] of springs) {
      if (!node.isConnected || node.matches(":disabled")) { release(node);continue; }
      const time=(clock-s.born)/1000;
      if(s.mode==="press")s.goal=-WardClips.at("control-press",time).ParamControlPress;
      if(s.mode==="pulse")s.goal=WardClips.at("control-focus",time).ParamControlLift;
      if(s.mode==="rest")s.goal=s.start*WardClips.at("control-release",time).ParamControlPress;
      s.speed=(s.speed+(s.goal-s.value)*.31*dt)*Math.pow(.57,dt);
      s.value+=s.speed*dt;
      if(Math.abs(s.speed)+Math.abs(s.goal-s.value)<.006 && (s.mode==="hover" || time>=.32)) {
        if(s.goal===0){ release(node);continue; }
        s.value=s.goal; s.speed=0;
      } else moving=true;
      const fixed=node.matches("input,textarea,select,summary");
      const amount=s.value*(fixed ? .29 : 1);
      const short=node.matches(".letter,.bar-actions button,.pickers button");
      // The near edge bends farther than the far edge; text stays editable.
      if (s.corner>0) {
        const left=s.corner-amount*(1-s.side)*2, right=s.corner-amount*(1+s.side)*2;
        const radius=v=>Math.max(1,v).toFixed(2)+"px";
        node.style.borderRadius=[left,right,right,left].map(radius).join(" ")+" / "+radius(s.corner+amount*2);
      }
      node.style.scale=(1+amount*(short ? .046 : .016)).toFixed(4)+" "+(1+amount*.052).toFixed(4);
      node.style.translate=(amount*s.side*1.5).toFixed(2)+"px "+(-amount*1.55).toFixed(2)+"px";
      if(root.dataset.panel==="inside") {
        // Project the same control clip into depth; keep text and hit regions native.
        node.style.setProperty("--press-pitch",(-amount*(2.7-2*s.vertical)).toFixed(2)+"deg");
        node.style.setProperty("--press-yaw",(amount*s.side*(short?5:2.2)).toFixed(2)+"deg");
      } else {
        node.style.rotate=(s.side*amount*(short?1.85:.46)).toFixed(2)+"deg";
      }
    }
    if (moving) frame=requestAnimationFrame(step);
  }
  function end(event) {
    if(!down)return;
    const node=down;
    down=null;
    const over=event.type==="pointerup" && event.pointerType==="mouse" && node.matches(":hover");
    respond(node,over?"hover":"rest");
  }
  document.addEventListener("pointerover", event=>{
    const node=control(event.target);
    if (node!==down && node!==control(event.relatedTarget) && event.pointerType!=="touch")
      respond(node,"hover",event);
  });
  document.addEventListener("pointerout", event=>{
    const node=control(event.target);
    if (node!==down && node!==control(event.relatedTarget)) respond(node,"rest");
  });
  document.addEventListener("pointermove",event=>{
    if (down && event.isPrimary) respond(down,"press",event);
  },{passive:true});
  document.addEventListener("pointerdown", event=>{
    if (event.button!==0 || !event.isPrimary || paused()) return;
    end(event);
    down=control(event.target);
    respond(down,"press",event);
  },true);
  for(const type of ["pointerup","pointercancel","lostpointercapture"]) document.addEventListener(type,end,true);
  document.addEventListener("keydown",event=>{
    if (event.repeat || paused() || !["Enter"," "].includes(event.key) ||
        !event.target.matches?.("button,summary")) return;
    end(event);
    down=control(event.target);
    respond(down,"press");
  },true);
  document.addEventListener("keyup",event=>{if (event.key==="Enter" || event.key===" ") end(event);},true);
  document.addEventListener("focusout",event=>{if(down && down===control(event.target))end(event);});
  for(const type of ["change","focusin"]) document.addEventListener(type,event=>{
    const node=control(event.target);
    if(node!==down && (type==="change" || node?.matches(":focus-visible")))respond(node,"pulse");
  });
  window.addEventListener("blur",stop);
  function update() {
    if(paused())stop();
    for(const listener of listeners)listener();
  }
  document.addEventListener("visibilitychange",update);
  system.addEventListener("change",update);
  new MutationObserver(update).observe(root,{attributes:true,attributeFilter:["data-motion","data-board-motion"]});
  return {limited,paused,watch(fn){listeners.add(fn);fn();},onInput(fn){gestures.add(fn);}};
})();
