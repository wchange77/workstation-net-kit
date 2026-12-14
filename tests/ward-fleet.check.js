// The offline gallery must exercise the complete intent flow without contacting any device.
setTimeout(async () => {
  const id = name => document.getElementById(name);
  const expect = (ok, why) => { if (!ok) throw Error(why); };
  const tick = () => new Promise(resolve => setTimeout(resolve, 30));
  const select = name => document.querySelector('[data-view="'+name+'"]')?.click();
  const rows = () => [...document.querySelectorAll(".device-row")];
  const open = () => id("intent").open;
  const fits = () => {
    expect(document.documentElement.scrollWidth <= innerWidth + 1, "overflow");
    for (const node of document.querySelectorAll("#view-fleet button,.view-bar button,#view-fleet input,#view-fleet select")) {
      if (!node.offsetWidth) continue;
      const rect = node.getBoundingClientRect();
      expect(rect.left >= -1 && rect.right <= innerWidth + 1, "bounds "+node.id);
      expect(node.textContent.trim() || node.labels?.length, "unnamed "+node.id);
      expect(node.scrollWidth <= node.clientWidth + 2 || node.matches("input"), "clipped "+node.id);
    }
  };
  try {
    const send = window.fetch;
    let writes = 0, contacts = 0;
    window.fetch = (...args) => {
      if (args[1]?.method === "POST") ++writes;
      if (args[0].startsWith("/api/fleet")) ++contacts;
      return send(...args);
    };
    select("fleet"); await tick();
    expect(rows().length === 4, "device count");
    expect(rows()[0].dataset.state === "blocked", "incident first");
    expect(!id("fleet-demo").hidden, "sample not labeled");
    const keys = id("fleet-keys");
    expect(keys && keys.contains(id("btn-theme")) && keys.contains(id("fleet-repair")), "direct action bar absent");
    expect(id("fleet-refresh").textContent==="一键连接" && id("fleet-target").textContent.length>0, "target or connect missing");
    expect(getComputedStyle(id("fleet-refresh")).backgroundImage.includes("image/png"), "art not embedded");
    const broken = rows()[0].textContent;
    for (const tag of ["route","grid","ledger","focus"]) {
      id("btn-theme").click(); id("preset").value=tag;
      id("preset").dispatchEvent(new Event("change")); id("done-look").click();
      fits();
      id("btn-lang").click(); fits(); id("btn-lang").click();
    }
    expect(id("fleet-repair").offsetWidth && !id("fleet-repair").disabled, "repair unavailable");
    rows()[1].click(); expect(id("fleet-repair").disabled && id("fleet-repair").offsetWidth, "healthy repair");
    rows()[0].click(); id("fleet-repair").click(); await tick();
    expect(open() && id("intent-message").textContent.includes("Studio"), "target missing");
    id("cancel-intent").click(); await tick();
    expect(!open() && rows()[0].textContent === broken, "cancel changed device");
    id("fleet-repair").click(); await tick();
    id("accept-intent").click(); id("accept-intent").click(); await tick(); await tick();
    expect(id("fleet-message").dataset.outcome === "verified", "read-back");
    expect(!rows().some(n=>n.dataset.state==="blocked"), "alert stuck");
    id("fleet-add").click(); fits();
    expect(id("device-name").readOnly && id("device-ssh").readOnly, "editable deployment data in rehearsal");
    id("fleet-form").requestSubmit(); await tick();
    expect(open(), "no enrollment review");
    id("accept-intent").click(); await tick(); await tick();
    expect(rows().length===5 && id("fleet-form").hidden,"enrollment");
    id("fleet-settings").open=true;
    id("fleet-access").click(); await tick(); expect(open(),"no consent");
    id("accept-intent").click(); await tick(); await tick();
    expect(id("fleet-code").textContent.length===12,"missing pairing id");
    expect(!id("copy-fleet-code")?.hidden && id("copy-fleet-code")?.offsetWidth,"no copy action");
    id("fleet-access").click(); await tick();
    id("accept-intent").click(); await tick(); await tick();
    expect(!id("fleet-code").textContent && id("copy-fleet-code").hidden,"old id retained");
    select("overview");
    expect(!!id("btn-theme").closest(".bar-actions"), "style did not return to main toolbar");
    id("scenario").value="failed"; id("scenario").onchange(); await tick();
    select("fleet"); await tick();
    expect(id("fleet-repair").offsetWidth && id("fleet-explain").textContent.includes("快照"),"rollback");
    select("overview");
    id("scenario").value="error"; id("scenario").onchange(); await tick();
    select("fleet");await tick();
    const offline=rows().find(r=>r.dataset.state==="offline");
    expect(offline, "offline case"); offline.click();
    expect(id("fleet-repair").disabled && !id("fleet-repair").hidden,"offline repair");
    id("scenario").value="setup"; id("scenario").onchange(); await tick();
    expect(rows().length===1 && rows()[0].dataset.state==="unconfigured","fresh setup while open");
    id("scenario").value="local"; id("scenario").onchange(); await tick();
    expect(rows().length===4 && id("fleet-repair").offsetWidth,"reset after rehearsal");
    fits();
    expect(!writes && !contacts,"preview contacted a device");
    document.title="PASS devices";
  } catch(error) { document.title="FAIL " + error.message; }
}, 90);
