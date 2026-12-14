// A read-only view of the server's verdict. Never decides whether a change may be applied.
const WardState = (() => {
  "use strict";
  const options = {
    layout: ["route", "grid", "ledger", "focus"],
    theme: ["ocean", "atelier", "night", "paper", "iris"],
    avatar: ["cat", "operator", "none"],
    lang: ["zh", "en"],
  };

  function preference(key, value) {
    if (key === "theme" && value === "daylight") return "atelier";
    return options[key].includes(value) ? value : options[key][0];
  }

  function route(data) {
    const r = data.report, m = r?.mihomo;
    if (!r?.machine || !m?.pinned_now || !m.pinned_group) return null;
    return JSON.stringify([data.config_revision, r.machine, r.platform, m.port, m.pinned_group, m.pinned_now,
      m.runtime_mode, r.per_app_router?.kind, r.per_app_router?.state, r.tailscale?.exit_active]);
  }

  // A local refresh must never renew the time of an earlier external check.
  function acceptSample(data, previous) {
    if (!valid(data) || !data.configured) return null;
    const p = data.presentation;
    const key = route(data);
    if (!key || !["pass","warning"].includes(p.local)) return null;
    if (p.live === "pass" && (!data.report.ok || data.report.issues.some(issue => issue.blocking))) return null;
    if (p.live === "pass" || p.live === "failed") {
      return {key, at: data.timestamp, verdict: p.live};
    }
    if (p.live !== "not_run" || previous?.key !== key || data.timestamp < previous.at) return null;
    return previous;
  }

  function valid(data) {
    if (!data || !Number.isFinite(data.timestamp) || data.timestamp <= 0) return false;
    const p = data.presentation;
    if (p?.version !== 1) return false;
    if (data.configured === false) return p.local === "unconfigured" && data.report === null;
    return data.configured === true && typeof data.report?.ok === "boolean" &&
      Array.isArray(data.report.issues) && data.report.issues.every(i =>
        i && typeof i.code === "string" && typeof i.blocking === "boolean") &&
      ["pass", "warning", "blocked", "unknown"].includes(p.local) &&
      ["pass", "failed", "not_run", "unknown"].includes(p.live);
  }

  const liveTTL = 120;
  function isFresh(proof, now) {
    return proof.at <= now + 5 && now - proof.at <= liveTTL;
  }

  function evaluate(data, now, proof, staleAfter = 60, recovery = data) {
    const f = recovery?.fuse;
    if (f?.status === "rollback_failed") return {kind: "failed"};
    if (f?.status === "corrupted") return {kind: "damaged"};
    if (f?.status === "armed") {
      if (!Number.isFinite(f.remaining_sec) || f.remaining_sec < 0) return {kind:"damaged"};
      const elapsed = now - recovery.timestamp;
      if (!Number.isFinite(elapsed) || elapsed < -5) return {kind:"confirming"};
      const seconds = Math.ceil(f.remaining_sec - Math.max(0, elapsed));
      return seconds > 0 ? {kind: "armed", seconds} : {kind: "confirming"};
    }
    if (!valid(data)) return {kind: "unknown"};
    const age = now - data.timestamp;
    const p = data.presentation;
    if (!Number.isFinite(age) || age < -5) return {kind: "unknown"};
    if (age > staleAfter) return {kind: "stale"};
    if (!["idle", "confirmed", "rolled_back"].includes(f?.status)) return {kind: "unknown"};
    if (!data.configured) return {kind: "setup"};
    const current = proof && proof.key === route(data) && isFresh(proof, now);
    if (p.local === "blocked") return {kind: "blocked"};
    if (p.live === "failed" || (current && proof.verdict === "failed")) return {kind: "liveFailed"};
    if (data.report.issues.some(i => i.blocking === true)) return {kind: "blocked"};
    if (p.local === "unknown" || p.live === "unknown") return {kind: "unknown"};
    if (p.local === "warning" || p.warnings > 0 || data.report.issues.length) return {kind: "warning"};
    if (!data.report.ok) return {kind: "unknown"};
    return {kind: current && proof.verdict === "pass" ? "live" : "local"};
  }

  function record(history, kind, at) {
    if (history[0]?.kind === kind) return;
    history.unshift({kind, at});
    if (history.length > 20) history.pop();
  }

  function platformTag(platform) {
    if (typeof platform !== "string") return "—";
    switch (platform.toLowerCase()) {
      case "windows": case "win32": return "Windows";
      case "darwin": case "macos": return "macOS";
      case "linux": return "Linux";
      default: return "—";
    }
  }

  return {preference, valid, evaluate, acceptSample, record, liveTTL, isFresh, platformTag};
})();
if (typeof module !== "undefined") module.exports = WardState;
