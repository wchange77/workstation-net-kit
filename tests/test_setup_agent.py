#!/usr/bin/env python3
"""Unit and loopback HTTP tests for the local Cindy Conversational Setup Agent."""
from __future__ import annotations

import base64
import gzip
import hashlib
import importlib.util
import io
import json
import os
import stat
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from pathlib import Path
from unittest.mock import patch

REPO_ROOT = Path(__file__).resolve().parent.parent


def _load(name: str, rel_path: str):
    spec = importlib.util.spec_from_file_location(name, REPO_ROOT / rel_path)
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


AGENT = _load("test_wnk_setup_agent", "bin/wnk-setup-agent.py")
UI = _load("test_wnk_ui_agent", "bin/wnk-ui.py")


class SetupAgentParserTest(unittest.TestCase):
    def test_parses_all_supported_proxy_uri_schemes_without_echoing_secrets(self):
        hy2_secret = "hy2-demo-secret-111"
        vless_uuid = "11111111-2222-3333-4444-555555555555"
        ss_secret = "ss-demo-secret-333"
        trojan_secret = "trojan-demo-secret-444"

        ss_b64 = base64.urlsafe_b64encode(f"aes-256-gcm:{ss_secret}".encode()).decode().rstrip("=")
        samples = [
            (
                f"朋友给了这个：hysteria2://{hy2_secret}@edge1.example.test:443?sni=sni.example.test&obfs=salamander&obfs-password=obfs1#🇺🇸洛杉矶主线",
                "hysteria2",
                "US",
                hy2_secret,
            ),
            (
                f"vless://{vless_uuid}@edge2.example.test:8443?security=reality&sni=www.example.test&fp=chrome&pbk=PUBKEYDEMO&sid=abcd&type=tcp#🇯🇵东京",
                "vless",
                "JP",
                vless_uuid,
            ),
            (
                f"ss://{ss_b64}@edge3.example.test:8388#新加坡节点",
                "ss",
                "SG",
                ss_secret,
            ),
            (
                f"trojan://{trojan_secret}@edge4.example.test:443?sni=t.example.test&type=ws&path=/ws#香港备用",
                "trojan",
                "HK",
                trojan_secret,
            ),
        ]

        for raw, expected_proto, expected_cc, secret in samples:
            with self.subTest(proto=expected_proto):
                public = AGENT.parse_node_input(raw, include_internal=False)
                self.assertEqual(public["status"], "ok")
                self.assertEqual(public["node_count"], 1)
                self.assertEqual(public["expected_country"], expected_cc)
                self.assertEqual(public["nodes"][0]["protocol"], expected_proto)
                self.assertNotIn(secret, json.dumps(public))
                self.assertNotIn("edge", json.dumps(public))

                internal = AGENT.parse_node_input(raw, include_internal=True)
                self.assertIn("proxies:", internal["_nodes_yaml"])
                self.assertIn(secret, internal["_nodes_yaml"])

    def test_parses_base64_subscription_and_legacy_ss(self):
        legacy = base64.b64encode(b"chacha20-ietf-poly1305:legacy-pass-777@ss.example.test:9443").decode()
        sub_blob = base64.b64encode(
            f"hy2://pw1@a.example.test:443#US-Primary\nss://{legacy}#GB-Backup\n".encode()
        ).decode()
        parsed = AGENT.parse_node_input(sub_blob, include_internal=True)
        self.assertEqual(parsed["status"], "ok")
        self.assertEqual(parsed["source_kind"], "base64-subscription")
        self.assertEqual(parsed["node_count"], 2)
        self.assertEqual(parsed["expected_country"], "US")
        self.assertEqual(parsed["nodes"][1]["protocol"], "ss")
        self.assertIn("legacy-pass-777", parsed["_nodes_yaml"])

    def test_parses_clash_yaml_and_multi_turn_conversational_text(self):
        yaml_cred = "yaml-fixture-demo-only"
        yaml_snippet = (
            "proxies:\n"
            '  - name: "Tokyo-HY2"\n'
            "    type: hysteria2\n"
            '    server: "jp.example.test"\n'
            "    port: 443\n"
            f'    password: "{yaml_cred}"\n'
        )
        res_y = AGENT.parse_node_input(yaml_snippet, include_internal=False)
        self.assertEqual(res_y["status"], "ok")
        self.assertEqual(res_y["source_kind"], "clash-yaml")
        self.assertEqual(res_y["expected_country"], "JP")
        self.assertNotIn(yaml_cred, json.dumps(res_y))

        turn1 = AGENT.parse_node_input("服务器 mynode.example.test 端口 8443", include_internal=False)
        self.assertEqual(turn1["status"], "incomplete")
        self.assertIn("credential", turn1["missing"])

        turn2 = AGENT.parse_node_input("服务器 mynode.example.test 端口 8443\nsuperpass999", include_internal=True)
        self.assertEqual(turn2["status"], "ok")
        self.assertEqual(turn2["nodes"][0]["port"], 8443)
        self.assertIn("superpass999", turn2["_nodes_yaml"])

    def test_official_mihomo_installer_verifies_sha256_and_blocks_bad_hosts(self):
        with self.assertRaises(ValueError):
            AGENT._fetch_allowlisted_bytes("https://evil.example.com/mihomo.gz")

        with tempfile.TemporaryDirectory() as td:
            fake_bin = b"#!/bin/sh\necho mihomo-demo\n"
            gz_buf = io.BytesIO()
            with gzip.GzipFile(fileobj=gz_buf, mode="wb") as gz:
                gz.write(fake_bin)
            gz_bytes = gz_buf.getvalue()
            good_sha = hashlib.sha256(gz_bytes).hexdigest()

            os_norm = AGENT._norm_os()
            arch = AGENT._norm_arch()
            ext = ".zip" if os_norm == "windows" else ".gz"
            if ext == ".zip":
                import zipfile
                zbuf = io.BytesIO()
                with zipfile.ZipFile(zbuf, "w") as zf:
                    zf.writestr("mihomo.exe", b"MZ-demo")
                gz_bytes = zbuf.getvalue()
                good_sha = hashlib.sha256(gz_bytes).hexdigest()

            release_json = json.dumps({
                "tag_name": "v1.19.0",
                "assets": [{
                    "name": f"mihomo-{os_norm}-{arch}-v1.19.0{ext}",
                    "browser_download_url": f"https://github.com/MetaCubeX/mihomo/releases/download/v1.19.0/mihomo{ext}",
                    "digest": f"sha256:{good_sha}",
                }],
            }).encode("utf-8")

            def fake_fetch(url, timeout=15.0, max_bytes=1024):
                return release_json if "api.github.com" in url else gz_bytes

            target = Path(td) / ("mihomo.exe" if os_norm == "windows" else "mihomo")
            env_mod = AGENT._load_sibling("wnk_env", "wnk-env.py")
            with patch.object(env_mod, "_find_mihomo_bin", return_value=None), \
                    patch.object(AGENT, "_user_mihomo_bin_path", return_value=target), \
                    patch.object(AGENT.shutil, "which", return_value=None), \
                    patch.object(AGENT.subprocess, "run") as run_mock:
                run_mock.return_value.returncode = 0
                res = AGENT.install_mihomo_official(Path(td) / "machine.json", fetcher=fake_fetch)
            self.assertTrue(res["ok"])
            self.assertEqual(res["method"], "github-release")
            self.assertTrue(target.is_file())


class SetupAgentHttpEndpointsTest(unittest.TestCase):
    def setUp(self):
        self.td = tempfile.TemporaryDirectory()
        self.cfg_path = Path(self.td.name) / "machine.json"
        self.state_dir = Path(self.td.name) / "state"
        handler = UI.make_handler(str(self.cfg_path), str(self.state_dir))
        self.server = UI.LoopbackServer(0, handler)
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
            with self.opener.open(req, timeout=8) as resp:
                return resp.status, json.loads(resp.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            try:
                return exc.code, json.loads(exc.read().decode("utf-8"))
            finally:
                exc.close()

    def _headers(self):
        _, sess = self._req("/api/session")
        return {"X-WNK-Token": sess["csrf_token"], "Origin": self.base}

    def test_agent_inspect_parse_save_and_csrf_guards(self):
        # Inspect works on fresh machine without exposing filesystem paths
        st, info = self._req("/api/agent/inspect")
        self.assertEqual(st, 200)
        self.assertTrue(info["ok"])
        self.assertFalse(info["configured"])
        self.assertNotIn(self.td.name, json.dumps(info))

        # POST without CSRF must be 403
        st_unauth, _ = self._req("/api/agent/parse", "POST", {"text": "hy2://a@b.test:443"})
        self.assertEqual(st_unauth, 403)

        headers = self._headers()
        demo_cred = "agent-http-fixture-555"
        uri = f"hy2://{demo_cred}@node.example.test:443?sni=node.example.test#🇯🇵日本主线"
        st_p, parsed = self._req("/api/agent/parse", "POST", {"text": uri}, headers)
        self.assertEqual(st_p, 200)
        self.assertEqual(parsed["status"], "ok")
        self.assertEqual(parsed["expected_country"], "JP")
        self.assertNotIn(demo_cred, json.dumps(parsed))

        # Save without revision must 409
        st_norev, _ = self._req("/api/agent/save", "POST", {"raw_nodes": uri}, headers)
        self.assertEqual(st_norev, 409)

        # Save with fresh plan revision writes 0600 files cleanly with simple profile
        _, plan = self._req("/api/setup/plan", headers=headers)
        st_s, saved = self._req(
            "/api/agent/save",
            "POST",
            {
                "revision": plan["revision"],
                "profile": "simple",
                "remote_desktop": "todesk",
                "raw_nodes": uri,
            },
            headers,
        )
        self.assertEqual(st_s, 200)
        self.assertTrue(saved["ok"])
        self.assertEqual(saved["node_count"], 1)
        self.assertEqual(saved["expected_country"], "JP")
        self.assertEqual(saved["remote_desktop"], "todesk")
        self.assertNotIn(demo_cred, json.dumps(saved))
        self.assertNotIn(self.td.name, json.dumps(saved))

        cfg = json.loads(self.cfg_path.read_text(encoding="utf-8"))
        self.assertEqual(cfg["remote_desktop_bypass"]["preset"], "todesk")
        self.assertFalse(cfg["tailscale"]["enabled"])
        self.assertIn(cfg["proxy"]["per_app_router"], ("system-proxy", "none"))
        if os.name != "nt":
            self.assertEqual(stat.S_IMODE(self.cfg_path.stat().st_mode), 0o600)
            self.assertEqual(stat.S_IMODE(self.cfg_path.with_name("vps-nodes.yaml").stat().st_mode), 0o600)

    def test_agent_apply_keeps_fuse_token_server_side_and_gates_confirm(self):
        headers = self._headers()
        agent_mod = UI._load_sibling("wnk_setup_agent", "wnk-setup-agent.py")
        secret_tok = "SERVER_ONLY_FUSE_TOKEN_XYZ"
        with patch.object(
            agent_mod,
            "apply_proxy_from_ui",
            return_value=({"ok": True, "status": "armed", "fuse_secs": 60}, (secret_tok, "ui-apply:demo")),
        ):
            st_a, res_a = self._req("/api/agent/apply", "POST", {"fuse_secs": 60}, headers)
        self.assertEqual(st_a, 200)
        self.assertTrue(res_a["ok"])
        self.assertIn("confirm_handle", res_a)
        self.assertNotIn(secret_tok, json.dumps(res_a))

        handle = res_a["confirm_handle"]
        with patch.object(
            agent_mod,
            "confirm_proxy_from_ui",
            return_value={"ok": False, "reason": "blocked", "blocking_count": 1},
        ) as conf_mock:
            st_b, res_b = self._req("/api/agent/confirm", "POST", {"confirm_handle": handle}, headers)
        self.assertEqual(st_b, 200)
        self.assertFalse(res_b["ok"])
        self.assertEqual(res_b["reason"], "blocked")
        conf_mock.assert_called_once()
        self.assertEqual(conf_mock.call_args.args[2], secret_tok)

        with patch.object(
            agent_mod,
            "confirm_proxy_from_ui",
            return_value={"ok": True, "status": "confirmed"},
        ):
            st_c, res_c = self._req("/api/agent/confirm", "POST", {"confirm_handle": handle}, headers)
        self.assertEqual(st_c, 200)
        self.assertTrue(res_c["ok"])

        # Handle is one-time use after confirmation
        st_reuse, _ = self._req("/api/agent/confirm", "POST", {"confirm_handle": handle}, headers)
        self.assertEqual(st_reuse, 409)


if __name__ == "__main__":
    unittest.main()
