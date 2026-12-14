// Runs inside a temporary, disconnected browser profile with synthetic fixtures only.
setTimeout(async () => {
  const id = name => document.getElementById(name);
  const select = name => document.querySelector('[data-choice="' + name + '"]').click();
  const key = (node, value) => node.dispatchEvent(new KeyboardEvent("keydown",
    {key:value, bubbles:true, cancelable:true}));
  const tick = () => new Promise(resolve => setTimeout(resolve, 15));
  const check = (value, text) => { if (!value) throw Error(text); };
  const preset = value => {
    id("preset").value = value;
    id("preset").dispatchEvent(new Event("change"));
  };
  const click = name => id(name).click();
  try {
    const dialog=id("intent");
    const dismissed=WardControls.confirmIntent("First","Dismiss outside the button handlers");
    dialog.close();
    const timeout=new Promise(resolve=>setTimeout(()=>resolve("stuck"),300));
    check(await Promise.race([dismissed,timeout])===false,"native dialog close not cancelled");
    const second=WardControls.confirmIntent("Next","A new decision");
    dialog.dispatchEvent(new Event("close"));
    check(dialog.open, "late close swallowed later decision");
    click("accept-intent");
    check(await second, "next decision cannot proceed");
    const doc = document.documentElement;
    const saved = localStorage.getItem("wnk-theme");
    const before = doc.dataset.theme;
    const draft = before === "iris" ? "paper" : "iris";
    click("btn-theme");
    select(draft);
    check(doc.dataset.theme === draft && localStorage.getItem("wnk-theme") === saved, "preview wrote settings");
    const peek=id("peek-look"), motion=id("low-motion");
    check(peek && motion && !peek.disabled,"missing appearance tools");
    const originalMotion=doc.dataset.motion;
    motion.click();
    check(doc.dataset.motion!==originalMotion && motion.getAttribute("aria-checked")===String(doc.dataset.motion==="still"), "motion toggle");
    if(doc.dataset.motion==="still")check(parseFloat(getComputedStyle(id("btn-live")).transitionDuration)===0,"motion did not stop");
    peek.focus(); key(peek," ");
    check(doc.dataset.theme===before && peek.getAttribute("aria-pressed")==="true","hold space for before");
    peek.dispatchEvent(new KeyboardEvent("keyup",{key:" ",bubbles:true}));
    check(doc.dataset.theme===draft && peek.getAttribute("aria-pressed")==="false","preview returned on release");
    key(peek,"Enter"); window.dispatchEvent(new Event("blur"));
    check(doc.dataset.theme===draft,"preview stuck after blur");
    key(document, "Escape");
    check(doc.dataset.theme === before && id("looks").hidden && document.activeElement === id("btn-theme"), "Escape");
    check(doc.dataset.motion===originalMotion,"motion not reverted");
    click("btn-theme"); preset("grid"); select("night"); click("done-look");
    click("btn-theme"); preset("focus"); click("done-look");
    click("btn-theme"); preset("grid");
    check(doc.dataset.theme === "night", "individual preset memory");
    click("reset-look");
    check(doc.dataset.layout === "grid" && doc.dataset.theme === "atelier", "reset current only");
    click("cancel-look");
    check(doc.dataset.layout === "focus", "undo reset");
    const toggle=id("focus-toggle"), readings=document.querySelector(".hud-rows");
    check(toggle.offsetWidth && !readings.offsetWidth, "focus should be quiet by default");
    toggle.click();
    check(readings.offsetWidth && toggle.getAttribute("aria-expanded")==="true","focus quick readings");
    const first=readings.querySelector("button");
    first.focus(); key(first,"Escape");
    check(!readings.offsetWidth && document.activeElement===toggle,"return to focus");
    const guide=id("cover-guide");
    guide.focus(); guide.click();
    check(id("reading").open && !id("reading-portrait").hidden && id("reading-current").textContent===id("ward-title").textContent, "current companion advice");
    id("scenario").value="armed"; id("scenario").onchange(); await tick();
    check(id("reading-current").textContent===id("ward-title").textContent && /42|41/.test(id("reading-time").textContent), "advice must follow recovery");
    click("close-reading"); await tick();
    check(document.activeElement===guide, "guide focus restored");
    id("scenario").value="local"; id("scenario").onchange(); await tick();
    click("btn-theme"); preset("route"); select("ocean"); click("done-look");
    const nav = [...document.querySelectorAll(".view-bar button")];
    key(nav[0], "ArrowRight");
    check(document.activeElement === nav[1] && !id("view-inspect").hidden, "keyboard navigation");
    key(nav[1], "Home");
    const metrics = [...document.querySelectorAll(".metric-action")];
    check(metrics.length === 6, "six explorable metrics");
    for (const metric of metrics) {
      metric.focus(); metric.click();
      check(id("reading").open && id("reading-portrait").hidden && id("reading-message").textContent.length>5,"metric help");
      click("close-reading"); await tick();
      check(document.activeElement === metric, "focus restored");
    }
    metrics[0].click(); click("jump-reading"); await tick();
    const rows = [...document.querySelectorAll("#hygiene-list details")];
    check(rows[0].open && !id("view-inspect").hidden, "jump to evidence");
    check(rows[0].querySelector(".check-note")?.textContent.length>8,"plain language before technical detail");
    nav[0].click(); metrics[3].click(); click("jump-reading"); await tick();
    check(document.querySelector('[data-evidence="tailscale"] details')?.open, "specific evidence rather than list position");
    click("expand-checks"); check(rows.every(e=>e.open), "expand");
    click("expand-checks"); check(rows.every(e=>!e.open), "collapse");
    id("scenario").value = "warning"; id("scenario").onchange(); await tick();
    const linked=document.querySelector("#issues-list button");
    check(linked,"actionable issue");
    linked.click();
    check(document.querySelector('[data-evidence="router"] details')?.open,"issue points at matching evidence");
    check(nav[0].getBoundingClientRect().top>=0,"navigation scrolled out with long evidence");
    check(document.activeElement.getBoundingClientRect().top>nav[0].getBoundingClientRect().bottom,"sticky bar covered keyboard focus");
    click("filter-checks");
    check(rows.filter(d=>!d.parentElement.hidden).length===1, "only show findings");
    click("filter-checks");
    check(rows.every(d=>!d.parentElement.hidden), "show all");
    let posts = 0;
    let plans = 0, planMode = "ready", approved = false;
    const revision = "8".repeat(64);
    const fetchFixture = window.fetch;
    let failPreview = true;
    window.fetch = async (path, options={}) => {
      if(path.startsWith("/api/preview?") && failPreview) return {ok:false,json:async()=>({ok:false})};
      if(path==="/api/session") return {ok:true,json:async()=>({csrf_token:"test-local"})};
      if(path==="/api/setup/plan"){
        ++plans;
        check(!options.body && (!options.method || options.method==="GET") &&
          options.headers["X-WNK-Token"]==="test-local","plan leaked form data");
        if(planMode==="delay") await tick();
        if(planMode==="fail") return {ok:false,status:409,json:async()=>({error:"private-fixture"})};
        const files = {machine:"update",nodes:"replace",rendered:"create"};
        if(planMode==="invalid") files.nodes="private-fixture";
        return {ok:true,json:async()=>({ok:true,revision,files})};
      }
      if(options.method==="POST"){
        if(path!=="/api/setup/vps") throw Error("unexpected write");
        posts++;
        approved = JSON.parse(options.body).revision === revision;
        await tick();
        if(planMode==="stale") return {ok:false,status:409,json:async()=>({error:"private-fixture"})};
        return {ok:true,json:async()=>({ok:true,message:"test saved"})};
      }
      return fetchFixture(path,options);
    };
    id("drawer-preview").open = true; await tick();
    check(!id("retry-preview").hidden && id("btn-copy-preview").disabled, "retry affordance");
    failPreview=false; click("retry-preview"); await tick();
    check(id("retry-preview").hidden && !id("btn-copy-preview").disabled, "preview restored");
    const tabs = [...document.querySelectorAll("[data-target]")];
    key(tabs[0],"End"); await tick();
    check(tabs.at(-1).getAttribute("aria-pressed")==="true", "keyboard preview");
    Object.defineProperty(navigator,"clipboard",{configurable:true,value:{writeText:async()=>{throw Error("fixture denied");}}});
    click("btn-copy-preview"); await tick();
    check(getSelection().toString()===id("preview-code").textContent, "manual copy selection");
    nav[2].click(); await tick();
    check(window.scrollY===0,"navigation kept stale scroll offset");
    const form=id("vps-form");
    check(id("vps-server").disabled && id("vps-cred").disabled && id("vps-sni").disabled &&
      id("btn-save-vps").disabled && !id("vps-proto").disabled && !id("vps-port").disabled,
      "only sample controls should be editable");
    id("vps-proto").value="ss";
    id("vps-proto").dispatchEvent(new Event("change"));
    check(id("sni-field").hidden, "protocol specific controls");
    id("vps-port").value="0";
    click("rehearse-save"); await tick();
    check(!id("intent").open && !plans && !posts, "invalid sample submitted");
    id("vps-port").value="8443";
    id("vps-cc").value="zz";
    id("vps-cc").dispatchEvent(new Event("change"));
    click("rehearse-save"); await tick();
    check(id("intent").open && id("intent-files")?.querySelectorAll("dd").length === 3, "rehearsal file plan");
    check(/Shadowsocks.+8443.+ZZ/.test(id("intent-message").textContent), "sample choices missing from review");
    click("accept-intent"); await tick();
    check(plans===0 && posts===0, "rehearsal contacted service");
    // This test alone enables the example fields; its transport never leaves the fixture.
    id("vps-proto").value="hysteria2";
    id("vps-proto").dispatchEvent(new Event("change"));
    id("btn-save-vps").hidden=false;
    id("rehearse-save").hidden=true;
    form.querySelectorAll("input,select,button").forEach(el=>el.disabled=false);
    id("vps-server").value="https://bad.example";
    id("vps-cc").value="X";
    id("vps-port").value="0";
    form.requestSubmit(); await tick();
    check(posts===0 && !id("intent").open && form.querySelectorAll('[aria-invalid="true"]').length>=3, "invalid fields");
    check(document.activeElement===form.querySelector('[aria-invalid="true"]'),"focus first invalid");
    id("vps-server").value="demo.example.test";
    id("vps-port").value="443";
    id("vps-cc").value="us";
    id("vps-cred").value="test-only-node";
    for(const input of form.querySelectorAll("input"))input.dispatchEvent(new Event("input",{bubbles:true}));
    for(const mode of ["fail","invalid"]){
      planMode=mode; form.requestSubmit(); await tick();
      check(!id("intent").open && !posts && !id("btn-save-vps").disabled && !id("setup-msg").hidden, "invalid plan was accepted");
      check(!id("setup-msg").textContent.includes("private-fixture"), "raw plan error");
      check(id("vps-cred").value==="test-only-node","failed preflight discarded form");
    }
    planMode="delay"; form.requestSubmit(); nav[0].click(); await tick(); await tick();
    check(!id("intent").open && !posts, "left setup but confirmation opened");
    nav[2].click(); await tick();
    planMode="ready"; const beforePlans=plans;
    form.requestSubmit(); form.requestSubmit(); await tick();
    check(plans===beforePlans+1 && id("intent").open && posts===0 && !/test-only-node|demo\.example|88888888/.test(id("intent").textContent), "save preflight");
    check(id("intent-files").querySelectorAll("dd").length===3 && id("intent-files").querySelector('[data-action="replace"]'), "replacement warning");
    check(id("vps-cred").disabled && id("cancel-intent")===document.activeElement,"freeze draft and default to cancel");
    check(id("intent").scrollWidth <= id("intent").clientWidth+1, "dialog overflows");
    click("cancel-intent"); await tick();
    check(!posts && id("vps-server").value==="demo.example.test" && !id("vps-cred").disabled &&
          document.activeElement===id("btn-save-vps"),"cancel save");
    id("vps-cred").value="test-only-node";
    form.requestSubmit(); await tick();
    check(id("intent").open,"second confirmation");
    click("accept-intent"); click("accept-intent"); form.requestSubmit();
    for(let attempt=0; attempt<20 && posts===0; attempt++)await tick();
    check(posts===1 && approved,"one local save: "+posts);
    await tick(); await tick();
    check(!id("vps-cred").value && !id("btn-save-vps").disabled,"clear on completion");
    id("vps-cred").value="test-only-node"; planMode="stale";
    form.requestSubmit(); await tick(); click("accept-intent"); await tick(); await tick();
    check(posts===2 && /变动|changed/i.test(id("setup-msg").textContent) &&
      !id("setup-msg").textContent.includes("private-fixture"), "stale plan should require review");
    check(!id("vps-cred").value && !id("btn-save-vps").disabled, "stale submit clears sensitive field");
    nav[0].click();
    id("scenario").value="error";id("scenario").onchange();await tick();
    check(id("ward-widget").dataset.verdict==="unknown","failed status");
    id("scenario").value="local";click("btn-more");await tick();
    check(id("ward-widget").dataset.verdict==="local" && !id("view-overview").hidden,"quick retry");
    document.title="PASS controls";
  } catch(e) { document.title = "FAIL "+e.message; }
}, 80);
