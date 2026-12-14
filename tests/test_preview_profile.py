"""Side-by-side application session: only scratch files, never the installed widget."""
import json
import os
import shutil
from pathlib import Path
import subprocess
import sys
import tempfile
import time
import unittest

from test_ui import OPENER

ROOT = Path(__file__).resolve().parents[1]


class PreviewProfileTests(unittest.TestCase):
    @unittest.skipUnless(sys.platform.startswith("linux"), "Linux side-by-side launcher")
    def test_linux_preview_creates_only_a_local_launcher_without_autostart(self):
        with tempfile.TemporaryDirectory() as td:
            work = Path(td) / "test installation"
            home = Path(td) / "home"
            home.mkdir()
            for part in ("widgets/linux", "ui", "tests"):
                shutil.copytree(ROOT / part, work / part)
            env = dict(os.environ, HOME=str(home))
            script = ["bash", str(work / "widgets/linux/install-linux-widget.sh"), "--side-by-side"]
            result = subprocess.run(script, cwd=work, env=env, capture_output=True, timeout=18)
            self.assertEqual(result.returncode, 0)
            self.assertTrue((work / "app/Practice.html").is_file())
            gallery = (work / "app/Practice.html").read_text(encoding="utf-8")
            frame = gallery.split('<script id="widget-source" type="application/json">', 1)[1].split("</script>", 1)[0]
            offline = json.loads(frame)
            self.assertTrue('id="fleet-keys"' in offline)
            self.assertFalse('url("/ward-actions.png")' in offline)
            self.assertTrue(os.access(work / "app/WardPreview", os.X_OK))
            for command in (script, script + ["--autostart"]):
                self.assertNotEqual(subprocess.run(command, env=env, capture_output=True, timeout=6).returncode, 0)
            self.assertFalse((home / ".config/autostart").exists())
            self.assertFalse((home / ".local/bin/wnk-ward-widget").exists())

    def test_managed_window_uses_a_private_profile_and_closes_on_parent_eof(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            args = [sys.executable, "-B", str(ROOT / "bin/wnk-ui.py"), "--port", "0", "--exit-on-eof",
                    "--config", str(root / "machine.json"), "--fleet", str(root / "fleet.json"),
                    "--state-dir", str(root / "recovery"), "--lock-dir", str(root / "session")]
            with subprocess.Popen(args, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE) as preview:
                try:
                    meta = root / "session/ui-instance.json"
                    limit = time.monotonic() + 10
                    while not meta.is_file() and preview.poll() is None and time.monotonic() < limit:
                        time.sleep(.05)
                    self.assertTrue(meta.is_file(), "missing preview instance")
                    info = json.loads(meta.read_bytes())
                    self.assertEqual(info["pid"], preview.pid)
                    self.assertTrue(info["url"].startswith("http://127.0.0.1:"))
                    with OPENER.open(info["url"]+"api/health", timeout=5) as response:
                        self.assertEqual(json.load(response)["pid"], preview.pid)
                    duplicate = subprocess.run(args, capture_output=True, timeout=10)
                    self.assertEqual(duplicate.returncode, 0)
                    self.assertIsNone(preview.poll())
                finally:
                    preview.stdin.close()
                    try:
                        preview.wait(6)
                    except subprocess.TimeoutExpired:
                        preview.terminate()  # only the isolated child created by this test
                        raise
                self.assertEqual(preview.returncode, 0)
                self.assertFalse(meta.exists())
                self.assertFalse((root / "machine.json").exists())
                self.assertFalse((root / "fleet.json").exists())

    @unittest.skipUnless(os.name == "nt", "Windows preview")
    def test_side_by_side_build_is_new_and_cannot_register_startup(self):
        with tempfile.TemporaryDirectory() as td:
            launch = ["powershell.exe", "-NoProfile", "-NonInteractive", "-File",
                      str(ROOT / "widgets/windows/build-windows-widget.ps1"), "-SideBySide"]
            dest = Path(td) / "new preview"
            result = subprocess.run(launch + ["-OutDir", str(dest)], capture_output=True, timeout=45)
            self.assertEqual(result.returncode, 0)
            self.assertTrue((dest / "WardPreview.exe").is_file())
            self.assertTrue((dest / "Practice.html").is_file())
            self.assertFalse((dest / "WardWidget.exe").exists())
            before = (dest / "WardPreview.exe").read_bytes()
            second = subprocess.run(launch + ["-OutDir", str(dest)], capture_output=True, timeout=12)
            self.assertNotEqual(second.returncode, 0)
            self.assertEqual((dest / "WardPreview.exe").read_bytes(), before)
            source = (ROOT / "widgets/windows/build-windows-widget.ps1").read_text(encoding="utf-8-sig")
            self.assertIn("$SideBySide -and $RegisterStartup", source)
            self.assertLess(source.index("$SideBySide -and $RegisterStartup"), source.index("Set-ItemProperty"))
