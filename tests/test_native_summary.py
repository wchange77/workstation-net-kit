"""Check real Linux presentation code without starting GTK, SSH or any desktop."""
import runpy
import subprocess
import sys
import tempfile
import threading
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

ROOT = Path(__file__).resolve().parents[1]


class NativeSummaryTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        repo = MagicMock()
        repo.Gtk.Window = object
        with patch.dict("sys.modules", {"gi": MagicMock(), "gi.repository": repo,
                                        "cairo": MagicMock(), "fcntl": MagicMock()}):
            cls.widget = runpy.run_path(str(ROOT / "widgets/linux/ward_widget.py"))["LinuxWardWindow"]

    def test_warning_is_not_healthy(self):
        state = SimpleNamespace(report={"summary": {"ok": 2, "warnings": 1, "total": 3, "errors": 1}})
        self.assertEqual(self.widget.compact_badge_text(state), "1/3 告警!")
        state.report["summary"] = {"ok": 1, "warnings": 1, "total": 1}
        self.assertEqual(self.widget.compact_badge_text(state), "0/1 提醒")
        state.report["summary"] = {"ok": 1, "total": 1}
        state.report["hosts"] = [{"expected_country": "demo"}]
        self.assertEqual(self.widget.compact_badge_text(state), "1/1 检查通过")
        state.report = {"summary": {"ok": 0, "total": 1, "errors": 1,
                                   "presentation": {"unconfigured": 1}}}
        self.assertEqual(self.widget.compact_badge_text(state), "未配置")

    def test_failure_is_not_permanent_loading(self):
        state = SimpleNamespace(report=None, is_refreshing=False)
        self.assertEqual(self.widget.compact_badge_text(state), "检查未完成")
        self.assertEqual(self.widget.current_mood(state), "warn")

    def test_drag_cancel_and_distant_release_are_not_taps(self):
        state = object.__new__(self.widget)
        state.pet_mascot, state.begin_move_drag = MagicMock(), MagicMock()
        state.is_pet_mode, state.toggle_mode = True, MagicMock()
        state.drag_check_threshold = lambda x, y, a, b: abs(x - a) > 5 or abs(y - b) > 5
        down = SimpleNamespace(x_root=10, y_root=10, button=1)
        far = SimpleNamespace(x_root=90, y_root=12, button=1, time=3)
        state._on_pet_press(None, down)
        state._on_pet_release(None, far)
        state.pet_mascot.assert_not_called()
        state._on_pet_press(None, down)
        state._on_pet_motion(None, far)
        state._on_pet_release(None, down)
        state.begin_move_drag.assert_called_once()
        state._on_pet_press(None, down)
        state._cancel_press()
        state._on_pet_release(None, down)
        state.pet_mascot.assert_not_called()
        state.toggle_mode.assert_not_called()
        state._on_pet_press(None, down)
        state._on_pet_release(None, down)
        state.toggle_mode.assert_called_once()
        state.pet_mascot.assert_not_called()
        state.is_pet_mode = False
        state._on_pet_press(None, down)
        state._on_pet_release(None, down)
        state.pet_mascot.assert_called_once()
        state.toggle_mode.assert_called_once()

    def test_urgent_first_stable_sort(self):
        hosts = [{"ok": True, "status": "ok"}, {"ok": True, "status": "warn"},
                 {"ok": False, "status": "error"}, {"ok": False, "reachable": False}]
        ordered = sorted(hosts, key=self.widget.host_priority)
        self.assertEqual(ordered, [hosts[2], hosts[3], hosts[1], hosts[0]])

    def test_pending_is_not_all_clear_or_a_host_failure(self):
        state = SimpleNamespace(is_refreshing=True, report={"summary": {
            "ok": 1, "total": 4, "errors": 0, "warnings": 0, "pending": 3}})
        self.assertEqual(self.widget.current_mood(state), "loading")
        self.assertIn("3 待返回", self.widget.compact_badge_text(state))
        state.is_refreshing = False
        self.assertIn("未完成", self.widget.compact_badge_text(state))

    def test_widget_publishes_a_partial_result_before_child_finishes(self):
        # The stub waits for the UI itself to acknowledge the first frame.
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            (root / "bin").mkdir()
            (root / "bin" / "wnk-fleet-probe.py").write_text("""
from pathlib import Path
import json, sys, time
assert "--progress" in sys.argv
assert "--dock" in sys.argv
ack = Path(__file__).parent.parent / 'ack'
row = {"summary":{"total":2,"pending":1,"ok":1,"errors":0,"warnings":0},
       "hosts":[{"id":"desk","ok":True}], "elapsed_ms":1, "partial":True,"pending":1}
print(json.dumps(row), flush=True)
for _ in range(100):
    if ack.exists(): break
    time.sleep(.02)
assert ack.exists()
row["summary"]={"total":2,"ok":1,"errors":1,"warnings":0,"offline":1}
row["hosts"].append({"id":"slow","ok":False})
del row["partial"], row["pending"]
print(json.dumps(row), flush=True)
""", encoding="utf-8")
            state = object.__new__(self.widget)
            state.is_refreshing = state.is_pet_mode = False
            state._card_sub = state._refresh_button = state.report = None
            state._repair_proc, state.preview = None, False
            state._readings, state._selected = [], None
            state.repo_dir, state.config_path = root, root/"fixture.json"
            state.get_mapped = lambda: True
            state._iconified = False
            updates, done = [], threading.Event()
            def paint():
                if state.report:
                    updates.append((state.is_refreshing, len(state.report["hosts"])))
                    if state.is_refreshing:
                        (root / "ack").touch()
                if not state.is_refreshing:
                    done.set()
            state._update_ui = paint
            glib = self.widget.trigger_refresh.__globals__["GLib"]
            with patch.object(glib, "idle_add", side_effect=lambda fn, *args: fn(*args)):
                state.trigger_refresh()
                self.assertTrue(done.wait(6))
            self.assertEqual(updates, [(True, 1), (False, 2)])
            self.assertIn("离线", state.compact_badge_text())

    def test_windows_refresh_is_announceable_and_gated(self):
        source = (ROOT / "widgets/windows/WardWidget.cs").read_text(encoding="utf8")
        self.assertIn('AutomationProperties.SetName(button, "刷新本机状态")', source)
        self.assertIn("SetRefreshControlsEnabled(false)", source)
        panel = (ROOT / "widgets/windows/TidePanel.cs").read_text(encoding="utf8")
        self.assertTrue("正在连接" in panel)
        self.assertTrue('NativeKey("一键连接"' in panel)
        self.assertTrue('AutomationProperties.SetName(this, title)' in panel)
        self.assertTrue('!busy && !_isRefreshing' in panel)

    def test_isolated_windows_build_never_terminates_the_running_widget(self):
        build = (ROOT / "widgets/windows/build-windows-widget.ps1").read_text(encoding="utf8")
        self.assertNotIn("Stop-Process", build)
        self.assertNotIn("taskkill", build.lower())

    def test_smoke_harness_refuses_existing_directories_before_build(self):
        with tempfile.TemporaryDirectory() as td:
            target = Path(td)
            result = subprocess.run([sys.executable, "-B", str(ROOT / "tests/native/run.py"), td],
                                    capture_output=True, text=True, timeout=6)
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("new directory", result.stderr)
            self.assertEqual(list(target.iterdir()), [])

    def test_smoke_harness_normalizes_sibling_output(self):
        with tempfile.TemporaryDirectory() as td:
            source = Path(td) / "source"
            source.mkdir()
            main = runpy.run_path(str(ROOT / "tests/native/run.py"))["main"]
            invoked = []
            def record(output, *args, **kwargs):
                invoked.append(output)
                self.assertEqual(output, output.resolve())
            with patch.dict(main.__globals__, check=record), \
                    patch.object(sys, "argv", ["run.py", str(source / "../evidence")]):
                main()
            self.assertTrue(invoked)

    def test_poll_cadence(self):
        for visible, seconds in [(True, 30), (False, 120)]:
            self.assertEqual(self.widget.poll_seconds(SimpleNamespace(get_mapped=lambda: visible, _iconified=False)), seconds)

    def test_rebuilding_a_busy_view_replaces_the_refresh_control(self):
        state = SimpleNamespace(is_refreshing=True)
        previous, current = MagicMock(), MagicMock()
        self.widget._register_refresh(state, previous)
        self.widget._register_refresh(state, current)
        self.assertIs(state._refresh_button, current)
        current.set_sensitive.assert_called_once_with(False)
        current.get_accessible.return_value.set_name.assert_called_once_with("刷新本机状态")
        state.is_refreshing = False
        self.widget._register_refresh(state, current)
        current.set_sensitive.assert_called_with(True)


if __name__ == "__main__":
    unittest.main()
