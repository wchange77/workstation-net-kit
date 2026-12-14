// Browser-only interactions. Never touches the network, live node settings or status timers.
const WardControls = (() => {
  "use strict";
  const $ = id => document.getElementById(id);
  const root = document.documentElement;
  const options = {
    layout: ["route", "grid", "ledger", "focus"],
    theme: ["ocean", "atelier", "night", "paper", "iris"],
    avatar: ["cat", "operator", "none"],
  };
  const defaults = {
    route: ["ocean", "cat"], grid: ["atelier", "operator"],
    ledger: ["paper", "none"], focus: ["iris", "cat"],
  };

  function read(name) {
    try { return localStorage.getItem("wnk-" + name); } catch { return null; }
  }
  function write(name, value) {
    try { localStorage.setItem("wnk-" + name, value); return true; } catch { return false; }
  }
  let feedbackTimer;
  function notify(message) {
    const toast = $("feedback");
    clearTimeout(feedbackTimer);
    toast.textContent = message;
    toast.hidden = false;
    feedbackTimer = setTimeout(() => { toast.hidden = true; }, 2800);
  }

  // Arrow keys only act within a group of actual buttons, never in form fields.
  function arrowGroup(group) {
    group.addEventListener("keydown", event => {
      if (event.altKey || event.ctrlKey || event.metaKey || event.shiftKey) return;
      const choices = [...group.querySelectorAll("button:not(:disabled,[hidden])")];
      const i = choices.indexOf(event.target);
      if (i < 0) return;
      const steps = { ArrowRight: i + 1, ArrowLeft: i - 1, Home: 0, End: choices.length - 1 };
      if (!Object.hasOwn(steps, event.key)) return;
      event.preventDefault();
      const next = choices[(steps[event.key] + choices.length) % choices.length];
      if (next !== event.target) {
        next.focus();
        next.click();
      }
    });
  }

  function appearance(t) {
    let before = null;
    const peek = $("peek-look"), motion = $("low-motion");
    const toggle = $("motion-toggle");
    let draft = null, wasStill;
    root.dataset.motion = read("motion") === "still" ? "still" : "auto";
    const stored = {};
    for (const layout of options.layout) {
      const raw = read("look-" + layout)?.split("/");
      if (raw?.length === 2 && options.theme.includes(raw[0]) && options.avatar.includes(raw[1])) {
        stored[layout] = raw;
      }
    }
    const current = () => [root.dataset.layout, root.dataset.theme, root.dataset.avatar];
    function sync() {
      const [layout, theme, avatar] = current();
      const guide = $("cover-guide");
      guide.title = t(avatar === "none" ? "coast" : avatar) + " · " + t("guide");
      guide.setAttribute("aria-label", guide.title);
      const restricted = typeof WardMotion !== "undefined" && WardMotion.limited();
      const still = restricted || root.dataset.motion === "still";
      toggle.hidden = typeof WardMotion === "undefined";
      toggle.disabled = motion.disabled = restricted;
      toggle.title = t(restricted ? "systemMotion" : still ? "playMotion" : "pauseMotion");
      toggle.setAttribute("aria-label", toggle.title);
      toggle.setAttribute("aria-pressed", String(still));
      motion.setAttribute("aria-checked", String(still));
      const pair = stored[layout] || defaults[layout];
      $("preset").value = pair[0] === theme && pair[1] === avatar ? layout : "";
      for (const key of Object.keys(options)) {
        for (const button of $(key + "s").children) {
          const on = button.dataset.choice === root.dataset[key];
          button.setAttribute("aria-pressed", String(on));
          button.tabIndex = on ? 0 : -1;
        }
      }
      const changed = before && before.join() !== current().join();
      peek.disabled = !changed && !draft;
      peek.setAttribute("aria-pressed", String(!!draft));
      peek.textContent = t(draft ? "before" : "peek");
      $("look-status").textContent = (changed ? t("previewing") : t("currentStyle")) + " · " +
        current().map(t).join(" / ");
      $("look-status").dataset.changed = String(Boolean(changed));
      $("reset-look").disabled = defaults[layout].join() === [theme, avatar].join();
    }
    function apply([layout, theme, avatar]) {
      Object.assign(root.dataset, {layout, theme, avatar});
      sync();
    }
    function compare(pressed) {
      if (!before || !!draft === pressed || (pressed && peek.disabled)) return;
      const next = pressed ? before : draft;
      draft = pressed ? current() : null;
      root.dataset.peeking = String(pressed);
      apply(next);
    }
    peek.onpointerdown = event => {
      if (event.button !== 0 || !event.isPrimary) return;
      peek.setPointerCapture(event.pointerId);
      compare(true);
    };
    peek.onkeydown = event => {
      if (event.key !== " " && event.key !== "Enter") return;
      event.preventDefault();
      if (!event.repeat) compare(true);
    };
    peek.onkeyup = event => {
      if (event.key === " " || event.key === "Enter") compare(false);
    };
    for (const name of ["pointerup","pointercancel","lostpointercapture","blur"]) {
      peek.addEventListener(name, () => compare(false));
    }
    window.addEventListener("blur", () => compare(false));
    document.addEventListener("visibilitychange", () => { if (document.hidden) compare(false); });
    motion.onclick = () => {
      root.dataset.motion = root.dataset.motion === "still" ? "auto" : "still";
      if (!before) write("motion", root.dataset.motion);
      sync();
    };
    toggle.onclick = motion.onclick;
    for (const [key, values] of Object.entries(options)) {
      const group = $(key + "s");
      for (const name of values) {
        const btn = document.createElement("button");
        btn.type = "button";
        btn.dataset.choice = name;
        if (key==="avatar") {
          const print=document.createElement("span"), caption=document.createElement("span");
          print.className="actor-print";
          print.setAttribute("aria-hidden","true");
          caption.dataset.i18n=name;
          btn.append(print,caption);
        } else btn.dataset.i18n = name;
        btn.addEventListener("click", () => {
          root.dataset[key] = name;
          sync();
        });
        group.append(btn);
      }
      arrowGroup(group);
    }

    const layout = WardState.preference("layout", read("layout"));
    const legacy = ["theme","avatar"].map(key => WardState.preference(key, read(key)));
    // The in-window view inherits the desktop companion. No second theme
    // profile, onboarding step, or localStorage writes to a user's browser.
    const paired = [
      ["route","ocean","cat"], ["route","night","cat"], ["grid","atelier","operator"],
      ["ledger","paper","none"], ["focus","iris","cat"]
    ];
    apply(root.dataset.panel === "inside" ? paired[Number(root.dataset.role)] : [layout, ...(stored[layout] || legacy)]);
    if (typeof WardMotion !== "undefined") WardMotion.watch(sync);
    function open() {
      before = current();
      wasStill = root.dataset.motion;
      root.dataset.looks = "open";
      $("looks").hidden = false;
      $("btn-theme").setAttribute("aria-expanded","true");
      sync();
      $("preset").focus();
    }
    function close(commit = false) {
      if (!before) return;
      compare(false);
      const [layout, theme, avatar] = current();
      if (commit && (current().join() !== before.join() || wasStill !== root.dataset.motion)) {
        stored[layout] = [theme, avatar];
        const durable = write("look-" + layout, theme + "/" + avatar) && write("layout",layout)
          && write("motion", root.dataset.motion);
        // Embedded previews are intentionally sandboxed; the outer gallery owns persistence.
        notify(t(window !== window.parent ? "previewApplied" : durable ? "lookSaved" : "temporaryLook"));
      } else {
        root.dataset.motion = wasStill;
        apply(before);
      }
      const returnFocus = $("looks").contains(document.activeElement) || document.activeElement===document.body;
      before = null;
      $("looks").hidden = true;
      root.dataset.looks = "closed";
      $("btn-theme").setAttribute("aria-expanded","false");
      if(returnFocus)$("btn-theme").focus();
    }
    $("btn-theme").addEventListener("click", () => before ? close() : open());
    $("preset").addEventListener("change", () => {
      const name = $("preset").value;
      if (options.layout.includes(name)) apply([name, ...(stored[name] || defaults[name])]);
    });
    $("cancel-look").addEventListener("click", () => close());
    $("done-look").addEventListener("click", () => close(true));
    $("reset-look").addEventListener("click", () => {
      const name = root.dataset.layout;
      apply([name, ...defaults[name]]);
    });
    document.addEventListener("keydown", event => {
      if (event.key === "Escape" && before && !document.querySelector("dialog[open]")) close();
    });
    return {close, sync};
  }

  function copy(button, source, t) {
    const btn = $(button), node = $(source);
    const status = document.createElement("p");
    status.setAttribute("role", "status");
    status.className = "copy-status";
    status.hidden = true;
    node.before(status);
    let timeout;
    function respond(message) {
      clearTimeout(timeout);
      status.textContent = message;
      status.hidden = false;
      timeout = setTimeout(() => { status.hidden = true; }, 2600);
    }
    btn.addEventListener("click", async () => {
      const content = node.textContent;
      if (!content || btn.disabled || btn.getAttribute("aria-busy") === "true") return;
      btn.setAttribute("aria-busy", "true");
      try {
        await navigator.clipboard.writeText(content);
        if (content === node.textContent) respond(t("copied"));
      } catch {
        if (content !== node.textContent || !node.getClientRects().length) return;
        node.focus();
        const range = document.createRange();
        range.selectNodeContents(node);
        const selection = window.getSelection();
        selection.removeAllRanges();
        selection.addRange(range);
        respond(t("copyManually"));
      } finally {
        btn.removeAttribute("aria-busy");
      }
    });
  }

  function checkList(t) {
    const list = $("hygiene-list");
    const filter = $("filter-checks"), expand = $("expand-checks");
    let onlyIssues = false;
    function sync() {
      const rows = [...list.children];
      $("check-tools").hidden = !rows.length;
      const findings = rows.filter(row => row.dataset.result !== "ok").length;
      for (const row of rows) row.hidden = onlyIssues && row.dataset.result === "ok";
      const visible = rows.filter(row => !row.hidden);
      $("no-findings").hidden = !rows.length || !onlyIssues || !!visible.length;
      filter.setAttribute("aria-pressed", String(onlyIssues));
      filter.textContent = onlyIssues ? t("allChecks") : t("onlyFindings") + " · " + findings;
      expand.disabled = !visible.length;
      expand.textContent = t(visible.length && visible.every(row => row.firstElementChild.open) ?
        "collapse" : "expand");
    }
    filter.onclick = () => { onlyIssues = !onlyIssues; sync(); };
    expand.onclick = () => {
      const visible = [...list.querySelectorAll("li:not([hidden]) details")];
      const open = visible.some(item => !item.open);
      for (const item of visible) item.open = open;
      sync();
    };
    list.addEventListener("toggle", sync, true);
    function reveal(key) {
      onlyIssues = false;
      sync();
      const row = [...list.children].find(item => item.dataset.evidence === key)?.firstElementChild;
      const section = $("drawer-matrix");
      section.open = true;
      if (row) row.open = true;
      const heading = (row || section).querySelector("summary");
      heading.focus({preventScroll:true});
      heading.scrollIntoView({block:"center"});
    }
    return {sync, reveal};
  }
  const intent = $("intent");
  // Resolve the specific interaction before another one can reopen this dialog.
  // A queued native "close" event may otherwise arrive after a second request.
  let pendingIntent;
  function settleIntent(accepted) {
    if (!pendingIntent) return;
    const resolve = pendingIntent;
    pendingIntent = null;
    if (intent.open) intent.close();
    resolve(accepted);
  }
  $("cancel-intent")?.addEventListener("click", () => settleIntent(false));
  $("accept-intent")?.addEventListener("click", () => settleIntent(true));
  intent?.addEventListener("cancel", ev => {
    ev.preventDefault();
    settleIntent(false);
  });
  // Native dismissal removes "open" even when cancel is skipped or the
  // queued close event waits for a frame in a background tab.
  if (intent) new MutationObserver(() => {
    if (!intent.open) settleIntent(false);
  }).observe(intent, {attributeFilter:["open"]});
  function confirmIntent(title, message, files = null) {
    if (!intent || pendingIntent || intent.open) return false;
    const list = $("intent-files");
    list.replaceChildren();
    list.hidden = !files;
    if (files) {
      const en = document.documentElement.lang === "en";
      const labels = [
        ["machine", "update", "工作站设置", "Workstation", "更新", "Update"],
        ["nodes", "replace", "本机节点", "Local nodes", "整份替换", "Replace all"],
        ["rendered", "regenerate", "配置预览", "Preview", "重新生成", "Rebuild"],
      ];
      for (const [key, existing, name, english, update, action] of labels) {
        const create = files[key] === "create";
        if (!create && files[key] !== existing) throw Error("invalid file plan");
        const dt = document.createElement("dt"), dd = document.createElement("dd");
        dt.textContent = en ? english : name;
        dd.dataset.action = files[key];
        dd.textContent = create ? (en ? "New file" : "新建") : (en ? "Existing → " + action : "已有 → " + update);
        list.append(dt, dd);
      }
    }
    $("intent-title").textContent = title;
    $("intent-message").textContent = message;
    $("accept-intent").textContent = title;
    intent.showModal();
    intent.scrollTop = 0;
    return new Promise(resolve => { pendingIntent = resolve; });
  }

  function readings(t, showView, checks) {
    const dialog = $("reading");
    const meanings = {
      proxy: "proxyHelp", egress: "egressHelp", router: "routerHelp",
      tailscale: "tsHelp", fuse: "fuseHelp", live: "liveHelp",
    };
    const hasEvidence = key => key !== "fuse" && key !== "live" && $("hygiene-list").children.length > 0;
    const toggle = $("focus-toggle"), guide = $("cover-guide");
    const expanded = () => toggle.getAttribute("aria-expanded") === "true";
    toggle.onclick = () => toggle.setAttribute("aria-expanded", String(!expanded()));
    $("view-overview").addEventListener("keydown", event => {
      if (event.key !== "Escape" || root.dataset.looks==="open" || root.dataset.layout !== "focus" || !expanded()) return;
      toggle.setAttribute("aria-expanded", "false");
      toggle.focus();
    });

    let metric;
    function refresh() {
      const kind = $("ward-widget").dataset.verdict;
      $("reading-portrait").hidden = !!metric;
      if (metric) {
        const key = metric.dataset.metric;
        $("reading-title").textContent = metric.querySelector("[data-i18n]").textContent;
        $("reading-message").textContent = t(meanings[key]);
        $("reading-current").textContent = $("val-" + key).textContent;
        $("reading-time").textContent = $("poll-meta").textContent;
        $("jump-reading").textContent = t(hasEvidence(key) ? "seeEvidence" : "report");
      } else {
        const help = {local:"guideLocal",live:"guideLive",warning:"guideWarning",blocked:"guideBlocked",setup:"guideSetup"};
        $("reading-title").textContent = guide.title;
        $("reading-current").textContent = $("ward-title").textContent;
        $("reading-message").textContent = help[kind] ? t(help[kind]) : $("ward-dialogue").textContent;
        $("reading-time").textContent = $("fuse-banner").hidden ? $("poll-meta").textContent : $("fuse-banner").textContent;
        $("jump-reading").textContent = $("more-label").textContent;
      }
    }
    function open(button) {
      metric = button;
      refresh();
      dialog.showModal();
    }
    guide.onclick = () => open(null);
    for (const btn of document.querySelectorAll(".metric-action")) btn.onclick = () => open(btn);
    $("close-reading").onclick = () => dialog.close();
    $("jump-reading").onclick = () => {
      dialog.close();
      if (!metric) return $("btn-more").click();
      const key = metric.dataset.metric;
      showView("inspect");
      if (hasEvidence(key)) checks.reveal(key);
      else {
        $("support").open = true;
        $("support").querySelector("summary").focus();
      }
    };
    return () => { if (dialog.open) refresh(); };
  }

  function nodeFields(t) {
    const form = $("vps-form");
    const protocol = $("vps-proto");
    const inputs = [...form.querySelectorAll("input")];
    const secret = $("vps-cred");
    const host = value => !!value && !/[\s/?#@\\]/.test(value);
    function reason(input) {
      const value = input.value.trim();
      switch (input.id) {
        case "vps-server": return !host(value) && "invalidHost";
        case "vps-sni": return value && !host(value) && "invalidHost";
        case "vps-port": return (!Number.isInteger(input.valueAsNumber) || input.valueAsNumber<1 ||
          input.valueAsNumber>65535 || !input.validity.valid) && "invalidPort";
        case "vps-cc": return value && !/^[a-z]{2}$/i.test(value) && "invalidRegion";
        case "vps-cred": return !value && "requiredCredential";
      }
    }
    function validate(input) {
      const error = !(input.id === "vps-sni" && protocol.value === "ss") && reason(input);
      const message = $(input.id + "-error");
      if (error) {
        message.textContent = t(error);
        message.hidden = false;
        input.setAttribute("aria-invalid", "true");
      } else {
        input.removeAttribute("aria-invalid");
        message.hidden = true;
      }
      return !error;
    }
    for (const input of inputs) {
      const message = document.createElement("small");
      message.className = "field-error";
      message.id = input.id + "-error";
      message.hidden = true;
      input.setAttribute("aria-describedby", message.id);
      input.after(message);
      input.addEventListener("input", () => {
        if (input.hasAttribute("aria-invalid")) validate(input);
      });
      input.addEventListener("blur", () => { if (input.value) validate(input); });
    }
    $("vps-cc").addEventListener("change", event => {
      event.target.value = event.target.value.trim().toUpperCase();
    });
    function sync() {
      $("sni-field").hidden = protocol.value === "ss";
      secret.closest("label").querySelector("span").textContent = protocol.value === "vless" ? "UUID" : t("password");
      for (const input of inputs) if (input.hasAttribute("aria-invalid")) validate(input);
    }
    protocol.onchange = sync;
    function check() {
      const invalid = inputs.filter(input => !validate(input));
      invalid[0]?.focus();
      return !invalid.length;
    }
    return {sync, check};
  }

  return {read, write, notify, confirmIntent, arrowGroup, appearance, copy, checkList, readings, nodeFields};
})();
