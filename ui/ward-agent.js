// Local conversational setup agent disguised as a warm Cindy-style chat assistant.
// 100% deterministic local state machine + loopback APIs; zero external LLM calls.
const WardAgent = (() => {
  "use strict";

  const $ = (id) => document.getElementById(id);
  const URI_DETECT = /(?:hysteria2|hy2|vless|ss|trojan):\/\/\S+/i;
  const REGIONS = ["US", "JP", "SG", "HK", "GB", "DE", "TW", "KR"];
  const RD_LABELS = {
    zh: { sunlogin: "向日葵", todesk: "ToDesk", rustdesk: "RustDesk", none: "不开启远控白名单" },
    en: { sunlogin: "Sunlogin", todesk: "ToDesk", rustdesk: "RustDesk", none: "No remote-desktop bypass" },
  };
  const ISSUE_ZH = {
    "mihomo-config-missing": "还没生成或部署 mihomo 配置文件",
    "proxy-down": "本地分流服务（mihomo）还没启动",
    "controller-unreachable": "本地分流控制器暂时没响应",
    "egress-unpinned": "当前主出口线路偏离了固定分组",
    "egress-dead": "主出口分组里暂时没有可用节点",
    "mihomo-tun-enabled": "开启了全局 TUN（建议关闭，避免远控和局域网断连）",
    "mihomo-ipv6-enabled": "未关闭 IPv6（可能导致地址泄漏）",
    "quic-not-blocked": "缺少 UDP 443 (QUIC) 拦截规则",
    "stun-not-blocked": "缺少 STUN 拦截规则",
    "remote-bypass-missing": "缺少远程桌面直连白名单",
    "per-app-router-inactive": "按应用分流工具未运行（单机可改用系统代理模式）",
    "tailscale-exit-loop": "Tailscale 出口节点已开启，与本地分流冲突",
  };
  const ISSUE_EN = {
    "mihomo-config-missing": "mihomo config file is not deployed yet",
    "proxy-down": "Local mihomo service is not running yet",
    "controller-unreachable": "Local mihomo controller is not responding",
    "egress-unpinned": "Pinned egress group drifted from target",
    "egress-dead": "No alive nodes in the pinned egress group",
    "mihomo-tun-enabled": "Global TUN is enabled (disable to keep LAN & remote desktop direct)",
    "mihomo-ipv6-enabled": "IPv6 is enabled (may leak local IPv6 address)",
    "quic-not-blocked": "UDP 443 (QUIC) reject rule is missing",
    "stun-not-blocked": "STUN reject rule is missing",
    "remote-bypass-missing": "Remote desktop direct bypass domains are missing",
    "per-app-router-inactive": "Per-app router is inactive (switch to system-proxy if standalone)",
    "tailscale-exit-loop": "Tailscale Exit Node is active and conflicts with local split proxy",
  };

  function isEn() {
    return document.documentElement.dataset.lang === "en";
  }

  function L(zh, en) {
    return isEn() ? en : zh;
  }

  function osLabel(p) {
    if (p === "darwin") return "macOS";
    if (p === "windows") return "Windows";
    if (p === "linux") return "Linux";
    return p || "Desktop";
  }

  function looksSensitive(text) {
    const t = text.trim();
    if (!t) return false;
    if (URI_DETECT.test(t)) return true;
    if (/^\s*proxies\s*:/m.test(t) || /^\s*-\s*name\s*:/m.test(t)) return true;
    if (/(?:password|uuid|密码|口令|凭据|secret|pbk)\s*[:：=]?\s*\S+/i.test(t)) return true;
    if (/^[A-Za-z0-9+/=_-]{32,}$/.test(t) && !/\s/.test(t)) return true;
    return false;
  }

  function attach(hooks) {
    const shell = $("agent-setup");
    if (!shell) return { enter() {}, syncLang() {} };

    const stream = $("agent-stream");
    const input = $("agent-input");
    const sendBtn = $("agent-send");
    const resetBtn = $("agent-reset");
    const manualBtn = $("agent-toggle-manual");
    const rail = $("agent-rail");

    let env = null;
    let initialized = false;
    let busy = false;
    let activeStep = "";
    let errorStep = "";
    let state = {
      stage: "intro", // intro | ask_rd | ask_node | ready_core | ready_deploy | ready_apply | fuse_armed | done
      profile: "simple",
      remoteDesktop: "none",
      expectedCountry: "US",
      pendingNodeLines: [],
      pendingParsed: null,
      confirmHandle: "",
      fuseDeadline: 0,
      fuseTimer: null,
    };

    function setBusy(next, step = "") {
      busy = next;
      activeStep = next ? step : "";
      if (next) errorStep = "";
      sendBtn.disabled = next;
      sendBtn.dataset.busy = String(next);
      input.disabled = next;
      renderRail();
    }

    function scrollBottom() {
      requestAnimationFrame(() => {
        stream.scrollTop = stream.scrollHeight;
      });
    }

    function clearFuseTimer() {
      if (state.fuseTimer) {
        clearInterval(state.fuseTimer);
        state.fuseTimer = null;
      }
    }

    function renderRail() {
      const steps = [
        { id: "inspect", zh: "体检", en: "Check", done: !!env },
        { id: "nodes", zh: "节点", en: "Nodes", done: !!(env && env.configured && env.vps && env.vps.ready) },
        { id: "core", zh: "核心", en: "Core", done: !!(env && env.mihomo && env.mihomo.installed) },
        { id: "deploy", zh: "启动", en: "Start", done: !!(env && env.mihomo && env.mihomo.listening) },
        {
          id: "activate",
          zh: "生效",
          en: "Live",
          done: !!(env && env.verify && env.verify.ok && (!env.can_apply_os_proxy || (env.fuse && env.fuse.status === "confirmed"))),
        },
      ];
      rail.replaceChildren(...steps.map((s) => {
        const el = document.createElement("span");
        el.className = "agent-step";
        el.dataset.step = s.id;
        let st = "pending";
        if (errorStep === s.id) st = "error";
        else if (activeStep === s.id) st = "active";
        else if (s.done) st = "done";
        el.dataset.state = st;
        const dot = document.createElement("span");
        dot.className = "agent-step-dot";
        dot.setAttribute("aria-hidden", "true");
        const lbl = document.createElement("span");
        lbl.className = "agent-step-label";
        lbl.textContent = L(s.zh, s.en);
        el.append(dot, lbl);
        return el;
      }));
    }

    function syncStaticCopy() {
      $("agent-name").textContent = L("巡线助手", "Setup Assistant");
      $("agent-badge").textContent = L("本地引擎 · 无需 API", "Local · No API");
      resetBtn.textContent = L("重来", "Restart");
      manualBtn.textContent = L("高级表单", "Manual form");
      input.placeholder = L(
        "粘贴节点链接（hy2/vless/ss/trojan）、配置文本，或直接告诉我你想做什么…",
        "Paste a node link (hy2/vless/ss/trojan), Clash YAML, or tell me what you need…"
      );
      sendBtn.setAttribute("aria-label", L("发送消息", "Send message"));
      $("agent-foot-left").textContent = L("凭据仅保存在本机 0600 文件，绝不上传。", "Credentials stay local (0600) and never leave this device.");
      renderRail();
    }

    function removeOldActionChips() {
      stream.querySelectorAll(".agent-chips").forEach((el) => el.remove());
    }

    function addUserBubble(displayText) {
      removeOldActionChips();
      const wrap = document.createElement("div");
      wrap.className = "agent-msg is-user";
      const bubble = document.createElement("div");
      bubble.className = "agent-bubble";
      bubble.textContent = displayText;
      wrap.appendChild(bubble);
      stream.appendChild(wrap);
      scrollBottom();
    }

    function addBotMessage(paragraphs, opts = {}) {
      removeOldActionChips();
      const wrap = document.createElement("div");
      wrap.className = "agent-msg is-bot";
      const lines = Array.isArray(paragraphs) ? paragraphs : [paragraphs];
      for (const line of lines) {
        if (!line) continue;
        const p = document.createElement("p");
        p.textContent = line;
        wrap.appendChild(p);
      }
      if (opts.tags && opts.tags.length) {
        const list = document.createElement("div");
        list.className = "agent-meta-list";
        for (const tag of opts.tags) {
          const sp = document.createElement("span");
          sp.className = "agent-meta-tag";
          if (tag.tone) sp.dataset.tone = tag.tone;
          sp.textContent = tag.text;
          list.appendChild(sp);
        }
        wrap.appendChild(list);
      }
      if (opts.card) {
        wrap.appendChild(opts.card);
      }
      if (opts.chips && opts.chips.length) {
        const box = document.createElement("div");
        box.className = "agent-chips";
        for (const chip of opts.chips) {
          const btn = document.createElement("button");
          btn.type = "button";
          btn.className = "agent-chip" + (chip.primary ? " is-primary" : "");
          btn.textContent = chip.label;
          btn.addEventListener("click", () => {
            if (busy) return;
            if (chip.onClick) chip.onClick();
            else handleUserTurn(chip.value || chip.label, { echo: chip.label });
          });
          box.appendChild(btn);
        }
        wrap.appendChild(box);
      }
      stream.appendChild(wrap);
      scrollBottom();
      return wrap;
    }

    function buildCard({ title, body, facts = [], tone = "", icon = "!", actions = [] }) {
      const card = document.createElement("div");
      card.className = "agent-card";
      if (tone) card.dataset.tone = tone;
      const head = document.createElement("div");
      head.className = "agent-card-head";
      const dot = document.createElement("span");
      dot.className = "agent-card-dot";
      dot.setAttribute("aria-hidden", "true");
      dot.textContent = icon;
      const h = document.createElement("span");
      h.textContent = title;
      head.append(dot, h);
      card.appendChild(head);

      if (body) {
        const b = document.createElement("p");
        b.className = "agent-card-body";
        b.textContent = body;
        card.appendChild(b);
      }
      if (facts.length) {
        const fg = document.createElement("div");
        fg.className = "agent-card-facts";
        for (const f of facts) {
          const sp = document.createElement("span");
          sp.className = "agent-fact";
          sp.textContent = f;
          fg.appendChild(sp);
        }
        card.appendChild(fg);
      }
      if (actions.length) {
        const act = document.createElement("div");
        act.className = "agent-card-actions";
        for (const a of actions) {
          const btn = document.createElement("button");
          btn.type = "button";
          btn.className = a.primary ? "agent-btn-cta" : "agent-btn-secondary";
          if (a.tone) btn.dataset.tone = a.tone;
          btn.textContent = a.label;
          btn.addEventListener("click", () => {
            if (busy) return;
            a.onClick(btn, card);
          });
          act.appendChild(btn);
        }
        card.appendChild(act);
      }
      return card;
    }

    async function apiInspect() {
      const r = await fetch("/api/agent/inspect", { cache: "no-store" });
      const data = await r.json();
      if (!r.ok || !data.ok) throw Error("inspect");
      env = data;
      state.remoteDesktop = data.remote_desktop?.current || "none";
      state.expectedCountry = data.expected_country || "US";
      renderRail();
      return data;
    }

    async function apiPost(path, body) {
      const tok = await hooks.ensureCsrf();
      const r = await fetch(path, {
        method: "POST",
        headers: { "Content-Type": "application/json", "X-WNK-Token": tok },
        body: JSON.stringify(body),
      });
      const data = await r.json().catch(() => ({ ok: false }));
      return { status: r.status, ok: r.ok, data };
    }

    function envSummaryTags(d) {
      const tags = [{ text: `${osLabel(d.platform)} · ${d.arch}` }];
      tags.push({
        text: d.mihomo.installed
          ? (d.mihomo.listening ? L(`分流运行中 :${d.mihomo.port}`, `mihomo up :${d.mihomo.port}`) : L("已装 mihomo（未启动）", "mihomo installed (stopped)"))
          : L("未装 mihomo 核心", "mihomo missing"),
        tone: d.mihomo.listening ? "ok" : "warn",
      });
      tags.push({
        text: d.vps.ready
          ? L(`已有 ${d.vps.node_count} 个本机节点`, `${d.vps.node_count} local node(s)`)
          : L("尚未填节点", "No nodes yet"),
        tone: d.vps.ready ? "ok" : "warn",
      });
      if (d.remote_desktop?.detected?.length) {
        const names = d.remote_desktop.detected.map((k) => RD_LABELS[isEn() ? "en" : "zh"][k] || k).join(" / ");
        tags.push({ text: L(`检测到远控：${names}`, `Remote desktop: ${names}`) });
      }
      if (d.import_candidates?.length) {
        tags.push({
          text: L(`发现 ${d.import_candidates.length} 份可导入配置`, `${d.import_candidates.length} importable config(s)`),
          tone: "ok",
        });
      }
      return tags;
    }

    async function startGreeting(fresh = false) {
      if (fresh || !stream.children.length) {
        clearFuseTimer();
        stream.replaceChildren();
        state.pendingNodeLines = [];
        state.pendingParsed = null;
        state.confirmHandle = "";
        const loading = document.createElement("div");
        loading.className = "agent-msg is-bot agent-loading";
        const lp = document.createElement("p");
        lp.textContent = L("正在本机体检环境与配置…", "Scanning local environment…");
        loading.appendChild(lp);
        stream.appendChild(loading);
      }
      setBusy(true, "inspect");
      try {
        const d = await apiInspect();
        stream.querySelectorAll(".agent-loading").forEach((el) => el.remove());
        setBusy(false);

        if (d.fuse && d.fuse.status === "armed") {
          showArmedFuseCard(d.fuse.remaining_sec || 30);
          return;
        }

        if (d.configured && d.vps.ready && d.verify && d.verify.ok) {
          state.stage = "done";
          const chips = [
            { label: L("验证真实出口", "Test live exit"), primary: true, onClick: () => runLiveVerify() },
            { label: L("更换节点链接", "Change node"), onClick: () => promptForNode() },
            { label: L("设置远控直连", "Remote desktop bypass"), onClick: () => promptRemoteDesktop(false) },
          ];
          if (d.can_apply_os_proxy && (!d.fuse || d.fuse.status !== "confirmed")) {
            chips.unshift({ label: L("开启系统代理（60s保护）", "Enable proxy (60s fuse)"), primary: true, onClick: () => offerSystemProxyApply() });
          } else if (d.fuse && d.fuse.status === "confirmed") {
            chips.push({ label: L("恢复默认系统代理", "Rollback proxy"), onClick: () => offerRollback() });
          }
          addBotMessage(
            [
              L(
                "你好！这台电脑的基础分流已经配好而且体检全绿啦。你想换节点、测一下真实出口，还是调整远控防断连？直接点下面或者跟我说就行。",
                "Hi! This machine is already configured and local checks are green. Pick an action below or tell me what you'd like to adjust."
              ),
            ],
            { tags: envSummaryTags(d), chips }
          );
          return;
        }

        if (d.configured && d.vps.ready && d.verify && !d.verify.ok) {
          diagnoseAndGuide(d);
          return;
        }

        // Fresh / unconfigured machine greeting!
        state.stage = "intro";
        const introLines = [
          L(
            `你好！我是巡线助手，全程在你的 ${osLabel(d.platform)} 本地运行（不调外部 AI、不用敲命令）。我刚帮你做了个静音体检，只要 2~3 步就能无痛配好：`,
            `Hi! I'm your local Setup Assistant on ${osLabel(d.platform)} (100% offline logic, zero terminal needed). I just scanned this device—2–3 quick steps and you're set:`
          ),
        ];
        const chips = [];
        if (d.import_candidates && d.import_candidates.length) {
          const first = d.import_candidates[0];
          introLines.push(
            L(
              `发现你电脑里已经有现成的 ${first.label} 配置（${first.node_count} 个节点），可以直接一键脱敏导入，省得重填节点！`,
              `I spotted an existing ${first.label} config (${first.node_count} nodes)—you can import it in one click!`
            )
          );
          chips.push({
            label: L(`一键导入已有 ${first.label}（${first.node_count} 节点）`, `Import ${first.label} (${first.node_count} nodes)`),
            primary: true,
            onClick: () => offerImportCandidate(first),
          });
        }
        chips.push({
          label: L("单机快速上手（推荐）", "Simple standalone setup (Recommended)"),
          primary: chips.length === 0,
          onClick: () => selectProfile("simple"),
        });
        chips.push({
          label: L("多机协作 + 远控防断连", "Multi-device + remote desktop guard"),
          onClick: () => selectProfile("full"),
        });
        chips.push({
          label: L("我直接粘贴节点链接", "Paste my node link directly"),
          onClick: () => promptForNode(),
        });
        addBotMessage(introLines, { tags: envSummaryTags(d), chips });
      } catch {
        stream.querySelectorAll(".agent-loading").forEach((el) => el.remove());
        setBusy(false);
        errorStep = "inspect";
        renderRail();
        addBotMessage(
          L("本机体检暂时没响应，你可以点下面重试，或者展开下方的「本机环境与节点」手工操作。", "Local scan is unavailable right now. Retry below or use the manual form underneath."),
          { chips: [{ label: L("重新体检", "Retry scan"), primary: true, onClick: () => startGreeting(true) }] }
        );
      }
    }

    function selectProfile(kind) {
      state.profile = kind;
      addUserBubble(kind === "simple" ? L("单机快速上手", "Simple standalone setup") : L("多机协作 + 完整防漏", "Multi-device full setup"));
      promptRemoteDesktop(true);
    }

    function promptRemoteDesktop(goNodeNext) {
      state.stage = goNodeNext ? "ask_rd" : "change_rd";
      const detected = env?.remote_desktop?.detected || [];
      const rdDict = RD_LABELS[isEn() ? "en" : "zh"];
      const hint = detected.length
        ? L(
            `我看到你这台电脑装了 ${detected.map((k) => rdDict[k] || k).join(" / ")}。为了开代理后远程控制不掉线，要不要顺手加上它的直连白名单？`,
            `I detected ${detected.map((k) => rdDict[k] || k).join(" / ")} on this device. Add it to the direct bypass list so remote control never drops?`
          )
        : L(
            "平时这台电脑用不用远程控制软件（向日葵 / ToDesk / RustDesk）？选好后我会自动把它们加入直连白名单，绝不断连。",
            "Do you use remote desktop apps (Sunlogin / ToDesk / RustDesk) on this machine? I'll keep them direct so you never get locked out."
          );
      const order = detected.length ? [...detected, "none", "sunlogin", "todesk", "rustdesk"] : ["none", "sunlogin", "todesk", "rustdesk"];
      const uniq = [...new Set(order)];
      const chips = uniq.map((key, idx) => ({
        label: key === "none" ? L("不用远控，直接下一步", "No remote desktop") : L(`用 ${rdDict[key]}（自动放行）`, `Keep ${rdDict[key]} direct`),
        primary: idx === 0,
        onClick: () => pickRemoteDesktop(key, goNodeNext),
      }));
      addBotMessage(hint, { chips });
    }

    async function pickRemoteDesktop(key, goNodeNext) {
      state.remoteDesktop = key;
      const rdDict = RD_LABELS[isEn() ? "en" : "zh"];
      addUserBubble(rdDict[key] || key);
      if (goNodeNext) {
        if (env?.import_candidates?.length && !env?.vps?.ready) {
          const first = env.import_candidates[0];
          addBotMessage(
            L(
              `好嘞！接下来需要你的代理节点。可以直接点下面导入已检测到的 ${first.label}（${first.node_count} 个节点），或者把节点链接直接发在下方输入框里：`,
              `Great! Next I need your proxy node(s). Import your detected ${first.label} (${first.node_count} nodes) below, or paste a node link in the composer:`
            ),
            {
              chips: [
                { label: L(`一键导入 ${first.label}`, `Import ${first.label}`), primary: true, onClick: () => offerImportCandidate(first) },
                { label: L("我自己粘贴节点链接", "Paste a link instead"), onClick: () => promptForNode() },
              ],
            }
          );
          state.stage = "ask_node";
        } else {
          promptForNode();
        }
        return;
      }
      // Updating remote desktop preset on an already configured machine
      offerProfileSaveCard(
        L(`更新远控白名单为：${rdDict[key]}`, `Update remote-desktop bypass to: ${rdDict[key]}`),
        { profile: "keep", remote_desktop: key }
      );
    }

    function promptForNode() {
      state.stage = "ask_node";
      state.pendingNodeLines = [];
      state.pendingParsed = null;
      const chips = [];
      if (env?.import_candidates?.length) {
        const first = env.import_candidates[0];
        chips.push({
          label: L(`导入已有 ${first.label}（${first.node_count} 节点）`, `Import ${first.label} (${first.node_count})`),
          onClick: () => offerImportCandidate(first),
        });
      }
      addBotMessage(
        [
          L(
            "把你的节点直接粘贴发给我就行～ 支持以下任意格式（凭据只在你本机解析，绝不上传）：",
            "Paste your node details right below—any of these formats work locally:"
          ),
          L(
            "• 分享链接：hysteria2://、hy2://、vless://、ss://、trojan://（支持一次贴多条或 Base64 订阅）\n• Clash / mihomo 的 proxies: YAML 片段\n• 或者直接打大白话，比如「地址 xxx.com 端口 443 密码 xxx 日本」",
            "• Share links: hysteria2://, hy2://, vless://, ss://, trojan:// (single, multi-line, or Base64)\n• Clash / mihomo YAML proxies snippet\n• Plain text like: server example.com port 443 password xxx US"
          ),
        ],
        { chips }
      );
      input.focus();
    }

    function offerImportCandidate(cand) {
      const rdDict = RD_LABELS[isEn() ? "en" : "zh"];
      const card = buildCard({
        title: L("确认脱敏导入本机配置", "Confirm local config import"),
        body: L(
          "将把节点与分流规则拆分保存到本机 0600 私有目录，并套用防漏规则模板（原 Clash 文件不会被覆盖）。",
          "Splits your nodes into local 0600 files with anti-leak rules (your original config file stays untouched)."
        ),
        facts: [
          `${cand.label}`,
          L(`${cand.node_count} 个节点`, `${cand.node_count} nodes`),
          `port ${cand.mixed_port}`,
          rdDict[state.remoteDesktop] || state.remoteDesktop,
        ],
        actions: [
          {
            label: L("确认导入并保存", "Import & save"),
            primary: true,
            onClick: () => executeSave({
              profile: env?.configured ? "keep" : state.profile,
              remote_desktop: state.remoteDesktop,
              expected_country: state.expectedCountry,
              import_candidate_id: cand.id,
            }),
          },
          { label: L("改用粘贴链接", "Paste link instead"), onClick: () => promptForNode() },
        ],
      });
      addBotMessage(L("我先给你列一下导入计划，确认后我再写本机文件：", "Here is the local import plan before I write anything:"), { card });
    }

    function offerProfileSaveCard(summaryText, saveBody) {
      const card = buildCard({
        title: L("确认保存本机配置", "Confirm local config update"),
        body: summaryText,
        actions: [
          {
            label: L("确认保存", "Save locally"),
            primary: true,
            onClick: () => executeSave(saveBody),
          },
        ],
      });
      addBotMessage(L("核对没问题点确认，我会原子更新本地文件：", "Confirm below to update your local settings atomically:"), { card });
    }

    function offerNodeSaveCard(parsed, rawText) {
      state.pendingParsed = parsed;
      state.expectedCountry = parsed.expected_country || state.expectedCountry || "US";
      const first = parsed.nodes[0] || {};
      const facts = [
        `${(first.protocol || "node").toUpperCase()}`,
        `${first.host_hint || "***"}:${first.port || 443}`,
        L(`共 ${parsed.node_count} 个节点`, `${parsed.node_count} node(s)`),
        L(`目标地区 ${state.expectedCountry}`, `Region ${state.expectedCountry}`),
      ];
      if (first.has_reality) facts.push("REALITY");
      if (first.network && first.network !== "tcp" && first.network !== "udp") facts.push(first.network.toUpperCase());

      const card = buildCard({
        title: L("已识别节点 · 确认保存到本机", "Node recognized · Confirm local save"),
        body: L(
          "将原子写入本机 0600 私有目录（machine.json、vps-nodes.yaml 与预览配置），密码已自动脱敏，绝不进 Git 或上传网络。",
          "Writes atomically to local 0600 files (machine.json, vps-nodes.yaml, and rendered preview). Credentials stay local only."
        ),
        facts,
        icon: "✓",
        tone: "ok",
        actions: [
          {
            label: L("确认保存到本机", "Save to this device"),
            primary: true,
            onClick: () => executeSave({
              profile: env?.configured ? "keep" : state.profile,
              remote_desktop: state.remoteDesktop,
              expected_country: state.expectedCountry,
              raw_nodes: rawText,
            }),
          },
          {
            label: L("切换出口地区", "Change region"),
            onClick: () => {
              const nextIdx = (REGIONS.indexOf(state.expectedCountry) + 1) % REGIONS.length;
              state.expectedCountry = REGIONS[nextIdx];
              offerNodeSaveCard({ ...parsed, expected_country: state.expectedCountry }, rawText);
            },
          },
        ],
      });
      addBotMessage(
        L(
          `认出来啦！解析到 ${parsed.node_count} 个可用节点（主节点 ${(first.protocol || "").toUpperCase()}，预计出口地区 ${state.expectedCountry}）。点确认我就帮你写好本机防漏配置：`,
          `Got it! Parsed ${parsed.node_count} node(s) (primary ${(first.protocol || "").toUpperCase()}, expected exit ${state.expectedCountry}). Confirm below to write your local config:`
        ),
        { card }
      );
    }

    async function executeSave(savePayload) {
      setBusy(true, "nodes");
      try {
        const tok = await hooks.ensureCsrf();
        const planResp = await fetch("/api/setup/plan", { cache: "no-store", headers: { "X-WNK-Token": tok } });
        const plan = await planResp.json();
        if (!planResp.ok || !plan.ok || !plan.revision) throw Error("plan");

        const { status, ok, data } = await apiPost("/api/agent/save", {
          ...savePayload,
          revision: plan.revision,
        });
        if (status === 409) {
          setBusy(false);
          addBotMessage(L("刚检测到本机文件有变动，点一下重试即可重新核对保存。", "Local files changed during review—click retry to re-check and save."), {
            chips: [{ label: L("重试保存", "Retry save"), primary: true, onClick: () => executeSave(savePayload) }],
          });
          return;
        }
        if (!ok || !data.ok) throw Error("save");

        state.pendingNodeLines = [];
        state.pendingParsed = null;
        hooks.onSaved?.();
        const d = await apiInspect();
        setBusy(false);

        addBotMessage(
          L(
            `已安全保存到本机（${data.node_count} 个节点，0600 仅本机可见），并生成了防漏规则配置！接下来把分流核心跑起来：`,
            `Saved locally (${data.node_count} node(s), 0600 private) and rendered your anti-leak config! Next, let's get the local core running:`
          )
        );
        continueAfterSave(d);
      } catch {
        setBusy(false);
        errorStep = "nodes";
        renderRail();
        addBotMessage(
          L("这次保存没确认成功，请检查节点内容是否完整后重试，或展开下方高级表单核对。", "Could not confirm saving local files. Please check your node details and retry."),
          { chips: [{ label: L("重新粘贴节点", "Re-enter node"), primary: true, onClick: () => promptForNode() }] }
        );
      }
    }

    function continueAfterSave(d) {
      if (!d.mihomo.installed) {
        offerInstallMihomo(d);
        return;
      }
      offerDeployAndStart(d);
    }

    function offerInstallMihomo(d) {
      state.stage = "ready_core";
      const methodNote = d.platform === "darwin" && d.has_brew
        ? L("将通过官方 Homebrew (`brew install mihomo`) 安装本地分流核心。", "Installs official mihomo via Homebrew (`brew install mihomo`).")
        : L(
            "将从 MetaCubeX/mihomo 官方 GitHub Release 下载对应架构核心并放到本机用户目录（无需管理员密码）。",
            "Downloads official MetaCubeX/mihomo for your architecture into your user folder (no admin needed)."
          );
      const card = buildCard({
        title: L("安装本地分流核心 (mihomo)", "Install local proxy core (mihomo)"),
        body: methodNote,
        facts: [`${osLabel(d.platform)} · ${d.arch}`, L("官方源 · 免全局 TUN", "Official release · No TUN")],
        actions: [
          {
            label: L("一键安装 mihomo", "Install mihomo"),
            primary: true,
            onClick: () => executeInstallMihomo(),
          },
          {
            label: L("我已手动装好，重新检查", "I installed it, recheck"),
            onClick: async () => {
              setBusy(true, "core");
              const next = await apiInspect().catch(() => null);
              setBusy(false);
              if (next?.mihomo?.installed) offerDeployAndStart(next);
              else addBotMessage(L("还没检测到 mihomo，确认放好后可以再点重新检查。", "Still cannot find mihomo. Try again once it's in place."), {
                chips: [{ label: L("再检查一次", "Check again"), primary: true, onClick: () => continueAfterSave(env) }],
              });
            },
          },
        ],
      });
      addBotMessage(L("还差本地分流核心 `mihomo`，授权后我直接帮你从官方源装好：", "We just need the local `mihomo` core—approve below and I'll install it from the official release:"), { card });
    }

    async function executeInstallMihomo() {
      setBusy(true, "core");
      try {
        const { ok, data } = await apiPost("/api/agent/install-mihomo", {});
        const d = await apiInspect().catch(() => env);
        setBusy(false);
        if (!ok || !data.ok) {
          errorStep = "core";
          renderRail();
          addBotMessage(
            L(
              "直连下载官方核心暂时没连上（可能是当前网络访问 GitHub 受限）。你可以用浏览器下载 MetaCubeX/mihomo 官方包后，点下面重新检查。",
              "Could not reach GitHub to download mihomo directly. Download the official MetaCubeX/mihomo binary in your browser, then click recheck."
            ),
            {
              chips: [
                { label: L("重试自动安装", "Retry install"), primary: true, onClick: () => executeInstallMihomo() },
                { label: L("我已放好，重新检查", "Recheck now"), onClick: () => startGreeting(false) },
              ],
            }
          );
          return;
        }
        hooks.onSaved?.();
        addBotMessage(L("mihomo 核心已经装好啦！下面自动校验配置并启动本地分流服务：", "mihomo is installed! Next let's validate your config and start the local service:"));
        offerDeployAndStart(d);
      } catch {
        setBusy(false);
        errorStep = "core";
        renderRail();
        addBotMessage(L("安装请求中断了，你可以再试一次。", "Install request was interrupted. Please try again."), {
          chips: [{ label: L("重试安装", "Retry"), primary: true, onClick: () => executeInstallMihomo() }],
        });
      }
    }

    function offerDeployAndStart(d) {
      state.stage = "ready_deploy";
      const card = buildCard({
        title: L("校验并启动本地分流服务", "Validate & start local mihomo"),
        body: L(
          `先运行 \`mihomo -t\` 检验规则语法，确认无误后再原子部署并启动 127.0.0.1:${d.mihomo.port}（不会影响原局域网与远控）。`,
          `Runs \`mihomo -t\` syntax check first, then deploys atomically and starts 127.0.0.1:${d.mihomo.port}.`
        ),
        facts: [`127.0.0.1:${d.mihomo.port}`, L("先校验再部署", "Test before deploy")],
        actions: [
          {
            label: L("校验并启动服务", "Validate & start"),
            primary: true,
            onClick: () => executeDeploy(),
          },
          {
            label: L("稍后再启动", "Later"),
            onClick: () => addBotMessage(L("好，配置已经留在本地了，随时对我说「启动服务」就行。", "Sure—your config is saved locally. Say \"start\" whenever you're ready.")),
          },
        ],
      });
      addBotMessage(L("准备好启动本地分流服务了吗？", "Ready to validate and start the local proxy service?"), { card });
    }

    async function executeDeploy() {
      setBusy(true, "deploy");
      try {
        const { ok, data } = await apiPost("/api/agent/deploy", {});
        const d = await apiInspect().catch(() => env);
        setBusy(false);
        if (!ok || !data.ok) {
          errorStep = "deploy";
          renderRail();
          const why = data.reason === "config_invalid"
            ? L("`mihomo -t` 校验发现节点参数格式有误，没有覆盖原有配置。建议重新粘贴一下正确的节点链接。", "`mihomo -t` rejected the node syntax. Existing config was untouched—please paste a valid node link.")
            : L("本地分流服务暂时没能拉起，请检查端口占用或重新检查节点后再试。", "Could not start the local mihomo service yet. Check port availability or retry.");
          addBotMessage(why, {
            chips: [
              { label: L("重新粘贴节点", "Re-enter node"), primary: true, onClick: () => promptForNode() },
              { label: L("重试启动", "Retry start"), onClick: () => executeDeploy() },
            ],
          });
          return;
        }
        hooks.onSaved?.();
        addBotMessage(
          L(
            `本地分流已经在 127.0.0.1:${data.port} 稳稳跑起来啦！只差最后一步，让浏览器和系统流量安全切过来：`,
            `Local mihomo is live on 127.0.0.1:${data.port}! One last step to route system traffic safely:`
          )
        );
        offerSystemProxyApply(d);
      } catch {
        setBusy(false);
        errorStep = "deploy";
        renderRail();
        addBotMessage(L("启动请求没响应，可以再试一次。", "Start request failed. Please retry."), {
          chips: [{ label: L("重试启动", "Retry"), primary: true, onClick: () => executeDeploy() }],
        });
      }
    }

    function offerSystemProxyApply(d = env) {
      state.stage = "ready_apply";
      if (!d || !d.can_apply_os_proxy) {
        const card = buildCard({
          title: L("Linux 环境变量与浏览器防漏", "Linux shell env & browser hygiene"),
          body: L(
            "Linux 没有统一的全局代理开关，我已经帮你生成好无条件生效的 `proxy-env.sh` 与 Chrome 防漏策略，点下面直接查看并一键复制即可。",
            "Linux does not have a single OS-wide GUI proxy toggle. Review and copy the generated `proxy-env.sh` and Chrome hygiene policy below."
          ),
          tone: "ok",
          icon: "✓",
          actions: [
            { label: L("打开脱敏预览复制", "Open preview to copy"), primary: true, onClick: () => hooks.openPreview?.("shell-env") },
            { label: L("立即实测真实出口", "Test live exit"), onClick: () => runLiveVerify() },
          ],
        });
        addBotMessage(L("Linux 端本地分流已经就绪！", "Local split routing is ready on Linux!"), { card });
        return;
      }

      const rdDict = RD_LABELS[isEn() ? "en" : "zh"];
      const rdLabel = rdDict[d.remote_desktop?.current || state.remoteDesktop] || rdDict.none;
      const card = buildCard({
        title: L("开启系统代理（自带 60 秒保险丝）", "Enable system proxy (60s auto-rollback)"),
        body: L(
          `将把 ${osLabel(d.platform)} 系统代理指向 127.0.0.1:${d.mihomo.port}，强制保留局域网与远控直连（${rdLabel}），并锁定浏览器 WebRTC 防漏。开启后有 60 秒试用确认窗口，超时未点确认会自动恢复原状。`,
          `Points ${osLabel(d.platform)} system proxy to 127.0.0.1:${d.mihomo.port}, preserves LAN & remote desktop bypass (${rdLabel}), and hardens WebRTC. Includes an automatic 60-second rollback fuse.`
        ),
        facts: [`127.0.0.1:${d.mihomo.port}`, L("60 秒自动回滚保护", "60s rollback fuse"), rdLabel],
        actions: [
          {
            label: L("试运行并开启（60s 保护）", "Apply with 60s fuse"),
            primary: true,
            onClick: () => executeApplyProxy(),
          },
          {
            label: L("先不改系统代理，只测出口", "Skip OS proxy, test exit only"),
            onClick: () => runLiveVerify(),
          },
        ],
      });
      addBotMessage(L("最后一步最安全：我先帮你备份当前网络设置，再试运行 60 秒：", "Final step with a safety net—I back up your current network settings before applying:"), { card });
    }

    async function executeApplyProxy() {
      setBusy(true, "activate");
      try {
        const { ok, data } = await apiPost("/api/agent/apply", { fuse_secs: 60 });
        setBusy(false);
        if (!ok || !data.ok) {
          errorStep = "activate";
          renderRail();
          const msg = data.reason === "port_not_listening"
            ? L("检测到本地分流端口还没监听，已阻止切换系统代理（防止断网）。先启动分流服务再试。", "Local proxy port is not listening, so OS proxy change was blocked to keep you online. Start mihomo first.")
            : L("没能开启系统代理（原有网络设置已保持不动）。", "Could not apply system proxy (your previous settings remain untouched).");
          addBotMessage(msg, {
            chips: [
              { label: L("先启动本地服务", "Start local mihomo"), primary: true, onClick: () => executeDeploy() },
              { label: L("重试开启", "Retry apply"), onClick: () => executeApplyProxy() },
            ],
          });
          return;
        }
        if (data.status === "linux_manual") {
          offerSystemProxyApply({ ...env, can_apply_os_proxy: false });
          return;
        }
        state.confirmHandle = data.confirm_handle || "";
        hooks.onSaved?.();
        showArmedFuseCard(data.fuse_secs || 60);
      } catch {
        setBusy(false);
        errorStep = "activate";
        renderRail();
        addBotMessage(L("试运行开启失败，原有网络设置未受影响。", "Apply failed; your previous network settings are untouched."));
      }
    }

    function showArmedFuseCard(seconds) {
      clearFuseTimer();
      state.stage = "fuse_armed";
      state.fuseDeadline = Date.now() + seconds * 1000;
      const timerEl = document.createElement("p");
      timerEl.className = "agent-fuse-timer";
      const updateTimer = () => {
        const left = Math.max(0, Math.ceil((state.fuseDeadline - Date.now()) / 1000));
        timerEl.textContent = left > 0
          ? L(`安全倒计时：剩余 ${left} 秒（未确认将自动恢复原状）`, `Safety timer: ${left}s left (auto-reverts unless confirmed)`)
          : L("倒计时已结束，系统正在自动恢复原设置…", "Timer expired—reverting automatically…");
        if (left <= 0) {
          clearFuseTimer();
          hooks.onSaved?.();
          apiInspect().catch(() => {});
        }
      };
      updateTimer();
      state.fuseTimer = setInterval(updateTimer, 1000);

      const actions = [];
      if (state.confirmHandle) {
        actions.push({
          label: L("网络正常，锁定生效", "Looks good, lock it in"),
          primary: true,
          tone: "ok",
          onClick: () => executeConfirmProxy(),
        });
      }
      actions.push({
        label: L("先实测一下出口", "Test live exit first"),
        onClick: () => runLiveVerify(),
      });
      actions.push({
        label: L("立即恢复原状", "Rollback now"),
        onClick: () => executeRollbackProxy(),
      });

      const card = buildCard({
        title: L("系统代理试运行中 · 等待确认", "System proxy trial active · Confirm"),
        body: L(
          "现在已经切到本地分流口了！你可以顺手点「先实测一下出口」确认地区，一切正常再点绿色按钮锁定生效。",
          "Traffic is now routed through your local split proxy. Run a live exit check if you like, then click the green button to lock it in."
        ),
        actions,
      });
      card.insertBefore(timerEl, card.querySelector(".agent-card-actions"));
      addBotMessage(L("60 秒保险丝已开启，请确认网络正常：", "The 60-second safety fuse is armed—confirm everything works:"), { card });
    }

    async function executeConfirmProxy() {
      if (!state.confirmHandle) return;
      setBusy(true, "activate");
      try {
        const { ok, data } = await apiPost("/api/agent/confirm", { confirm_handle: state.confirmHandle });
        const d = await apiInspect().catch(() => env);
        setBusy(false);
        if (!ok || !data.ok) {
          const msg = data.reason === "blocked"
            ? L("刚检查到本机还有阻断项，为了安全我暂时没有锁定配置。你可以点「立即恢复原状」或先排查问题。", "Blocking issues were detected locally, so I did not lock the change. Roll back or inspect issues first.")
            : L("确认窗口可能已经过期或已自动恢复，已为你刷新最新状态。", "The confirmation window may have expired and reverted. Status refreshed.");
          addBotMessage(msg, {
            chips: [
              { label: L("立即恢复原状", "Rollback now"), onClick: () => executeRollbackProxy() },
              { label: L("帮我排查问题", "Diagnose"), primary: true, onClick: () => diagnoseAndGuide(d) },
            ],
          });
          return;
        }
        clearFuseTimer();
        state.confirmHandle = "";
        state.stage = "done";
        hooks.onSaved?.();
        const card = buildCard({
          title: L("全部配置完成，已锁定生效！", "All set and locked in!"),
          body: L(
            `你的 ${osLabel(d.platform)} 已开启防漏分流（固定出口 ${d.expected_country}，局域网与远控直连，无全局 TUN）。平时合上窗口就行，顶部灵动岛会一直帮你守着线路。`,
            `Your ${osLabel(d.platform)} split proxy is locked in (pinned ${d.expected_country}, LAN/remote desktop direct, no global TUN).`
          ),
          tone: "ok",
          icon: "✓",
          actions: [
            { label: L("验证一次真实出口", "Verify live exit"), primary: true, onClick: () => runLiveVerify() },
            { label: L("去看看总览", "View Overview"), onClick: () => hooks.showView?.("overview") },
          ],
        });
        addBotMessage(L("搞定啦！以后想换节点、加远控放行或者排查断流，随时回来跟我说一句就行。", "Done! Come back anytime to swap nodes, adjust bypasses, or run a health check."), { card });
      } catch {
        setBusy(false);
        addBotMessage(L("确认请求失败，如果超过 60 秒会自动恢复原设置。", "Confirm failed; settings auto-revert after 60 seconds."));
      }
    }

    function offerRollback() {
      const card = buildCard({
        title: L("恢复之前的系统代理设置", "Restore previous system proxy"),
        body: L("将从最近一次备份快照立即还原系统代理和浏览器策略，不会删除你的节点文件。", "Restores system proxy & browser policy from your snapshot immediately without deleting your saved nodes."),
        actions: [
          { label: L("确认恢复原状", "Restore now"), primary: true, onClick: () => executeRollbackProxy() },
        ],
      });
      addBotMessage(L("确定要把系统代理还原回之前的样子吗？", "Restore system proxy back to your previous snapshot?"), { card });
    }

    async function executeRollbackProxy() {
      setBusy(true, "activate");
      try {
        const { ok, data } = await apiPost("/api/agent/rollback", {});
        clearFuseTimer();
        state.confirmHandle = "";
        await apiInspect().catch(() => {});
        setBusy(false);
        hooks.onSaved?.();
        if (ok && data.ok) {
          addBotMessage(L("已经恢复成原来的系统代理设置啦！你的节点文件还安全留在本地，随时可以重新开启。", "Restored your original system proxy settings! Your saved nodes remain intact."), {
            chips: [{ label: L("重新开启试运行", "Apply again"), onClick: () => offerSystemProxyApply() }],
          });
        } else {
          addBotMessage(L("当前没有需要回滚的快照，系统代理已处于原状。", "No active rollback snapshot found—settings are already clean."));
        }
      } catch {
        setBusy(false);
        addBotMessage(L("回滚请求失败，请展开检查依据核对状态。", "Rollback request failed. Please check the Inspect tab."));
      }
    }

    async function runLiveVerify() {
      setBusy(true, "activate");
      try {
        const r = await fetch("/api/status?live=1", { cache: "no-store" });
        const data = await r.json();
        await apiInspect().catch(() => {});
        setBusy(false);
        hooks.onSaved?.();
        const live = data?.report?.live_egress;
        if (live && live.ok && live.fail_closed_ok !== false) {
          const cc = live.country || "?";
          const expected = live.expected_country || state.expectedCountry;
          const matched = !expected || cc === expected;
          const text = matched
            ? L(`实测通过！当前真实出口地区是 ${cc}，防直连断流测试也全部通过，可以放心使用啦。`, `Live check passed! Real exit region is ${cc} and fail-closed probe succeeded.`)
            : L(`测通了，当前真实出口地区是 ${cc}（和你之前设的期望地区 ${expected} 不太一样）。要不要把期望地区改成 ${cc}？`, `Reachable via ${cc}, which differs from your expected region ${expected}. Update expected region to ${cc}?`);
          const chips = matched
            ? [{ label: L("去看看总览", "Go to Overview"), primary: true, onClick: () => hooks.showView?.("overview") }]
            : [{
                label: L(`把期望地区改成 ${cc}`, `Update region to ${cc}`),
                primary: true,
                onClick: () => executeSave({ profile: "keep", expected_country: cc }),
              }];
          addBotMessage(text, { chips });
        } else {
          addBotMessage(
            L("刚才的在线出口实测没走通，通常是节点过期、密码写错或者本地核心没连上上游 VPS。要不要我帮你检查一下？", "The live exit check did not pass—usually due to an expired node, credential mismatch, or unreachable upstream."),
            {
              chips: [
                { label: L("换一个节点试试", "Try another node"), primary: true, onClick: () => promptForNode() },
                { label: L("做一次全面诊断", "Run diagnosis"), onClick: () => diagnoseAndGuide(env) },
              ],
            }
          );
        }
      } catch {
        setBusy(false);
        addBotMessage(L("实测请求超时了，你可以稍后再试。", "Live check timed out. Try again in a moment."));
      }
    }

    function diagnoseAndGuide(d) {
      if (!d) return;
      const dict = isEn() ? ISSUE_EN : ISSUE_ZH;
      const blockers = d.verify?.blocking_codes || [];
      const warns = d.verify?.warning_codes || [];
      if (!blockers.length && !warns.length) {
        addBotMessage(L("刚又全盘体检了一遍，没有发现阻断项，一切正常！", "Re-scanned everything—no blocking issues found!"), {
          tags: envSummaryTags(d),
          chips: [{ label: L("验证真实出口", "Test live exit"), primary: true, onClick: () => runLiveVerify() }],
        });
        return;
      }
      const bullets = [...blockers, ...warns].map((c) => `• ${dict[c] || c}`).join("\n");
      const chips = [];
      if (!d.mihomo.installed) {
        chips.push({ label: L("一键安装 mihomo", "Install mihomo"), primary: true, onClick: () => offerInstallMihomo(d) });
      } else if (blockers.includes("proxy-down") || blockers.includes("mihomo-config-missing") || blockers.includes("controller-unreachable")) {
        chips.push({ label: L("一键校验并启动服务", "Validate & start service"), primary: true, onClick: () => offerDeployAndStart(d) });
      }
      if (warns.includes("per-app-router-inactive")) {
        chips.push({
          label: L("改为系统代理模式（消除提醒）", "Switch to system-proxy mode"),
          onClick: () => offerProfileSaveCard(
            L("将改为单机系统代理模式，不再要求安装 Antify / ProxyBridge。", "Switches to standalone system-proxy mode so per-app router is optional."),
            { profile: "simple" }
          ),
        });
      }
      chips.push({ label: L("更换节点", "Update node"), onClick: () => promptForNode() });
      chips.push({ label: L("看详细检查依据", "Open Inspect"), onClick: () => hooks.showView?.("inspect") });
      addBotMessage(
        [
          L("我帮你定位到这几个需要处理的地方：", "Here is what I found on this machine:"),
          bullets,
        ],
        { tags: envSummaryTags(d), chips }
      );
    }

    async function tryParseNodeMessage(raw) {
      const combined = [...state.pendingNodeLines, raw].join("\n");
      setBusy(true, "nodes");
      try {
        const { ok, data } = await apiPost("/api/agent/parse", { text: combined });
        setBusy(false);
        if (!ok || !data.ok) return false;
        if (data.status === "ok" && data.node_count > 0) {
          state.pendingNodeLines = [];
          offerNodeSaveCard(data, combined);
          return true;
        }
        if (data.status === "incomplete") {
          state.pendingNodeLines.push(raw);
          const dr = data.draft_redacted || {};
          const miss = data.missing || [];
          const ask = miss.includes("credential") && !miss.includes("server")
            ? L(`收到服务器（${dr.host_hint}:${dr.port}）啦！还差密码（或 UUID），直接发给我就行（绝不上传）。`, `Got server (${dr.host_hint}:${dr.port})! Just send the password or UUID next (stays local).`)
            : miss.includes("server") && !miss.includes("credential")
              ? L("收到凭据啦！还差服务器地址（域名或 IP）和端口，发给我就行。", "Got the credential! Now send the server host/IP (and port if not 443).")
              : L("收到一部分节点信息啦，请再补一下服务器地址和密码/UUID。", "Got partial node info—please add the server address and password/UUID.");
          addBotMessage(ask);
          return true;
        }
      } catch {
        setBusy(false);
      }
      return false;
    }

    async function handleUserTurn(rawText, opts = {}) {
      const raw = (rawText || "").trim();
      if (!raw || busy) return;
      const sensitive = looksSensitive(raw);
      const echo = opts.echo || (sensitive
        ? L("已发送节点信息（凭据已自动隐藏）", "Sent node details (credentials masked)")
        : raw);
      addUserBubble(echo);
      input.value = "";
      input.style.height = "";

      const low = raw.toLowerCase();

      // 1. Always try node parser first when message looks like a link, YAML, or we are waiting for node info
      if (sensitive || state.stage === "ask_node" || state.pendingNodeLines.length > 0) {
        const handled = await tryParseNodeMessage(raw);
        if (handled) return;
      }

      // 2. Conversational intent routing (100% local)
      if (/^(重来|重新开始|reset|restart)/i.test(raw)) {
        return startGreeting(true);
      }
      if (/向日葵|sunlogin|oray/.test(low)) {
        return pickRemoteDesktop("sunlogin", state.stage === "ask_rd");
      }
      if (/todesk/.test(low)) {
        return pickRemoteDesktop("todesk", state.stage === "ask_rd");
      }
      if (/rustdesk/.test(low)) {
        return pickRemoteDesktop("rustdesk", state.stage === "ask_rd");
      }
      if (/不用远控|没装远控|没有远控|无远控|no remote/.test(low)) {
        return pickRemoteDesktop("none", state.stage === "ask_rd");
      }
      if (/单机|简单|新手|自己用|simple|standalone/.test(low)) {
        return selectProfile("simple");
      }
      if (/多机|多台|完整|组网|antify|proxybridge|full/.test(low) && !/另一台|配对|加设备/.test(low)) {
        return selectProfile("full");
      }
      if (/导入|clash|verge|已有配置|import/.test(low)) {
        if (env?.import_candidates?.length) return offerImportCandidate(env.import_candidates[0]);
        return addBotMessage(
          L("没在常见目录扫到现成的 Clash/mihomo 配置文件，你也可以直接把 `config.yaml` 里的 `proxies:` 内容粘贴发给我！", "I didn't spot an existing Clash/mihomo file in default locations—feel free to paste its `proxies:` YAML right here!"),
          { chips: [{ label: L("改粘贴节点链接", "Paste a node link"), primary: true, onClick: () => promptForNode() }] }
        );
      }
      if (/回滚|恢复默认|关掉代理|关闭代理|撤回|撤销|rollback|restore/.test(low)) {
        return offerRollback();
      }
      if (/验证|实测|测出口|测一下|测试|verify|test exit/.test(low)) {
        return runLiveVerify();
      }
      if (/安装|装.*mihomo|核心|install/.test(low)) {
        return offerInstallMihomo(env || { platform: "darwin", arch: "arm64", has_brew: false });
      }
      if (/启动|重启|部署|deploy|start/.test(low)) {
        return offerDeployAndStart(env || { mihomo: { port: 7897 } });
      }
      if (/开启代理|系统代理|生效|应用|apply/.test(low)) {
        return offerSystemProxyApply(env);
      }
      if (/检查|诊断|排查|怎么坏|连不上|断了|报错|check|diagnose/.test(low)) {
        setBusy(true, "inspect");
        const d = await apiInspect().catch(() => env);
        setBusy(false);
        return diagnoseAndGuide(d);
      }
      if (/另一台|加设备|配对|多设备|fleet|device/.test(low)) {
        addBotMessage(L("好，我带你切到「设备」页，那里可以生成配对码或添加另一台电脑。", "Opening the Devices tab so you can pair or add another machine."));
        hooks.showView?.("fleet");
        return;
      }
      if (/换节点|改节点|填节点|新节点|node/.test(low)) {
        return promptForNode();
      }
      if (/手动|表单|高级|manual/.test(low)) {
        $("drawer-setup").open = true;
        $("drawer-setup").scrollIntoView({ behavior: "smooth", block: "start" });
        addBotMessage(L("已经帮你滚动到下方的「本机环境与节点」传统表单啦。", "Scrolled down to the classic manual form below."));
        return;
      }

      // Region switch in chat
      const regionMatch = [
        ["JP", /日本|东京|大阪|\bjp\b/i],
        ["US", /美国|美西|美东|洛杉矶|\bus\b/i],
        ["SG", /新加坡|狮城|\bsg\b/i],
        ["HK", /香港|\bhk\b/i],
        ["GB", /英国|伦敦|\b(gb|uk)\b/i],
        ["TW", /台湾|台北|\btw\b/i],
        ["DE", /德国|法兰克福|\bde\b/i],
        ["KR", /韩国|首尔|\bkr\b/i],
      ].find(([, re]) => re.test(raw));
      if (regionMatch && env?.configured) {
        state.expectedCountry = regionMatch[0];
        return offerProfileSaveCard(
          L(`把期望出口地区调整为 ${regionMatch[0]}（不改动节点凭据）。`, `Update expected exit region to ${regionMatch[0]} (keeps existing nodes).`),
          { profile: "keep", expected_country: regionMatch[0] }
        );
      }

      // Last attempt: maybe user typed a bare host or free-form node text outside ask_node stage
      const parsedFallback = await tryParseNodeMessage(raw);
      if (parsedFallback) return;

      // Friendly contextual help reply
      const chips = [
        { label: L("从头一步步带我配", "Guide me step by step"), primary: true, onClick: () => startGreeting(true) },
        { label: L("直接粘贴节点链接", "Paste a node link"), onClick: () => promptForNode() },
        { label: L("帮我检查哪里有问题", "Diagnose this device"), onClick: () => diagnoseAndGuide(env) },
      ];
      addBotMessage(
        L(
          "我就在本机随时待命！直接把节点链接贴给我，或者点下面让我带你一步步完成配置：",
          "I'm right here locally! Paste any node link, or pick one of these quick actions:"
        ),
        { chips }
      );
    }

    sendBtn.addEventListener("click", () => handleUserTurn(input.value));
    input.addEventListener("keydown", (ev) => {
      if (ev.key === "Enter" && !ev.shiftKey && !ev.isComposing) {
        ev.preventDefault();
        handleUserTurn(input.value);
      }
    });
    input.addEventListener("input", () => {
      input.style.height = "auto";
      input.style.height = Math.min(92, Math.max(36, input.scrollHeight)) + "px";
    });
    resetBtn.addEventListener("click", () => {
      if (!busy) startGreeting(true);
    });
    manualBtn.addEventListener("click", () => {
      $("drawer-setup").open = true;
      $("drawer-setup").scrollIntoView({ behavior: "smooth", block: "start" });
    });

    syncStaticCopy();
    return {
      enter() {
        syncStaticCopy();
        if (!initialized) {
          initialized = true;
          startGreeting(false);
        } else {
          apiInspect().catch(() => {});
        }
      },
      syncLang() {
        syncStaticCopy();
      },
    };
  }

  return { attach };
})();
