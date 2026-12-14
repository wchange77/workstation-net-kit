// A separate, offline reference player. The sample receives only preset and action IDs.
(() => {
  "use strict";
  const $=id=>document.getElementById(id);
  const sample=$("sample"), template=JSON.parse($("source").textContent);
  const looks=["route ocean cat","grid atelier operator","ledger paper none","focus iris cat"];
  const source=$("model").textContent, poster=$("still").textContent;
  const posterBox=/*POSTER_BOX*/null;
  const actor=$("actor"), yaw=$("yaw"), zoom=$("zoom");
  const poses=[...document.querySelectorAll("[data-pose]")];
  const limit=(x,n=1)=>Math.max(-n,Math.min(n,x));
  let current=null, generation=0, loading=false, visible=true, view="empty";
  let x=0,y=0, lookX=0,lookY=0, lastMove=0, gesture=null, moved=false;
  let frame=0, last=0, elapsed=0, action="", actionStart=0;

  function select(group,button) {
    for(const item of $(group).querySelectorAll("button"))
      item.setAttribute("aria-pressed",String(item===button));
  }
  function showLook(button) {
    select("choices",button);
    const data={look:looks[Number(button.dataset.look)].split(" "),generation:++generation,
      lang:"zh",page:"overview",still:false,paused:WardMotion.paused(),scene:"local",deadline:0};
    sample.srcdoc=template.replace("/*TRIAL*/",JSON.stringify(data));
  }
  function tell(fields){sample.contentWindow.postMessage({generation,...fields},"*");}
  window.addEventListener("message",event=>{
    if(event.source!==sample.contentWindow || event.origin!=="null")return;
    const info=event.data;
    if(info?.type!=="display" || info.generation!==generation)return;
    if(Number.isFinite(info.height))sample.style.height=Math.min(725,Math.max(375,Math.ceil(info.height)))+"px";
    sample.dataset.look=info.layout;
    if(info.paused!==WardMotion.paused())tell({paused:WardMotion.paused()});
  });
  for(const button of $("choices").children)button.onclick=()=>showLook(button);
  for(const group of [$("choices"),$("view")]) {
    group.onkeydown=event=>{
      if (!["ArrowLeft","ArrowRight","Home","End"].includes(event.key))return;
      const items=[...group.querySelectorAll("button:enabled")];
      const i=items.indexOf(event.target);
      if(i<0)return;
      event.preventDefault();
      const next=event.key==="Home"?0:event.key==="End"?items.length-1:
        (i+(event.key==="ArrowLeft"?-1:1)+items.length)%items.length;
      items[next].click();
      items[next].focus();
    };
  }
  showLook($("choices").children[1]);
  if(poster)$("poster").src="data:image/png;base64,"+poster;
  if(source)$("privacy").textContent="页面内含本机模型，请勿转发。选择其他文件仅在本次有效。";

  function message(text){
    $("notice").hidden=!text;
    $("notice").textContent=text;
  }
  function manifest(bytes) {
    if(bytes.length<9 || bytes.length>32*1024*1024 || new DataView(bytes.buffer).getUint32(0)!==0x4b324431)
      throw Error("header");
    const size=new DataView(bytes.buffer).getUint32(4,true), start=8+size;
    if(start>=bytes.length || size>8*1024*1024)throw Error("manifest bounds");
    const model=JSON.parse(new TextDecoder().decode(bytes.subarray(8,start)),(key,value)=>{
      if(["__proto__","prototype","constructor"].includes(key))throw Error("invalid key");
      return value;
    });
    const dimension=v=>Number.isInteger(v) && v>0 && v<=8192;
    if(!Array.isArray(model.size) || model.size.length!==2 || !model.size.every(dimension) ||
        !Array.isArray(model.layers) || !model.layers.length || model.layers.length>256 ||
        !model.curves?.face || !model.curves?.eyeR || !model.curves?.eyeL || !model.curves?.mouth)
      throw Error("not a character");
    let pixels=0;
    for(const layer of model.layers) {
      if(typeof layer.name!=="string" || typeof layer.path!=="string" ||
          !dimension(layer.w) || !dimension(layer.h) || !Number.isInteger(layer.off) || layer.off<0 ||
          !Number.isInteger(layer.len) || layer.len<=0 || start+layer.off+layer.len>bytes.length ||
          !["image/webp","image/png","image/jpeg"].includes(layer.mime || "image/webp"))
        throw Error("invalid layer");
      pixels+=layer.w*layer.h;
    }
    if(pixels>64*1024*1024)throw Error("texture budget");
    return {model,payload:bytes.subarray(start)};
  }
  function category(entry){
    if(/髪/.test(entry.path))return "头发";
    if(/瞳/.test(entry.path))return "眼睛";
    if(/口/.test(entry.path))return "口型";
    return /上半身|下装/.test(entry.path)?"身体与服饰":"脸部与配饰";
  }
  const lens=$("magnifier");
  const names=new Map([
    ["頭飾リボンR","后发与肩饰"],["後頭部","后脑发底"],["後髪右束","后发右束"],["後髪左束","后发左束"],
    ["首","颈部"],["下装","下层装饰"],["右耳","右耳"],["輪郭ベース","面部底色"],["頬","脸颊"],
    ["白目","眼白"],["瞳ベース","虹膜"],["上まぶた肌","上眼睑"],["下まつ毛","下睫毛"],["上まつ毛","上睫毛"],
    ["前髪","前发"],["眉","眉毛"],["右耳飾","右耳饰"],["頭飾","发饰"],["口P2L","口型"]
  ]);
  function layerName(name){
    if(names.has(name))return names.get(name);
    const [base,suffix]=name.split(/(?=[LR]$|_\d+$)/);
    if(!suffix || !names.has(base))return name;
    const side=suffix==="L"?"左":suffix==="R"?"右":"";
    return side+names.get(base)+(side?"":" "+(Number(suffix.slice(1))+1));
  }
  let shown=[], cursor=0;
  function showTexture(index){
    cursor=(index+shown.length)%shown.length;
    const {url,layer,number}=shown[cursor];
    $("texture").src=url;
    $("texture-title").textContent=String(number).padStart(2,"0")+"　"+layerName(layer.name);
    $("texture-title").title=layer.name;
    $("size").textContent=layer.w+" × "+layer.h;
    if(!lens.open)lens.showModal();
  }
  $("close-texture").onclick=()=>lens.close();
  $("prev-texture").onclick=()=>showTexture(cursor-1);
  $("next-texture").onclick=()=>showTexture(cursor+1);
  lens.onkeydown=e=>{
    if(e.key==="ArrowLeft" || e.key==="ArrowRight"){
      e.preventDefault();showTexture(cursor+(e.key==="ArrowLeft"?-1:1));
    }
  };
  function showParts(categoryName){
    if(!current)return;
    if(!current.parts){
      current.parts=current.model.layers.map((layer,i)=>{
        const data=current.payload.subarray(layer.off,layer.off+layer.len);
        const url=URL.createObjectURL(new Blob([data],{type:layer.mime || "image/webp"}));
        return {layer,url,number:i+1};
      });
    }
    shown=current.parts.filter(item=>!categoryName || category(item.layer)===categoryName);
    $("layer-list").replaceChildren(...shown.map(({url,layer,number},index)=>{
      const b=document.createElement("button"), img=document.createElement("img"), text=document.createElement("span");
      img.alt="";img.src=url;
      text.textContent=String(number).padStart(2,"0")+" · "+layerName(layer.name);
      b.title=layer.name+"　"+layer.w+" × "+layer.h;
      b.append(img,text);
      b.onclick=()=>showTexture(index);
      return b;
    }));
    $("layer-list").scrollTop=0;
    $("status").textContent=(categoryName || "全部纹理")+" · "+shown.length+" 层";
  }
  function dispose(){
    current?.player?.dispose();
    for(const item of current?.parts || [])URL.revokeObjectURL(item.url);
    $("layer-list").replaceChildren();
    shown=[];
  }

  function describe(model){
    $("name").textContent=typeof model.name==="string" && model.name.trim() ?
      model.name.trim().slice(0,1).toUpperCase()+model.name.trim().slice(1,36) : "Live2D Forge";
    $("facts").textContent=model.layers.length+" 层 · "+model.size.join(" × ");
    const groups=new Map();
    for(const entry of model.layers){
      const key=category(entry);
      groups.set(key,(groups.get(key)||0)+1);
    }
    $("diagnosis").textContent="当前模型　"+[...groups].map(([name,count])=>name+" "+count+" 层").join(" · ");
    $("layer-filters").replaceChildren(...[["",model.layers.length],...groups].map(([name,count])=>{
      const b=document.createElement("button");
      b.textContent=(name || "全部")+" "+count;
      b.setAttribute("aria-pressed",String(!name));
      b.onclick=()=>{select("layer-filters",b);showParts(name);};
      return b;
    }));
  }
  function act(name) {
    if(!current?.player || view!=="rig" || WardMotion.paused())return;
    action=name;actionStart=elapsed;
    for(const button of poses)button.setAttribute("aria-pressed",String(button.dataset.pose===name));
    if(name==="nod")current.player.triggerBounce(.35);
  }
  function pose(player,dt) {
    const t=elapsed-actionStart;
    if(action && t>1.45)act("");
    const idle=WardClips.at("idle",elapsed);
    const response=action==="wink"?WardClips.at("iris",t):action==="nod"?WardClips.at("pilot",t):{};
    const lift=action==="smile"?Math.sin(t*Math.PI/1.45)**2:0;
    const breeze=action==="wind"?Math.sin(t*Math.PI/1.45):0;
    const blend=1-Math.exp(-dt*10);
    if(!gesture && elapsed-lastMove>2.3)lookX=lookY=0;
    x+=(lookX-x)*blend;y+=(lookY-y)*blend;
    const params={
      ParamAngleX:limit(Number(yaw.value)+idle.ParamAngleX*.32+x*6,13),
      ParamAngleY:limit((response.ParamAngleY||0)*.5+y*4,7),
      ParamAngleZ:limit((response.ParamAngleZ||0)*.52+x*2,5),
      ParamBodyAngleX:x*2,ParamEyeBallX:limit(idle.ParamEyeBallX+x*.87),
      ParamEyeBallY:limit(idle.ParamEyeBallY+y*.8),
      ParamEyeLOpen:response.ParamEyeLOpen??idle.ParamEyeLOpen,ParamEyeROpen:response.ParamEyeROpen??idle.ParamEyeROpen,
      ParamEyeLSmile:lift*.62,ParamEyeRSmile:lift*.62,ParamCheek:lift*.6,
      ParamMouthForm:Math.max(lift,response.ParamMouthForm||0),
      ParamMouthOpenY:.22*lift+.08*(response.ParamMouthForm||0),
    };
    for(const [key,value] of Object.entries(params))player.setParameter(key,value);
    player.view.zoom=Number(zoom.value)/100;
    player.wind(breeze*9,breeze*-1.8);
    player.update(dt);
    player.draw();
  }
  function pauseLoop(){
    cancelAnimationFrame(frame);frame=0;last=0;
  }
  function lost(player) {
    if(current?.player!==player)return;
    pauseLoop();
    player.dispose();current.player=null;
    actor.replaceChildren();
    view=current.bundled && poster?"poster":"parts";
    message("图形设备连接已断开。仍可查看分层，或重试播放。");
    sync();
  }
  function tick(now){
    frame=0;
    if(!current?.player || !visible || view!=="rig" || WardMotion.paused())return;
    if(!last || now-last>=1000/36) {
      const dt=last?Math.min(.05,(now-last)/1000):1/30;
      last=now; elapsed+=dt;
      try {pose(current.player,dt);} catch {lost(current.player);return;}
    }
    frame=requestAnimationFrame(tick);
  }
  function sync(){
    pauseLoop();
    const paused=WardMotion.paused(), hasPoster=!!poster && (!current || current.bundled);
    const live=!!current?.player && view==="rig", parts=view==="parts", split=view==="split";
    $("file").disabled=loading;
    $("restore").hidden=!source || !current || current.bundled;
    $("restore").disabled=loading;
    $("original").hidden=$("poster").hidden=(!split && view!=="poster") || !hasPoster;
    $("compare").disabled=!hasPoster || !current?.player || loading;
    $("divider").hidden=$("overlap-hint").hidden=!split;
    $("photo").disabled=!hasPoster || loading;
    $("rig").disabled=!current?.player || loading;
    $("layers").disabled=!current || loading;
    select("view",$({poster:"photo",parts:"layers",rig:"rig",split:"compare"}[view]));
    if(!split)$("poster").removeAttribute("style");
    $("parts").hidden=!parts;
    $("pose-controls").hidden=$("levels").hidden=parts || split;
    $("layer-hint").hidden=!parts;
    actor.hidden=!live && !split;actor.disabled=!live || paused;
    $("fallback").hidden=live || parts || split || (view==="poster" && hasPoster);
    $("pause").disabled=WardMotion.limited();
    $("pause").textContent=paused?"恢复动效":"暂停动效";
    $("pause").setAttribute("aria-pressed",String(paused));
    $("greet").disabled=paused;
    $("greet").querySelector("span").textContent=live?"一起打招呼":"海岸版问好";
    $("pose-hint").hidden=!live || paused;
    for(const button of poses)button.disabled=!live || paused;
    for(const field of [yaw,zoom,$("reset")])field.disabled=!live;
    $("retry").hidden=loading || !!current?.player || !current;
    $("status").textContent=loading?"正在准备模型…":live?paused?"WebGPU · 已暂停":
      current.model.head3dMode==="true3d"?"WebGPU · 3D 头部投影":"WebGPU · 分层播放":
      view==="poster"?"静态原画":parts?"分层纹理":split?"原画 ↔ 默认姿态":"等待模型";
    if(parts && !loading){
      if(!shown.length)showParts("");
      else $("status").textContent="分层纹理 · "+shown.length+" 层";
    }
    document.title="巡线台 · 角色对照室 · "+$("status").textContent;
    document.body.dataset.view=loading?"loading":view;
    if(live && !paused && visible)frame=requestAnimationFrame(tick);
  }
  function levels(){
    $("degrees").value=yaw.value+"°";
    $("percent").value=zoom.value+"%";
  }
  function reset(){
    x=y=lookX=lookY=elapsed=lastMove=0;action="";gesture=null;moved=false;
    for(const button of poses)button.setAttribute("aria-pressed","false");
    yaw.value=yaw.defaultValue;zoom.value=zoom.defaultValue;
    levels();
    if(current?.player){current.player.reset();current.player.setActingEnabled(false);pose(current.player,0);}
  }
  async function load(file){
    if(loading)return;
    loading=true;message("");sync();
    const canvas=document.createElement("canvas");
    let next, parsed;
    try {
      if(file && (file.size>32*1024*1024 || !file.name.toLowerCase().endsWith(".k2d")))throw Error("size");
      const bytes=file?new Uint8Array(await file.arrayBuffer()):Uint8Array.from(atob(source),s=>s.charCodeAt(0));
      parsed=manifest(bytes);
      if(!navigator.gpu)throw Error("WebGPU");
      canvas.style.visibility="hidden";
      actor.hidden=false; actor.append(canvas);
      next=await K2DStagePlayer.fromBytes(canvas,bytes,{query:new URLSearchParams(),baseOffsetY:0,maxDpr:1.5});
      next.setActingEnabled(false);
      next.view.zoom=Number(zoom.defaultValue)/100;
      next.update(1/30);next.draw();
      await next.gpu.device.queue.onSubmittedWorkDone();
      if(!next.getTelemetry().layers)throw Error("no drawable parts");
      dispose();
      current={...parsed,player:next,bundled:!file,file};
      const mounted=next;
      next.gpu.device.lost.then(()=>lost(mounted));
      actor.replaceChildren(canvas);canvas.style.visibility="";
      next=null;
      view="rig";describe(current.model);reset();
    } catch {
      next?.dispose();
      canvas.remove();
      if(parsed && !current?.player) {
        dispose();
        current={...parsed,player:null,bundled:!file,file};
        view=!file && poster?"poster":"parts";
        describe(current.model);
      }
      message(!parsed?"无法读取该模型，请选用完整的 .k2d 文件（最大 32 MB）。":
        "未能启动 WebGPU 播放。可查看分层纹理，或检查浏览器图形加速后重试。");
    } finally {
      loading=false;$("file").value="";sync();
    }
  }
  $("file").onchange=event=>{const file=event.target.files[0];if(file)load(file);};
  $("restore").onclick=()=>load(null);
  $("retry").onclick=()=>load(current?.file);
  $("photo").onclick=()=>{view="poster";sync();};
  $("layers").onclick=()=>{view="parts";sync();};
  $("rig").onclick=()=>{view="rig";sync();pose(current.player,0);};
  function restPose(){
    if(view!=="split" || !current?.player)return;
    const player=current.player;
    player.reset();
    player.setAdvanced(false);
    player.view.zoom=Number(zoom.defaultValue)/100;
    player.update(1/30);
    player.draw();
    if(posterBox) {
      const {scale,left,top}=player.layout();
      const [ox,oy,w,h]=posterBox;
      Object.assign($("poster").style,{left:left+scale*ox+"px",top:top+scale*oy+"px",
        width:w*scale+"px",height:h*scale+"px"});
    }
    player.setAdvanced(true);
  }
  $("divider").oninput=event=>{
    const percent=event.target.value;
    actor.parentElement.style.setProperty("--split",percent+"%");
    event.target.setAttribute("aria-valuetext","原画 "+percent+"%，模型 "+(100-percent)+"%");
  };
  $("compare").onclick=()=>{
    view="split";sync();
    $("divider").value="50";
    $("divider").dispatchEvent(new Event("input"));
    requestAnimationFrame(restPose);
  };
  new ResizeObserver(()=>{if(view==="split")requestAnimationFrame(restPose);}).observe(actor.parentElement);
  $("reset").onclick=reset;
  $("pause").onclick=()=>{document.documentElement.dataset.motion=WardMotion.paused()?"auto":"still";};
  $("greet").onclick=()=>{act("nod");tell({greet:true});};
  for(const button of poses)button.onclick=()=>act(button.dataset.pose);
  yaw.oninput=zoom.oninput=()=>{
    levels();
    if(current?.player && WardMotion.paused())pose(current.player,0);
  };
  actor.onpointerdown=e=>{
    if(!e.isPrimary || e.button!==0 || actor.disabled)return;
    actor.setPointerCapture(e.pointerId);
    gesture={id:e.pointerId,x:e.clientX,y:e.clientY};
    moved=false;
  };
  actor.onpointermove=e=>{
    if(actor.disabled || !e.isPrimary)return;
    if(gesture && Math.hypot(e.clientX-gesture.x,e.clientY-gesture.y)>5)moved=true;
    const r=actor.getBoundingClientRect();
    lookX=limit((e.clientX-r.left)/r.width*2-1);
    lookY=limit(1-(e.clientY-r.top)/r.height*2);
    lastMove=elapsed;
  };
  actor.onpointerup=actor.onpointercancel=actor.onlostpointercapture=e=>{
    if(e.pointerId!==gesture?.id)return;
    moved=moved || e.type!=="pointerup" || Math.hypot(e.clientX-gesture.x,e.clientY-gesture.y)>5;
    gesture=null;
  };
  actor.onclick=e=>{if(!e.detail || !moved)act("smile");};
  new IntersectionObserver(entries=>{visible=entries[0].isIntersecting; sync();}).observe(actor.parentElement);
  WardMotion.watch(()=>{sync();tell({paused:WardMotion.paused()});});
  window.addEventListener("pagehide",event=>{pauseLoop();if(!event.persisted)dispose();});
  window.addEventListener("pageshow",event=>{if(event.persisted)sync();});
  levels();
  if(source)load(null);
})();
