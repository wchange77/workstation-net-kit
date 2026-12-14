// Isolated Chromium test. No real settings, pointer automation or media capture.
setTimeout(async()=>{
  const id=k=>document.getElementById(k);
  const choose=k=>document.querySelector('[data-choice="'+k+'"]').click();
  const tick=(delay=75)=>new Promise(resolve=>setTimeout(resolve,delay));
  const check=(ok,text)=>{if(!ok)throw Error(text);};
  try {
    const stage=id("ward-rig"), root=document.documentElement, touch=id("scene-touch");
    check(stage && touch && stage.querySelector("canvas"),"missing live rig");
    const image=()=>stage.querySelector("canvas").toDataURL();
    const renderer=stage.dataset.renderer;
    check(["webgl","software"].includes(renderer) && stage.dataset.running==="true","inactive renderer");
    check(image().length>60000,"blank artwork");
    id("btn-theme").click();await tick(240);
    check([...document.querySelectorAll("#avatars canvas")].filter(c=>!c.hidden && c.width>90).length===3,"still thumbnails");
    id("cancel-look").click();
    id("cover-guide").click();await tick(240);
    check(id("reading-portrait").querySelector("canvas:not([hidden])"),"still guide portrait");
    id("close-reading").click();
    let requests=0;
    const fixture=window.fetch; window.fetch=(...args)=>{requests++;return fixture(...args)};
    for(const [i,look] of ["route ocean cat","grid atelier operator","ledger paper none","focus iris cat"].entries()){
      for(const choice of look.split(" "))choose(choice);
      await tick(100);
      check(stage.dataset.scene===String(i),"wrong rig "+i);
      const before=image();
      touch.click(); await tick(150);
      check(before!==image(),"still after interaction "+i);
      check(touch.getAttribute("aria-label") && !id("feedback").hidden,"no companion response");
    }
    const trigger = document.querySelector('[data-view=inspect]');
    const pointer=(name,x)=>new PointerEvent(name,{clientX:x,clientY:120,bubbles:true,isPrimary:true,pointerId:1,button:0});
    trigger.dispatchEvent(pointer("pointerdown",50));await tick();
    check(trigger.dataset.kinetic==="press" && trigger.style.scale && trigger.style.borderRadius.includes("/"),"no button deformation");
    trigger.dispatchEvent(pointer("pointercancel",50));
    await tick(550);
    check(!trigger.dataset.kinetic && !trigger.style.scale && !trigger.style.borderRadius,"stuck down after cancel");
    touch.setPointerCapture=()=>{};
    touch.dispatchEvent(pointer("pointerdown",125));
    touch.dispatchEvent(pointer("pointermove",205));
    check(stage.dataset.gesture==="turn","dragging should turn, not pet");
    touch.dispatchEvent(pointer("pointercancel",205));
    check(!stage.dataset.gesture,"gesture stuck");
    id("motion-toggle").click();
    await tick();
    check(root.dataset.motion==="still" && stage.dataset.running==="false","pause");
    const paused=image();
    trigger.dispatchEvent(pointer("pointerover",42));
    await tick(220);
    check(paused===image() && !trigger.dataset.kinetic,"paused frame or button still moving");
    id("motion-toggle").click();await tick();
    check(stage.dataset.running==="true","resume");
    Object.defineProperty(document,"hidden",{configurable:true,value:true});
    document.dispatchEvent(new Event("visibilitychange"));
    check(stage.dataset.running==="false","hidden rig busy");
    Object.defineProperty(document,"hidden",{configurable:true,value:false});
    document.dispatchEvent(new Event("visibilitychange"));
    await tick();
    check(stage.dataset.running==="true","hidden rig never resumed");
    if(renderer==="webgl"){
      stage.querySelector("canvas").dispatchEvent(new Event("webglcontextlost"));
      await tick(160);
      check(stage.dataset.renderer==="software" && image().length>60000,"context loss blanked art");
    }
    check(!requests,"motion generated requests");
    document.title="PASS rig";
  } catch(e) {document.title="FAIL "+e.message;}
},180);
