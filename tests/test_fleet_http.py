"""Loopback API contract, using one controller and three private device profiles."""
from __future__ import annotations

import io
import json
import os
import shutil
import subprocess
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from http.server import ThreadingHTTPServer
from pathlib import Path
from unittest.mock import patch

from test_device import check
from test_ui import UI, OPENER


class FleetHTTPTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.config = self.root / "machine.json"
        self.state = self.root / "fuse"
        self.path = self.root / "my-fleet.json"
        self.fleet = UI._load_sibling("wnk_fleet_control", "wnk-fleet-control.py")
        self.healthy = {"studio": True, "workshop": False, "notebook": True, "monitor": True}
        self.config.write_text('{"test":"studio"}', encoding="utf-8")
        self.peers, self.writes, self.contacts = {}, [], []
        for alias in ("workshop", "notebook", "monitor"):
            home = self.root / alias
            home.mkdir()
            machine = home / "machine.json"
            machine.write_text(json.dumps({"test": alias}), encoding="utf-8")
            unit = self.fleet.device.Device(machine, home / "fuse", runner=lambda a, h=alias: self.service(h, a))
            unit.set_access(True)
            self.peers[alias] = unit
        for p in (patch.object(self.fleet, "remote", side_effect=self.exchange),
                  patch.object(self.fleet.device.platform, "system", return_value="Linux"),
                  patch.object(self.fleet.device.verify, "run_verify", side_effect=self.verify)):
            p.start()
            self.addCleanup(p.stop)
        handler = UI.make_handler(str(self.config), str(self.state))
        handler.fleet_path = self.path
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), handler)
        self.thread = threading.Thread(target=self.server.serve_forever, kwargs={"poll_interval": .02}, daemon=True)
        self.thread.start()
        self.addCleanup(self.stop)
        self.base = "http://127.0.0.1:" + str(self.server.server_port)
        with OPENER.open(self.base + "/api/session", timeout=3) as resp:
            self.token = json.load(resp)["csrf_token"]

    def stop(self):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(2)

    def service(self, name, args):
        if "start" in args:
            self.writes.append(name)
            self.healthy[name] = True
            return 0, "", ""
        return 0, "LoadState=loaded\nActiveState=inactive", ""

    def exchange(self, alias, kind, request=None):
        self.contacts.append(alias)
        target = self.peers[alias]
        return target.inspect() if request is None else target.recover(request)

    def verify(self, cfg, *, offline, live):
        self.assertTrue(offline and not live)
        return check() if self.healthy[cfg["test"]] else check("proxy-down")

    def call(self, suffix="", body=None, expected=200, **headers):
        args = {"X-WNK-Token": self.token, "Origin": self.base, "Content-Type": "application/json", **headers}
        request = urllib.request.Request(self.base + "/api/fleet" + suffix,
                                         None if body is None else json.dumps(body).encode(), args)
        try:
            response = OPENER.open(request, timeout=5)
        except urllib.error.HTTPError as exc:
            response = exc
        with response:
            data = response.read().decode()
            self.assertEqual(response.code, expected, data[:110])
            self.assertNotIn("never-forward", data)
            self.assertNotIn(str(self.root).replace("\\", "\\\\"), data)
            return json.loads(data)

    def test_one_click_checks_just_the_paired_device(self):
        for alias, peer in self.peers.items():
            revision = self.call()["revision"]
            self.call("/add", {"ssh": alias, "name": alias.title(), "platform": "posix",
                               "code": peer.access(), "revision": revision})
        rows = self.call()["hosts"]
        self.assertEqual(len(rows), 4)
        self.assertFalse(self.writes)
        row = rows[1]
        self.assertEqual(row["action"], "start")
        self.contacts.clear()
        data = {"id": row["id"], "ticket": row["ticket"]}
        self.assertEqual(self.call("/repair", data)["outcome"], "verified")
        self.assertEqual(set(self.contacts), {"workshop"})
        self.call("/repair", data, 409)
        self.assertEqual(self.writes, ["workshop"])
        self.assertTrue(all(h["state"] == "ok" for h in self.call()["hosts"]))
        self.assertFalse((self.root / "fleet.json").exists())

    def test_origin_and_token_required_even_for_read_only_contacts(self):
        for path, body in (("", None), ("/add", {}), ("/access", {}), ("/pair", {}), ("/repair", {})):
            for bad in ({"X-WNK-Token": ""}, {"Origin": "null"}, {"Host": "example.invalid"}):
                self.call(path, body, 403, **bad)
        self.assertFalse(self.path.exists())
        self.assertFalse(self.contacts)
        self.assertFalse(self.writes)

    def test_rejected_post_does_not_reset_a_client_with_unread_small_body(self):
        # On Windows a close with unread bytes can reset the connection before the
        # caller receives the refusal. Discard only bounded bytes, without parsing.
        handler = self.server.RequestHandlerClass
        request = object.__new__(handler)
        request.server = self.server
        request.path = "/api/fleet/add"
        response = []
        request._send_json = lambda status, _: response.append(status)
        for length, consumed in (("2", 2), ("-1", 0), ("999999999", 0), ("bad", 0)):
            request.headers = {"Content-Length": length, "Host": "rejected.invalid"}
            request.rfile = io.BytesIO(b"{}")
            with patch.object(json, "loads", side_effect=AssertionError("untrusted body decoded")):
                request.do_POST()
            self.assertEqual(response[-1], 403)
            self.assertEqual(request.rfile.tell(), consumed)
        self.assertFalse(self.writes)

    @unittest.skipUnless(os.environ.get("WNK_TEST_BROWSER"), "set WNK_TEST_BROWSER to Chromium")
    def test_live_browser_enroll_cancel_repair_with_four_scratch_profiles(self):
        for alias in ("notebook", "monitor"):
            self.call("/add", {"ssh": alias, "name": alias.title(), "platform": "posix", "code": "",
                               "revision": self.call()["revision"]})
        ui = self.root / "test-ui"
        shutil.copytree(UI.UI_DIR, ui)
        with (ui / "app.js").open("a", encoding="utf-8") as script:
            script.write("\nconst pairingExample=" + json.dumps(self.peers["workshop"].access()) + ";\n")
            script.write(r"""
;(async()=>{
  const id=k=>document.getElementById(k);
  const rows=()=>[...document.querySelectorAll('.device-row')];
  const wait=async (test,label)=>{
    for(let n=0;n<220;n++){if(test())return;await new Promise(r=>setTimeout(r,20));}
    throw Error(label);
  };
  const review=async accept=>{
    await wait(()=>id('intent').open,'review');
    if(!id('intent-message').textContent.includes("Workshop"))throw Error("missing target");
    id((accept?'accept':'cancel')+'-intent').click();
  };
  try{
    await wait(()=>rows().length===3,'starting roster');
    if(!id('fleet-demo').hidden)throw Error("unexpected rehearsal");
    id('fleet-add').click();
    id('device-name').value='Workshop';id('device-ssh').value='workshop';id('device-code').value=pairingExample;
    id('fleet-form').requestSubmit();await review(true);
    await wait(()=>rows().length===4&&!id('fleet-repair').disabled,'enrollment');
    if(rows()[0].dataset.state!=='blocked')throw Error("not selected");
    id('fleet-repair').click();await review(false);
    await new Promise(r=>setTimeout(r,60));
    if(id('fleet-message').dataset.outcome==='verified')throw Error("cancelled repair");
    const real=window.fetch;
    let lost;
    window.fetch=(url,options)=>url==="/api/fleet/repair"?new Promise(r=>{
      lost=()=>r({ok:true,json:async()=>({ok:true,outcome:"unconfirmed"})});
    }):real(url,options);
    id('fleet-repair').click();await review(true);
    await wait(()=>lost,"repair in flight");
    document.querySelector("[data-view=overview]").click();
    document.querySelector("[data-view=fleet]").click();
    lost();
    await wait(()=>rows().length===4 && id("view-fleet").getAttribute("aria-busy")==="false","reopened panel");
    if(id("fleet-message").dataset.outcome!=="unconfirmed" ||
      !id("fleet-message").textContent.includes("Workshop"))throw Error("lost receipt after returning");
    window.fetch=real;
    id('fleet-repair').click();await review(true);
    id('accept-intent').click();
    await wait(()=>id('fleet-message').dataset.outcome==='verified','no receipt');
    if(rows().filter(r=>r.dataset.state==='verified').length!==1)throw Error('wrong count');
    const transport=window.fetch;
    window.fetch=(url,options)=>url==="/api/fleet"
      ? Promise.reject(Error("unavailable")) : transport(url,options);
    id('fleet-settings').open=true;
    id('fleet-access').click();
    await wait(()=>id('intent').open,'access review');
    id('accept-intent').click();
    await wait(()=>id('view-fleet').getAttribute("aria-busy")==="false" &&
      ["savedUnknown","unavailable"].includes(id("fleet-message").dataset.outcome),"stale refresh");
    if(id('fleet-message').dataset.outcome!=="savedUnknown" || rows().length ||
       id('ward-stamp').classList.contains("stamp-ok"))throw Error("stale roster after save");
    window.fetch=transport;
    id("fleet-refresh").click();
    await wait(()=>id("fleet-code").textContent.length===12,"saved access not recovered");
    let finish;
    window.fetch=async (url,options)=>{
      const response=await transport(url,options);
      if(url==="/api/fleet")await new Promise(resolve=>{finish=resolve;});
      return response;
    };
    id("fleet-refresh").click();
    await wait(()=>finish,"delayed read");
    document.querySelector("[data-view=overview]").click();
    finish();
    await new Promise(r=>setTimeout(r,100));
    if(id("fleet-code").textContent || rows().length)throw Error("private roster restored after leaving");
    document.title="PASS isolated deployment";
  }catch(e){document.title="FAIL "+e.message;}
})();
""")
        handler = UI.make_handler(str(self.config), str(self.state), ui)
        handler.fleet_path = self.path
        with patch.object(self.server, "RequestHandlerClass", handler), \
                patch.object(UI, "build_status_payload", return_value={"configured": False}):
            run = subprocess.run([os.environ["WNK_TEST_BROWSER"], "--headless", "--disable-background-networking",
                                  "--no-first-run", "--disable-sync", "--disable-extensions", "--disable-gpu",
                                  "--user-data-dir=" + str(self.root / "test-browser"), "--window-size=390,660",
                                  "--virtual-time-budget=12000", "--dump-dom", self.base + "/#fleet"],
                                 capture_output=True, check=True, timeout=35)
            self.assertEqual(run.stdout.decode().split("<title>")[1].split("</title>")[0], "PASS isolated deployment")
        self.assertEqual(self.writes, ["workshop"])
        self.assertTrue(all(self.healthy.values()))

    def test_deep_link_refuses_another_roster(self):
        lock = UI.SingleInstanceLock(self.root / "locks")
        self.assertTrue(lock.acquire()[0])
        self.addCleanup(lock.release)
        profile = UI.profile_id(self.config, self.state, self.path)
        lock.write_metadata(self.server.server_port, self.base + "/", profile)
        args = ["--app", "--open-fleet", "--config", str(self.config), "--state-dir", str(self.state),
                "--lock-dir", str(lock.lock_dir), "--fleet"]
        with patch.object(UI, "open_widget_window") as launch:
            self.assertNotEqual(UI.main(args + [str(self.root / "different.json")]), 0)
            launch.assert_not_called()
            self.assertEqual(UI.main(args + [str(self.path)]), 0)
            launch.assert_called_once_with(self.base + "/#fleet", prefer_app=True)

    def test_request_to_a_missing_peer_is_not_saved(self):
        body = dict(ssh="offline", platform="posix", name="Offline", code="", revision=self.call()["revision"])
        self.call("/add", body, 503)
        self.assertFalse(self.path.exists())

    def test_busy_request_releases_the_device_panel(self):
        started, done = threading.Event(), threading.Event()

        def delayed():
            started.set()
            done.wait(5)
            return {"hosts": []}

        with patch.object(self.fleet.Fleet, "snapshot", side_effect=delayed):
            t = threading.Thread(target=self.call)
            t.start()
            try:
                self.assertTrue(started.wait(3))
                self.assertEqual(self.call(expected=409)["error"], "busy")
            finally:
                done.set()
                t.join(5)
        self.assertEqual(len(self.call()["hosts"]), 1)

    def test_json_shape_conflicts_and_revocation(self):
        self.call("/access", {"enabled": 1, "revision": self.call()["revision"]}, 400)
        body = {"enabled": True, "revision": self.call()["revision"]}
        self.assertEqual(len(self.call("/access", body)["code"]), 12)
        self.call("/access", body, 409)
        self.call("/repair", {"ticket": "invalid", "id": "local"}, 409)
        self.call("/repair", {"command": "arbitrary"}, 400)
        self.call("/invent", {"command": "arbitrary"}, 404)
        old = self.call()["revision"]
        self.assertEqual(self.call("/access", {"enabled": False, "revision": old})["code"], "")
        self.assertFalse(self.writes)
