// Present only the observations in a check. The server, not this view, decides overall health.
const WardEvidence = (() => {
  "use strict";
  const issues = {
    proxy: ["proxy-down", "controller-exposed", "controller-unreachable", "controller-port-mismatch", "mihomo-mode-not-rule"],
    scope: ["mihomo-config-missing", "mihomo-tun-enabled", "mihomo-ipv6-enabled"],
    egress: ["egress-unpinned", "egress-dead", "group-direct-fallback", "proxy-topology-cycle"],
    rules: ["quic-not-blocked", "stun-not-blocked", "google-stun-shadowed", "google-rules-unpinned", "cidr-or-keyword-before-protected"],
    dns: ["mihomo-dns-local-leak", "geoip-cn-missing-no-resolve"],
    desktop: ["remote-bypass-missing"],
    shell: ["shell-proxy-fail-open"],
    router: ["per-app-router-inactive"],
    tailscale: ["tailscale-exit-loop", "tailscale-status-unknown"],
  };
  const issueKey = code => Object.keys(issues).find(key => issues[key].includes(code));
  const empty = list => Array.isArray(list) ? list.length === 0 : null;
  const flag = (value, expected=true) => typeof value === "boolean" ? value === expected : null;
  const check = (...tests) => tests.includes(false) ? "danger" : tests.every(v=>v===true) ? "ok" : "muted";

  function readings(report, lang) {
    const t = (zh,en) => lang === "en" ? en : zh;
    const m = report.mihomo || {}, cfg = report.mihomo_config || {};
    const router = report.per_app_router || {}, ts = report.tailscale || {};
    const count = values => Array.isArray(values) ? values.length : "—";
    const yes = value => value===true ? t("是","Yes") : value===false ? t("否","No") : "—";
    const row = (key, label, state, note, detail) => ({key, label, state, note, detail});
    const proxy = check(flag(m.listening), flag(m.controller_loopback), flag(m.controller_ok),
      m.runtime_mode ? m.runtime_mode==="rule" : null, flag(m.port_owner_ok));
    const egress = m.controller_ok===true ? check(flag(m.pinned_ok),
      Number.isInteger(m.alive_nodes) ? m.alive_nodes>0 : null,
      empty(m.direct_fallback_groups),empty(m.topology_cycles)) : "muted";
    const routing = !router.state || ["not-configured","unchecked"].includes(router.state)
      ? "muted" : router.state==="active" ? "ok" : "warn";
    const exit = ts.installed===true && ts.status_ok===true ? check(flag(ts.exit_active,false)) : "muted";

    return [
      row("proxy", t("本机转发服务","Local forwarding"), proxy,
        t("先核对本机服务和控制器，再检查线路。两者都响应才算就绪。",
          "Check the service and controller before the route. Both must respond."),
        t("监听","Listening")+" "+yes(m.listening)+" · "+t("控制器","Controller")+" "+yes(m.controller_ok)
          +" · "+t("端口匹配","Port matches")+" "+yes(m.port_owner_ok)+" · "+(m.runtime_mode || "—")),
      row("scope",t("全局接管与 IPv6","Device routing and IPv6"),
        check(flag(cfg.tun_enabled,false),flag(cfg.ipv6_disabled)),
        t("检查配置中的全局接管和 IPv6 开关。缺少记录时不能推断开关已关闭。",
          "Checks the configured switches. A missing reading does not mean the switch is off."),
        "TUN "+t("已启用","enabled")+" "+yes(cfg.tun_enabled)+" · IPv6 "+t("已关闭","off")+" "+yes(cfg.ipv6_disabled)),
      row("egress",t("固定出口与备用路径","Pinned exit and fallback"),egress,
        t("核对所选线路和可用节点。这里只看本机报告，不代表已测得出口地区。",
          "Checks the selected route and available nodes, not the observed exit region."),
        t("可用节点","Available")+" "+(m.alive_nodes ?? "—")+" · "+t("直接回退","Direct fallback")+" "+
          count(m.direct_fallback_groups)+" · "+t("循环","Cycles")+" "+count(m.topology_cycles)),
      row("rules",t("分流规则顺序","Rule order"),
        check(flag(cfg.quic_udp443_reject),flag(cfg.stun_udp_reject),flag(cfg.google_stun_shadowed,false),
          empty(cfg.missing_google_pinned),empty(cfg.cidr_before_protected)),
        t("检查专用规则是否排在通用规则之前。顺序异常时，先核对配置预览。",
          "Specific rules should come before broad ones. Review the preview if the order differs."),
        "QUIC "+yes(cfg.quic_udp443_reject)+" · STUN "+yes(cfg.stun_udp_reject)+" · "+
          t("提前匹配","Early matches")+" "+count(cfg.cidr_before_protected)+" · "+t("缺少","Missing")+" "+count(cfg.missing_google_pinned)),
      row("dns",t("域名解析策略","DNS policy"),
        check(flag(cfg.dns_local_plain,false),flag(cfg.geoip_cn_no_resolve)),
        t("核对解析设置是否与预期一致。检查只看配置，不记录你访问的域名。",
          "Checks configured resolution behavior without collecting your browsing history."),
        t("本地明文 DNS","Plain local DNS")+" "+yes(cfg.dns_local_plain)+" · no-resolve "+yes(cfg.geoip_cn_no_resolve)),
      row("desktop",t("远程桌面直连","Remote desktop"),check(empty(cfg.missing_remote_bypass)),
        t("远程工作时先保留现有连接，再核对缺少的直连规则。", "Keep the current session open while reviewing any missing direct rules."),
        t("缺少的直连规则","Missing direct rules")+" "+count(cfg.missing_remote_bypass)),
      row("shell",t("终端断流保护","Terminal fallback"),check(empty(report.shell_fail_open)),
        t("核对终端配置中服务中断后的回退行为。这不代表所有进程都已检查。",
          "Checks terminal fallback settings, not each running process."),
        t("需核对的终端配置","Entries to review")+" "+count(report.shell_fail_open)),
      row("router",t("应用分流","Per-app routing"),routing,
        t("这里只检查分流组件。组件已启动，也不能证明每个应用的实际路径。",
          "A running component does not prove how every app is routed."),
        [router.kind,router.state].filter(Boolean).join(" · ") || "—"),
      row("tailscale",t("Tailscale 出口节点","Tailscale exit node"),exit,
        t("核对是否启用了额外出口节点。未安装、未读取和明确关闭是三种不同情况。",
          "Checks for an additional exit node. Missing, unknown and explicitly off are separate states."),
        t("已安装","Installed")+" "+yes(ts.installed)+" · "+t("出口节点已启用","Exit enabled")+" "+
          yes(ts.installed && ts.status_ok ? ts.exit_active : null)),
    ];
  }

  return {readings, issueKey};
})();
if (typeof module !== "undefined") module.exports = WardEvidence;
