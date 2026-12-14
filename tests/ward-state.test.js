const test = require("node:test");
const assert = require("node:assert/strict");
const { evaluate, record, preference, acceptSample } = require("../ui/ward-state.js");

function sample(local = "pass", live = "not_run") {
  return {
    timestamp: 1000, configured: true, fuse: { status: "idle" },
    report: { machine: "desk", platform: "win32", ok: local === "pass", issues: [],
      mihomo: { pinned_group: "A", pinned_now: "B", port: 8888 }, mihomo_config: { tun_enabled: false } },
    presentation: { version: 1, local, live, sampled_at: 1000, warnings: 0, primary_issue: null },
  };
}

test("only an explicit unconfigured response means onboarding", () => {
  assert.equal(acceptSample(null),null);
  assert.equal(acceptSample(undefined),null);
  assert.equal(evaluate(sample(),NaN).kind,"unknown");
  const d = sample();
  for (const value of [null, {ok:false}, {...d, report:null}, {...d, timestamp:0},
    {...d,presentation:{...d.presentation,version:22}}, {...d,configured:"false"}]) {
    assert.equal(evaluate(value,1000).kind,"unknown");
  }
  assert.equal(evaluate({...sample("unconfigured"),configured:false,report:null},1000).kind,"setup");
});
test("a local check never invents a live result and warnings remain visible", () => {
  assert.equal(evaluate(sample(),1000).kind,"local");
  assert.equal(evaluate(sample("warning"),1000).kind,"warning");
  assert.equal(evaluate(sample("blocked"),1000).kind,"blocked");
  const d = sample();
  d.report.issues.push({code:"proxy-down",blocking:true});
  assert.equal(evaluate(d,1000).kind,"blocked");
});
test("independent evidence expires on a route change, loss of freshness, or suspended display", () => {
  const d=sample("pass","pass");
  const proof=acceptSample(d);
  assert.equal(evaluate(d,1000,proof).kind,"live");
  const next=sample(); next.timestamp=1030;
  assert.equal(evaluate(next,1030,acceptSample(next,proof)).kind,"live");
  assert.equal(acceptSample(next,proof).at,1000);
  next.report.mihomo.pinned_now="C";
  assert.equal(acceptSample(next,proof),null);
  assert.equal(evaluate(next,1030,proof).kind,"local");
  assert.equal(evaluate(d,1061,proof).kind,"stale");
  assert.equal(evaluate(d,990,proof).kind,"unknown");
  const broken = sample("pass","failed");
  assert.equal(evaluate(broken,1001,acceptSample(broken)).kind,"liveFailed");
});
test("a failed live check is not forgotten on the following local refresh", () => {
  const fail=sample("pass","failed");
  fail.report.ok=false;
  fail.report.issues=[{code:"egress-country-mismatch",blocking:true}];
  assert.equal(evaluate(fail,1000,acceptSample(fail)).kind,"liveFailed");
  const offline=sample();
  const proof=acceptSample(offline,acceptSample(fail));
  assert.equal(evaluate(offline,1010,proof).kind,"liveFailed");
  offline.timestamp=1121;
  assert.equal(evaluate(offline,1121,proof).kind,"local");
});
test("rollback failure and countdown override status; zero needs an actual read-back", () => {
  const d=sample();
  d.fuse={status:"armed",remaining_sec:42};
  assert.deepEqual(evaluate(d,1012),{kind:"armed",seconds:30});
  assert.equal(evaluate(d,1042).kind,"confirming");
  d.fuse.status="rollback_failed";
  assert.equal(evaluate(d,1043).kind,"failed");
  d.fuse.status="corrupted";
  assert.equal(evaluate(d,1043).kind,"damaged");
});
test("history never stores raw evidence; repeats collapse, last twenty transitions stay", () => {
  const history=[];
  for(let i=0;i<45;i++) record(history,i%2?"warning":"local",i);
  record(history,"local",46);
  assert.equal(history.length,20);
  assert.deepEqual(history[0],{kind:"local",at:44});
  assert.equal(history.at(-1).at,25);
});

test("support uses platform labels, not arbitrary system or issue strings", () => {
  const { platformTag } = require("../ui/ward-state.js");
  assert.equal(platformTag("win32"), "Windows");
  assert.equal(platformTag("darwin"), "macOS");
  assert.equal(platformTag("Linux"), "Linux");
  for (const raw of ["Desk address", null, "__proto__", ["win32"], 42]) assert.equal(platformTag(raw), "—");
  const recent=[];
  for (let i=0; i<1000; i++) record(recent, i<100 || i%2 ? "local" : "warning", i);
  assert.equal(recent.length,20);
  assert.equal(recent[0].at,999);
});
test("legacy themes survive, and untrusted preferences are never CSS selectors", () => {
  for(const v of ["atelier","night","ocean","paper","iris"]) assert.equal(preference("theme",v),v);
  assert.equal(preference("theme","daylight"),"atelier");
  assert.equal(preference("layout","bad"),"route");
  assert.equal(preference("avatar","none"),"none");
  assert.equal(preference("avatar","../../x"),"cat");
});

test("a settings edit or inconsistent live evidence invalidates the exit sample", () => {
  const d = {...sample("pass", "pass"), config_revision:"one"};
  const proof = acceptSample(d);
  const next = {...sample(), config_revision:"two"};
  assert.equal(acceptSample(next, proof), null);
  assert.equal(evaluate(next, 1000, proof).kind, "local");
  d.report.ok = false;
  assert.equal(acceptSample(d), null);
  d.report.ok = true;
  d.report.issues.push({code:"unverified"});
  assert.equal(evaluate(d, 1000, proof).kind, "unknown");
});

test("rollback evidence is independent of report availability or the local clock", () => {
  const d = {timestamp:1000, fuse:{status:"rollback_failed"}};
  assert.equal(evaluate(d,1000).kind,"failed");
  d.fuse = {status:"armed", remaining_sec:0};
  assert.equal(evaluate(d,1000).kind,"confirming");
  d.fuse.remaining_sec=42;
  assert.equal(evaluate(d,1001).seconds,41);
  assert.equal(evaluate(d,800).kind,"confirming");
  d.fuse.remaining_sec="bad";
  assert.equal(evaluate(d,1001).kind,"damaged");
});

test("the same evidence drives the overview and details, missing is not down or passed", () => {
  const { readings, issueKey } = require("../ui/ward-evidence.js");
  const read = report => Object.fromEntries(readings(report,"zh").map(row=>[row.key,row]));
  const missing = read({});
  assert.equal(Object.keys(missing).length,9);
  for (const row of Object.values(missing)) {
    assert.equal(row.state,"muted",row.key);
    assert.doesNotMatch(row.note + row.detail,/null|undefined|DOWN/);
  }
  const d=sample().report;
  assert.equal(read(d).scope.state,"muted");
  d.mihomo_config.ipv6_disabled=true;
  assert.equal(read(d).scope.state,"ok");
  d.mihomo_config.tun_enabled=true;
  assert.equal(read(d).scope.state,"danger");
  d.mihomo.listening=false;
  assert.equal(read(d).proxy.state,"danger");
  d.tailscale={installed:false,exit_active:false};
  assert.equal(read(d).tailscale.state,"muted");
  d.tailscale={installed:true,status_ok:true,exit_active:true};
  assert.equal(read(d).tailscale.state,"danger");
  assert.equal(issueKey("tailscale-exit-loop"),"tailscale");
  assert.equal(issueKey("unknown-item"),undefined);
  d.per_app_router={state:"unchecked"};
  assert.equal(read(d).router.state,"muted");
  d.per_app_router.state="inactive";
  assert.equal(read(d).router.state,"warn");
  d.mihomo_config.missing_remote_bypass=["private-fixture.example"];
  assert.doesNotMatch(JSON.stringify(read(d)),/private-fixture/);
});
