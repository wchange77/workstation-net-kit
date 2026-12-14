"""Settings belong to their own host, do not launch a browser or reuse a foreign session."""
import http.client
import json
import os
from pathlib import Path
import runpy
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
UI = ROOT / "bin" / "wnk-ui.py"


class OwnedPanelTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name)
        self.command = [sys.executable, "-B", str(UI), "--embedded",
                        "--config", str(self.home/"machine.json"), "--fleet", str(self.home/"fleet.json"),
                        "--state-dir", str(self.home/"recovery"), "--lock-dir", str(self.home/"cache")]
        self.env = dict(os.environ, HOME=tmp.name, USERPROFILE=tmp.name, PYTHONUTF8="1")

    def test_owner_port_health_ui_and_eof(self):
        with subprocess.Popen(self.command, env=self.env, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                              stderr=subprocess.PIPE) as child:
            try:
                line = child.stdout.readline(128)
                self.assertRegex(line.strip(), rb"^WNK-EMBED/1 \d+ \d+$")
                pid, port = map(int, line.split()[1:])
                self.assertEqual(pid, child.pid)
                self.assertTrue(0 < port <= 65535)
                client = http.client.HTTPConnection("127.0.0.1", port, timeout=6)
                client.request("GET", "/api/health")
                health = json.loads(client.getresponse().read())
                self.assertTrue(health["loopback"])
                self.assertEqual(health["pid"], child.pid)
                client.request("GET", "/?panel=1&role=1")
                r = client.getresponse()
                body = r.read()
                self.assertEqual(r.status, 200)
                self.assertEqual(r.getheader("X-Frame-Options"), "DENY")
                for view in ("overview", "inspect", "setup", "fleet"):
                    self.assertTrue(f'id="view-{view}"'.encode() in body)
                client.request("GET", "/api/fleet")
                r = client.getresponse()
                r.read()
                self.assertEqual(r.status, 403, "embedding must not remove browser session checks")
                client.request("GET", "/api/health", headers={"Origin": "https://example.invalid"})
                r = client.getresponse()
                r.read()
                self.assertEqual(r.status, 403)
                client.close()
            finally:
                child.stdin.close()
                child.wait(timeout=8)
            self.assertEqual(child.returncode, 0)
        self.assertFalse((self.home/"cache/ui-instance.json").exists())
        self.assertFalse((self.home/"machine.json").exists())
        self.assertFalse((self.home/"fleet.json").exists())

    def test_no_implicit_open_or_foreign_instance(self):
        for opt in ("--app", "--open", "--open-looks", "--allow-multiple"):
            r = subprocess.run(self.command + [opt], env=self.env, stdin=subprocess.DEVNULL,
                               capture_output=True, timeout=6)
            self.assertEqual(r.returncode, 2)
            self.assertNotIn(b"WNK-EMBED/1", r.stdout)

    def test_sdk_rejects_unverified_input_before_extracting(self):
        from unittest.mock import patch
        stage = runpy.run_path(str(ROOT / "widgets/windows/webview.py"))["stage"]
        package = self.home / "wrong.nupkg"
        package.write_bytes(b"not a trusted browser")
        with patch.dict(os.environ, WNK_WEBVIEW2_PACKAGE=str(package)):
            with self.assertRaisesRegex(ValueError, "checksum"):
                stage(self.home)
        self.assertEqual(list(self.home.iterdir()), [package])
