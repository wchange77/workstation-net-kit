setTimeout(async()=>{
  const id=n=>document.getElementById(n);
  const wait=n=>new Promise(r=>setTimeout(r,n));
  const check=(ok,msg)=>{if(!ok)throw Error(msg);};
  try {
    id("btn-theme").click();
    document.querySelector("[data-choice=operator]").click();
    id("done-look").click();
    document.querySelector('[data-view="fleet"]').click();
    const actor=id("pilot-touch");
    check(actor,"missing model control");
    // The server returns a damaged bundle once. Ordinary controls must work
    // without the renderer and opening Devices again must recover the rig.
    for(let n=0;n<200 && id("fleet-add").disabled;n++)await wait(20);
    await wait(100);
    check(id("fleet-add").offsetWidth && !id("fleet-add").disabled,"control hidden by model failure");
    document.querySelector('[data-view="overview"]').click();
    document.querySelector('[data-view="fleet"]').click();
    for(let n=0;n<300 && actor.hidden;n++)await wait(25);
    check(!actor.hidden && Number(actor.dataset.layers)>20, "model not ready");
    const portrait=actor.querySelector("canvas");
    const sample=()=>portrait.toDataURL("image/png");
    const first=sample();
    check(first.length>5000,"empty model");
    actor.click();
    for(let n=0;n<75 && sample()===first;n++)await wait(20);
    check(sample()!==first,"static model");
    const held=id("fleet-add");
    held.dispatchEvent(new PointerEvent("pointerdown",{pointerId:6,isPrimary:true,bubbles:true,button:0}));
    check(document.querySelector(".pin-spark")?.dataset.layer==="pin","missing model pin on control");
    held.dispatchEvent(new PointerEvent("pointerup",{pointerId:6,isPrimary:true,bubbles:true}));
    id("motion-toggle").click(); await wait(30);
    check(actor.dataset.running==="false" && !document.querySelector(".pin-spark"),"did not pause");
    const still=sample(); await wait(180);
    check(sample()===still && actor.disabled,"hidden motion");
    id("motion-toggle").click();
    document.querySelector('[data-view="overview"]').click(); await wait(50);
    check(actor.hidden && actor.dataset.running==="false","pilot not asleep");
    document.title="PASS pilot";
  } catch(error){document.title="FAIL "+error.message;}
  finally {await fetch("/finish");}
},100);
