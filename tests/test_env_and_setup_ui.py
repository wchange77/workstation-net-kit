#!/usr/bin/env python3
"""Unit tests for first-run environment doctor, official installer, and local setup UI endpoints."""
from __future__ import annotations

import importlib.util
import json
import os
import stat
import tempfile
import threading
import unittest
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import patch
import urllib.error
import urllib.request
from http.server import ThreadingHTTPServer
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent


def _load(name: str, rel_path: str):
    spec = importlib.util.spec_from_file_location(name, REPO_ROOT / rel_path)
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


wnk_env = _load("test_wnk_env", "bin/wnk-env.py")
wnk_ui = _load("test_wnk_ui", "bin/wnk-ui.py")


class EnvDoctorAndInstallerTest(unittest.TestCase):
    def test_plan_is_metadata_only_and_rejects_ambiguous_targets(self):
        with tempfile.TemporaryDirectory() as td:
            cfg = Path(td) / "machine.json"
            nodes = cfg.with_name("vps-nodes.yaml")
            cfg.write_text("fixture-unreadable", encoding="utf-8")
            nodes.write_text("private-fixture", encoding="utf-8")
            with patch.object(Path, "read_text", side_effect=AssertionError("preview read data")), \
                    patch.object(Path, "read_bytes", side_effect=AssertionError("preview read bytes")):
                plan = wnk_env.setup_file_plan(cfg)
            self.assertEqual(plan["files"], {"machine": "update", "nodes": "replace", "rendered": "create"})
            self.assertEqual(plan, wnk_env.setup_file_plan(cfg))
            self.assertNotIn("fixture", json.dumps(plan))
            with self.assertRaises(ValueError):
                wnk_env.setup_file_plan(nodes)
            os.link(nodes, cfg.parent / "another-name")
            with self.assertRaises(ValueError):
                wnk_env.setup_file_plan(cfg)

    @unittest.skipIf(os.name == "nt", "symlink creation requires a Windows privilege")
    def test_plan_refuses_linked_output_directory(self):
        with tempfile.TemporaryDirectory() as td:
            cfg = Path(td) / "machine.json"
            (cfg.parent / "rendered").symlink_to(cfg.parent, target_is_directory=True)
            with self.assertRaises(ValueError):
                wnk_env.setup_file_plan(cfg)

    def test_failed_render_or_mid_save_never_partially_replaces_a_node_set(self):
        with tempfile.TemporaryDirectory() as td:
            cfg = Path(td) / "machine.json"
            payload = {"server": "demo.example.test", "credential": "sample-only"}
            render = wnk_env._load_sibling("wnk_render", "wnk-render.py")
            with patch.object(render, "render_mihomo_yaml", side_effect=ValueError("fixture error")):
                with self.assertRaises(ValueError):
                    wnk_env.save_local_vps_nodes(payload, cfg)
            self.assertFalse(list(cfg.parent.iterdir()), "failed render created local settings")
            wnk_env.save_local_vps_nodes(payload, cfg)
            targets = [cfg, cfg.with_name("vps-nodes.yaml"), cfg.parent / "rendered/mihomo-config.yaml"]
            before = {p: p.read_bytes() for p in targets}
            replace = os.replace
            failures = []
            def fail_once(src, dst):
                if Path(dst) == cfg and not failures:
                    failures.append(True)
                    raise PermissionError("file locked")
                return replace(src, dst)
            with patch.object(os, "replace", side_effect=fail_once):
                with self.assertRaises(OSError):
                    wnk_env.save_local_vps_nodes(dict(payload, expected_country="JP", credential="changed-demo"), cfg)
            self.assertTrue(failures)
            self.assertEqual({p: p.read_bytes() for p in targets}, before)
            self.assertFalse(list(cfg.parent.glob(".wnk-save-*")))

    def test_install_plans_all_os_and_reject_unknown(self):
        for os_name in ("darwin", "windows", "linux"):
            for comp in ("init", "tailscale", "mihomo", "antify", "proxybridge"):
                plan = wnk_env.get_install_plan(comp, os_name=os_name)
                self.assertEqual(plan["component"], comp)
                self.assertIn("cmd_display", plan)
                self.assertIsInstance(plan["auto_supported"], bool)
        with self.assertRaises(ValueError):
            wnk_env.get_install_plan("curl-evil-sh", os_name="linux")

    def test_dry_run_install_never_executes(self):
        with tempfile.TemporaryDirectory() as td:
            cfg = Path(td) / "machine.json"
            res = wnk_env.run_install("tailscale", dry_run=True, config_path=cfg)
            self.assertTrue(res["ok"])
            self.assertTrue(res["dry_run"])
            self.assertFalse(cfg.exists())

    def test_doctor_and_local_vps_writer_0600_no_secret_echo(self):
        with tempfile.TemporaryDirectory() as td:
            cfg = Path(td) / "machine.json"
            doc_before = wnk_env.run_doctor(cfg)
            self.assertEqual(doc_before["schema_version"], 1)
            by_id = {it["id"]: it for it in doc_before["items"]}
            self.assertEqual(by_id["machine_config"]["status"], "missing")
            self.assertEqual(by_id["vps_nodes"]["status"], "missing")

            # Initialize machine.json via run_install("init")
            init_res = wnk_env.run_install("init", dry_run=False, config_path=cfg)
            self.assertTrue(init_res["ok"])
            self.assertTrue(cfg.is_file())

            # Save local VPS nodes (primary + optional secondary) and verify 0600 + zero credential leak
            secret_a = "unit-test-secret-alpha-999"
            secret_b = "unit-test-secret-beta-888"
            saved = wnk_env.save_local_vps_nodes(
                {
                    "protocol": "hysteria2",
                    "server": "edge-a.example.test",
                    "port": 443,
                    "credential": secret_a,
                    "sni": "edge-a.example.test",
                    "secondary_server": "edge-b.example.test",
                    "secondary_port": 8443,
                    "secondary_credential": secret_b,
                    "expected_country": "US",
                },
                config_path=cfg,
            )
            self.assertTrue(saved["ok"])
            self.assertEqual(saved["node_count"], 2)
            self.assertNotIn(secret_a, json.dumps(saved))
            self.assertNotIn(secret_b, json.dumps(saved))

            nodes_path = Path(saved["nodes_file"])
            rendered_path = Path(saved["rendered_mihomo"])
            self.assertTrue(nodes_path.is_file())
            self.assertTrue(rendered_path.is_file())
            if os.name != "nt":
                self.assertEqual(stat.S_IMODE(nodes_path.stat().st_mode), 0o600)
                self.assertEqual(stat.S_IMODE(cfg.stat().st_mode), 0o600)

            verify = wnk_env._load_sibling("wnk_verify", "wnk-verify.py")
            with patch.object(verify, "run_verify", return_value={"ok": True, "issues": []}):
                doc_after = wnk_env.run_doctor(cfg)
            doc_json = json.dumps(doc_after)
            self.assertNotIn(secret_a, doc_json)
            self.assertNotIn(secret_b, doc_json)
            self.assertNotIn("edge-a.example.test", doc_json)
            by_id_after = {it["id"]: it for it in doc_after["items"]}
            self.assertEqual(by_id_after["machine_config"]["status"], "ready")
            self.assertEqual(by_id_after["vps_nodes"]["status"], "ready")


class SetupUIEndpointsTest(unittest.TestCase):
    def setUp(self):
        self.td = tempfile.TemporaryDirectory()
        self.cfg_path = Path(self.td.name) / "machine.json"
        self.state_dir = Path(self.td.name) / "state"
        handler = wnk_ui.make_handler(str(self.cfg_path), str(self.state_dir))
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), handler)
        self.port = self.server.server_address[1]
        self.base = f"http://127.0.0.1:{self.port}"
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()
        self.td.cleanup()

    def _req(self, path: str, method: str = "GET", body: dict | None = None, headers: dict | None = None):
        hdrs = dict(headers or {})
        data = None
        if body is not None:
            data = json.dumps(body).encode("utf-8")
            hdrs.setdefault("Content-Type", "application/json")
        req = urllib.request.Request(f"{self.base}{path}", data=data, headers=hdrs, method=method)
        try:
            with self.opener.open(req, timeout=5) as resp:
                return resp.status, json.loads(resp.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            return exc.code, json.loads(exc.read().decode("utf-8"))

    def _headers(self):
        return {"X-WNK-Token": self._req("/api/session")[1]["csrf_token"], "Origin": self.base}

    def test_plan_stale_and_duplicate_saves(self):
        headers = self._headers()
        unreviewed = {"server": "studio.example.test", "credential": "sample"}
        status, _ = self._req("/api/setup/vps", "POST", unreviewed, headers)
        self.assertEqual(status, 409)
        status, plan = self._req("/api/setup/plan", headers=headers)
        self.assertEqual(status, 200)
        self.assertEqual(plan["files"], dict.fromkeys(("machine", "nodes", "rendered"), "create"))
        self.assertRegex(plan["revision"], r"^[a-f0-9]{64}$")
        self.assertFalse(list(self.cfg_path.parent.iterdir()))
        self.assertNotIn(str(self.cfg_path.parent), json.dumps(plan))
        payload = {"server": "demo.example.test", "credential": "demo-secret", "revision": plan["revision"]}
        nodes = self.cfg_path.with_name("vps-nodes.yaml")
        nodes.write_text("another-edit", encoding="utf8")
        status, _ = self._req("/api/setup/vps", "POST", payload, headers)
        self.assertEqual(status, 409)
        self.assertFalse(self.cfg_path.exists())
        self.assertEqual(nodes.read_text(encoding="utf8"), "another-edit")
        _, plan = self._req("/api/setup/plan", headers=headers)
        self.assertEqual(plan["files"]["nodes"], "replace")
        payload["revision"] = plan["revision"]
        def save(_):
            return self._req("/api/setup/vps", "POST", payload, headers)
        with ThreadPoolExecutor(max_workers=2) as pool:
            replies = list(pool.map(save, range(2)))
        self.assertEqual(sorted(code for code, _ in replies), [200, 409])
        for private in ("demo-secret", "demo.example.test", self.cfg_path.parent.name, "another-edit"):
            self.assertNotIn(private, json.dumps(replies))
        _, after = self._req("/api/setup/plan", headers=headers)
        self.assertEqual(after["files"], {"machine": "update", "nodes": "replace", "rendered": "regenerate"})
        self.assertNotEqual(after["revision"], plan["revision"])
        del payload["revision"]
        self.assertEqual(save(0)[0], 409)

    def test_single_node_ignores_unused_secondary_port(self):
        headers = self._headers()
        for port in (None, ""):
            _, plan = self._req("/api/setup/plan", headers=headers)
            data = {"server": "studio.example.test", "credential": "sample",
                    "secondary_port": port, "revision": plan["revision"]}
            status, result = self._req("/api/setup/vps", "POST", data, headers)
            self.assertEqual(status, 200)
            self.assertEqual(result["node_count"], 1)

        data.update(secondary_server="backup.example.test", secondary_credential="sample", secondary_port=True)
        data["revision"] = self._req("/api/setup/plan", headers=headers)[1]["revision"]
        self.assertEqual(self._req("/api/setup/vps", "POST", data, headers)[0], 400)

    def test_invalid_plan_never_writes_or_discloses_details(self):
        headers = self._headers()
        self.assertEqual(self._req("/api/setup/plan")[0], 403)
        foreign = dict(headers, Origin="http://localhost:1")
        self.assertEqual(self._req("/api/setup/plan", headers=foreign)[0], 403)
        self.cfg_path.mkdir()
        code, body = self._req("/api/setup/plan", headers=headers)
        self.assertEqual(code, 409)
        self.assertNotIn(self.cfg_path.parent.name, json.dumps(body))

    def test_errors_cannot_echo_file_paths_or_installer_logs(self):
        headers = self._headers()
        env = wnk_ui._load_sibling("wnk_env", "wnk-env.py")
        with patch.object(env, "run_install", return_value={"ok": False, "message": "private-log"}):
            _, result = self._req("/api/setup/install", "POST", {"component": "demo"}, headers)
            self.assertFalse(result["ok"])
            self.assertNotIn("private-log", json.dumps(result))
        with patch.object(env, "run_doctor", side_effect=OSError("private-log")):
            code, result = self._req("/api/doctor")
            self.assertEqual(code, 500)
            self.assertNotIn("private-log", json.dumps(result))
        with patch.object(wnk_ui, "build_preview_payload", side_effect=ValueError("private-log")):
            code, result = self._req("/api/preview")
            self.assertEqual(code, 400)
            self.assertNotIn("private-log", json.dumps(result))
        self.assertEqual(self._req("/api/session", headers={"Host": "other.example.test"})[0], 403)

    def test_doctor_csrf_and_setup_endpoints(self):
        st, doc = self._req("/api/doctor")
        self.assertEqual(st, 200)
        self.assertIn("summary", doc)
        self.assertIn("items", doc)

        # POST without CSRF token must be rejected (403)
        st_no_tok, _ = self._req("/api/setup/install", method="POST", body={"component": "tailscale", "dry_run": True})
        self.assertEqual(st_no_tok, 403)

        # Fetch per-process CSRF token
        st_sess, sess = self._req("/api/session")
        self.assertEqual(st_sess, 200)
        tok = sess["csrf_token"]
        _, plan = self._req("/api/setup/plan", headers={"X-WNK-Token": tok})
        self.assertTrue(len(tok) >= 16)

        # POST with hostile Origin must still be rejected (403)
        st_bad_org, _ = self._req(
            "/api/setup/install",
            method="POST",
            body={"component": "tailscale", "dry_run": True},
            headers={"X-WNK-Token": tok, "Origin": "https://evil.example"},
        )
        self.assertEqual(st_bad_org, 403)

        # Valid dry-run install succeeds (200)
        st_ok, res_ok = self._req(
            "/api/setup/install",
            method="POST",
            body={"component": "tailscale", "dry_run": True},
            headers={"X-WNK-Token": tok, "Origin": self.base},
        )
        self.assertEqual(st_ok, 200)
        self.assertTrue(res_ok["ok"])
        self.assertTrue(res_ok["dry_run"])

        # Valid local VPS save writes files and does not echo secret
        secret = "ui-test-vless-uuid-0001"
        st_vps, res_vps = self._req(
            "/api/setup/vps",
            method="POST",
            body={
                "protocol": "vless",
                "revision": plan["revision"],
                "server": "node1.example.test",
                "port": 443,
                "credential": secret,
                "sni": "node1.example.test",
                "expected_country": "JP",
            },
            headers={"X-WNK-Token": tok, "Origin": self.base},
        )
        self.assertEqual(st_vps, 200)
        self.assertTrue(res_vps["ok"])
        self.assertNotIn(secret, json.dumps(res_vps))
        self.assertTrue((Path(self.td.name) / "vps-nodes.yaml").is_file())
        self.assertTrue((Path(self.td.name) / "rendered" / "mihomo-config.yaml").is_file())


if __name__ == "__main__":
    unittest.main()
