"""Local optical control surfaces for the GTK tray. No device access."""
import ctypes
from pathlib import Path

from gi.repository import Gtk, Gdk, GdkPixbuf, GLib


# Keep the native keys usable when the optional renderer is absent.
def optics(repo: Path):
    path = repo / "widgets" / "linux" / "libWardSurface.so"
    if path.is_symlink() or not path.is_file():
        return None
    try:
        lib = ctypes.CDLL(str(path.resolve()))
        draw = lib.ward_surface
        draw.coast = lib.ward_coast
        draw.coast.restype = ctypes.c_int
        draw.coast.argtypes = (ctypes.c_void_p, ctypes.c_int, ctypes.c_int, ctypes.c_int,
                               ctypes.c_char_p, ctypes.c_int, ctypes.c_int, ctypes.c_uint,
                               ctypes.c_float, ctypes.c_float, ctypes.c_float, ctypes.c_uint)
        draw.restype = ctypes.c_int
        draw.argtypes = (ctypes.c_void_p, ctypes.c_int, ctypes.c_int, ctypes.c_int,
                          ctypes.c_float, ctypes.c_int, ctypes.c_uint, ctypes.c_float,
                          ctypes.c_float, ctypes.c_float, ctypes.c_float, ctypes.c_float, ctypes.c_uint)
        return draw
    except (OSError, AttributeError):
        return None


class Optic:
    """Native button first; only the material underneath is rendered."""
    def __init__(self, render, title, width, height, content, on_click):
        self.render = render
        self.w, self.h = width, height
        self.key = Gtk.Button()
        self.key.set_size_request(width, height)
        self.key.get_style_context().add_class("wnk-optic")
        self.key.get_accessible().set_name(title)
        self.key.set_tooltip_text(title)
        self.key._optic = self
        layer = Gtk.Overlay()
        self.glass = Gtk.Image()
        self.glass.set_size_request(width, height)
        layer.add(self.glass)
        if content is not None:
            layer.add_overlay(content)
            layer.set_overlay_pass_through(content, True)
            content.set_valign(Gtk.Align.CENTER)
            content.set_halign(Gtk.Align.CENTER)
        self.key.add(layer)
        self.key.connect("clicked", on_click)
        self.key.add_events(Gdk.EventMask.POINTER_MOTION_MASK | Gdk.EventMask.LEAVE_NOTIFY_MASK)
        self.key.connect("motion-notify-event", self._move)
        self.key.connect("leave-notify-event", self._leave)
        self.key.connect("state-flags-changed", self._state)
        self.key.connect("unmap", self._stop)
        self.kind, self.tint = 2, 0xffffff
        self.press = self.power = self.light = self.over = 0.
        self.x = self.y = self.dx = self.dy = 0.
        self.timer = None
        self.pixels = None
        self.lights = None

    def coast(self, states, active, tint):
        if self.lights != (states, active, tint):
            self.lights = states, active, tint
            self.kind = 5
            self._paint()

    def set(self, kind, tint):
        if (self.kind, self.tint) == (kind, tint):
            return
        self.kind, self.tint = kind, tint
        skin = self.key.get_style_context()
        r, g, b = (tint >> 16) & 255, (tint >> 8) & 255, tint & 255
        bright = (r * 299 + g * 587 + b * 114) >= 145000
        light_key = (kind in (1, 3)) and bright
        dark_solid = (kind in (1, 3)) and not bright
        for style, on in (("tide-white", light_key), ("tide-dark-cta", dark_solid), ("tide-solid", (kind in (1, 3)) and not self.render)):
            (skin.add_class if on else skin.remove_class)(style)
        self._paint()

    def _move(self, button, event):
        self.dx = min(1., max(-1., event.x*2 / self.w-1))
        self.dy = min(1., max(-1., event.y*2 / self.h-1))
        self._animate()
        return False

    def _leave(self, *_):
        self.dx = self.dy = 0.
        self._animate()
        return False

    def _state(self, button, *_):
        state = button.get_state_flags()
        self.power = float(bool(state & Gtk.StateFlags.ACTIVE))
        self.over = float(bool(state & (Gtk.StateFlags.PRELIGHT | Gtk.StateFlags.FOCUSED)))
        self._animate()

    def _stop(self, *_):
        if self.timer is not None:
            GLib.source_remove(self.timer)
            self.timer = None
        self.press = self.power = self.light = self.over = 0.
        self.x = self.y = self.dx = self.dy = 0.
        self._paint()

    def _animate(self):
        if not self.key.get_mapped() or not self.key.get_settings().get_property("gtk-enable-animations"):
            self.x = self.y = self.press = 0.
            self.light = self.over
            self._paint()
        elif self.timer is None:
            self.timer = GLib.timeout_add(16, self._tick)

    def _tick(self):
        moving = False
        for name, goal, rate in (("x", self.dx, .24), ("y", self.dy, .24), ("press", self.power, .48),
                                 ("light", self.over, .25)):
            value = getattr(self, name)
            if abs(value-goal) < .004:
                setattr(self, name, goal)
            else:
                setattr(self, name, value + rate*(goal-value))
                moving = True
        self._paint()
        if not moving:
            self.timer = None
        return moving

    def _paint(self):
        if not self.render or (self.kind in (2,4) and not self.light and not self.press):
            self.glass.clear()
            return
        pad = 0 if self.lights else 8
        width, height = (self.w+pad)*2, (self.h+pad)*2
        n = width*height*4
        if self.pixels is None or len(self.pixels) != n:
            self.pixels = ctypes.create_string_buffer(n)
        if self.lights:
            states, active, tint = self.lights
            size = self.render.coast(self.pixels, n, width, height, states, len(states), active,
                                     tint, self.x, self.y, self.press, 0)
        else:
            size = self.render(self.pixels, n, width, height, 2, self.kind, self.tint, self.x, self.y,
                               self.press, 1, self.light, 0)
        if size != n:
            return
        image = GdkPixbuf.Pixbuf.new_from_bytes(GLib.Bytes.new(self.pixels.raw), GdkPixbuf.Colorspace.RGB,
                                                True, 8, width, height, width*4)
        crop = image.new_subpixbuf(pad, pad, self.w*2, self.h*2)
        self.glass.set_from_pixbuf(crop.scale_simple(self.w, self.h, GdkPixbuf.InterpType.BILINEAR))
