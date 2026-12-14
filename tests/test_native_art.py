"""Native clients share one local motion atlas. No production config is needed."""
import struct
import unittest
from pathlib import Path


class NativeArtTests(unittest.TestCase):
    def test_all_shells_have_the_same_pose_and_pin_sources(self):
        root = Path(__file__).resolve().parents[1] / "widgets"
        for asset, size in (("ward-poses.png", (512, 2560)), ("ward-pin.png", (132, 160)),
                            ("ward-actions.png", (1024, 288))):
            path = root / asset
            self.assertFalse(path.is_symlink())
            data = path.read_bytes()
            self.assertEqual(data[:8], b"\x89PNG\r\n\x1a\n")
            self.assertEqual(struct.unpack_from(">II", data, 16), size)
            self.assertLess(len(data), 4_000_000)
            if asset == "ward-actions.png":
                # The standalone web gallery uses this sprite sheet.
                self.assertIn(asset, (root.parent / "tests/export_native_poses.js").read_text("utf-8"))
                continue
            for platform in ("windows/WardWidget.cs", "linux/ward_widget.py", "macos/WardWidget.swift"):
                with self.subTest(asset=asset, platform=platform):
                    source = (root / platform).read_text(encoding="utf-8")
                    self.assertTrue(asset in source, asset)
                    self.assertNotIn("查看四台设备", source)
                    for name in ("深海猫", "侧脸巡线员", "晴空巡线员", "灯塔", "星夜猫"):
                        self.assertTrue(name in source, name)

    def test_action_depth_and_color_are_registered_and_local(self):
        from hashlib import sha256
        root = Path(__file__).resolve().parents[1]
        layers = {
            "ward-charms.png": "63674d7168f86d970c2313866ecd0cc6aa483968f2538cd1fbbd9bbad04532a8",
            "ward-charms-depth.png": "edcce3bec1c60095f8186833b1391a5f8e70d44bc1a3a17f69490300374969d8",
        }
        for name, expected in layers.items():
            data = (root / "assets" / name).read_bytes()
            self.assertEqual(struct.unpack_from(">II", data, 16), (1024, 1024))
            self.assertEqual(sha256(data).hexdigest(), expected)
            self.assertIn(name, (root / "tests/export_native_poses.js").read_text("utf-8"))

    def test_primary_controls_do_not_send_the_user_to_a_second_level(self):
        root = Path(__file__).resolve().parents[1] / "widgets"
        for path, panel, browser in (("windows/WardWidget.cs","windows/TidePanel.cs","WebView2CompositionControl"),
                                     ("linux/ward_widget.py","linux/tide.py","WebKit2.WebView"),
                                     ("macos/WardWidget.swift","macos/TidePanel.swift","WKWebView")):
            source = (root / path).read_text("utf-8") + (root / panel).read_text("utf-8")
            for inside in (root / path).parent.glob("InsidePanel.*"):
                source += inside.read_text("utf-8")
            self.assertTrue("ward_surface" in source, path)
            for name in ("ward_coast", browser, "--embedded", "WNK-EMBED/1", "overview", "panel=1"):
                self.assertTrue(name in source, f"{path}: missing {name}")
            self.assertFalse("ward-actions.png" in source, path)
            for name in ("一键连接", "一键修复", "外观", "确认修复", "取消", "wnk-dock.py", "--dock"):
                self.assertTrue(name in source, f"{path}: {name}")
            for old in ("四款外观", "四种外观", "设备联动 ↗", "网页外观", "--open-looks", "--app"):
                self.assertFalse(old in source, f"{path}: {old}")
