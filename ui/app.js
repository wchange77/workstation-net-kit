(() => {
  "use strict";

  const VISIBLE_POLL_MS = 30000;
  const HIDDEN_POLL_MS = 120000;
  const STALE_REFOCUS_MS = 10000;

  const {verdicts}=WardText;
  const $ = (id) => document.getElementById(id);
  const root = document.documentElement;
  const params = new URLSearchParams(location.search);
  const inPanel = params.get("panel") === "1";
  const ua = (navigator.userAgentData?.platform || navigator.platform || navigator.userAgent || "").toLowerCase();
  root.dataset.platform = ua.includes("win") ? "win32" : ua.includes("mac") ? "darwin" : "linux";
  if (inPanel) {
    root.dataset.panel = "inside";
    root.dataset.role = /^[0-4]$/.test(params.get("role")) ? params.get("role") : "1";
    root.dataset.mode = params.get("mode") === "light" ? "light" : "dark";
  }
  const routerLabels = new Map([["active","运行中"],["inactive","未启动"],["not-configured","未配置"]]);
  const languageIndex = () => lang === "en" ? 1 : 0;
  function t(key) {
    return WardText.caption(lang,key);
  }
  let lang = WardState.preference("lang", WardControls.read("lang"));
  let lastStatus = null;
  let proof = null;
  let lastFetchAt = 0;
  let statusRead = null;
  let recovery = null;
  let checkedExpiry = false;
  let pollTimer = null;
  let displayTimer = null;
  let fetchError = false;
  let previewLoaded = false;
  let activePreviewTarget = "mihomo";
  let lastDoctor = null;
  let activeView = "overview";
  let previewRequest = 0;
  let previewController;
  const history = [];
  let transitions = 0;
  const now = () => Date.now() / 1000;
  const timeLabel = seconds => new Date(seconds * 1000).toLocaleTimeString([], {hour12:false});
  function setDot(id, state) {
    $(id).className = "dot dot-" + state;
    $(id).setAttribute("role", "img");
    $(id).setAttribute("aria-label", t(state));
    $(id).closest(".hud-row").dataset.tone=state;
  }
  function showText(id, text) {
    if ($(id).textContent !== text) $(id).textContent = text;
  }
  const looks = WardControls.appearance(t);
  const checks = WardControls.checkList(t);
  const fields = WardControls.nodeFields(t);
  const refreshReading = WardControls.readings(t, showView, checks);
  const devices = typeof WardFleet === "undefined" ? null : WardFleet.attach(ensureCsrf, revalidateStatus);
  if (!devices) document.querySelector('[data-view="fleet"]').remove();
  const agent = typeof WardAgent === "undefined" ? null : WardAgent.attach({
    ensureCsrf,
    showView,
    onSaved: () => {
      proof = null;
      previewLoaded = false;
      fetchDoctor();
      revalidateStatus();
    },
    openPreview: (target) => {
      showView("inspect");
      $("drawer-preview").open = true;
      loadPreview(target || "shell-env");
    },
  });
  const artwork = $("scene-image");
  function checkArtwork() {
    if (artwork.complete && !artwork.naturalWidth) artwork.hidden = true;
  }
  artwork.addEventListener("error", checkArtwork);
  checkArtwork();
  function showView(name) {
    ++setupVisit;
    looks.close();
    if (name !== activeView) window.scrollTo(0, 0);
    activeView=name;
    root.dataset.screen=name;
    if (lastStatus || fetchError) renderStatus();
    else if(name!=="fleet"){
      showText("ward-title",lang==="en"?"Checking this device…":"正在检查本机…");
      showText("ward-dialogue","");showText("ward-stamp","…");
      $("ward-stamp").className="stamp stamp-muted";
    }
    for (const btn of document.querySelectorAll("[data-view]")) {
      const active=btn.dataset.view===name;
      btn.setAttribute("aria-pressed",String(active));
      $("view-"+btn.dataset.view).hidden=!active;
    }
    if (name==="setup") {
      if ($("drawer-setup").open) fetchDoctor();
      else $("drawer-setup").open=true;
      agent?.enter();
    }
    if (name==="inspect") $("drawer-matrix").open=true;
    devices?.enter(name==="fleet");
  }
  function applyLang(next) {
    lang=next;
    root.dataset.lang = lang;
    WardControls.write("lang", next);
    root.lang = lang === "zh" ? "zh-CN" : "en";
    $("btn-lang").textContent = lang === "zh" ? "EN" : "中文";
    $("btn-offline").title = t("refresh");
    $("btn-offline").setAttribute("aria-label",t("refresh"));
    document.querySelectorAll("[data-i18n]").forEach(el=>{ el.textContent=t(el.dataset.i18n); });
    looks.sync();
    fields.sync();
    devices?.draw();
    agent?.syncLang();
    if (lastStatus || fetchError) renderStatus();
    renderEvents();
    if (lastDoctor && !writing) renderDoctor(lastDoctor);
  }
  function currentPollMs() {
    return document.hidden ? HIDDEN_POLL_MS : VISIBLE_POLL_MS;
  }
  function scheduleNextPoll() {
    clearTimeout(pollTimer);
    pollTimer = setTimeout(() => fetchStatus(false), currentPollMs());
  }

  function renderHygieneList(rows) {
    const list = $("hygiene-list");
    let passed = 0;
    rows.forEach(({key,label,state,note,detail}, index) => {
      if (state === "ok") passed += 1;
      // Reuse each disclosure so polling never closes the item being read.
      let item = list.children[index];
      if (!item) {
        item = document.createElement("li");
        item.className = "check-item";
        const details = document.createElement("details");
        const top = document.createElement("summary");
        top.className = "check-top";
        const name = document.createElement("span");
        name.className = "check-name";
        top.append(name, document.createElement("span"));
        const meaning = document.createElement("p");
        meaning.className = "check-note";
        const evidence = document.createElement("p");
        evidence.className = "check-detail mono";
        details.append(top, meaning, evidence);
        item.append(details);
        list.append(item);
      }
      item.dataset.evidence = key;
      item.dataset.result = state;
      const top = item.querySelector("summary");
      top.firstElementChild.textContent = label;
      top.lastElementChild.className = "pill pill-" + state;
      top.lastElementChild.textContent = t(state);
      item.querySelector(".check-note").textContent = note;
      item.querySelector(".check-detail").textContent = detail;
      const dot = $("dot-" + (key==="tailscale" ? "ts" : key));
      if (dot) setDot(dot.id,state);
    });
    checks.sync();
    const sum = $("matrix-summary");
    sum.textContent = passed + "/" + rows.length + " " + t("ok");
    const tone = passed === rows.length ? "ok" : rows.some(r => r.state === "danger") ? "danger" : "warn";
    sum.className = "pill mono pill-" + tone;
  }

  function renderMesh(mesh) {
    const box = $("mesh-content");
    box.textContent = "";
    if (!mesh.enabled) {
      $("mesh-badge").className = "pill pill-muted mono";
      $("mesh-badge").textContent = lang === "zh" ? "仅本机" : "Standalone";
      box.textContent = t("meshOff");
      return;
    }
    $("mesh-badge").className = "pill pill-ok mono";
    $("mesh-badge").textContent = mesh.count + (lang === "zh" ? " 台设备" : " peers");
    if (!mesh.peers || !mesh.peers.length) {
      box.textContent = mesh.error || `peers.conf missing (${mesh.missing_file || ""})`;
      return;
    }
    const ul = document.createElement("ul");
    ul.className = "peer-list";
    mesh.peers.forEach((p) => {
      const li = document.createElement("li");
      li.className = "peer-row mono";
      const left = document.createElement("span");
      left.textContent = p.name;
      const right = document.createElement("span");
      right.textContent = p.ts_ip ? `${p.lan_ip} / ${p.ts_ip}` : p.lan_ip;
      li.append(left, right);
      ul.appendChild(li);
    });
    box.appendChild(ul);
  }

  function renderEvents() {
    $("event-count").textContent = String(transitions);
    $("events").replaceChildren(...history.map(({kind,at}, index) => {
      const item=document.createElement("li");
      const time=document.createElement("time");
      time.textContent=timeLabel(at);
      item.dataset.tone = verdicts[kind][4];
      const prefix = index === transitions ? t("baseline") + " · " : "";
      item.append(time,prefix+verdicts[kind][languageIndex()*2]);
      return item;
    }));
  }

  function updateVerdict() {
    clearTimeout(displayTimer);
    const n=now();
    const data=lastStatus;
    const staleAfterSeconds = 2 * currentPollMs() / 1000;
    const result=WardState.evaluate(data,n,proof,staleAfterSeconds,recovery);
    const protection=["failed","damaged","armed","confirming"].includes(result.kind);
    const kind=fetchError && !protection ? "unknown" : result.kind;
    const row=verdicts[kind];
    const reason = data?.presentation?.primary_issue;
    const blocker = data?.presentation?.local === "blocked" || data?.report?.issues?.some(i=>i.blocking);
    const hold = kind === "armed" && (blocker || !data?.configured || fetchError || data.presentation.local==="unknown");
    const stopped = kind === "blocked" && reason === "proxy-down";
    const title=stopped ? ["本机转发已停止","Local proxy stopped"][languageIndex()] : row[languageIndex()*2];
    const widget=$("ward-widget");
    widget.dataset.state={ok:"ok",danger:"alert",warn:"unconfigured",muted:"unknown"}[row[4]];
    widget.dataset.verdict=kind;
    if (activeView==="fleet") devices?.cover();
    else {
      showText("ward-title", title);
      showText("ward-dialogue", hold ? t(blocker ? "holdConfirm" : "waitConfirm") : stopped
        ? ["检查本机服务即可，不用重填节点。","Check the local service before changing any node settings."][languageIndex()]
        : row[languageIndex()*2+1]);
      $("ward-stamp").className="stamp stamp-"+row[4];
      showText("ward-stamp", t(kind==="local"?"localScope":kind==="live"?"liveScope":row[4]));
    }
    const retry = ["stale","unknown"].includes(kind);
    $("more-label").textContent=t(retry ? "retry" : kind === "setup" ? "continueSetup" : "details");
    $("btn-more").disabled = retry && !!statusRead;
    $("btn-live").disabled=!!statusRead || !data?.configured || fetchError || protection || ["blocked","unknown","stale"].includes(kind);
    const sample=data ? timeLabel(data.timestamp) : "—";
    $("poll-meta").textContent=t("last")+" "+sample;
    $("poll-meta").title=(lang==="zh"?"刷新间隔 ":"Refresh interval ")+currentPollMs()/1000+" s";
    const old=fetchError || ["stale","unknown"].includes(kind);
    const f=recovery?.fuse?.status;
    const fuse=result.seconds!=null ? result.seconds+" s" : f==="armed" ? t("working") :
      ["confirmed","rolled_back","rollback_failed","corrupted","idle"].includes(f) ? t(f) : t("unavailable");
    const banner=$("fuse-banner");
    const warning = hold && blocker ? (lang==="zh" ? "存在阻断" : "Blocked") :
      blocker && old ? t("unresolved") : "";
    banner.hidden = !protection && !warning;
    banner.dataset.urgent = String(!!warning || !!hold || kind==="failed" || kind==="damaged");
    const parts = protection ? [title, result.seconds ? fuse : "", fetchError ? t("unavailable") : ""] : [];
    showText("fuse-banner", [...parts,warning].filter(Boolean).join(" · "));
    const readBack = f==="confirmed" || f==="rolled_back";
    $("val-fuse").textContent=old && !protection && !readBack ? t("unavailable") : fuse;
    setDot("dot-fuse",protection ? row[4] : old || f==="idle" ? "muted" : "ok");
    const expired=old || (proof && !WardState.isFresh(proof,n));
    const liveText=proof ? (expired ? t("expired") : t(proof.verdict==="pass"?"ok":"danger"))+" · "+timeLabel(proof.at) : t("untested");
    $("val-live").textContent=liveText;
    setDot("dot-live",!proof || expired ? "muted" : proof.verdict==="pass" ? "ok" : "danger");
    if (!statusRead && !document.hidden && history[0]?.kind!==kind) {
      if (history.length) ++transitions;
      WardState.record(history,kind,n);
      renderEvents();
    }
    // Only fixed vocabulary, sample times and counts. No host, route, address or raw issue.
    const platform = WardState.platformTag(data?.report?.platform || data?.platform);
    const range = history.length ? timeLabel(history[history.length-1].at)+" — "+timeLabel(history[0].at) : "—";
    showText("report-text", ["WNK · "+platform+" · v1", title, t("last")+" "+sample,
      t("evidence")+" "+liveText, t("teleFuse")+" "+$("val-fuse").textContent,
      t("range")+" "+range+" · "+history.length].join("\n"));
    if(old) clearChecks();
    refreshReading();
    if (kind !== "confirming") checkedExpiry=false;
    if (document.hidden) return;
    if (result.seconds) {
      displayTimer=setTimeout(updateVerdict,1000);
    } else if (kind==="confirming" && !statusRead && !checkedExpiry) {
      // Give the independent recovery process a moment. One read, not a polling loop.
      displayTimer=setTimeout(()=>{
        checkedExpiry=true;
        fetchStatus(false);
      },650);
    } else if (!old && data && !protection) {
      const untilStale=data.timestamp+staleAfterSeconds-n;
      const delay=proof && !expired ? Math.min(untilStale,proof.at+WardState.liveTTL-n) : untilStale;
      displayTimer=setTimeout(updateVerdict,Math.max(250,delay*1000+100));
    }
  }

  function clearChecks() {
    for(const key of ["proxy","egress","router","tailscale"]) {
      $("val-"+key).textContent="—";
      setDot("dot-"+(key==="tailscale"?"ts":key),"muted");
    }
    $("hygiene-list").replaceChildren();
    checks.sync();
    $("matrix-summary").textContent=t("unavailable");
    $("matrix-summary").className="pill pill-muted mono";
    $("issues-strip").hidden=true;
    $("empty-onboarding").hidden=true;
  }

  // The overview stays compact. The reading dialog uses the complete text, not the ellipsis.
  function compactValue(key, text) {
    const node=$("val-"+key);
    if(node.firstElementChild && node.textContent===text) return;
    const value=document.createElement("span");
    value.className="reading-value";
    value.textContent=text;
    node.replaceChildren(value);
  }

  function renderStatus() {
    const data=lastStatus;
    updateVerdict();
    if (!data || fetchError || ["stale","unknown"].includes($("ward-widget").dataset.verdict)) {
      clearChecks();
      return;
    }
    renderMesh(data.mesh || {enabled:false});
    if (!data.configured) {
      clearChecks();
      $("val-machine").title = $("val-machine").textContent = [data.host,data.platform].filter(Boolean).join(" · ");
      $("empty-onboarding").hidden = false;
      return;
    }
    $("empty-onboarding").hidden = true;
    const rep=data.report;
    const ml=rep.mihomo || {};
    const ts=rep.tailscale || {};
    const rt=rep.per_app_router || {};
    $("val-machine").title = $("val-machine").textContent = [rep.machine,rep.platform].filter(Boolean).join(" · ");
    const unknown=t("muted");
    compactValue("proxy", ml.listening==null ? unknown :
      (ml.listening ? (ml.runtime_mode==="rule" && lang==="zh" ? "规则模式" : ml.runtime_mode || unknown) + " · " + (ml.port || "?") : (lang==="zh"?"未启动":"Stopped")));
    compactValue("egress",ml.controller_ok ? [ml.pinned_group,ml.pinned_now].filter(Boolean).join(" → ") || unknown : unknown);
    const routerLabel = lang === "zh" ? routerLabels.get(rt.state) : null;
    compactValue("router",[rt.kind,routerLabel || rt.state].filter(Boolean).join(" · ") || unknown);
    const known=ts.installed===true && ts.status_ok===true && typeof ts.exit_active==="boolean";
    $("val-tailscale").textContent = ts.installed===false ? t("missing") : !known ? unknown :
      (lang === "zh" ? (ts.exit_active ? "出口节点已开" : "出口节点已关") : (ts.exit_active ? "Exit on" : "Exit off"));
    const rows=WardEvidence.readings(rep,lang);
    const issues=[...rep.issues].sort((a,b)=>Number(b.blocking)-Number(a.blocking));
    $("issues-strip").hidden=!issues.length || activeView!=="inspect";
    const blocking=issues.some(i=>i.blocking);
    $("issues-strip").dataset.warning=String(!blocking);
    $("issues-count").className="pill mono "+(blocking?"pill-danger":"pill-warn");
    $("issues-count").textContent=String(issues.length);
    $("issues-list").replaceChildren(...issues.map(iss=>{
      const li=document.createElement("li");
      li.className="issue-row";
      li.dataset.blocking=String(!!iss.blocking);
      const evidence=rows.find(row=>row.key===WardEvidence.issueKey(iss.code));
      const code=document.createElement(evidence ? "button" : "span");
      code.className="issue-code";
      if (evidence) {
        code.type="button";
        code.textContent=evidence.label+" ↓";
        code.onclick=()=>checks.reveal(evidence.key);
      } else code.textContent=iss.code;
      const msg=document.createElement("span");
      msg.textContent=evidence ? evidence.detail : (iss.message || "");
      if(evidence && issues.some(other=>other!==iss && WardEvidence.issueKey(other.code)===evidence.key))
        msg.prepend(iss.code+" · ");
      li.append(code,msg);
      return li;
    }));
    renderHygieneList(rows);
    refreshReading();
  }

  function revalidateStatus() {
    const previous = statusRead;
    statusRead = null;
    previous?.abort();
    proof = null;
    fetchStatus(false);
    if (lastStatus || recovery) updateVerdict();
  }

  async function fetchStatus(live, manual = false) {
    if (statusRead) return;
    clearTimeout(pollTimer);
    const controller = new AbortController();
    statusRead = controller;
    $("btn-offline").setAttribute("aria-busy","true");
    if (manual) $("poll-meta").textContent=t("working");
    $("btn-offline").disabled=$("btn-live").disabled=true;
    $("live-label").textContent=t(live?"working":"liveCheck");
    const deadline=setTimeout(()=>controller.abort(),45000);
    try {
      const resp = await fetch("/api/status?live="+(live?"1":"0"),{cache:"no-store",signal:controller.signal});
      const data=await resp.json();
      if (controller !== statusRead) return;
      if (controller.signal.aborted) throw Error("timeout");
      if (data?.fuse && Number.isFinite(data.timestamp)) {
        recovery = {timestamp:data.timestamp, fuse:data.fuse};
      }
      if (!resp.ok || !WardState.valid(data) || !data.fuse) throw Error("status");
      proof=WardState.acceptSample(data,proof);
      lastStatus=data;
      lastFetchAt=Date.now();
      fetchError=false;
      renderStatus();
    } catch {
      if (controller !== statusRead) return;
      fetchError=true;
      proof=null;
      clearChecks();
    } finally {
      clearTimeout(deadline);
      if (controller === statusRead) {
        statusRead=null;
        $("btn-offline").removeAttribute("aria-busy");
        if (manual && !live) WardControls.notify(t(fetchError ? "retryStatus" : "refreshed"));
        $("btn-offline").disabled=false;
        $("live-label").textContent=t("liveCheck");
        updateVerdict();
        scheduleNextPoll();
      }
    }
  }

  async function loadPreview(target) {
    const seq = ++previewRequest;
    previewController?.abort();
    const controller = new AbortController();
    previewController = controller;
    const timeout = setTimeout(() => controller.abort(), 15000);
    previewLoaded = false;
    $("btn-copy-preview").disabled=true;
    $("retry-preview").hidden=true;
    $("preview-code").setAttribute("aria-busy","true");
    $("preview-meta").textContent="";
    activePreviewTarget = target;
    document.querySelectorAll(".tab").forEach((btn) => {
      const active = btn.getAttribute("data-target") === target;
      btn.classList.toggle("is-active", active);
      btn.setAttribute("aria-pressed", active ? "true" : "false");
    });
    $("preview-code").textContent = t("working");
    try {
      const resp = await fetch(`/api/preview?target=${encodeURIComponent(target)}`, { cache: "no-store", signal:controller.signal });
      const data = await resp.json();
      if (seq !== previewRequest) return;
      if (!resp.ok || !data.ok || typeof data.content !== "string") throw new Error("preview failed");
      $("btn-copy-preview").disabled=false;
      previewLoaded = true;
      $("preview-meta").textContent = `${data.filename} · ${data.source} (redacted)`;
      $("preview-code").textContent = data.content;
    } catch (err) {
      if (seq !== previewRequest) return;
      $("preview-code").textContent = "";
      $("preview-meta").textContent = t("previewError");
      $("retry-preview").hidden = false;
    } finally {
      clearTimeout(timeout);
      if (seq === previewRequest) {
        $("preview-code").removeAttribute("aria-busy");
        previewController = null;
      }
    }
  }

  WardControls.arrowGroup(document.querySelector(".view-bar"));
  WardControls.arrowGroup(document.querySelector(".tab-strip"));
  $("retry-preview").onclick = () => {
    document.querySelector(".tab.is-active").focus();
    loadPreview(activePreviewTarget);
  };
  for (const btn of document.querySelectorAll("[data-view]")) {
    btn.addEventListener("click", () => {
      if (activeView !== btn.dataset.view) showView(btn.dataset.view);
    });
  }
  $("btn-more").addEventListener("click",()=>{
    const kind=$("ward-widget").dataset.verdict;
    if (kind==="unknown" || kind==="stale") return fetchStatus(false, true);
    const name=kind==="setup" ? "setup" : "inspect";
    showView(name);
    document.querySelector('[data-view="'+name+'"]').focus();
  });
  $("btn-lang").addEventListener("click",()=>applyLang(lang==="zh"?"en":"zh"));
  $("btn-offline").addEventListener("click",event=>fetchStatus(false,event.isTrusted));
  $("btn-live").addEventListener("click", async () => {
    clearTimeout(pollTimer);
    const accepted=await WardControls.confirmIntent(t("liveCheck"), t("askLive"));
    if (accepted && !$("btn-live").disabled) return fetchStatus(true,true);
    if (accepted) WardControls.notify(t("retryStatus"));
    if (!statusRead) scheduleNextPoll();
  });
  $("drawer-preview").addEventListener("toggle",ev=>{
    if (ev.target.open && !previewLoaded) loadPreview(activePreviewTarget);
  });
  $("review-config").addEventListener("click", () => {
    showView("inspect");
    $("drawer-preview").open = true;
    $("drawer-preview").querySelector("summary").focus();
  });
  for(const btn of document.querySelectorAll(".tab")) btn.addEventListener("click",()=>loadPreview(btn.dataset.target));
  WardControls.copy("btn-copy-preview","preview-code",t);
  WardControls.copy("copy-report","report-text",t);
  WardControls.copy("copy-fleet-code","fleet-code",t);
  document.addEventListener("visibilitychange",()=>{
    root.toggleAttribute("data-sleep",document.hidden);
    if (document.hidden) {
      clearTimeout(displayTimer);
      scheduleNextPoll();
    } else {
      if (Date.now()-lastFetchAt>STALE_REFOCUS_MS || recovery?.fuse?.status==="armed") revalidateStatus();
      else {
        if (lastStatus || fetchError) renderStatus();
        scheduleNextPoll();
      }
    }
  });

  window.addEventListener("pageshow", event => { if (event.persisted) revalidateStatus(); });
  window.addEventListener("online", revalidateStatus);
  window.addEventListener("offline", revalidateStatus);

  async function ensureCsrf(signal) {
    const resp = await fetch("/api/session", { cache: "no-store", signal });
    const data = await resp.json();
    if (!resp.ok || !data.csrf_token) throw Error(t("unavailable"));
    return data.csrf_token;
  }

  function showSetupMsg(text, tone = "") {
    const el = $("setup-msg");
    if (!el) return;
    el.textContent = text;
    el.dataset.tone = tone;
    el.hidden = !text;
    if (text && activeView === "setup" && !el.hidden) el.scrollIntoView({block:"nearest"});
  }

  let setupVisit = 0;
  let writing=false;
  let doctorBusy=false;
  async function fetchDoctor() {
    if (doctorBusy) return;
    doctorBusy=true;
    $("doctor-refresh").disabled=true;
    $("doctor-refresh").textContent=t("working");
    $("doctor-list").setAttribute("aria-busy","true");
    const controller = new AbortController();
    const timeout = setTimeout(() => controller.abort(), 30000);
    try {
      const resp=await fetch("/api/doctor",{cache:"no-store",signal:controller.signal});
      if (!resp.ok) throw Error("doctor");
      lastDoctor=await resp.json();
      if (!lastDoctor.summary || !Array.isArray(lastDoctor.items)) throw Error("doctor");
      renderDoctor(lastDoctor);
    } catch {
      lastDoctor=null;
      $("doctor-list").textContent=t("unavailable");
      $("setup-summary").textContent="—";
      $("setup-summary").className="pill pill-muted mono";
    } finally {
      clearTimeout(timeout);
      doctorBusy=false;
      $("doctor-refresh").disabled=false;
      $("doctor-refresh").textContent=t("checkAgain");
      $("doctor-list").removeAttribute("aria-busy");
    }
  }

  $("doctor-refresh").onclick = fetchDoctor;

  function renderDoctor(data) {
    const list = $("doctor-list");
    list.textContent = "";
    const sum = data.summary || { ready: 0, total: 0 };
    const sumEl = $("setup-summary");
    if (sumEl) {
      sumEl.textContent = `${sum.ready}/${sum.total}`;
      sumEl.className = `pill mono ${sum.all_ready ? "pill-ok" : "pill-warn"}`;
    }
    (data.items || []).forEach((item) => {
      const li = document.createElement("li");
      li.className = "check-item";
      const top = document.createElement("div");
      top.className = "check-top";
      const name = document.createElement("span");
      name.className = "check-name";
      name.textContent = item.name;

      const right = document.createElement("div");
      right.className="check-actions";

      const badge = document.createElement("span");
      const bCls = item.ready ? "ok" : (item.status === "missing" ? "danger" : "warn");
      badge.className = `pill pill-${bCls}`;
      badge.textContent = t(item.ready ? "ready" : item.status === "missing" ? "missing" : "next");
      right.appendChild(badge);

      if (!item.ready && item.install_plan) {
        const btn = document.createElement("button");
        btn.type = "button";
        btn.className = "mini-action";
        btn.textContent = item.install_plan.auto_supported
          ? (lang === "zh" ? "一键安装" : "Install")
          : (lang === "zh" ? "查看命令" : "How");
        btn.addEventListener("click", async () => {
          if (writing) return;
          if (!item.install_plan.auto_supported) {
            showSetupMsg(item.install_plan.cmd_display || item.detail || t("unavailable"));
            return;
          }
          const message = [item.name, t("askInstall"), item.install_plan.cmd_display].filter(Boolean).join("\n");
          if (!await WardControls.confirmIntent(t("install"), message) || writing || !btn.isConnected) return;
          writing=true;
          btn.disabled = true;
          showSetupMsg(`${item.name}: ${lang === "zh" ? "执行中…" : "Working…"}`);
          try {
            const tok = await ensureCsrf();
            const r = await fetch("/api/setup/install", {
              method: "POST",
              headers: { "Content-Type": "application/json", "X-WNK-Token": tok },
              body: JSON.stringify({ component: item.component, dry_run: false }),
            });
            const out = await r.json();
            if (!r.ok || out.ok !== true) throw Error("install");
            showSetupMsg(t("done"), "ok");
            revalidateStatus();
            await fetchDoctor();
          } catch {
            showSetupMsg(t("installFailed"), "warn");
          } finally {
            writing=false;
            btn.disabled = false;
          }
        });
        right.appendChild(btn);
      }

      top.append(name, right);
      const det = document.createElement("p");
      det.className = "check-detail mono";
      det.textContent = item.detail || "";
      li.append(top, det);
      list.appendChild(li);
    });
  }

  $("vps-form").addEventListener("submit", async (ev) => {
    ev.preventDefault();
    const btn = $("btn-save-vps");
    if (writing || btn.disabled || !fields.check()) return;
    const form = ev.currentTarget;
    const protocol = $("vps-proto").value;
    const port = $("vps-port").valueAsNumber;
    const region = $("vps-cc").value.trim().toUpperCase();
    const notice = [protocol.toUpperCase(), t("port")+" "+port, region].filter(Boolean).join(" · ");
    const visit = setupVisit;
    const stillEditing = () => visit === setupVisit && activeView === "setup" && $("drawer-setup").open;
    if (!stillEditing()) return;
    writing = true;
    form.setAttribute("aria-busy", "true");
    const inputs = [...form.querySelectorAll("input, select, button")].filter(field => !field.disabled);
    for (const input of inputs) input.disabled = true;
    btn.textContent = t("checkingFiles");
    showSetupMsg("");
    let submitted = false;
    const controller = new AbortController();
    let timeout = setTimeout(() => controller.abort(), 12000);
    try {
      const tok = await ensureCsrf(controller.signal);
      const headers = { "X-WNK-Token": tok };
      const review = await fetch("/api/setup/plan", {headers, cache:"no-store", signal:controller.signal});
      const plan = await review.json();
      clearTimeout(timeout);
      if (!stillEditing()) return;
      if (!review.ok || plan.ok !== true || !plan.files || !/^[0-9a-f]{64}$/.test(plan.revision)) throw Error("plan");
      const message = notice + "\n\n" + t(plan.files.nodes === "replace" ? "saveNotice" : "createNotice");
      if (!await WardControls.confirmIntent(t("saveNode"), message, plan.files) || !stillEditing()) return;

      submitted = true;
      btn.textContent = t("working");
      timeout = setTimeout(() => controller.abort(), 30000);
      const resp = await fetch("/api/setup/vps", {
        method: "POST", signal: controller.signal,
        headers: { ...headers, "Content-Type": "application/json" },
        body: JSON.stringify({
          revision: plan.revision, protocol, server: $("vps-server").value.trim(), port,
          credential: $("vps-cred").value,
          sni: protocol === "ss" ? "" : $("vps-sni").value.trim(),
          expected_country: region,
        }),
      });
      if (resp.status === 409) {
        showSetupMsg(t("changedFiles"), "warn");
        return;
      }
      if (!resp.ok || (await resp.json()).ok !== true) throw Error("save");
      proof = null;
      previewLoaded = false;
      ++previewRequest;
      previewController?.abort();
      $("preview-code").textContent = "";
      $("preview-code").removeAttribute("aria-busy");
      $("preview-meta").textContent = "";
      $("retry-preview").hidden = true;
      $("btn-copy-preview").disabled = true;
      $("drawer-preview").open = false;
      showSetupMsg(t("savedNode"), "ok");
      fetchDoctor();
      revalidateStatus();
    } catch {
      if (submitted || stillEditing()) showSetupMsg(t(submitted ? "saveFailed" : "planFailed"), "warn");
    } finally {
      clearTimeout(timeout);
      if (submitted) $("vps-cred").value = "";
      writing = false;
      form.removeAttribute("aria-busy");
      for (const input of inputs) input.disabled = false;
      btn.textContent = t("btnSaveVps");
      if (stillEditing()) ($("setup-msg").hidden ? btn : $("setup-msg")).focus({preventScroll:true});
    }
  });

  $("drawer-setup").addEventListener("toggle",ev=>{
    if(ev.target.open) fetchDoctor();
    else ++setupVisit;
  });
  applyLang(lang);
  showView(window.location.hash === "#setup" ? "setup" : devices && window.location.hash === "#fleet" ? "fleet" : "overview");
  if (!inPanel && window.location.hash === "#looks") $("btn-theme").click();
  fetchStatus(false);
})();
