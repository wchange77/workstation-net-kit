"""Optional Chromium smoke tests. Set WNK_TEST_BROWSER to a headless Chromium executable."""
import os
import shutil
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from preview_widget import build, ROOT
from test_ui import UI
from threading import Event, Thread

CHECKS = r"""
window.onerror=()=>{document.title='FAIL: script error'};
setTimeout(async()=>{
  const id=k=>document.getElementById(k);
  const buttons=()=>[...document.querySelectorAll('[data-view]')];
  function check(condition,label) { if(!condition) throw Error(label); }
  function fits(label){
    const width=document.documentElement.clientWidth;
    for(const e of document.querySelectorAll('button,.hud-row,.brand,fieldset,.hero-copy,summary,label,pre,.view-bar')){
      if(!e.getClientRects().length)continue;
      const r=e.getBoundingClientRect();
      check(r.left>=-1 && r.right<=width+1,label+' bounds '+(e.id||e.className));
      if(e.tagName!=='PRE' && e.tagName!=='LABEL')check(e.scrollWidth<=e.clientWidth+2,label+' clip '+(e.id||e.className));
    }
  }
  async function scene(name,expected){
    id('scenario').value=name;
    id('scenario').onchange();
    await new Promise(r=>setTimeout(r,5));
    check(id('ward-widget').dataset.verdict===expected,name+' got '+id('ward-widget').dataset.verdict);
  }
  try{
    check(id('ward-widget').dataset.verdict==='local','initial');
    check(id('scene-image').complete && id('scene-image').naturalWidth>0,'missing scene');
    check(id('scene-image').naturalWidth===1536 && id('scene-image').naturalHeight===1024,'atlas size');
    let calls=0;
    const fake=window.fetch;
    window.fetch=(...args)=>{calls++;return fake(...args)};
    let count=0;
    id('btn-theme').click();
    for(let pass=0;pass<2;pass++){
      for(const l of id('layouts').children)for(const p of id('themes').children)for(const a of id('avatars').children){
        l.click();p.click();a.click();
        const s=document.documentElement.dataset;
        check(s.layout===l.dataset.choice && s.theme===p.dataset.choice && s.avatar===a.dataset.choice,'selection');
        const label=[s.layout,s.theme,s.avatar,s.lang].join(' ');
        for(const c of [l,p,a])check(c.getAttribute('aria-pressed')==='true','pressed '+label);
        check((id('ward-cat').offsetWidth>0)===(s.avatar==='cat'),'cat '+label);
        check((document.querySelector('.operator-badge').offsetWidth>0)===(s.avatar==='operator'),'operator '+label);
        fits('picker '+label);
        id('done-look').click();
        check((document.querySelector('.hud-rows').offsetWidth===0)===(s.layout==='focus'),'focus '+label);
        fits(label);
        id('btn-theme').click();
        count++;
      }
      id('btn-lang').click();
    }
    check(!calls,'appearance made network request');
    check(document.querySelectorAll('.hud-row .metric-icon').length===6,'metric icons');
    for(const v of ['route','grid','ledger','focus']){
      id('preset').value=v;
      id('preset').dispatchEvent(new Event('change'));
      check(document.documentElement.dataset.layout===v && id('preset').value===v,'preset '+v);
    }
    id('reset-look').click();
    id('done-look').click();
    check(id('looks').hidden,'picker');
    id('btn-live').click();
    check(id('intent').open && !calls,'exit check needs confirmation');
    id('cancel-intent').click();
    await new Promise(r=>setTimeout(r,10));
    check(!id('intent').open && !calls,'cancel must stay offline');
    await scene('live','live');
    await scene('local','local');
    await scene('warning','warning');
    await scene('blocked','blocked');
    check(id('matrix-summary').classList.contains('pill-danger'),'blocked check downgraded in list');
    await scene('setup','setup');
    id('btn-more').click();
    await new Promise(r=>setTimeout(r,20));
    check(!id('view-setup').hidden && id('drawer-setup').open && id('vps-cred').disabled,'setup');
    fits('setup');
    const requestsBeforeDemo=calls;
    id('rehearse-save').click();
    check(id('intent').open && id('btn-save-vps').disabled,'dry run only');
    id('accept-intent').click();
    await new Promise(r=>setTimeout(r,10));
    check(calls===requestsBeforeDemo && id('vps-cred').disabled,'demo cannot send data');
    id('review-config').click();
    await new Promise(r=>setTimeout(r,20));
    check(id('drawer-preview').open && id('preview-meta').textContent.includes('redacted'),'preview');
    buttons()[0].click();
    await scene('error','unknown');
    id('btn-lang').click();
    check(id('ward-widget').dataset.verdict==='unknown' && id('empty-onboarding').hidden,'error became setup');
    await scene('stale','stale');
    await scene('armed','armed');
    check(!id('fuse-banner').hidden && id('btn-live').disabled,'fuse');
    await scene('failed','failed');
    const expected = document.documentElement.lang==='en' ? 'Rollback failed' : '自动恢复失败';
    check(id('ward-title').textContent===expected && id('btn-live').disabled,'rollback');
    await scene('error','failed');
    check(!id('fuse-banner').hidden,'service error must not erase a prior rollback failure');
    await scene('local','local');
    buttons()[1].click();
    check(!id('view-inspect').hidden,'inspect');
    const detail=document.querySelector('#hygiene-list details');
    check(detail && !detail.open && document.querySelectorAll('#hygiene-list details').length===9,'folded evidence');
    detail.querySelector('summary').click();
    await scene('local','local');
    check(detail.isConnected && detail.open,'preserve inspected evidence through refresh');
    id('support').open=true;
    check(!/Studio-01|Harbor|7897/.test(id('report-text').textContent),'identifiers');
    fits('inspect');
    document.title='PASS '+count;
  }catch(err){document.title='FAIL '+err.message;}
},50);
"""


class GalleryTests(unittest.TestCase):
    @unittest.skipUnless(os.environ.get("WNK_TEST_BROWSER"), "set WNK_TEST_BROWSER to Chromium")
    def test_loopback_confirmation_cancel_failure_and_single_save(self):
        """Use the production UI and server on scratch files; no actual installer or network checks."""
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            cfg = root / "local/machine.json"
            ui = root / "ui"
            shutil.copytree(ROOT / "ui", ui)
            with (ui / "app.js").open("a", encoding="utf-8") as script:
                script.write(r"""
;(async () => {
  const id=k=>document.getElementById(k);
  const dialog=id("intent"), form=id("vps-form"), msg=id("setup-msg");
  async function until(test, label) {
    for(let n=0;n<100;n++){
      if(test()) return;
      await new Promise(resolve=>setTimeout(resolve,15));
    }
    throw Error(label);
  }
  try {
    const install=()=>document.querySelector("#doctor-list button");
    await until(install,"doctor");
    document.querySelectorAll("#doctor-list button")[1].click();
    if(!msg.textContent.includes("manual example"))throw Error("instructions needlessly went to the installer");
    install().click();
    await until(()=>dialog.open,"install review");
    id("cancel-intent").click();
    await new Promise(resolve=>setTimeout(resolve,20));
    install().click();
    await until(()=>dialog.open,"second review");
    id("accept-intent").click();
    await until(()=>msg.dataset.tone==="warn" && !install().disabled,"install error");
    if(msg.textContent.includes("raw-fixture"))throw Error("unsafe installer error");
    id("vps-server").value="local.example.test";
    id("vps-cred").value="isolated-demo-only";
    form.requestSubmit();
    await until(()=>dialog.open,"preview");
    if(dialog.querySelectorAll('[data-action="create"]').length!==3)throw Error("wrong file plan");
    id("cancel-intent").click();
    await until(()=>!id("btn-save-vps").disabled,"cancel");
    form.requestSubmit();
    await until(()=>dialog.open,"save review");
    id("accept-intent").click();
    form.requestSubmit();
    await until(()=>msg.dataset.tone==="ok" && !id("vps-cred").value,"save");
    document.title="PASS local review";
  } catch (e) { document.title="FAIL "+e.message; }
})();
""")
            doctor = {"summary": {"total": 1, "ready": 0, "all_ready": False},
                      "items": [{"name": "Demo", "component": "demo", "ready": False, "status": "missing",
                                 "install_plan": {"auto_supported": True, "cmd_display": "fixture only"}}]}
            doctor["items"].append({"component": "mihomo", "name": "Local help", "status": "missing",
                                    "install_plan": {"auto_supported": False, "cmd_display": "manual example"}})
            env = UI._load_sibling("wnk_env", "wnk-env.py")
            handler = UI.make_handler(str(cfg), str(root / "state"), ui)
            with patch.object(env, "run_doctor", return_value=doctor), \
                    patch.object(env, "run_install", return_value={"ok": False, "message": "raw-fixture"}) as install, \
                    patch.object(env, "save_local_vps_nodes", wraps=env.save_local_vps_nodes) as save, \
                    patch.object(UI, "build_status_payload", return_value={}), \
                    UI.LoopbackServer(0, handler) as server:
                thread = Thread(target=server.serve_forever, daemon=True)
                thread.start()
                try:
                    page = subprocess.run([
                        os.environ["WNK_TEST_BROWSER"], "--headless", "--disable-background-networking",
                        "--disable-extensions", "--disable-sync", "--no-first-run", "--disable-gpu",
                        "--window-size=360,640", f"--user-data-dir={tmp}/browser", "--virtual-time-budget=8000",
                        "--dump-dom", f"http://127.0.0.1:{server.server_port}/#setup",
                    ], capture_output=True, check=True, timeout=45)
                    self.assertEqual(page.stdout.decode().split("<title>")[1].split("</title>")[0], "PASS local review")
                    self.assertEqual(install.call_count, 1)
                    self.assertEqual(save.call_count, 1)
                    self.assertTrue((cfg.parent / "rendered/mihomo-config.yaml").is_file())
                finally:
                    server.shutdown()
                    thread.join(timeout=5)

    @unittest.skipUnless(os.environ.get("WNK_TEST_BROWSER"), "set WNK_TEST_BROWSER to Chromium")
    def test_conversational_setup_agent_painless_flow(self):
        """End-to-end local conversational agent flow: paste URI -> masked bubble -> confirm save -> deploy -> 60s apply -> confirm."""
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            cfg = root / "local/machine.json"
            ui = root / "ui"
            shutil.copytree(ROOT / "ui", ui)
            with (ui / "app.js").open("a", encoding="utf-8") as script:
                script.write(r"""
;(async () => {
  const id = k => document.getElementById(k);
  async function until(fn, label) {
    for (let i = 0; i < 120; i++) {
      const val = fn();
      if (val) return val;
      await new Promise(r => setTimeout(r, 20));
    }
    throw Error(label);
  }
  try {
    await until(() => document.querySelectorAll("#agent-stream .agent-chip").length > 0, "greeting chips");
    const demoCred = "e2e-agent-fixture-4242";
    const input = id("agent-input");
    input.value = "hy2://" + demoCred + "@edge.example.test:443?sni=edge.example.test#🇯🇵东京主线";
    id("agent-send").click();
    await until(() => document.querySelector("#agent-stream .agent-card .agent-btn-cta"), "save card");
    if (id("agent-stream").textContent.includes(demoCred)) throw Error("secret echoed in chat");
    document.querySelector("#agent-stream .agent-card .agent-btn-cta").click();
    const deployBtn = await until(() => {
      const btns = [...document.querySelectorAll("#agent-stream .agent-btn-cta")];
      return btns.find(b => /启动|Validate/.test(b.textContent));
    }, "deploy card");
    deployBtn.click();
    const applyBtn = await until(() => {
      const btns = [...document.querySelectorAll("#agent-stream .agent-btn-cta")];
      return btns.find(b => /试运行|Apply/.test(b.textContent));
    }, "apply card");
    applyBtn.click();
    const lockBtn = await until(() => {
      const btns = [...document.querySelectorAll("#agent-stream .agent-btn-cta")];
      return btns.find(b => /锁定生效|lock it in/i.test(b.textContent));
    }, "armed fuse card");
    lockBtn.click();
    await until(() => /全部配置完成|All set/.test(id("agent-stream").textContent), "done card");
    if (document.documentElement.scrollWidth > innerWidth + 1) throw Error("agent overflow");
    document.title = "PASS agent";
  } catch (e) {
    document.title = "FAIL " + e.message;
  }
})();
""")
            agent_mod = UI._load_sibling("wnk_setup_agent", "wnk-setup-agent.py")
            env_mod = UI._load_sibling("wnk_env", "wnk-env.py")
            handler = UI.make_handler(str(cfg), str(root / "state"), ui)
            with patch.object(env_mod, "_find_mihomo_bin", return_value="/usr/local/bin/mihomo"), \
                    patch.object(agent_mod, "deploy_and_start_mihomo", return_value={"ok": True, "listening": True, "controller_ok": True, "port": 7897, "method": "managed"}), \
                    patch.object(agent_mod, "apply_proxy_from_ui", return_value=({"ok": True, "status": "armed", "fuse_secs": 60}, ("TOK_SECRET_E2E", "ui-apply:e2e"))), \
                    patch.object(agent_mod, "confirm_proxy_from_ui", return_value={"ok": True, "status": "confirmed"}), \
                    UI.LoopbackServer(0, handler) as server:
                thread = Thread(target=server.serve_forever, daemon=True)
                thread.start()
                try:
                    page = subprocess.run([
                        os.environ["WNK_TEST_BROWSER"], "--headless", "--disable-background-networking",
                        "--disable-extensions", "--disable-sync", "--no-first-run", "--disable-gpu",
                        "--window-size=356,530", f"--user-data-dir={tmp}/browser", "--virtual-time-budget=9000",
                        "--dump-dom", f"http://127.0.0.1:{server.server_port}/#setup",
                    ], capture_output=True, check=True, timeout=45)
                    title = page.stdout.decode().split("<title>")[1].split("</title>")[0]
                    self.assertEqual(title, "PASS agent")
                    self.assertTrue(cfg.is_file())
                    self.assertTrue((cfg.parent / "vps-nodes.yaml").is_file())
                    self.assertNotIn("TOK_SECRET_E2E", page.stdout.decode())
                finally:
                    server.shutdown()
                    thread.join(timeout=5)

    @unittest.skipUnless(shutil.which("node"), "optional Node.js state tests")
    def test_state_model(self):
        subprocess.run(["node", "--test", "tests/ward-state.test.js", "tests/ward-mesh.test.js"], cwd=ROOT,
                       check=True, timeout=30, stdout=subprocess.PIPE)

    @unittest.skipUnless(os.environ.get("WNK_TEST_BROWSER"), "set WNK_TEST_BROWSER to Chromium")
    def test_puppet_and_control_springs(self):
        checks=(ROOT/"tests/ward-motion.check.js").read_text(encoding="utf8")
        self.run_widget(checks, "PASS rig", (420,), budget=3600,
                        startup="window.requestAnimationFrame=cb=>setTimeout(()=>cb(performance.now()),16);window.cancelAnimationFrame=clearTimeout;")

    @unittest.skipUnless(os.environ.get("WNK_TEST_BROWSER"), "set WNK_TEST_BROWSER to Chromium")
    def test_real_server_with_empty_and_unreadable_config(self):
        with tempfile.TemporaryDirectory() as tmp:
            cfg = Path(tmp) / "fixture.json"
            handler = UI.make_handler(str(cfg), str(Path(tmp) / "state"))
            with UI.LoopbackServer(0, handler) as server:
                thread = Thread(target=server.serve_forever, daemon=True)
                thread.start()
                try:
                    for state in ("setup", "unknown"):
                        if state == "unknown":
                            cfg.write_text("{", encoding="utf-8")
                        page = subprocess.run([
                            os.environ["WNK_TEST_BROWSER"], "--headless", "--disable-background-networking",
                            "--disable-extensions", "--disable-sync", "--no-first-run", "--disable-gpu",
                            "--window-size=420,660", f"--user-data-dir={tmp}/browser",
                            "--virtual-time-budget=1500", "--dump-dom",
                            f"http://127.0.0.1:{server.server_port}/#looks",
                        ], capture_output=True, check=True, timeout=30)
                        self.assertTrue(f'data-verdict="{state}"' in page.stdout.decode(), state)
                        self.assertIn('data-looks="open"', page.stdout.decode()[:500])
                finally:
                    server.shutdown()
                    thread.join(timeout=5)

    def test_gallery_is_not_a_production_endpoint(self):
        html = build()
        self.assertIn("connect-src 'none'", html)
        self.assertIn("form-action 'none'", html)
        self.assertNotIn('src="/', html)
        self.assertNotIn("demoParam", (ROOT / "ui/app.js").read_text(encoding="utf-8"))
        self.assertEqual(html.count('<button data-preset="'), 4)

    @unittest.skipUnless(os.environ.get("WNK_TEST_BROWSER"), "set WNK_TEST_BROWSER to Chromium")
    def test_offline_widget(self):
        self.run_widget(CHECKS, "PASS 120", (320, 420, 768, 1120))

    @unittest.skipUnless(os.environ.get("WNK_TEST_BROWSER"), "set WNK_TEST_BROWSER to Chromium")
    def test_live_pilot_and_control_pin(self):
        # ImageBitmap decoding and actual compositor frames use the wall clock.
        # Keep the test page loading until the last animation assertion, rather
        # than racing virtual JS timers against Chromium's image decoder.
        with tempfile.TemporaryDirectory() as td:
            temp = Path(td)
            ui = temp / "ui"
            shutil.copytree(ROOT / "ui", ui)
            index = ui / "index.html"
            index.write_text(index.read_text(encoding="utf-8").replace(
                "</body>", '<img hidden alt="" src="/clock"></body>'), encoding="utf-8")
            with (ui / "ward-pilot.js").open("a", encoding="utf-8") as script:
                script.write("\n" + (ROOT / "tests/ward-pilot.check.js").read_text(encoding="utf-8"))
            ready = Event()
            attempts = []

            class Clock(UI.make_handler(str(temp / "machine.json"), str(temp / "state"), ui)):
                fleet_path = temp / "fleet.json"
                def do_GET(self):
                    if self.path == "/rowan.k2d":
                        attempts.append(1)
                        if len(attempts) == 1:
                            self._send_bytes(200, "application/octet-stream", b"truncated")
                            return
                    if self.path == "/clock":
                        ready.wait(15)
                    elif self.path == "/finish":
                        ready.set()
                    else:
                        return super().do_GET()
                    self._send_bytes(204, "image/png", b"")

            with UI.LoopbackServer(0, Clock) as server:
                worker = Thread(target=server.serve_forever, daemon=True)
                worker.start()
                try:
                    page = subprocess.run([
                        os.environ["WNK_TEST_BROWSER"], "--headless", "--disable-background-networking",
                        "--disable-extensions", "--disable-sync", "--disable-gpu", "--no-first-run",
                        "--window-size=420,660", f"--user-data-dir={td}/browser", "--dump-dom",
                        f"http://127.0.0.1:{server.server_port}/#fleet",
                    ], capture_output=True, timeout=25, check=True)
                    self.assertEqual(page.stdout.decode().split("<title>")[1].split("</title>")[0], "PASS pilot")
                    self.assertEqual(len(attempts), 2)
                finally:
                    ready.set()
                    server.shutdown()
                    worker.join(timeout=3)

    @unittest.skipUnless(os.environ.get("WNK_TEST_BROWSER"), "set WNK_TEST_BROWSER to Chromium")
    def test_fleet_rehearsal(self):
        checks = (ROOT / "tests/ward-fleet.check.js").read_text(encoding="utf-8")
        self.run_widget(checks, "PASS devices", (320, 420, 900), budget=3500)

    @unittest.skipUnless(os.environ.get("WNK_TEST_BROWSER"), "set WNK_TEST_BROWSER to Chromium")
    def test_control_interactions(self):
        checks = (ROOT / "tests/ward-controls.check.js").read_text(encoding="utf-8")
        self.run_widget(checks, "PASS controls", (320, 420, 900))

    @unittest.skipUnless(os.environ.get("WNK_TEST_BROWSER"), "set WNK_TEST_BROWSER to Chromium")
    def test_lifecycle_and_guard(self):
        checks = (ROOT / "tests/ward-lifecycle.check.js").read_text(encoding="utf-8")
        self.run_widget(checks, "PASS lifecycle", (420,))

    @unittest.skipUnless(os.environ.get("WNK_TEST_BROWSER"), "set WNK_TEST_BROWSER to Chromium")
    def test_all_cover_scenes(self):
        checks = (ROOT / "tests/ward-layout.check.js").read_text(encoding="utf-8")
        self.run_widget(checks, "PASS 104", (320, 360, 420, 1024))

    @unittest.skipUnless(os.environ.get("WNK_TEST_BROWSER"), "set WNK_TEST_BROWSER to Chromium")
    def test_missing_artwork_zoom_and_accessibility_preferences(self):
        checks = """
setTimeout(async()=>{
  const check=(ok,msg)=>{if(!ok)throw Error(msg);};
  const id=k=>document.getElementById(k);
  const fits=()=>check(document.documentElement.scrollWidth<=innerWidth+1,"horizontal overflow");
  try {
    const root=document.documentElement;
    root.style.zoom="200%";
    const img=id("scene-image");
    img.src="data:image/webp;base64,AAAA";
    await new Promise(r=>setTimeout(r,40));
    check(img.hidden, "missing art");
    check(matchMedia("(prefers-reduced-motion:reduce)").matches && matchMedia("(forced-colors:active)").matches,"browser flags");
    check(parseFloat(getComputedStyle(id("btn-live")).transitionDuration)===0,"motion");
    for(const tag of ["route","grid","ledger","focus"]){
      document.querySelector("[data-choice="+tag+"]").click();
      for(const nav of document.querySelectorAll(".view-bar button")){
        nav.click();fits();
        check(nav.getAttribute("aria-pressed")==="true","view not announced");
        check(id("ward-title").textContent && id("ward-title").offsetWidth>0, "verdict hidden");
        for(const button of document.querySelectorAll("button")){
          if(!button.offsetWidth || button.disabled)continue;
          check(button.textContent.trim() || button.getAttribute("aria-label"),"unnamed "+button.id);
        }
      }
      document.querySelector("[data-view=overview]").click();
      id("btn-theme").click();fits();
      id("cancel-look").click();
    }
    document.title="PASS zoom";
  } catch(e){document.title="FAIL "+e.message;}
},80);
"""
        self.run_widget(checks, "PASS zoom", (640,840), flags=("--force-high-contrast","--force-prefers-reduced-motion"))

    @unittest.skipUnless(os.environ.get("WNK_TEST_BROWSER"), "set WNK_TEST_BROWSER to Chromium")
    def test_long_exit_confirmation_suspends_poll_but_does_not_queue_a_stale_intent(self):
        checks = """
setTimeout(async()=>{
  const id=k=>document.getElementById(k), delay=ms=>new Promise(r=>setTimeout(r,ms));
  const read=window.fetch;
  let live=0,local=0,release,hold=false;
  window.fetch=(path,opts)=>{
    if(path==="/api/status?live=1")live++;
    if(path==="/api/status?live=0"){
      local++;
      if(hold)return new Promise(resolve=>{release=()=>resolve(read(path,opts));});
    }
    return read(path,opts);
  };
  try {
    id("btn-live").click(); await delay(32000);
    if(!id("intent").open || live || local)throw Error("poll during confirmation");
    id("accept-intent").click();await delay(50);
    if(live!==1)throw Error("explicit check lost");
    id("btn-live").click();hold=true;
    window.dispatchEvent(new Event("online"));await delay(30);
    id("accept-intent").click();await delay(30);
    if(!release || live!==1 || id("feedback").hidden)throw Error("silent or repeated action");
    release();await delay(50);
    if(live!==1 || id("btn-offline").disabled)throw Error("stale intent queued");
    document.title="PASS user intent";
  } catch(error){document.title="FAIL "+error.message;}
},100);
"""
        self.run_widget(checks, "PASS user intent", (420,), budget=35000)

    @unittest.skipUnless(os.environ.get("WNK_TEST_BROWSER"), "set WNK_TEST_BROWSER to Chromium")
    def test_repeated_refresh_bounds_history_and_network(self):
        checks = """
setTimeout(async()=>{
  let requests=0;
  const id=k=>document.getElementById(k);
  const mock=window.fetch;
  window.fetch=(...args)=>{requests++;return mock(...args);};
  try {
    const row=document.querySelector("#hygiene-list details");
    row.open=true;
    for(let n=0;n<1000;n++){
      id("scenario").value=n<100||n%2===1?"local":"warning";
      id("scenario").onchange();
      for(let j=0;j<8 && id("btn-offline").disabled;j++)await Promise.resolve();
      if(id("btn-offline").disabled)throw Error("refresh did not complete");
      if(n===99 && id("events").children.length!==1)throw Error("repeat");
    }
    if(id("events").children.length!==20 || id("event-count").textContent!=="900")throw Error("history");
    if(requests!==1000 || !row.isConnected || !row.open)throw Error("extra requests or discarded reading");
    document.title="PASS stress";
  } catch(e){document.title="FAIL "+e.message;}
},70);
"""
        self.run_widget(checks, "PASS stress", (420,))

    @unittest.skipUnless(os.environ.get("WNK_TEST_BROWSER"), "set WNK_TEST_BROWSER to Chromium")
    def test_long_aliases_keep_actions_visible_and_open_in_full(self):
        checks = """
setTimeout(async()=>{
  const id=k=>document.getElementById(k), label="Example-"+"A".repeat(145);
  const fixture=window.fetch;
  window.fetch=async(path,opts)=>{
    const resp=await fixture(path,opts),data=await resp.json();
    data.report.machine=label;
    data.report.mihomo.pinned_group=label;
    data.report.mihomo.pinned_now=label;
    data.report.per_app_router.kind=label;
    return {ok:true,json:async()=>data};
  };
  id("btn-offline").click();
  await new Promise(resolve=>setTimeout(resolve,30));
  for(const layout of ["route","grid","ledger","focus"]){
    document.querySelector('[data-choice="'+layout+'"]').click();
    if(id("btn-more").getBoundingClientRect().bottom>innerHeight || document.documentElement.scrollWidth>innerWidth){
      document.title="FAIL bounds "+layout; return;
    }
  }
  document.querySelector('[data-choice=route]').click();
  document.querySelector('[data-metric=egress]').click();
  const full=id("reading-current").textContent;
  document.title=full===label+" → "+label && !id("report-text").textContent.includes(label) &&
    id("val-machine").title.includes(label) ? "PASS aliases" : "FAIL full reading";
},90);
"""
        self.run_widget(checks, "PASS aliases", (420,))

    @unittest.skipUnless(os.environ.get("WNK_TEST_BROWSER"), "set WNK_TEST_BROWSER to Chromium")
    def test_studio_recovery_countdown_survives_the_regular_poll(self):
        checks = """
setTimeout(()=>{
  const id=k=>document.getElementById(k);
  const mock=window.fetch;
  let calls=0;
  window.fetch=(...args)=>{calls++;return mock(...args)};
  const chooser=id("scenario");
  chooser.value="armed";
  chooser.dispatchEvent(new Event("change"));
  let observed;
  setTimeout(()=>{observed=parseInt(id("val-fuse").textContent)},32000);
  setTimeout(()=>{
    const restored=/已恢复|Restored/.test(id("val-fuse").textContent);
    document.title=observed>0 && observed<=11 && restored && calls===3?"PASS expiry":
      "FAIL expiry "+observed+" "+restored+" "+calls;
  },44500);
},80);
"""
        self.run_widget(checks, "PASS expiry", (420,), studio=True, budget=46000)

    @unittest.skipUnless(os.environ.get("WNK_TEST_BROWSER"), "set WNK_TEST_BROWSER to Chromium")
    def test_single_lab_uses_current_palette_and_never_wraps_its_controls(self):
        checks = """
setTimeout(()=>{
  const items=[...document.querySelectorAll('#studio [data-preset]')];
  const fit=()=>document.documentElement.scrollWidth<=innerWidth+1 &&
    [...document.querySelectorAll('#studio button,#studio select')].every(el=>el.scrollWidth<=el.clientWidth+1);
  const ok=items.every(button=>{
    button.click();
    const box=button.querySelector('i');
    return button.getAttribute('aria-pressed')==='true' && getComputedStyle(box).backgroundImage.includes('data:image') &&
      getComputedStyle(button).borderTopStyle==='solid' && fit();
  });
  document.title=ok?'PASS studio':'FAIL studio';
},80);
"""
        self.run_widget(checks,"PASS studio",(320, 390, 1280), studio=True)

    @unittest.skipUnless(os.environ.get("WNK_TEST_BROWSER"), "set WNK_TEST_BROWSER to Chromium")
    def test_cold_start_does_not_paint_the_standalone_layout(self):
        # Stop at the parser boundary before the application script. A test
        # that only looks at the loaded document cannot observe a one-frame flash.
        probe = """
<script>
{
  const stage=document.querySelector(".widget-stage");
  const unloaded=!document.documentElement.dataset.screen;
  const layer=getComputedStyle(stage);
  window.firstPaint={unloaded, closed:layer.display==="none" && document.documentElement.scrollHeight<=innerHeight,
    paper:getComputedStyle(document.body).backgroundColor};
}
</script>
"""
        checks = """
setTimeout(()=>{
  const before=window.firstPaint, root=document.documentElement;
  const destination=location.hash.slice(1);
  const ready=root.dataset.screen===destination && root.dataset.panel==="inside" &&
    getComputedStyle(document.querySelector(".widget-stage")).visibility==="visible" &&
    document.getElementById("view-"+destination).getBoundingClientRect().width>0;
  document.title=before.unloaded && before.closed && before.paper==="rgb(24, 24, 24)" && ready
    ? "PASS cold" : "FAIL "+JSON.stringify({before,ready});
},200);
"""
        for page in ("overview", "setup", "fleet"):
            with self.subTest(page=page):
                self.run_widget(checks, "PASS cold", (356,), height=486,
                                url_suffix=f"?panel=1&role=1#{page}", before_app=probe)

    @unittest.skipUnless(os.environ.get("WNK_TEST_BROWSER"), "set WNK_TEST_BROWSER to Chromium")
    def test_panel_tilt_releases_and_respects_motion_preferences(self):
        steps = """
setTimeout(async () => {
  try {
    const node=document.querySelector(".hud-row");
    const rect=node.getBoundingClientRect(), x=rect.left+rect.width*.77, y=rect.top+5;
    const point=type=>node.querySelector("button").dispatchEvent(new PointerEvent(type,
      {bubbles:true,button:0,isPrimary:true,clientX:x,clientY:y,pointerType:"mouse"}));
    point("pointerdown");
    await new Promise(r=>setTimeout(r,120));
    const still=matchMedia("(prefers-reduced-motion:reduce)").matches;
    const tilted=getComputedStyle(node).transform.startsWith("matrix3d");
    if(tilted===still)throw Error(still?"ignores motion setting":"no projection");
    point("pointercancel");
    await new Promise(r=>setTimeout(r,900));
    if(node.dataset.kinetic || node.style.getPropertyValue("--press-pitch"))throw Error("stuck");
    document.title="PASS tilt";
  }catch(e){document.title="FAIL "+e.message}
},140);
"""
        for flags in [(), ("--force-prefers-reduced-motion",)]:
            self.run_widget(steps, "PASS tilt", (356,), flags=flags, height=486, url_suffix="?panel=1#overview",
                            startup="window.requestAnimationFrame=cb=>setTimeout(()=>cb(performance.now()),16);"
                                    "window.cancelAnimationFrame=clearTimeout;")

    @unittest.skipUnless(os.environ.get("WNK_TEST_BROWSER"), "set WNK_TEST_BROWSER to Chromium")
    def test_embedded_settings_land_on_the_actual_overview(self):
        steps = """
setTimeout(async () => {
  try {
    const $=id=>document.getElementById(id);
    const assert=(ok,why)=>{if(!ok)throw new Error(why)};
    const root=document.documentElement;
    assert(root.dataset.panel==="inside","not integrated");
    assert(root.dataset.screen==="overview" && $("looks").hidden,"appearance intercepted settings");
    assert(!$("view-overview").hidden && document.querySelectorAll(".hud-row").length>=6,"missing readings");
    for(const reading of document.querySelectorAll(".hud-row"))
      assert(reading.getBoundingClientRect().width>0,"hidden reading");
    const cover=document.querySelector(".cover"), copy=document.querySelector(".hero-copy");
    assert(document.querySelector(".scenery").getBoundingClientRect().top===cover.getBoundingClientRect().top,
           "gap above illustration");
    assert(getComputedStyle(copy).backgroundImage==="none","mixed light and dark headings");
    const same=window.location.href;
    for(const id of ["inspect","setup","fleet","overview"]) {
      document.querySelector('[data-view="'+id+'"]').click();
      await new Promise(r=>setTimeout(r,60));
      assert(root.dataset.screen===id && !$("view-"+id).hidden,"missing "+id);
      assert(document.documentElement.scrollWidth<=innerWidth+1,"overflow "+id);
      assert(window.location.href===same && $("looks").hidden,"escaped "+id);
    }
    assert($("btn-live").getBoundingClientRect().bottom<innerHeight,"main action below viewport");
    document.title="PASS inside";
  }catch(e){document.title="FAIL "+e.message}
},200);
"""
        self.run_widget(steps,"PASS inside",(320,356,412),height=486,url_suffix="?panel=1&role=1#overview")
        for role in [0, 2, 3, 4]:
            with self.subTest(role=role):
                self.run_widget(steps, "PASS inside", (356,), height=486, url_suffix=f"?panel=1&role={role}#looks")

    def run_widget(self, checks, expected, widths, studio=False, flags=(), budget=2000, startup="", url_suffix="", height=660,
                   before_app=""):
        with tempfile.TemporaryDirectory() as tmp:
            page = Path(tmp) / "sample.html"
            html = build(studio=studio, checks=checks)
            if before_app:
                html = html.replace("<noscript>", before_app + "<noscript>", 1)
            if startup:
                html = html.replace("<body>", "<body><script>" + startup + "</script>")
            page.write_text(html, encoding="utf-8")
            for width in widths:
                with self.subTest(width=width):
                    output = subprocess.run([
                        os.environ["WNK_TEST_BROWSER"], "--headless", "--disable-background-networking",
                        "--disable-extensions", "--disable-sync", "--disable-gpu", "--no-first-run",
                        "--hide-scrollbars", "--force-device-scale-factor=1", *flags, f"--window-size={width},{height}",
                        f"--user-data-dir={tmp}/profile-{width}", f"--virtual-time-budget={budget}", "--dump-dom", page.as_uri()+url_suffix,
                    ], capture_output=True, check=True, timeout=45)
                    title = output.stdout.decode().split("<title>")[1].split("</title>")[0]
                    self.assertEqual(title, expected)


if __name__ == "__main__":
    unittest.main()
