#!/usr/bin/env python3
"""Behavior tests for bin/wnk-ui.py loopback dashboard and secret redaction."""
from __future__ import annotations

import importlib.util
import json
import sys
import tempfile
import threading
import time
import unittest
import urllib.error
import urllib.request
from http.server import ThreadingHTTPServer
from pathlib import Path
from unittest.mock import patch

REPO = Path(__file__).resolve().parent.parent


def load_mod(name: str, rel_path: str):
    spec = importlib.util.spec_from_file_location(name, REPO / rel_path)
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


UI = load_mod("wnk_ui", "bin/wnk-ui.py")
OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}))


class TestWnkUI(unittest.TestCase):
    def test_loopback_startup_does_not_wait_for_reverse_dns(self):
        with patch("socket.getfqdn", side_effect=AssertionError("loopback startup requested reverse DNS")), \
                patch.object(ThreadingHTTPServer, "serve_forever", autospec=True) as serve:
            self.assertEqual(UI.main(["--port", "0", "--allow-multiple"]), 0)
            server = serve.call_args.args[0]
            self.assertEqual(server.server_name, "127.0.0.1")
            self.assertGreater(server.server_port, 0)
            self.assertEqual(server.server_address, (server.server_name, server.server_port))

    def test_fuse_rejects_damaged_data_and_never_echoes_diagnostics(self):
        with tempfile.TemporaryDirectory() as td:
            record = Path(td) / "fuse.json"
            self.assertEqual(UI.read_fuse_summary(td)["status"], "idle")
            for invalid in (None, [], {}, {"status": "future"}, {"status": ["armed"]},
                            *({"status": "armed", "deadline": value}
                              for value in (None, True, "42", 0, {}, float("nan"), float("inf")))):
                record.write_text(json.dumps(invalid), encoding="utf-8")
                self.assertEqual(UI.read_fuse_summary(td)["status"], "corrupted")
            record.write_text(json.dumps({"status": "armed", "deadline": time.time() - 1}), encoding="utf-8")
            summary = UI.read_fuse_summary(td)
            self.assertEqual((summary["status"], summary["remaining_sec"]), ("armed", 0))
            record.write_text(json.dumps({"status": "rollback_failed", "reason": "raw-fixture",
                                          "errors": ["raw-fixture"], "fuse_secs": "raw-fixture"}), encoding="utf-8")
            summary = UI.read_fuse_summary(td)
            self.assertEqual(summary["status"], "rollback_failed")
            self.assertNotIn("raw-fixture", json.dumps(summary))

    def test_recovery_readback_survives_unreadable_machine(self):
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / "machine.json"
            path.write_text("{", encoding="utf-8")
            record = Path(td) / "fuse.json"
            server, base, thread = self._start_server(str(path), td)
            try:
                for status in ("armed", "rolled_back", "rollback_failed"):
                    record.write_text(json.dumps({"status": status, "deadline": time.time() - 2,
                                                  "reason": "raw-fixture"}), encoding="utf-8")
                    with self.assertRaises(urllib.error.HTTPError) as error:
                        OPENER.open(base + "/api/status", timeout=5)
                    with error.exception as response:
                        body = json.load(response)
                    self.assertEqual(body["fuse"]["status"], status)
                    self.assertNotIn("raw-fixture", json.dumps(body))
                    self.assertNotIn("report", body)
            finally:
                server.shutdown()
                server.server_close()
                thread.join(timeout=5)

    def test_config_revision_is_opaque_and_changes_without_a_route_rename(self):
        with tempfile.TemporaryDirectory() as td:
            cfg = Path(td) / "machine.json"
            check = UI._load_sibling("wnk_verify", "wnk-verify.py")
            with patch.object(check, "run_verify", return_value={"ok": True, "issues": []}):
                def revision():
                    return UI.build_status_payload(str(cfg), td)["config_revision"]
                cfg.write_text("{}", encoding="utf8")
                old = revision()
                self.assertRegex(old, r"^[a-f0-9]{64}$")
                self.assertEqual(old, revision())
                cfg.write_text('{"proxy":{"expected_country":"US"}}', encoding="utf8")
                self.assertNotEqual(revision(), old)

    def _start_server(self, cfg_path: str, state_dir: str) -> tuple[ThreadingHTTPServer, str, threading.Thread]:
        srv = UI.LoopbackServer(0, UI.make_handler(cfg_path, state_dir))
        port = srv.server_address[1]
        t = threading.Thread(target=srv.serve_forever, daemon=True)
        t.start()
        return srv, f"http://127.0.0.1:{port}", t

    def test_static_assets_security_headers_and_traversal_block(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            srv, base, t = self._start_server(str(Path(td) / "missing.json"), str(Path(td) / "state"))
            try:
                for path, ctype in (("/", "text/html"), ("/style.css", "text/css"), ("/app.js", "application/javascript"),
                                    ("/ward-state.js", "application/javascript"), ("/ward-controls.js", "application/javascript"),
                                    ("/ward-text.js", "application/javascript"),
                                    ("/ward-fleet.css", "text/css"),
                                    ("/ward-inside.css", "text/css"),
                                    ("/ward-agent.css", "text/css"),
                                    ("/ward-fleet.js", "application/javascript"),
                                    ("/ward-agent.js", "application/javascript"),
                                    ("/ward-pilot.js", "application/javascript"),
                                    ("/rowan.k2d", "application/octet-stream"),
                                    ("/rowan-pin.webp", "image/webp"),
                                    ("/ward-actions.png", "image/png"),
                                    ("/ward-evidence.js", "application/javascript"),
                                    ("/ward-motion.css", "text/css"),
                                    ("/ward-clips.js", "application/javascript"),
                                    ("/ward-motion.js", "application/javascript"),
                                    ("/ward-mesh.js", "application/javascript"),
                                    ("/ward-paint.js", "application/javascript"),
                                    ("/ward-scene.js", "application/javascript"),
                                    ("/ward.svg", "image/svg+xml"),
                                    ("/coast.webp", "image/webp")):
                    with OPENER.open(base + path, timeout=5) as r:
                        self.assertEqual(r.status, 200)
                        self.assertIn(ctype, r.headers.get("Content-Type", ""))
                        self.assertEqual(r.headers.get("X-Frame-Options"), "DENY")
                        self.assertEqual(r.headers.get("X-Content-Type-Options"), "nosniff")
                        self.assertIn("default-src 'self'", r.headers.get("Content-Security-Policy", ""))
                        if path == "/rowan.k2d":
                            self.assertEqual(r.read(), (UI.UI_DIR / "rowan.k2d").read_bytes())
                            continue
                        if path == "/ward-actions.png":
                            self.assertEqual(r.read(), (UI.REPO_ROOT / "widgets" / "ward-actions.png").read_bytes())
                            continue
                        if path.endswith(".webp"):
                            image = r.read()
                            self.assertEqual((image[:4], image[8:12]), (b"RIFF", b"WEBP"))
                            self.assertLess(len(image), 512 * 1024)
                            continue
                        body = r.read().decode("utf-8")
                        self.assertTrue(len(body) > 100)
                        if path == "/":
                            self.assertIn('id="drawer-matrix"', body)
                            self.assertIn('id="drawer-preview"', body)
                            self.assertIn('id="looks"', body)
                            self.assertIn('id="view-fleet"', body)
                            self.assertIn('id="agent-setup"', body)
                            self.assertIn('id="pilot-touch"', body)
                            self.assertNotIn("FleetRehearsal", body)
                            self.assertLess(body.index('/ward-state.js'), body.index('/ward-controls.js'))
                            self.assertLess(body.index('/ward-controls.js'), body.index('/app.js'))
                        elif path == "/ward.svg":
                            self.assertNotIn("<script", body)
                            self.assertNotRegex(body, r'href="(?!#portrait")')
                        elif path == "/app.js":
                            self.assertIn("visibilitychange", body)
                            self.assertIn("VISIBLE_POLL_MS = 30000", body)
                            self.assertIn("HIDDEN_POLL_MS = 120000", body)

                with self.assertRaises(urllib.error.HTTPError) as ctx:
                    OPENER.open(base + "/../bin/wnk-ui.py", timeout=5)
                self.assertEqual(ctx.exception.code, 404)
                ctx.exception.close()
                for private in ("/fleet.json", "/device-link.json", "/rowan.psd", "/sample.k2d"):
                    with self.assertRaises(urllib.error.HTTPError) as ctx:
                        OPENER.open(base + private, timeout=5)
                    self.assertEqual(ctx.exception.code, 404)
                    ctx.exception.close()
            finally:
                srv.shutdown()
                srv.server_close()
                t.join(timeout=2)

    def test_api_status_and_preview_redact_secrets_and_fuse_tokens(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            cfg = json.loads((REPO / "templates/machine.example.json").read_text(encoding="utf-8"))
            cfg["proxy"]["controller_secret"] = "SUPER_SECRET_NEVER_EXPOSE_999"
            cfg["proxy"]["config_path"] = str(Path(td) / "nonexistent-mihomo.yaml")
            cfg_p = Path(td) / "machine.json"
            cfg_p.write_text(json.dumps(cfg), encoding="utf-8")

            st_d = Path(td) / "state"
            st_d.mkdir()
            (st_d / "fuse.json").write_text(json.dumps({
                "token": "SECRET_FUSE_TOKEN_777",
                "status": "armed",
                "deadline": time.time() + 45,
                "fuse_secs": 60,
            }), encoding="utf-8")

            # Exercise the real handler and redactor, not the host's installed networking tools.
            verifier = UI._load_sibling("wnk_verify", "wnk-verify.py")
            fake = patch.object(verifier, "run_verify", return_value={"ok": True, "issues": []})
            fake.start()
            self.addCleanup(fake.stop)
            srv, base, t = self._start_server(str(cfg_p), str(st_d))
            try:
                with OPENER.open(base + "/api/status?live=0", timeout=15) as r:
                    raw = r.read().decode("utf-8")
                    self.assertNotIn("SUPER_SECRET_NEVER_EXPOSE_999", raw)
                    self.assertNotIn("SECRET_FUSE_TOKEN_777", raw)
                    data = json.loads(raw)
                    self.assertTrue(data["configured"])
                    self.assertEqual(data["machine_config"]["proxy"]["controller_secret"], "***REDACTED***")
                    self.assertEqual(data["fuse"]["status"], "armed")
                    self.assertGreater(data["fuse"]["remaining_sec"], 0)

                for target in ("mihomo", "proxybridge", "antify", "shell-env", "chrome-policy"):
                    with OPENER.open(f"{base}/api/preview?target={target}", timeout=5) as r:
                        raw_p = r.read().decode("utf-8")
                        self.assertNotIn("SUPER_SECRET_NEVER_EXPOSE_999", raw_p)
                        obj = json.loads(raw_p)
                        self.assertTrue(obj["ok"])
                        self.assertTrue(len(obj["content"]) > 20)

                with self.assertRaises(urllib.error.HTTPError) as ctx:
                    OPENER.open(base + "/api/preview?target=unknown", timeout=5)
                self.assertEqual(ctx.exception.code, 400)
                ctx.exception.close()
            finally:
                srv.shutdown()
                srv.server_close()
                t.join(timeout=2)

    def test_api_status_handles_unconfigured_host_cleanly(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            srv, base, t = self._start_server(str(Path(td) / "nope.json"), str(Path(td) / "state"))
            try:
                with OPENER.open(base + "/api/status", timeout=5) as r:
                    data = json.loads(r.read().decode("utf-8"))
                    self.assertFalse(data["configured"])
                    self.assertEqual(data["presentation"]["local"], "unconfigured")
                    self.assertEqual(data["fuse"]["status"], "idle")
            finally:
                srv.shutdown()
                srv.server_close()
                t.join(timeout=2)

    def test_bad_configuration_is_not_an_onboarding_response(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            config = Path(td) / "missing-private-location.json"
            config.write_text("{", encoding="utf8")
            srv, base, t = self._start_server(str(config), str(Path(td) / "state"))
            try:
                with self.assertRaises(urllib.error.HTTPError) as ctx:
                    OPENER.open(base + "/api/status", timeout=5)
                with ctx.exception as response:
                    self.assertEqual(response.code, 500)
                    body = json.load(response)
                    self.assertEqual(body.pop("fuse")["status"], "idle")
                    self.assertIsInstance(body.pop("timestamp"), int)
                    self.assertEqual(body, {"ok": False, "error": "status unavailable"})
            finally:
                srv.shutdown()
                srv.server_close()
                t.join(timeout=5)

    def test_single_instance_lock_reuses_live_server_without_spawning_duplicate(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            lock_dir = Path(td) / "lock"
            srv, base, t = self._start_server(str(Path(td) / "missing.json"), str(Path(td) / "state"))
            port = srv.server_address[1]
            lock1 = UI.SingleInstanceLock(lock_dir)
            try:
                ok1, existing1 = lock1.acquire()
                self.assertTrue(ok1)
                self.assertIsNone(existing1)
                lock1.write_metadata(port, base + "/")

                # Second lock attempt in the same lock_dir MUST detect active instance
                lock2 = UI.SingleInstanceLock(lock_dir)
                ok2, existing2 = lock2.acquire()
                self.assertFalse(ok2)
                assert existing2 is not None
                self.assertEqual(existing2["url"], base + "/")
                self.assertTrue(existing2["alive"])

                # CLI main() MUST exit 0 cleanly by reusing existing single instance
                rc = UI.main(["--port", "0", "--lock-dir", str(lock_dir), "--config", str(Path(td) / "missing.json")])
                self.assertEqual(rc, 0)
                for section in ("setup", "looks"):
                    with patch.object(UI, "open_widget_window") as launch:
                        rc = UI.main(["--app","--open-"+section,"--lock-dir",str(lock_dir)])
                        self.assertEqual(rc, 0)
                        launch.assert_called_once_with(base + "/#" + section, prefer_app=True)
            finally:
                lock1.release()
                srv.shutdown()
                srv.server_close()
                t.join(timeout=2)

            # After release, acquiring again succeeds cleanly
            lock3 = UI.SingleInstanceLock(lock_dir)
            try:
                ok3, _ = lock3.acquire()
                self.assertTrue(ok3)
            finally:
                lock3.release()


if __name__ == "__main__":
    unittest.main()
