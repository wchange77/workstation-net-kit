"""Render the live desktop controls in a scratch directory, without GUI or network."""
import ctypes as c
import os
from pathlib import Path
import runpy
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
BUILD = ROOT / "widgets" / "surface" / "build.py"


class SurfaceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        tmp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(tmp.cleanup)
        path = runpy.run_path(str(BUILD))["build"](Path(tmp.name))
        if not path:
            if os.environ.get("WNK_REQUIRE_3D") == "1":
                raise RuntimeError("native renderer required")
            raise unittest.SkipTest("No supported C compiler")
        cls.lib = c.CDLL(str(path))
        if sys.platform == "win32":
            import _ctypes
            cls.addClassCleanup(_ctypes.FreeLibrary, cls.lib._handle)
        render = cls.lib.ward_surface
        render.restype = c.c_int
        render.argtypes = [c.c_void_p, c.c_int, c.c_int, c.c_int, c.c_float, c.c_int,
                           c.c_uint, c.c_float, c.c_float, c.c_float, c.c_float, c.c_float, c.c_uint]
        cls.render = staticmethod(render)

    def frame(self, shape, size, x=0, y=0, press=0, hover=1, flags=0):
        w, h = ((int(dim) + 8)*2 for dim in size)
        n = w*h*4
        dest = (c.c_ubyte * (n + 16))()
        self.assertEqual(self.render(dest, n, w, h, 2, shape, 0xc1bdb6, x, y, press, 1, hover, flags), n)
        self.assertEqual(bytes(dest[n:]), bytes(16))
        self.assertEqual(dest[3], 0)
        return bytes(dest)[:n]

    def test_every_material_moves_and_returns_to_rest(self):
        for shape, size in enumerate(((90, 32), (64, 28), (100, 33), (28, 28)), start=1):
            with self.subTest(shape=shape):
                rest = self.frame(shape, size)
                tilt = self.frame(shape, size, -.86, .78, .20)
                press = self.frame(shape, size, .26, -.34, 1)
                self.assertEqual(len({rest, tilt, press}), 3)
                self.assertTrue(rest == self.frame(shape, size))
        self.assertFalse(any(self.frame(2, (70,26), hover=0)[3::4]))

    def test_control_channel_order_and_alpha(self):
        size = (100, 33)
        frame, bgr = self.frame(3, size), self.frame(3, size, flags=1)
        self.assertTrue(frame[0::4] == bgr[2::4] and frame[2::4] == bgr[0::4])
        self.assertTrue(frame[1::4] == bgr[1::4] and frame[3::4] == bgr[3::4])
        a = self.frame(4, (26,26), flags=2)
        self.assertLessEqual(max(a[0::4]), max(a[3::4]))

    def test_coast_roster_focus_pressure_and_bounds(self):
        render = self.lib.ward_coast
        render.restype = c.c_int
        render.argtypes = [c.c_void_p, c.c_int, c.c_int, c.c_int, c.c_void_p, c.c_int, c.c_int,
                           c.c_uint, c.c_float, c.c_float, c.c_float, c.c_uint]
        w, h = 712, 232
        n = 4*w*h
        out = c.create_string_buffer(n + 4)

        def draw(active, states=b"\1\1\1\1", tilt=0, press=0, flags=0):
            out[n:] = b"keep"
            self.assertEqual(render(out, n, w, h, states, len(states), active, 0x9ddacc,
                                    tilt, 0, press, flags), n)
            self.assertEqual(out[n:], b"keep")
            return out[:n]

        base = draw(1)
        alert = draw(1, b"\1\3\1\1")
        changed = {i//4 % w for i, (a, b) in enumerate(zip(base, alert)) if a != b}
        self.assertTrue(changed and min(changed) >= w//4 and max(changed) < w//2)
        self.assertEqual(len({base, alert, draw(2), draw(1, tilt=.8), draw(1, press=1),
                              draw(1, b"\1\4\1\1"), draw(-1, b"")}), 7)
        self.assertTrue(base[0::4] == draw(1, flags=1)[2::4])
        self.assertEqual(draw(1), base)
        for size, states, count, active, tilt in ((n-1, b"\1", 1, 0, 0), (n, None, 1, 0, 0),
                (n, b"\1", 1, 1, 0), (n, b"", 0, 0, 0), (n, bytes(65), 65, -1, 0),
                (n, b"\1", 1, 0, float("nan"))):
            self.assertEqual(render(out, size, w, h, states, count, active, 0, tilt, 0, 0, 0), 0)
            self.assertEqual(out[:n], base)

    def test_invalid_extents_do_not_touch_output(self):
        sentinel = c.create_string_buffer(b"unchanged", 100000)
        for cap, w, h, scale, shape, angle, press in (
                (4, 100, 70, 2, 0, 0, 0), (4, 90000, 40, 1, 3, 1, 0),
                (4, -1, 1, 2, 1, 0, 0), (4, 1, 1, 0, 0, 0, 0),
                (99999, 24, 35, 1, 0, 0, 0), (99999, 24, 35, 1, 1, float("nan"), 0),
                (99999, 24, 35, 1, 1, 0, float("inf")),
                (99999, 24, 35, 1, 10, 0, 0), (16, 2, 2, 3, 1, 0, 0)):
            self.assertEqual(self.render(sentinel, cap, w, h, scale, shape, 1, angle, 0, press, 1, 0, 0), 0)
            self.assertEqual(sentinel.value, b"unchanged")
