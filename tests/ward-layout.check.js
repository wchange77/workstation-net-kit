// Cover and action geometry must also hold under alerts, not just the all-clear illustration.
setTimeout(async () => {
  const id=k=>document.getElementById(k);
  const choose=k=>document.querySelector('[data-choice="'+k+'"]').click();
  const cases=["local","live","exit-failed","warning","blocked","setup","stale","armed","armed-blocked",
    "restored","failed","damaged","error"];
  const problems=[];
  let n=0;
  try {
    const cover=document.querySelector(".cover"),guide=id("cover-guide");
    for(let pass=0;pass<2;pass++) {
      for(const look of ["route ocean cat","grid atelier operator","ledger paper none","focus iris cat"]) {
        for(const key of look.split(" "))choose(key);
        for(const scene of cases) {
          id("scenario").value=scene;
          id("scenario").onchange();
          await new Promise(resolve=>setTimeout(resolve,3));
          const label=look.split(" ")[0]+":"+document.documentElement.lang+":"+scene;
          const check=(ok,where)=>{ if(!ok)problems.push(label+" "+where); };
          check(document.documentElement.scrollWidth<=innerWidth+1,"page width");
          const left=guide.getBoundingClientRect();
          const coverBox=cover.getBoundingClientRect();
          for(const text of ["ward-stamp","ward-title","ward-dialogue"]) {
            const range=document.createRange();
            range.selectNodeContents(id(text));
            for(const r of range.getClientRects()){
              check(r.right<=left.left || r.left>=left.right || r.bottom<=left.top || r.top>=left.bottom,"guide collision");
              check(r.left>=coverBox.left && r.right<=coverBox.right+1 && r.bottom<=coverBox.bottom,"cover clipping");
            }
          }
          if(scene==="armed-blocked")check(/不要确认|do not confirm/i.test(id("ward-dialogue").textContent),"conflicting advice");
          if(innerWidth===420)check(id("btn-more").getBoundingClientRect().bottom<=innerHeight+1,"action below fold");
          if(scene==="setup") {
            document.querySelector('[data-view=setup]').click();
            id("rehearse-save").click();
            check(id("intent").querySelectorAll('[data-action=create]').length===3,"first run plan");
            id("cancel-intent").click();
            document.querySelector('[data-view=overview]').click();
          }
          n++;
        }
      }
      id("btn-lang").click();
    }
    document.title=problems.length?"FAIL "+problems.length+" "+problems.slice(0,5).join(","):"PASS "+n;
  } catch(e) {document.title="FAIL "+e.message;}
},60);
