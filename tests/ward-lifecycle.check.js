// The fixture replaces all transport. Late replies intentionally ignore abort.
setTimeout(async () => {
  const id = key => document.getElementById(key);
  const verdict = () => id("ward-widget").dataset.verdict;
  const tick = () => new Promise(resolve => setTimeout(resolve, 10));
  function check(ok, label) { if (!ok) throw Error(label); }
  const fixture = window.fetch;
  let calls = 0, response, late, signal;
  try {
    const sample = await (await fixture("/api/status?live=0")).json();
    check(id("event-count").textContent==="0", "baseline counted as a change");
    const value = () => ({...sample, timestamp: Date.now()/1000, config_revision:"demo-A"});
    window.fetch = async (path, options) => {
      if (!path.startsWith("/api/status")) return fixture(path, options);
      calls++;
      if (response === "hold") {
        signal=options.signal;
        return new Promise(resolve => { late = data => resolve({ok:true, json:async()=>data}); });
      }
      const current = response;
      return {ok:!current.error, json:async()=>current};
    };
    async function refresh(data, expected) {
      response=data;
      id("btn-offline").click();
      await tick();
      check(verdict() === expected, "expected "+expected+" got "+verdict());
    }
    const blocked = () => {
      const d = value();
      d.report = {...d.report,ok:false,issues:[{code:"proxy-down",blocking:true,message:"raw-fixture"}]};
      d.presentation = {...d.presentation,local:"blocked",primary_issue:"proxy-down"};
      return d;
    };
    await refresh(blocked(), "blocked");
    await refresh({error:true}, "unknown");
    check(!id("fuse-banner").hidden && /上次|previous/i.test(id("fuse-banner").textContent), "lost prior blocker");
    const guarded = blocked();
    guarded.fuse = {status:"armed",remaining_sec:42};
    await refresh(guarded, "armed");
    check(/阻断|blocked/i.test(id("fuse-banner").textContent), "armed advice hides blocker");
    const serverError={error:true,timestamp:Date.now()/1000,fuse:{status:"rollback_failed"}};
    await refresh(serverError, "failed");
    check(!id("fuse-banner").hidden && id("btn-live").disabled, "missing recovery warning");
    await refresh({...serverError,fuse:{status:"corrupted"}}, "damaged");
    await refresh(value(), "local");
    response="hold"; id("btn-offline").click(); await tick();
    const before = calls;
    response = value();
    window.dispatchEvent(new Event("online"));
    await tick();
    check(signal.aborted && calls===before+1, "old request was not superseded");
    late(blocked()); await tick();
    check(verdict()==="local" && !id("btn-offline").disabled, "late result overwrote current state");
    await refresh({...value(),presentation:{...sample.presentation,live:"pass"}}, "live");
    await refresh(value(), "live");
    await refresh({...value(),config_revision:"demo-B"}, "local");
    check(!/raw-fixture|Studio-01|Harbor A|demo-(A|B)/.test(id("report-text").textContent), "report disclosures");
    let hidden=false;
    Object.defineProperty(document,"hidden",{configurable:true,get:()=>hidden});
    await refresh({...value(),fuse:{status:"armed",remaining_sec:42}}, "armed");
    const start=calls;
    hidden=true; document.dispatchEvent(new Event("visibilitychange"));
    response={...value(),fuse:{status:"armed",remaining_sec:0}};
    hidden=false; document.dispatchEvent(new Event("visibilitychange"));
    await tick();
    check(calls===start+1 && verdict()==="confirming", "resume did not read back expiry");
    response={...value(),fuse:{status:"rolled_back"}};
    await new Promise(resolve => setTimeout(resolve,1050));
    check(calls===start+2 && verdict()==="local" && /恢复|Restored/.test(id("val-fuse").textContent),"one recovery readback");
    check(!id("report-text").textContent.includes("Studio-01"),"private machine in report");
    check(/Windows.+v1/.test(id("report-text").textContent),"missing support scope");
    const rules=blocked();
    rules.report.issues=["quic-not-blocked","stun-not-blocked"].map(code=>({code,blocking:true,message:"raw-fixture"}));
    rules.report.mihomo={...rules.report.mihomo,pinned_ok:false};
    await refresh(rules,"blocked");
    const items=Array.from(id("issues-list").children,n=>n.textContent);
    check(items.length===2 && new Set(items).size===2 && !items.join("").includes("raw-fixture"),"rules indistinguishable");
    const egress=id("val-egress");
    check(egress.closest(".hud-row").dataset.tone==="danger" &&
      getComputedStyle(egress).color===getComputedStyle(id("matrix-summary")).color,"egress color masks fault");
    document.title="PASS lifecycle";
  } catch (e) { document.title="FAIL "+e.message; }
},60);
