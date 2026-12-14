#!/usr/bin/env python3
"""ward_widget.py — Zero-pip-dependency native Linux GTK3 + Cairo desktop pet & status widget
for workstation-net-kit.

Features & safeguards:
  1. Strict single-instance lock via fcntl.flock (~/.cache/workstation-net-kit/linux-widget.lock).
  2. Two seamless modes in one borderless floating window:
       Interactive Floating Chibi Cyber-Cat Pet <-> 2-Tab Status & Setup Card.
  3. Status tab polls bin/wnk-fleet-probe.py asynchronously (1 host standalone or N hosts via fleet.json).
  4. Environment & Setup tab runs bin/wnk-env.py doctor with official one-click install / command copy
     and embeds the local setup wizard in the same window.
  5. Adaptive polling (30s visible / 120s minimized) and pauses animation when minimized.
"""
from __future__ import annotations

import argparse
import fcntl
import importlib.util
import io
import json
import math
import os
import re
import shutil
import signal
import subprocess
import sys
import tempfile
import threading
import time
import webbrowser
from functools import lru_cache
from pathlib import Path

try:
    import cairo
    import gi

    gi.require_version("Gtk", "3.0")
    gi.require_version("Gdk", "3.0")
    gi.require_version("GdkPixbuf", "2.0")
    from gi.repository import Gdk, GdkPixbuf, GLib, Gtk, Pango  # type: ignore
except Exception as exc:  # pragma: no cover - depends on Linux desktop GTK3
    sys.stderr.write(
        "ward_widget.py requires GTK3 + Cairo (PyGObject), preinstalled on Ubuntu GNOME.\n"
        "On minimal Linux desktops, install: sudo apt install python3-gi gir1.2-gtk-3.0 python3-cairo\n"
        f"Import error: {exc}\n"
    )
    raise SystemExit(1)


HERE = Path(__file__).resolve().parent
REPO_ROOT = HERE.parent.parent
DEFAULT_CONFIG = Path.home() / ".config" / "workstation-net-kit" / "machine.json"
DEFAULT_PREFS = Path.home() / ".config" / "workstation-net-kit" / "linux-widget-prefs.json"
DEFAULT_LOCK = Path.home() / ".cache" / "workstation-net-kit" / "linux-widget.lock"

HAPPY_LINES = [
    "这次检查通过啦，伸个懒腰吧。",
    "岬灯亮着，我在这里陪你。",
    "本机检查和出口实测分开记录哦。",
    "巡线结束，记得让眼睛歇一会儿。",
]

CSS = b"""
window.wnk-transparent {
    background-color: rgba(0, 0, 0, 0);
}
.wnk-transparent button {
    background-image: none;
    box-shadow: none;
    text-shadow: none;
    transition: background-color 140ms ease-out, border-color 140ms ease-out;
}
.wnk-transparent button label {
    margin: 1px 0;
    transition: margin 120ms ease-out;
}
.wnk-transparent button:hover label { margin: 0 0 2px; }
.wnk-transparent button:active label { margin: 2px 0 0; }
.wnk-transparent button:focus, .wnk-mascot:focus {
    outline: 2px solid #417cdd;
    outline-offset: -2px;
}
.wnk-transparent button:active { box-shadow: inset 0 1px rgba(0, 0, 0, 0.22); }
.wnk-transparent button:disabled { color: #8a857e; background-color: transparent; }
.wnk-transparent button.wnk-actor-picker {
    padding: 0; min-height: 18px; min-width: 19px; border: 1px solid rgba(242, 239, 233, 0.22);
    border-radius: 999px; color: #f2efe9; background-color: #232220;
}
.wnk-bubble {
    background-color: rgba(35, 34, 32, 0.96);
    color: #f2efe9;
    border-radius: 999px;
    box-shadow: inset 0 0 0 1px rgba(242, 239, 233, 0.14);
    padding: 4px 10px;
    font-size: 10.5px;
    font-weight: 500;
}
.wnk-bubble.cindy-light {
    background-color: rgba(249, 247, 242, 0.96);
    color: #26221c;
    box-shadow: inset 0 0 0 1px rgba(38, 34, 28, 0.12);
}
.wnk-island-pill {
    background-image: linear-gradient(180deg, #252422 0%, #191817 100%);
    color: #f2efe9;
    border-radius: 21px;
    box-shadow: inset 0 0 0 1px rgba(242, 239, 233, 0.15);
}
.wnk-island-pill.cindy-light {
    background-image: linear-gradient(180deg, #faf8f3 0%, #ece9e2 100%);
    color: #26221c;
    box-shadow: inset 0 0 0 1px rgba(38, 34, 28, 0.14);
}
.wnk-island-pill.wnk-pill-alert {
    box-shadow: inset 0 0 0 1px rgba(217, 31, 55, 0.78);
}
.wnk-island-pill.wnk-pill-warn {
    box-shadow: inset 0 0 0 1px rgba(234, 107, 23, 0.70);
}
.wnk-island-paw {
    background-color: #f7f4ec;
    border-radius: 3px;
    box-shadow: inset 0 0 0 1px rgba(38, 34, 28, 0.72);
}
.wnk-island-btn {
    background-color: transparent;
    border: 0;
    padding: 0;
    min-height: 0;
    min-width: 0;
    color: #f2efe9;
    font-size: 12px;
    font-weight: 500;
}
.cindy-light .wnk-island-btn { color: #26221c; }
.wnk-island-ref {
    background-color: transparent;
    border: 0;
    border-radius: 999px;
    padding: 0;
    min-height: 20px;
    min-width: 20px;
    color: #b5b0a8;
    font-size: 10.5px;
}
.wnk-island-ref:hover { background-color: rgba(242, 239, 233, 0.10); }
.cindy-light .wnk-island-ref { color: #6b665e; }
.cindy-light .wnk-island-ref:hover { background-color: rgba(38, 34, 28, 0.08); }
.wnk-crown-bar {
    background-color: rgba(242, 239, 233, 0.18);
    border-radius: 2px;
}
.cindy-light .wnk-crown-bar { background-color: rgba(38, 34, 28, 0.15); }
.tide-ratio { color: #f2efe9; font-size: 25px; font-weight: 600; }
.cindy-light .tide-ratio { color: #26221c; }
.tide-role-pill {
    background-color: rgba(242, 239, 233, 0.09);
    color: #b5b0a8;
    border-radius: 999px;
    padding: 1px 5px;
    font-size: 9.5px;
}
.cindy-light .tide-role-pill { background-color: rgba(38, 34, 28, 0.07); color: #6b665e; }
.tide-state-pill {
    border-radius: 999px;
    padding: 1px 6px;
    font-size: 10.5px;
    font-weight: 600;
}
.tide-state-ok { background-color: rgba(42, 174, 91, 0.16); color: #2aae5b; }
.cindy-light .tide-state-ok { background-color: rgba(23, 124, 60, 0.11); color: #177c3c; }
.tide-state-warn { background-color: rgba(243, 161, 21, 0.17); color: #f3a115; }
.cindy-light .tide-state-warn { background-color: rgba(196, 81, 14, 0.12); color: #c4510e; }
.tide-state-alert { background-color: rgba(248, 113, 113, 0.18); color: #f87171; }
.cindy-light .tide-state-alert { background-color: rgba(217, 31, 55, 0.12); color: #d91f37; }
.tide-state-muted { background-color: rgba(242, 239, 233, 0.09); color: #a8a39b; }
.cindy-light .tide-state-muted { background-color: rgba(38, 34, 28, 0.07); color: #757068; }
.tide-repair-muted {
    background-color: rgba(242, 239, 233, 0.08);
    box-shadow: inset 0 0 0 1px rgba(242, 239, 233, 0.11);
    border-radius: 999px;
}
.cindy-light .tide-repair-muted {
    background-color: rgba(38, 34, 28, 0.06);
    box-shadow: inset 0 0 0 1px rgba(38, 34, 28, 0.10);
}
/* Cindy Quota-Tray Solid Warm Charcoal (Linux blur-free native fallback) */
.wnk-card-shell {
    background-image: linear-gradient(135deg, #312924 0%, #232220 45%, #1e1d1c 100%);
    border-radius: 20px;
    box-shadow: inset 0 0 0 1px rgba(242, 239, 233, 0.12);
    color: #f2efe9;
}
.wnk-card-shell.sea-0 { background-image: linear-gradient(135deg, #2d2926 0%, #232220 48%, #1e1d1c 100%); }
.wnk-card-shell.sea-2 { background-image: linear-gradient(135deg, #2b2c30 0%, #232220 48%, #1e1d1c 100%); }
.wnk-card-shell.sea-3 { background-image: linear-gradient(135deg, #342a22 0%, #232220 48%, #1e1d1c 100%); }
.wnk-card-shell.sea-4 { background-image: linear-gradient(135deg, #2f2a2e 0%, #232220 48%, #1e1d1c 100%); }
/* Cindy Quota-Tray Light Mode (Warm Paper) */
.wnk-card-shell.cindy-light {
    background-image: linear-gradient(135deg, #f5eee5 0%, #eceae4 48%, #e7e5e0 100%);
    box-shadow: inset 0 0 0 1px rgba(38, 34, 28, 0.12);
    color: #26221c;
}
.tide-logo { font-size: 14px; font-weight: 500; color: #f2efe9; }
.tide-headline { color: #f2efe9; font-size: 24px; font-weight: 600; }
.tide-title, .tide-ink { color: #f2efe9; font-weight: 500; font-size: 12.5px; }
.tide-low { color: #a8a39b; font-size: 11px; }
.tide-note { color: #cec9c1; font-size: 12px; }
.tide-ok { color: #2aae5b; font-size: 12px; font-weight: 500; }
.tide-alert { color: #f87171; }
.tide-warn { color: #f3a115; }
.tide-rule { background: rgba(242, 239, 233, 0.10); }
.cindy-light .tide-logo, .cindy-light .tide-headline, .cindy-light .tide-title, .cindy-light .tide-ink { color: #26221c; }
.cindy-light .tide-low { color: #757068; }
.cindy-light .tide-note { color: #545049; }
.cindy-light .tide-ok { color: #177c3c; }
.cindy-light .tide-alert { color: #d91f37; }
.cindy-light .tide-warn { color: #c4510e; }
.cindy-light .tide-rule { background: rgba(38, 34, 28, 0.10); }
.wnk-transparent button.wnk-optic, .wnk-transparent button.wnk-optic:disabled,
.wnk-transparent button.wnk-optic:active {
    border: 0; padding: 0; margin: 0; box-shadow: none; background-image: none;
    background-color: transparent; color: #beb9b0; font-size: 12px; min-height: 0; min-width: 0;
    border-radius: 999px;
}
.cindy-light button.wnk-optic { color: #58544c; }
.wnk-transparent button.wnk-optic label { margin: 0; }
.wnk-transparent button.wnk-optic:active label { margin: 1px 0 0; }
.wnk-transparent button.wnk-optic:disabled { color: #7e7a74; }
.wnk-transparent button.wnk-optic.tide-white { color: #151515; font-size: 12px; font-weight: 600; }
.wnk-transparent button.wnk-optic.tide-dark-cta { color: #ffffff; font-size: 12px; font-weight: 600; }
.wnk-transparent button.wnk-optic.tide-solid.tide-white { background-color: #f2efe9; border-radius: 999px; }
.wnk-transparent button.wnk-optic.tide-solid.tide-dark-cta { background-color: #1f1e1c; border-radius: 999px; }
.tide-row-tile { background-color: rgba(242, 239, 233, 0.05); box-shadow: inset 0 0 0 1px rgba(242, 239, 233, 0.08); border-radius: 12px; }
.tide-selected { background-color: rgba(242, 239, 233, 0.11); box-shadow: inset 0 0 0 1px rgba(65, 124, 221, 0.58); border-radius: 12px; }
.tide-fault-row { background-color: rgba(248, 113, 113, 0.10); box-shadow: inset 0 0 0 1px rgba(248, 113, 113, 0.45); border-radius: 12px; }
.cindy-light .tide-row-tile { background-color: rgba(255, 255, 255, 0.58); box-shadow: inset 0 0 0 1px rgba(38, 34, 28, 0.09); border-radius: 12px; }
.cindy-light .tide-selected { background-color: rgba(255, 255, 255, 0.90); box-shadow: inset 0 0 0 1px rgba(65, 124, 221, 0.65); border-radius: 12px; }
.cindy-light .tide-fault-row { background-color: rgba(217, 31, 55, 0.09); box-shadow: inset 0 0 0 1px rgba(217, 31, 55, 0.40); border-radius: 12px; }
.wnk-sub { color: #a8a39b; font-size: 11px; }
.wnk-notice-ok {
    background-color: rgba(42, 174, 91, 0.16);
    border: 1px solid rgba(42, 174, 91, 0.40);
    border-radius: 10px;
    padding: 5px 9px;
    color: #f2efe9;
    font-size: 10.5px;
}
.wnk-notice-err {
    background-color: rgba(234, 107, 23, 0.16);
    border: 1px solid rgba(234, 107, 23, 0.48);
    border-radius: 10px;
    padding: 5px 9px;
    color: #fef3c7;
    font-size: 10.5px;
}
.wnk-host-card {
    background-color: #1f1f1f;
    border-radius: 12px;
    border: 1px solid rgba(242, 239, 233, 0.10);
    padding: 8px 10px;
}
.cindy-light .wnk-host-card {
    background-color: #fdfdf8;
    border: 1px solid rgba(38, 34, 28, 0.09);
}
.wnk-host-card-err {
    border-color: rgba(217, 31, 55, 0.65);
}
.wnk-host-name {
    color: #f2efe9;
    font-size: 12px;
    font-weight: 600;
}
.cindy-light .wnk-host-name { color: #26221c; }
.wnk-host-meta {
    color: #a8a39b;
    font-family: monospace;
    font-size: 10px;
}
.wnk-chip-ok {
    background-color: rgba(42, 174, 91, 0.18);
    color: #2aae5b;
    border-radius: 999px;
    padding: 2px 7px;
    font-size: 10px;
    font-weight: 600;
}
.wnk-chip-warn {
    background-color: rgba(234, 107, 23, 0.18);
    color: #f3a115;
    border-radius: 999px;
    padding: 2px 7px;
    font-size: 10px;
    font-weight: 600;
}
.wnk-chip-err {
    background-color: rgba(217, 31, 55, 0.18);
    color: #f87171;
    border-radius: 999px;
    padding: 2px 7px;
    font-size: 10px;
    font-weight: 600;
}
.wnk-chip-muted {
    background-color: rgba(242, 239, 233, 0.10);
    color: #beb9b0;
    border-radius: 999px;
    padding: 2px 7px;
    font-size: 10px;
    font-weight: 600;
}
.wnk-issue { color: #f3a115; font-size: 10px; }
.wnk-action-primary {
    background-color: #f2efe9;
    color: #151515;
    border-radius: 999px;
    border: 1px solid transparent;
    padding: 4px 11px;
    font-size: 10.5px;
    font-weight: 600;
    min-height: 0;
}
.wnk-action-primary:hover { background-color: #ffffff; }
.wnk-action-secondary {
    background-color: rgba(242, 239, 233, 0.08);
    color: #f2efe9;
    border-radius: 999px;
    border: 1px solid rgba(242, 239, 233, 0.14);
    padding: 4px 11px;
    font-size: 10.5px;
    font-weight: 500;
    min-height: 0;
}
.wnk-link-btn {
    background-color: transparent;
    color: #a8a39b;
    border: none;
    padding: 2px 6px;
    font-size: 11px;
    min-height: 0;
}
.wnk-link-btn:hover { color: #f2efe9; }
"""


def acquire_single_instance(lock_path: Path):
    lock_path.parent.mkdir(parents=True, exist_ok=True)
    fp = lock_path.open("a+", encoding="utf-8")
    try:
        fcntl.flock(fp.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        fp.close()
        return None
    fp.seek(0)
    fp.truncate()
    fp.write(f"{os.getpid()}\n")
    fp.flush()
    return fp


def _mood_rgb(mood: str) -> tuple[float, float, float]:
    if mood == "happy":
        return (40 / 255.0, 205 / 255.0, 142 / 255.0)
    if mood == "warn":
        return (245 / 255.0, 158 / 255.0, 11 / 255.0)
    if mood == "alert":
        return (244 / 255.0, 63 / 255.0, 94 / 255.0)
    return (56 / 255.0, 189 / 255.0, 248 / 255.0)


def _rounded_rect(ctx: cairo.Context, x: float, y: float, w: float, h: float, r: float) -> None:
    r = min(r, w / 2.0, h / 2.0)
    ctx.new_sub_path()
    ctx.arc(x + w - r, y + r, r, -math.pi / 2.0, 0.0)
    ctx.arc(x + w - r, y + h - r, r, 0.0, math.pi / 2.0)
    ctx.arc(x + r, y + h - r, r, math.pi / 2.0, math.pi)
    ctx.arc(x + r, y + r, r, math.pi, 3.0 * math.pi / 2.0)
    ctx.close_path()


def _ellipse(ctx: cairo.Context, cx: float, cy: float, rx: float, ry: float) -> None:
    ctx.save()
    ctx.translate(cx, cy)
    ctx.scale(rx, ry)
    ctx.arc(0.0, 0.0, 1.0, 0.0, 2.0 * math.pi)
    ctx.restore()


def _quad_curve(
    ctx: cairo.Context, x0: float, y0: float, cx: float, cy: float, x1: float, y1: float
) -> None:
    c1x = x0 + (2.0 / 3.0) * (cx - x0)
    c1y = y0 + (2.0 / 3.0) * (cy - y0)
    c2x = x1 + (2.0 / 3.0) * (cx - x1)
    c2y = y1 + (2.0 / 3.0) * (cy - y1)
    ctx.move_to(x0, y0)
    ctx.curve_to(c1x, c1y, c2x, c2y, x1, y1)


ACTORS = ("深海猫", "侧脸巡线员", "晴空巡线员", "灯塔", "星夜猫")


def _material():
    spec = importlib.util.spec_from_file_location("ward_tide", HERE / "tide.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def pose_sheet(repo: Path):
    try:
        path = repo / "widgets" / "ward-poses.png"
        if path.stat().st_size < 4_000_000:
            sheet = cairo.ImageSurface.create_from_png(str(path))
            if (sheet.get_width(), sheet.get_height()) == (512, 512 * len(ACTORS)):
                return sheet
    except (OSError, cairo.Error):
        pass
    return None


def draw_mascot(
    ctx: cairo.Context,
    width: float,
    height: float,
    mood: str,
    phase: float,
    is_petted: bool,
    is_blinking: bool,
    gaze: tuple[int, int] = (0, 0),
    poses=None,
    actor: int = 0,
) -> None:
    """Use the shared pose sheet, with the original vector cat as fallback."""
    ctx.set_operator(cairo.OPERATOR_CLEAR)
    ctx.paint()
    ctx.set_operator(cairo.OPERATOR_OVER)

    sz = min(width, height)
    s = sz / 100.0
    ox = (width - 100.0 * s) / 2.0
    oy = (height - 100.0 * s) / 2.0
    bob = math.sin(phase) * 2.8 * s
    tail_swing = math.sin(phase + 0.6) * 4.5

    hr, hg, hb = _mood_rgb(mood)
    sakura = (244 / 255.0, 114 / 255.0, 182 / 255.0)
    cyan = (56 / 255.0, 189 / 255.0, 248 / 255.0)
    fur = (252 / 255.0, 248 / 255.0, 244 / 255.0)
    ink = (30 / 255.0, 41 / 255.0, 59 / 255.0)

    def px(x: float) -> float:
        return ox + x * s

    def py(y: float, with_bob: bool = True) -> float:
        return oy + y * s + (bob if with_bob else 0.0)

    # 1. Soft guardian aura & dashed ring
    ctx.set_source_rgba(hr, hg, hb, 0.25 if mood == "alert" else 0.16)
    ctx.arc(px(50), py(50, False), 46 * s, 0, 2 * math.pi)
    ctx.fill()

    ctx.save()
    ctx.set_source_rgba(hr, hg, hb, 0.78)
    ctx.set_line_width(max(1.2, 2.0 * s))
    ctx.set_dash([7 * s, 5 * s], phase * (6 * s / math.pi))
    ctx.arc(px(50), py(50, False), 43 * s, 0, 2 * math.pi)
    ctx.stroke()
    ctx.restore()

    def badges():
        # 11. Floating heart when petted
        if is_petted:
            ctx.set_source_rgb(*sakura)
            ctx.select_font_face("Sans", cairo.FONT_SLANT_NORMAL, cairo.FONT_WEIGHT_BOLD)
            ctx.set_font_size(max(11.0, 18.0 * s))
            ctx.move_to(px(74), py(21))
            ctx.show_text("♡")

        # 12. Alert badge
        if mood == "alert":
            ctx.arc(px(84), py(15, False), 10.5 * s, 0, 2 * math.pi)
            ctx.set_source_rgb(225 / 255.0, 29 / 255.0, 72 / 255.0)
            ctx.fill_preserve()
            ctx.set_source_rgb(1, 1, 1)
            ctx.set_line_width(max(1.0, 1.5 * s))
            ctx.stroke()
            ctx.select_font_face("Sans", cairo.FONT_SLANT_NORMAL, cairo.FONT_WEIGHT_BOLD)
            ctx.set_font_size(max(10.0, 14.0 * s))
            ctx.move_to(px(81.2), py(20.0, False))
            ctx.show_text("!")

    if poses is not None:
        ix, iy = (round(v / 4) + 1 for v in gaze)
        frame = 12 + ix if is_petted else 9 + ix if is_blinking else iy * 3 + ix
        tile = frame + 16 * actor
        ctx.save()
        ctx.translate(px(50), py(50))
        ctx.rotate(gaze[0] * math.pi / 144)
        ctx.scale(s * 80 / 128, s * 80 / 128)
        ctx.rectangle(-64, -64, 128, 128)
        ctx.clip()
        ctx.set_source_surface(poses, -64 - (tile % 4) * 128, -64 - (tile // 4) * 128)
        ctx.paint()
        ctx.restore()
        badges()
        return

    # 2. Swaying cat tail
    ctx.save()
    ctx.set_line_cap(cairo.LINE_CAP_ROUND)
    _quad_curve(
        ctx,
        px(66),
        py(77),
        px(85),
        py(76),
        px(84 + tail_swing),
        py(57 - tail_swing * 0.4),
    )
    ctx.set_source_rgb(*fur)
    ctx.set_line_width(6.8 * s)
    ctx.stroke_preserve()
    ctx.set_source_rgba(*ink, 0.65)
    ctx.set_line_width(max(0.9, 1.5 * s))
    ctx.stroke()
    ctx.restore()

    # 3. Plump sitting body
    _rounded_rect(ctx, px(31), py(61), 38 * s, 28 * s, 13 * s)
    ctx.set_source_rgb(*fur)
    ctx.fill_preserve()
    ctx.set_source_rgba(*ink, 0.8)
    ctx.set_line_width(max(1.0, 1.8 * s))
    ctx.stroke()

    # 4. Left & right ears
    dx, dy = (v / 4 for v in gaze)
    ctx.save()
    ctx.translate(px(50 + dx), py(64 + dy))
    ctx.rotate(dx * 0.09)
    ctx.translate(-px(50), -py(64))
    for outer, inner in (
        ([(26, 40), (22, 16), (43, 27)], [(27.5, 36), (25.5, 22), (38, 29)]),
        ([(74, 40), (78, 16), (57, 27)], [(72.5, 36), (74.5, 22), (62, 29)]),
    ):
        ctx.move_to(px(outer[0][0]), py(outer[0][1]))
        for x, y in outer[1:]:
            ctx.line_to(px(x), py(y))
        ctx.close_path()
        ctx.set_source_rgb(*fur)
        ctx.fill_preserve()
        ctx.set_source_rgba(*ink, 0.82)
        ctx.set_line_width(max(1.0, 1.8 * s))
        ctx.set_line_join(cairo.LINE_JOIN_ROUND)
        ctx.stroke()

        ctx.move_to(px(inner[0][0]), py(inner[0][1]))
        for x, y in inner[1:]:
            ctx.line_to(px(x), py(y))
        ctx.close_path()
        ctx.set_source_rgba(*sakura, 0.65)
        ctx.fill()

    # 5. Rounded head
    _ellipse(ctx, px(50), py(47), 29 * s, 23 * s)
    ctx.set_source_rgb(*fur)
    ctx.fill_preserve()
    ctx.set_source_rgba(*ink, 0.84)
    ctx.set_line_width(max(1.0, 1.9 * s))
    ctx.stroke()

    # Cyber hairpin charm
    ctx.move_to(px(63), py(28))
    ctx.line_to(px(72), py(26))
    ctx.line_to(px(68), py(33))
    ctx.close_path()
    ctx.set_source_rgb(*cyan)
    ctx.fill()

    # 6. Tactical cyan ribbon & sakura bell
    _rounded_rect(ctx, px(34), py(64), 32 * s, 7 * s, 3.5 * s)
    ctx.set_source_rgb(*cyan)
    ctx.fill()

    ctx.arc(px(50), py(71), 4 * s, 0, 2 * math.pi)
    ctx.set_source_rgb(*sakura)
    ctx.fill_preserve()
    ctx.set_source_rgba(1, 1, 1, 0.88)
    ctx.set_line_width(max(0.8, 1.0 * s))
    ctx.stroke()

    # 7. Cheek blush
    blush_a = 0.66 if is_petted else 0.36
    ctx.set_source_rgba(*sakura, blush_a)
    _ellipse(ctx, px(31.5), py(53.4), 4.5 * s, 2.4 * s)
    ctx.fill()
    _ellipse(ctx, px(68.5), py(53.4), 4.5 * s, 2.4 * s)
    ctx.fill()

    # 8. Expressive anime eyes
    ctx.save()
    ctx.translate(dx * s * 1.7, dy * s * 1.3)
    ctx.set_line_cap(cairo.LINE_CAP_ROUND)
    ctx.set_line_join(cairo.LINE_JOIN_ROUND)
    if is_petted or is_blinking:
        ctx.set_source_rgb(*ink)
        ctx.set_line_width(max(1.2, 2.3 * s))
        _quad_curve(ctx, px(33), py(47), px(38), py(40.5), px(43), py(47))
        ctx.stroke()
        _quad_curve(ctx, px(57), py(47), px(62), py(40.5), px(67), py(47))
        ctx.stroke()
    elif mood == "alert":
        ctx.set_source_rgb(*ink)
        ctx.set_line_width(max(1.2, 2.3 * s))
        ctx.move_to(px(33), py(42))
        ctx.line_to(px(42), py(46))
        ctx.line_to(px(33), py(50))
        ctx.stroke()
        ctx.move_to(px(67), py(42))
        ctx.line_to(px(58), py(46))
        ctx.line_to(px(67), py(50))
        ctx.stroke()
    else:
        for cx in (38.0, 62.0):
            _ellipse(ctx, px(cx), py(46.3), 4.4 * s, 5.1 * s)
            ctx.set_source_rgb(*ink)
            ctx.fill()
            _ellipse(ctx, px(cx), py(48.3), 2.9 * s, 2.1 * s)
            ctx.set_source_rgba(hr, hg, hb, 0.88)
            ctx.fill()
            ctx.arc(px(cx - 0.9), py(43.7), 1.4 * s, 0, 2 * math.pi)
            ctx.set_source_rgb(1, 1, 1)
            ctx.fill()
            ctx.arc(px(cx + 1.6), py(48.0), 0.75 * s, 0, 2 * math.pi)
            ctx.set_source_rgba(1, 1, 1, 0.9)
            ctx.fill()

    # 9. Cat mouth (ω)
    ctx.restore()
    ctx.set_source_rgb(*ink)
    ctx.set_line_width(max(1.0, 1.7 * s))
    if mood == "alert" and not is_petted:
        _ellipse(ctx, px(50), py(56.3), 2.8 * s, 2.3 * s)
        ctx.stroke()
    else:
        _quad_curve(ctx, px(44.5), py(54.5), px(47.2), py(58.2), px(50), py(54.5))
        ctx.stroke()
        _quad_curve(ctx, px(50), py(54.5), px(52.8), py(58.2), px(55.5), py(54.5))
        ctx.stroke()

    # 10. Tiny paws
    ctx.restore()
    for cx in (40.5, 59.5):
        _ellipse(ctx, px(cx), py(81.2), 4.5 * s, 3.2 * s)
        ctx.set_source_rgb(*fur)
        ctx.fill_preserve()
        ctx.set_source_rgba(*ink, 0.72)
        ctx.set_line_width(max(0.9, 1.4 * s))
        ctx.stroke()

    badges()


# One seamless 36-frame loop. Never encode a fresh PNG on every idle tick.
@lru_cache(maxsize=48)
def render_mascot_pixbuf(
    size: int, mood: str, phase: float, is_petted: bool, is_blinking: bool,
    gaze: tuple[int, int] = (0, 0), poses=None, actor: int = 0, compact: bool = False,
) -> GdkPixbuf.Pixbuf:
    """Render mascot to a Cairo ImageSurface and load via PixbufLoader (zero gi-cairo dependency)."""
    surface = cairo.ImageSurface(cairo.FORMAT_ARGB32, size, size)
    ctx = cairo.Context(surface)
    if compact and poses is not None:
        ix, iy = (round(v / 4) + 1 for v in gaze)
        frame = 12 + ix if is_petted else 9 + ix if is_blinking else iy * 3 + ix
        tile = frame + 16 * actor
        bob = math.sin(phase) * 1.4
        ctx.save()
        ctx.translate(size / 2.0, size / 2.0 - 2.0 + bob)
        ctx.rotate(gaze[0] * math.pi / 144.0)
        r = size * 0.44
        ctx.arc(0, 0, r, 0, math.tau)
        ctx.clip()
        d = size * 0.92
        ctx.scale(d / 128.0, d / 128.0)
        ctx.set_source_surface(poses, -64 - (tile % 4) * 128, -64 - (tile // 4) * 128)
        ctx.paint()
        ctx.restore()
        if mood == "alert":
            ctx.arc(size * 0.82, size * 0.20, 6.5, 0, math.tau)
            ctx.set_source_rgb(0.969, 0.004, 0.129)
            ctx.fill_preserve()
            ctx.set_source_rgb(1, 1, 1)
            ctx.set_line_width(1.2)
            ctx.stroke()
    else:
        draw_mascot(ctx, float(size), float(size), mood, phase, is_petted, is_blinking, gaze, poses, actor)
    buf = io.BytesIO()
    surface.write_to_png(buf)
    loader = GdkPixbuf.PixbufLoader.new_with_type("png")
    loader.write(buf.getvalue())
    loader.close()
    return loader.get_pixbuf()


class LinuxWardWindow(Gtk.Window):
    def __init__(self, repo_dir: Path, config_path: Path, prefs_path: Path, preview: bool = False):
        super().__init__(title="巡线台 · 独立试用" if preview else "workstation-net-kit")
        self.repo_dir = repo_dir
        self.poses = pose_sheet(repo_dir)
        self.material = _material()
        self.surface = self.material.optics(repo_dir)
        self._history_open = False
        self._selected = None
        self._prior_report = None
        self._readings = []
        self.config_path = config_path
        self.prefs_path = prefs_path

        self.preview = preview
        self._owner = self._browser = self._panel_deadline = None
        self._known_issues = set()
        self.header_actor = 1
        self.is_light_theme = False
        self.is_pet_mode = not preview
        self.is_pinned = not preview
        self._indicator = None
        self.active_tab = 0
        self.is_refreshing = False
        self.is_doctor_refreshing = False
        self.installing_comp: str | None = None
        self.report: dict | None = None
        self.doctor: dict | None = None
        self.last_updated_text = "巡检结界中…"
        self.action_notice: str | None = None
        self.action_is_error = False

        self.is_petted = False
        self.is_blinking = False
        self.pet_bubble: str | None = None
        self.happy_idx = 0
        self.anim_phase = 0.0
        self.blink_ticks = 0
        self._pet_reset_id: int | None = None
        self._poll_id: int | None = None
        self._drag_pressed = False
        self._drag_origin = (0, 0)
        self._anim_id: int | None = None
        self._gaze = self._goal = (0, 0)
        self._last_success = 0.0
        self._iconified = False

        self._load_prefs()

        # Enable RGBA transparency for floating pet mode
        self.set_app_paintable(True)
        screen = self.get_screen()
        visual = screen.get_rgba_visual()
        if visual is not None and screen.is_composited():
            self.set_visual(visual)
        self.get_style_context().add_class("wnk-transparent")
        pin = self.repo_dir / "widgets" / "ward-pin.png"
        if pin.is_file():
            try:
                effect = Gtk.CssProvider()
                effect.load_from_data((".wnk-feedback button:active { background-image: url('" +
                    pin.resolve().as_uri() + "'); background-size: 13px 16px; background-position: right top; "
                    "background-repeat: no-repeat; }").encode())
                Gtk.StyleContext.add_provider_for_screen(screen, effect, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION + 1)
            except (GLib.Error, OSError):
                pass

        self.set_decorated(False)
        self.set_resizable(False)
        self.set_skip_taskbar_hint(True)
        self.set_keep_above(self.is_pinned)
        self.connect("destroy", Gtk.main_quit)
        self.add_events(
            Gdk.EventMask.POINTER_MOTION_MASK
            | Gdk.EventMask.ENTER_NOTIFY_MASK
            | Gdk.EventMask.LEAVE_NOTIFY_MASK
        )
        self.connect("motion-notify-event", self._track_pointer)
        self.connect("enter-notify-event", self._enter_window)
        self.connect("leave-notify-event", self._leave_window)
        self._hover_open_id: int | None = None
        self._hover_close_id: int | None = None
        self._hover_expanded = False
        self._island_pill: Gtk.Box | None = None
        self._island_bars_img: Gtk.Image | None = None
        self._island_orb_img: Gtk.Image | None = None
        self._island_paws: Gtk.Image | None = None
        self._tubes_img: Gtk.Image | None = None
        self._hero_ratio: Gtk.Label | None = None
        self._brand_dot_img: Gtk.Image | None = None
        self._header_theme_btn: Gtk.Button | None = None
        self._repair_muted_bg: Gtk.Box | None = None

        self.root_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        self.add(self.root_box)

        self._pet_img: Gtk.Image | None = None
        self._header_img: Gtk.Image | None = None
        self._bubble_lbl: Gtk.Label | None = None
        self._pill_btn: Gtk.Button | None = None
        self._card_title: Gtk.Label | None = None
        self._card_sub: Gtk.Label | None = None
        self._notice_box: Gtk.Box | None = None
        self._notice_lbl: Gtk.Label | None = None
        self._card_bubble_lbl: Gtk.Label | None = None
        self._body_box: Gtk.Box | None = None
        self._refresh_button: Gtk.Button | None = None
        self._dock_connect: Gtk.Button | None = None
        self._dock_repair: Gtk.Button | None = None
        self._dock_looks: Gtk.Button | None = None
        self._dock_confirm: Gtk.Button | None = None
        self._dock_cancel: Gtk.Button | None = None
        self._repair_proc: subprocess.Popen | None = None
        self._repair_phase = self._result = ""
        self._looks_open = False

        self._rebuild_view()
        self._position_window(initial=True)
        self._setup_tray_indicator()

        self.connect("map", self._visibility_changed)
        self.connect("unmap", self._visibility_changed)
        self.connect("window-state-event", self._window_state_changed)
        self.get_settings().connect("notify::gtk-enable-animations", self._motion_changed)
        self._reschedule_poll()
        self._motion_changed()
        self.trigger_refresh()
        self.trigger_doctor_refresh()

    def _load_prefs(self) -> None:
        try:
            if self.prefs_path.is_file():
                data = json.loads(self.prefs_path.read_text(encoding="utf-8"))
                if isinstance(data.get("pet_mode"), bool):
                    self.is_pet_mode = data["pet_mode"]
                if isinstance(data.get("pinned"), bool):
                    self.is_pinned = data["pinned"]
                if isinstance(data.get("light_theme"), bool):
                    self.is_light_theme = data["light_theme"]
                actor = data.get("header_actor")
                if type(actor) is int and 0 <= actor < len(ACTORS):
                    self.header_actor = actor
        except Exception:
            pass

    def _save_prefs(self) -> None:
        try:
            self.prefs_path.parent.mkdir(parents=True, exist_ok=True)
            prefs = json.loads(self.prefs_path.read_text(encoding="utf-8-sig")) if self.prefs_path.exists() else {}
            if not isinstance(prefs, dict):
                return
            prefs.update(pet_mode=self.is_pet_mode, pinned=self.is_pinned,
                         light_theme=self.is_light_theme, header_actor=self.header_actor)
            with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=self.prefs_path.parent, delete=False) as out:
                json.dump(prefs, out, indent=2)
                out.write("\n")
            os.replace(out.name, self.prefs_path)
        except Exception:
            pass

    def _panel_height(self) -> int:
        return 530

    def _position_window(self, initial: bool = False) -> None:
        w, h = (264, 106) if self.is_pet_mode else (356, self._panel_height())
        self.set_size_request(w, h)
        minimum, _ = self.get_preferred_size()
        w, h = max(w, minimum.width), max(h, minimum.height)
        old_w, _old_h = self.get_size()
        self.resize(w, h)
        display = Gdk.Display.get_default()
        if display is None:
            return
        mon = display.get_monitor_at_window(self.get_window()) if not initial and self.get_window() else None
        mon = mon or display.get_primary_monitor() or display.get_monitor(0)
        if mon is None:
            return
        work = mon.get_workarea()
        if initial:
            if self.is_pet_mode and not self.preview:
                x = work.x + (work.width - w) // 2
                y = work.y + 6
            else:
                x = work.x + 20 if self.preview else work.x + work.width - w - 20
                y = work.y + work.height - h - 24
            self.move(x, y)
        else:
            cx, cy = self.get_position()
            mid_x = cx + max(old_w, 1) // 2
            nx = max(work.x + 8, min(work.x + work.width - w - 8, mid_x - w // 2))
            ny = max(work.y + 4, min(work.y + work.height - h - 8, cy))
            self.move(nx, ny)

    def current_mood(self) -> str:
        if not self.report:
            return "loading" if self.is_refreshing else "warn"
        s = self.report.get("summary") or {}
        if s.get("pending") and not s.get("errors"):
            return "loading" if self.is_refreshing else "warn"
        if s.get("errors") and s["errors"] == s.get("offline", 0) + (s.get("presentation") or {}).get("unconfigured", 0):
            return "warn"
        if s.get("errors", 0) > 0 or s.get("ok", 0) < s.get("total", 0):
            return "alert"
        if s.get("warnings", 0) > 0:
            return "warn"
        return "happy"

    @staticmethod
    def host_priority(host: dict) -> int:
        if not host.get("ok") or host.get("reachable") is False:
            return 0
        return 1 if host.get("status") == "warn" else 2

    def compact_badge_text(self) -> str:
        if not self.report:
            return "巡检中…" if self.is_refreshing else "检查未完成"
        s = self.report.get("summary") or {}
        # Fleet probe's "ok" count includes warning hosts for compatibility.
        ok, total = max(0, s.get("ok", 0) - s.get("warnings", 0)), s.get("total", 0)
        if s.get("pending"):
            state = "待返回" if self.is_refreshing else "未完成"
            return f"{ok}/{total} · {s['pending']} {state}"
        setup = (s.get("presentation") or {}).get("unconfigured", 0)
        if setup == total:
            return "未配置"
        if s.get("errors", 0) > setup + s.get("offline", 0):
            return f"{ok}/{total} 告警!"
        if s.get("offline"):
            return f"{ok}/{total} · {s['offline']} 离线"
        if setup:
            return f"{ok}/{total} · {setup} 未配置"
        if s.get("warnings", 0) > 0:
            return f"{ok}/{total} 提醒"
        return f"{ok}/{total} 检查通过"

    def _attach_pet_interactions(self, evbox: Gtk.EventBox) -> None:
        evbox.add_events(
            Gdk.EventMask.BUTTON_PRESS_MASK
            | Gdk.EventMask.BUTTON_RELEASE_MASK
            | Gdk.EventMask.POINTER_MOTION_MASK
        )
        evbox.set_can_focus(True)
        who = "岬灯猫" if self.is_pet_mode or self.poses is None else "巡线员"
        evbox.get_accessible().set_name("打开巡线台，空格打招呼" if self.is_pet_mode else f"和{who}打招呼，按回车或空格")
        evbox.get_style_context().add_class("wnk-mascot")
        evbox.connect("key-press-event", self._on_pet_key)
        evbox.connect("grab-broken-event", self._cancel_press)
        evbox.connect("button-press-event", self._on_pet_press)
        evbox.connect("motion-notify-event", self._on_pet_motion)
        evbox.connect("button-release-event", self._on_pet_release)

    def _cancel_press(self, *_args) -> bool:
        self._drag_pressed = False
        return False

    def _on_pet_key(self, _widget, ev) -> bool:
        if ev.keyval not in (Gdk.KEY_Return, Gdk.KEY_KP_Enter, Gdk.KEY_space):
            return False
        if self.is_pet_mode and ev.keyval != Gdk.KEY_space:
            self.toggle_mode()
        else:
            self.pet_mascot()
        return True

    def _on_pet_press(self, _widget, ev) -> bool:
        self._cancel_press()
        if ev.button == 3:
            self._show_context_menu(ev)
            return True
        if ev.button == 1:
            self._drag_pressed = True
            self._drag_origin = (int(ev.x_root), int(ev.y_root))
            return True
        return False

    def _on_pet_motion(self, _widget, ev) -> bool:
        x, y = int(ev.x_root), int(ev.y_root)
        if self._drag_pressed and self.drag_check_threshold(*self._drag_origin, x, y):
            self._cancel_press()
            self.begin_move_drag(1, x, y, ev.time)
        return False

    def _on_pet_release(self, _widget, ev) -> bool:
        if ev.button == 1:
            was_click = self._drag_pressed and not self.drag_check_threshold(
                *self._drag_origin, int(ev.x_root), int(ev.y_root))
            self._cancel_press()
            if was_click:
                if self.is_pet_mode:
                    self.toggle_mode()
                else:
                    self.pet_mascot()
                return True
        return False

    def _on_header_drag_press(self, _widget, ev) -> bool:
        if ev.button == 1:
            self.begin_move_drag(1, int(ev.x_root), int(ev.y_root), ev.time)
            return True
        if ev.button == 3:
            self._show_context_menu(ev)
            return True
        return False

    def _toggle_theme(self, *_args) -> None:
        self.is_light_theme = not self.is_light_theme
        self._prior_report = None
        self._save_prefs()
        self._update_ui()

    def _setup_tray_indicator(self) -> None:
        """Optional Linux click-triggered AppIndicator tray (Cindy Linux convention). No hard deps."""
        if __name__ == "ward_smoke" or self.preview:
            return
        ind_mod = None
        for mod_name, ver in (("AyatanaAppIndicator3", "0.1"), ("AppIndicator3", "0.1")):
            try:
                gi.require_version(mod_name, ver)
                ind_mod = getattr(__import__("gi.repository", fromlist=[mod_name]), mod_name)
                break
            except Exception:
                continue
        if ind_mod is None:
            return
        try:
            ind = ind_mod.Indicator.new(
                "workstation-net-kit-ward",
                "network-workgroup-symbolic",
                ind_mod.IndicatorCategory.APPLICATION_STATUS,
            )
            ind.set_status(ind_mod.IndicatorStatus.ACTIVE)
            menu = Gtk.Menu()
            def toggle_tray(*_):
                if self.get_visible():
                    self.hide()
                else:
                    if self.is_pet_mode:
                        self.toggle_mode()
                    self.show_all()
                    self.present()
            for label, cb in (
                ("展开 / 收起巡线台", toggle_tray),
                ("立即刷新状态", lambda *_: (self.trigger_refresh(), self.trigger_doctor_refresh())),
                ("切换 暖纸 / 暖炭 主题", self._toggle_theme),
                ("环境与一键安装", lambda *_: (self.show_all(), self.open_setup_tab())),
                ("退出 WardWidget", lambda *_: Gtk.main_quit()),
            ):
                item = Gtk.MenuItem(label=label)
                item.connect("activate", cb)
                menu.append(item)
            menu.show_all()
            ind.set_menu(menu)
            self._indicator = ind
        except Exception:
            self._indicator = None

    def _show_context_menu(self, ev) -> None:
        menu = Gtk.Menu()
        items = [
            ("展开 / 切回萌宠模式", lambda *_: self.toggle_mode()),
            ("切换 暖纸 / 暖炭 主题", self._toggle_theme),
            ("环境与一键安装", lambda *_: self.open_setup_tab()),
            ("立即刷新状态", lambda *_: (self.trigger_refresh(), self.trigger_doctor_refresh())),
            ("切换置顶" + (" ✓" if self.is_pinned else ""), lambda *_: self.toggle_pin()),
            ("退出 WardWidget", lambda *_: Gtk.main_quit()),
        ]
        for label, cb in items:
            mi = Gtk.MenuItem(label=label)
            mi.connect("activate", cb)
            menu.append(mi)
        menu.show_all()
        menu.popup_at_pointer(ev)

    def _dock_connect_now(self, *_args):
        if not self._repair_proc and not self.is_refreshing:
            self.active_tab = 0
            self._looks_open = self._history_open = False
            self.action_notice = None
            self._result = ""
            self.trigger_refresh()

    def _eligible(self, host: dict) -> bool:
        return bool(not self.preview and not self.is_refreshing and self._repair_proc is None
                    and not self.installing_comp and self.report and not self.report.get("partial")
                    and host.get("reachable") and not host.get("ok")
                    and host.get("action") in ("start", "restore")
                    and host.get("access") in ("local", "paired")
                    and re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9_.-]{0,62}", host.get("id") or "")
                    and re.fullmatch(r"[0-9a-f]{64}", host.get("proof") or ""))

    def _dock_repair_now(self, *_args):
        self.active_tab = 0
        self._looks_open = self._history_open = False
        targets = [h for h in (self.report or {}).get("hosts", []) if self._eligible(h)]
        selected = targets[0] if len(targets) == 1 else next((h for h in targets if h["id"] == self._selected), None)
        if selected:
            self._selected = selected["id"]
            self._begin_repair(selected)
        else:
            self._result = "请先选择需要修复的设备。"
            self._update_ui()

    def _begin_repair(self, host):
        if not self._eligible(host) or host not in self.report["hosts"]:
            return
        try:
            proc = subprocess.Popen(
                [sys.executable, "-B", str(self.repo_dir / "bin/wnk-dock.py"), "--config",
                 str(self.config_path), "--repair", host["id"], host["proof"]],
                stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
        except OSError:
            self._result = "暂时无法核对故障，请重新连接"
            self._update_ui()
            return
        self._repair_proc, self._repair_phase = proc, "checking"
        self._looks_open = False
        self._result = f"{host['name']} · 正在核对故障…"
        self._update_ui()

        def read():
            try:
                reply = proc.stdout.readline(32).strip()
                if reply == b"ready":
                    GLib.idle_add(self._repair_ready, proc, host)
                    reply = proc.stdout.readline(32).strip()
                if proc.wait() != 0:
                    reply = b""
            except OSError:
                reply = b""
            finally:
                proc.stdout.close()
            GLib.idle_add(self._repair_finished, proc, host["name"], reply)

        threading.Thread(target=read, daemon=True).start()

    def _repair_ready(self, proc, host):
        if self._repair_proc is proc and self._repair_phase == "checking":
            if self.is_pet_mode or not self.get_mapped() or self._iconified:
                self._cancel_repair()
                return
            self._repair_phase = "ready"
            action = "启动已停止的代理服务" if host["action"] == "start" else "恢复上次的网络与浏览器设置"
            self._result = f"{host['name']} · {action}？"
            self._update_ui()

    def _confirm_repair(self, *_args):
        if self._repair_phase != "ready" or not self.get_mapped() or self.is_pet_mode:
            return
        self._repair_phase = "sent"
        self._result = "正在修复所选设备并复查…"
        self._update_ui()
        try:
            self._repair_proc.stdin.write(b"confirm\n")
            self._repair_proc.stdin.close()
        except OSError:
            pass  # Only the receipt determines success. Never repeat a lost write.

    def _cancel_repair(self, *_args):
        if self._repair_proc is None or self._repair_phase == "sent":
            return
        proc, self._repair_proc = self._repair_proc, None
        self._repair_phase = ""
        try:
            proc.stdin.close()
        except OSError:
            pass
        self._result = "已取消，未作更改"
        self._update_ui()

    def _repair_finished(self, proc, name, reply):
        if self._repair_proc is not proc:
            return
        try:
            proc.stdin.close()
        except OSError:
            pass
        sent = self._repair_phase == "sent"
        self._repair_proc, self._repair_phase = None, ""
        message = {
            b"verified": "修复完成，复查通过" if sent else "未提交修复",
            b"incomplete": "仍有问题，请在设备上检查", b"stale": "状态已变，请重新检查",
            b"failed": "修复未完成", b"expired": "确认已过期，未执行", b"cancelled": "已取消"
        }.get(reply, "结果未确认，请先复查，不要重复提交" if sent else "预检未完成，未执行")
        self._result = f"{name} · {message}"
        self.trigger_refresh()

    def _open_actor_picker(self, *_args):
        if self._repair_proc is None:
            self.active_tab = 0
            self._looks_open = not self._looks_open
            self._history_open = False
            self._update_ui()

    def _select_actor(self, _item, actor):
        self.header_actor = actor
        self._looks_open = False
        self._save_prefs()
        self._update_ui()

    def _rebuild_view(self) -> None:
        for child in list(self.root_box.get_children()):
            self.root_box.remove(child)
        self._cancel_press()
        self._pet_img = self._header_img = self._pill_btn = self._card_sub = None
        self._body_box = self._bubble_lbl = self._card_bubble_lbl = self._notice_box = None
        self._dock_connect = self._dock_repair = self._dock_looks = None
        self._dock_confirm = self._dock_cancel = None

        if self.is_pet_mode:
            # Cindy Dynamic Island (264 x 106) with corner-perched mini mascot + resting paws
            fixed = Gtk.Fixed()
            fixed.set_size_request(264, 106)

            # Layer 1 (Back): Corner-perched mini mascot on top-right shoulder
            pet_ev = Gtk.EventBox()
            pet_ev.set_visible_window(False)
            pet_ev.set_tooltip_text("悬停展开灵动岛 · 点击固定巡线台 · 拖动移动")
            self._pet_img = Gtk.Image()
            self._pet_img.set_size_request(50, 50)
            pet_ev.add(self._pet_img)
            self._attach_pet_interactions(pet_ev)
            fixed.put(pet_ev, 194, 0)

            # Layer 2 (Middle): Sleek 236x42 Cindy Dynamic Island capsule
            pill = self._island_pill = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
            pill.set_size_request(236, 42)
            pill.get_style_context().add_class("wnk-island-pill")

            self._island_orb_img = Gtk.Image()
            self._island_orb_img.set_margin_start(12)
            pill.pack_start(self._island_orb_img, False, False, 0)

            self._pill_btn = Gtk.Button(label="巡检中…")
            self._pill_btn.get_style_context().add_class("wnk-island-btn")
            self._pill_btn.set_tooltip_text("鼠标放上自动展开，点击固定巡线台")
            self._pill_btn.connect("clicked", lambda *_: (setattr(self, "_hover_expanded", False), self.toggle_mode()))
            pill.pack_start(self._pill_btn, True, True, 0)

            self._island_bars_img = Gtk.Image()
            pill.pack_start(self._island_bars_img, False, False, 2)

            ref_btn = Gtk.Button(label="↻")
            self._register_refresh(ref_btn)
            ref_btn.get_style_context().add_class("wnk-island-ref")
            ref_btn.set_tooltip_text("立即刷新")
            ref_btn.connect("clicked", lambda *_: (self.trigger_refresh(), self.trigger_doctor_refresh()))

            chev = Gtk.Label(label="▾")
            chev.get_style_context().add_class("tide-low")
            chev.set_margin_end(9)
            pill.pack_end(chev, False, False, 0)
            pill.pack_end(ref_btn, False, False, 0)

            fixed.put(pill, 14, 38)

            # Layer 3 (Front): Crisp Cairo resting cat paws gripping the top-right rim
            paw_surf = cairo.ImageSurface(cairo.FORMAT_ARGB32, 32, 10)
            pctx = cairo.Context(paw_surf)
            for px in (1.0, 20.5):
                # Soft drop shadow under paw
                _rounded_rect(pctx, px, 3.0, 9.5, 5.5, 2.75)
                pctx.set_source_rgba(0, 0, 0, 0.22)
                pctx.fill()
                # Cream cat paw with warm ink hairline
                _rounded_rect(pctx, px, 1.5, 9.5, 5.5, 2.75)
                pctx.set_source_rgb(0.969, 0.957, 0.925)
                pctx.fill_preserve()
                pctx.set_source_rgba(0.15, 0.13, 0.11, 0.72)
                pctx.set_line_width(0.85)
                pctx.stroke()
            paws = self._island_paws = Gtk.Image.new_from_pixbuf(self._pixels(paw_surf))
            paws.set_size_request(32, 10)
            fixed.put(paws, 203, 34)

            # Layer 4 (Below Island): Optional gentle speech toast when petted
            self._bubble_lbl = Gtk.Label(label="")
            self._bubble_lbl.set_ellipsize(Pango.EllipsizeMode.END)
            self._bubble_lbl.set_max_width_chars(28)
            self._bubble_lbl.set_size_request(232, 22)
            self._bubble_lbl.set_justify(Gtk.Justification.CENTER)
            self._bubble_lbl.get_style_context().add_class("wnk-bubble")
            self._bubble_lbl.set_no_show_all(True)
            fixed.put(self._bubble_lbl, 16, 82)

            self.root_box.pack_start(fixed, True, True, 0)
        else:
            self._tide_panel()

        self.show_all()
        self._update_ui()

    def _key(self, name, w, h, run, content=None, material=2):
        if content is None:
            content = Gtk.Label(label=name)
        part = self.material.Optic(self.surface, name, w, h, content, run)
        if material == 1:
            part.set(1, 0xf2f0eb)
        return part.key

    def _tide_panel(self):
        self._shell = Gtk.Stack()
        self._shell.get_style_context().add_class("wnk-card-shell")
        self.root_box.pack_start(self._shell, True, True, 0)
        shell = Gtk.Fixed()
        self._shell.add_named(shell, "home")
        self._prior_report = None

        def text(parent, label, style, x, y, width, height=18):
            item = Gtk.Label(label=label, xalign=0.)
            item.get_style_context().add_class(style)
            item.set_size_request(width, height)
            item.set_ellipsize(Pango.EllipsizeMode.END)
            item.set_max_width_chars(1)
            parent.put(item, x, y)
            return item

        def button(parent, title, x, y, width, height, callback, child=None):
            item = self._key(title, width, height, callback, child)
            parent.put(item, x, y)
            return item

        def handle(parent):
            bar = Gtk.EventBox()
            bar.set_visible_window(False)
            bar.set_size_request(356, 44)
            bar.add_events(Gdk.EventMask.BUTTON_PRESS_MASK)
            bar.connect("button-press-event", self._on_header_drag_press)
            parent.put(bar, 0, 0)

        def icon(name, label="", end=False):
            image = Gtk.Image.new_from_icon_name(name, Gtk.IconSize.MENU)
            image.set_pixel_size(13)
            if not label:
                return image
            row = Gtk.Box(spacing=6)
            title = Gtk.Label(label=label)
            row.add(title if end else image)
            row.add(image if end else title)
            return row

        handle(shell)
        # Subtle Dynamic Island crown grab-bar at top center
        crown = Gtk.Box()
        crown.set_size_request(34, 4)
        crown.get_style_context().add_class("wnk-crown-bar")
        shell.put(crown, 161, 5)
        self._header_img = Gtk.Image()
        self._avatar_key = button(shell, "更换左上角角色", 14, 15, 28, 30, self._open_actor_picker, self._header_img)
        text(shell, "巡线台 · 试用" if self.preview else "巡线台", "tide-logo", 48, 19, 90, 22)
        self._brand_dot_img = Gtk.Image()
        shell.put(self._brand_dot_img, 128 if self.preview else 93, 28)
        self._header_theme_btn = button(shell, "切换 暖纸 / 暖炭 主题", 174, 15, 28, 28, self._toggle_theme,
                                        icon("weather-clear-night-symbolic"))
        self._dock_looks = button(shell, "外观", 205, 15, 42, 28, self._open_actor_picker)
        self._settings = button(shell, "设置", 251, 15, 60, 28, lambda *_: self._open_inside("overview"),
                                icon("preferences-system-symbolic", "设置"))
        button(shell, "收起为灵动岛", 316, 15, 28, 28, lambda *_: (setattr(self, "_hover_expanded", False), self.toggle_mode()),
               icon("go-up-symbolic"))
        self._hero_ratio = text(shell, "", "tide-ratio", 19, 60, 56, 34)
        self._headline = text(shell, "", "tide-headline", 72, 69, 160, 24)
        self._card_sub = text(shell, "", "tide-low", 19, 99, 216)
        self._dock_connect = button(shell, "一键连接", 238, 74, 100, 33, self._dock_connect_now,
                                    icon("insert-link-symbolic", "一键连接"))
        self._register_refresh(self._dock_connect)
        self._dock_connect.get_accessible().set_name("一键连接")
        self._tubes_img = Gtk.Image()
        self._tubes_img.set_size_request(356, 116)
        self._coast = button(shell, "选择设备", 0, 125, 356, 116, self._pick_light, self._tubes_img)
        view = self._device_view = Gtk.Fixed()
        shell.put(view, 0, 243)
        text(view, "我的设备", "tide-title", 19, 6, 148)
        self._trace = button(view, "最近检查记录", 253, 0, 60, 30, self._history,
                             icon("document-open-recent-symbolic", "记录"))
        self._add = button(view, "添加设备或配对", 316, 1, 28, 28,
                           lambda *_: self._open_inside("fleet"), icon("list-add-symbolic"))
        self._rows = Gtk.ScrolledWindow()
        self._rows.set_size_request(324, 172)
        self._rows.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        self._devices = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        self._rows.add(self._devices)
        view.put(self._rows, 16, 36)

        detail = self._detail = Gtk.Fixed()
        shell.put(detail, 0, 243)
        self._caption = text(detail, "", "tide-title", 19, 6, 120)
        self._theme_btn = button(detail, "切换主题", 210, 0, 76, 28, self._toggle_theme)
        self._return = button(detail, "返回", 296, 0, 44, 28, self._back_home)
        self._graph = Gtk.Image()
        detail.put(self._graph, 130, 4)
        self._looks = Gtk.Box()
        detail.put(self._looks, 16, 58)
        for index, name in enumerate(ACTORS):
            group = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
            img = render_mascot_pixbuf(42, "happy", 0, False, False, (0, 0), self.poses, index)
            group.add(Gtk.Image.new_from_pixbuf(img))
            caption = Gtk.Label(label=name)
            caption.get_style_context().add_class("tide-low")
            group.add(caption)
            option = self._key(name, 64, 88, lambda item, pos=index: self._select_actor(item, pos), group)
            self._looks.pack_start(option, False, False, 0)
        self._log = Gtk.ScrolledWindow()
        self._log.set_size_request(318, 160)
        self._log.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        self._past = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        self._log.add(self._past)
        detail.put(self._log, 19, 37)
        self._impact = text(detail, "", "tide-note", 20, 49, 314, 70)
        self._impact.set_line_wrap(True)
        self._impact.set_line_wrap_mode(Pango.WrapMode.WORD_CHAR)
        self._impact.set_lines(3)
        self._dock_cancel = button(detail, "取消", 165, 146, 64, 34, self._cancel_repair)
        self._dock_confirm = button(detail, "确认修复", 236, 146, 101, 34, self._confirm_repair)
        self._dock_confirm._optic.set(3, 0xd91f37)
        rule = Gtk.Separator(orientation=Gtk.Orientation.HORIZONTAL)
        rule.set_size_request(322, 1)
        rule.get_style_context().add_class("tide-rule")
        shell.put(rule, 17, 458)
        self._system = text(shell, "", "tide-ink", 19, 473, 205)
        self._dock_note = text(shell, "", "tide-low", 19, 495, 207)
        self._repair_muted_bg = Gtk.Box()
        self._repair_muted_bg.set_size_request(104, 34)
        self._repair_muted_bg.get_style_context().add_class("tide-repair-muted")
        shell.put(self._repair_muted_bg, 234, 477)
        self._dock_repair = button(shell, "一键修复", 234, 477, 104, 34, self._dock_repair_now,
                                   icon("go-next-symbolic", "一键修复", True))

        self._inside = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        self._shell.add_named(self._inside, "settings")
        bar = Gtk.Fixed()
        handle(bar)
        self._back = button(bar, "返回", 3, 6, 64, 32, self._back_home, icon("go-previous-symbolic", "返回"))
        text(bar, "设置", "tide-note", 88, 13, 136)
        text(bar, "巡线台", "tide-low", 296, 13, 50)
        self._inside.pack_start(bar, False, False, 0)
        self._message = Gtk.Label(label="正在读取本机状态…")
        self._message.get_style_context().add_class("tide-note")
        self._inside.pack_start(self._message, True, True, 0)
        self._setup = Gtk.ScrolledWindow()
        self._setup.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        self._body_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=7)
        self._body_box.set_margin_start(16)
        self._body_box.set_margin_end(16)
        self._setup.add(self._body_box)
        self._inside.pack_start(self._setup, True, True, 0)
        for child in (self._device_view, self._setup, self._looks, self._theme_btn, self._return, self._impact, self._log,
                      self._dock_cancel, self._dock_confirm, self._detail, self._graph, self._message):
            child.show_all()
            child.set_no_show_all(True)
        self._setup.hide()

    def _pick_light(self, *_):
        hosts = (self.report or {}).get("hosts", [])
        if not hosts or self._repair_proc:
            return
        index = next((i for i, h in enumerate(hosts) if h["id"] == self._selected), -1)
        event = Gtk.get_current_event()
        if event and event.type == Gdk.EventType.BUTTON_RELEASE:
            index = max(0, min(len(hosts)-1, int(event.x*len(hosts)/356)))
        else:
            index = (index+1) % len(hosts)
        self._choose(hosts[index]["id"])
        self._rows.get_vadjustment().set_value(max(0, index-2)*43)

    def _choose(self, ident):
        if self._repair_proc or self.active_tab:
            return
        self._selected = ident
        self._result = ""
        self.action_notice = None
        self._prior_report = None
        self._back_home()

    def _history(self, *_):
        self._history_open = True
        self._update_ui()

    def _record_check(self, report):
        summary = report["summary"]
        self._readings.insert(0, (max(0, summary["ok"]-summary["warnings"]), summary["total"], report.get("elapsed_ms", 0)))
        self._readings = self._readings[:18]
        hosts = report["hosts"]
        selected = next((h for h in hosts if h["id"] == self._selected), None)
        fault = next((h for h in hosts if h.get("action")), None) or next((h for h in hosts if not h["ok"]), None)
        if hosts and (not selected or (selected.get("ok") and fault and fault["id"] not in self._known_issues)):
            self._selected = (fault or hosts[0])["id"]
        self._known_issues = {h["id"] for h in hosts if not h["ok"]}

    def _draw_checks(self):
        canvas = cairo.ImageSurface(cairo.FORMAT_ARGB32, 110, 21)
        ctx = cairo.Context(canvas)
        ctx.set_source_rgba(.65, .63, .60, .55)
        ctx.set_line_width(0.8)
        ctx.set_dash([1, 3])
        ctx.move_to(2, 18.0)
        ctx.line_to(108, 18.0)
        ctx.stroke()
        ctx.set_dash([])
        pts = []
        n_pts = len(self._readings)
        denom = max(1, n_pts - 1)
        if n_pts == 1:
            passed, total, _ = self._readings[0]
            y = 18.0 - 14.0 * passed / max(total, 1)
            pts = [(106.0, y), (4.0, y)]
        else:
            for i, (passed, total, _) in enumerate(self._readings):
                x = 106.0 - i * 102.0 / denom
                y = 18.0 - 14.0 * passed / max(total, 1)
                pts.append((x, y))
        if len(pts) > 1:
            grad = cairo.LinearGradient(0, 4, 0, 18)
            grad.add_color_stop_rgba(0, 0.255, 0.486, 0.867, 0.30)
            grad.add_color_stop_rgba(1, 0.255, 0.486, 0.867, 0.02)
            ctx.move_to(pts[-1][0], 18.0)
            for x, y in reversed(pts):
                ctx.line_to(x, y)
            ctx.line_to(pts[0][0], 18.0)
            ctx.close_path()
            ctx.set_source(grad)
            ctx.fill()
        if pts:
            ctx.set_source_rgba(0.255, 0.486, 0.867, 0.90)
            ctx.set_line_width(1.35)
            for i, (x, y) in enumerate(reversed(pts)):
                (ctx.move_to if i == 0 else ctx.line_to)(x, y)
            ctx.stroke()
            ctx.arc(pts[0][0], pts[0][1], 2.2, 0, math.tau)
            ctx.fill()
        self._graph.set_from_pixbuf(self._pixels(canvas))

    def _draw_island_decor(self, mood: str) -> None:
        # 1. Breathing status orb
        if self._island_orb_img is not None:
            rgb = {
                "happy": (0.165, 0.682, 0.357),
                "warn": (0.918, 0.420, 0.090),
                "alert": (0.851, 0.122, 0.216),
            }.get(mood, (0.255, 0.486, 0.867))
            orb = cairo.ImageSurface(cairo.FORMAT_ARGB32, 16, 16)
            ctx = cairo.Context(orb)
            ctx.arc(8, 8, 7.2, 0, math.tau)
            ctx.set_source_rgba(*rgb, 0.24)
            ctx.fill()
            ctx.arc(8, 8, 3.8, 0, math.tau)
            ctx.set_source_rgb(*rgb)
            ctx.fill()
            self._island_orb_img.set_from_pixbuf(self._pixels(orb))

        # 2. Micro-fleet vertical liquid bars
        if self._island_bars_img is not None:
            hosts = ((self.report or {}).get("hosts") or [])[:5]
            n = max(len(hosts), 3)
            bw, gap = 5, 3
            w = 10 + n * bw + (n - 1) * gap
            h = 18
            surf = cairo.ImageSurface(cairo.FORMAT_ARGB32, w, h)
            ctx = cairo.Context(surf)
            # Subtle 1px divider on the left
            div_rgb = (0.15, 0.13, 0.11, 0.14) if self.is_light_theme else (0.95, 0.94, 0.91, 0.16)
            ctx.set_source_rgba(*div_rgb)
            ctx.rectangle(1, 2, 1, 14)
            ctx.fill()
            track = (0.15, 0.13, 0.11, 0.10) if self.is_light_theme else (1.0, 1.0, 1.0, 0.12)
            for i in range(n):
                x = 8 + i * (bw + gap)
                _rounded_rect(ctx, x, 1.5, bw, 15, 2.2)
                ctx.set_source_rgba(*track)
                ctx.fill()
                if i < len(hosts):
                    st = self._signal(hosts[i])
                    ratio = 0.88 if st == 1 else 0.64 if st == 2 else 0.40 if st == 3 else 0.24
                    col = ((0.851, 0.122, 0.216) if st == 3 else (0.918, 0.420, 0.090) if st == 2 else
                           (0.165, 0.682, 0.357) if st == 1 else (0.55, 0.53, 0.50))
                    fh = max(3.5, 13.5 * ratio)
                    _rounded_rect(ctx, x + 0.6, 16.0 - fh, bw - 1.2, fh, 1.8)
                    ctx.set_source_rgb(*col)
                    ctx.fill()
            self._island_bars_img.set_from_pixbuf(self._pixels(surf))

    def _draw_tubes_overlay(self, hosts: list, current) -> None:
        if self._tubes_img is None:
            return
        surf = cairo.ImageSurface(cairo.FORMAT_ARGB32, 356, 116)
        ctx = cairo.Context(surf)
        # Recessed frosted glass stage matching macOS / Windows
        _rounded_rect(ctx, 16, 4, 324, 108, 14)
        if self.is_light_theme:
            ctx.set_source_rgba(1.0, 1.0, 1.0, 0.58)
            ctx.fill_preserve()
            ctx.set_source_rgba(0.15, 0.13, 0.11, 0.09)
        else:
            ctx.set_source_rgba(0.95, 0.94, 0.91, 0.055)
            ctx.fill_preserve()
            ctx.set_source_rgba(0.95, 0.94, 0.91, 0.095)
        ctx.set_line_width(0.8)
        ctx.stroke()

        if not hosts:
            self._tubes_img.set_from_pixbuf(self._pixels(surf))
            return

        n = len(hosts)
        inner_left, inner_w = 24.0, 308.0
        col_w = inner_w / n
        tube_w = min(40.0, max(26.0, col_w - 14.0))
        tube_h = 56.0
        for i, host in enumerate(hosts):
            active = host is current
            st = self._signal(host)
            col = ((0.851, 0.122, 0.216) if st == 3 else (0.918, 0.420, 0.090) if st == 2 else
                   (0.165, 0.682, 0.357) if st == 1 else (0.55, 0.53, 0.50))
            ratio = 0.86 if st == 1 else 0.60 if st == 2 else 0.34 if st == 3 else 0.18
            cx = inner_left + col_w * (i + 0.5)
            tx = round(cx - tube_w / 2.0)
            ty = 24.0 if active else 26.0

            # Metric label above tube
            took = host.get("elapsed_ms") or 0
            metric = "离线" if not host.get("reachable") else "异常" if st == 3 else (
                f"{took} ms" if took < 1000 else f"{took/1000:.1f} s")
            ctx.select_font_face("Sans", cairo.FONT_SLANT_NORMAL,
                                 cairo.FONT_WEIGHT_BOLD if active else cairo.FONT_WEIGHT_NORMAL)
            ctx.set_font_size(9.8)
            ext = ctx.text_extents(metric)
            ink = ((0.15, 0.13, 0.11, 0.92 if active else 0.62) if self.is_light_theme
                   else (0.95, 0.94, 0.91, 0.94 if active else 0.62))
            ctx.set_source_rgba(*ink)
            ctx.move_to(cx - ext.width / 2.0, 19.0)
            ctx.show_text(metric)

            # Fill-only ghost depth card behind selected tube
            if active:
                _rounded_rect(ctx, tx + 4.5, ty + 2.0, tube_w, tube_h - 4.0, 10.0)
                ctx.set_source_rgba(*col, 0.18 if self.is_light_theme else 0.22)
                ctx.fill()

            # Frosted glass vessel
            ctx.save()
            _rounded_rect(ctx, tx, ty, tube_w, tube_h, 10.0)
            ctx.set_source_rgba(1.0, 1.0, 1.0, 0.78) if self.is_light_theme else ctx.set_source_rgba(0.0, 0.0, 0.0, 0.34)
            ctx.fill_preserve()
            ctx.clip()

            # Diagonal subtle cavity hatch
            ctx.set_source_rgba(0.15, 0.13, 0.11, 0.05) if self.is_light_theme else ctx.set_source_rgba(1.0, 1.0, 1.0, 0.055)
            ctx.set_line_width(0.75)
            hx = -tube_h
            while hx < tube_w + tube_h:
                ctx.move_to(tx + hx, ty + tube_h)
                ctx.line_to(tx + hx + tube_h, ty)
                hx += 6.5
            ctx.stroke()

            # Liquid column with smooth curved wave meniscus
            fill_h = max(9.0, (tube_h - 6.0) * ratio)
            top_y = ty + tube_h - 2.5 - fill_h
            ctx.move_to(tx + 2.5, ty + tube_h - 2.5)
            steps = 14
            for s_i in range(steps + 1):
                u = s_i / steps
                px = tx + 2.5 + u * (tube_w - 5.0)
                wy = top_y + (1.4 if active else 0.8) * math.sin(u * math.pi * 2.0 + i * 1.1)
                ctx.line_to(px, wy)
            ctx.line_to(tx + tube_w - 2.5, ty + tube_h - 2.5)
            ctx.close_path()
            lg = cairo.LinearGradient(0, top_y, 0, ty + tube_h)
            lg.add_color_stop_rgba(0, *col, 0.94 if active else 0.76)
            lg.add_color_stop_rgba(1, *col, 0.68 if active else 0.48)
            ctx.set_source(lg)
            ctx.fill()

            # Bright top meniscus rim
            for s_i in range(steps + 1):
                u = s_i / steps
                px = tx + 2.5 + u * (tube_w - 5.0)
                wy = top_y + (1.4 if active else 0.8) * math.sin(u * math.pi * 2.0 + i * 1.1)
                (ctx.move_to if s_i == 0 else ctx.line_to)(px, wy)
            ctx.set_source_rgba(1.0, 1.0, 1.0, 0.65 if self.is_light_theme else 0.40)
            ctx.set_line_width(1.0)
            ctx.stroke()
            ctx.restore()

            # Vessel border
            _rounded_rect(ctx, tx, ty, tube_w, tube_h, 10.0)
            if active:
                ctx.set_source_rgba(0.255, 0.486, 0.867, 0.88)
                ctx.set_line_width(1.25)
            else:
                ctx.set_source_rgba(0.15, 0.13, 0.11, 0.11) if self.is_light_theme else ctx.set_source_rgba(0.95, 0.94, 0.91, 0.12)
                ctx.set_line_width(0.7)
            ctx.stroke()

            # Device name below tube
            name = str(host.get("name") or "")
            if len(name) > 7:
                name = name[:6] + "…"
            ctx.select_font_face("Sans", cairo.FONT_SLANT_NORMAL,
                                 cairo.FONT_WEIGHT_BOLD if active else cairo.FONT_WEIGHT_NORMAL)
            ctx.set_font_size(10.0)
            ne = ctx.text_extents(name)
            ctx.set_source_rgba(*ink)
            ctx.move_to(cx - ne.width / 2.0, 99.0)
            ctx.show_text(name)

        self._tubes_img.set_from_pixbuf(self._pixels(surf))

    @staticmethod
    def _pixels(canvas):
        stream = io.BytesIO()
        canvas.write_to_png(stream)
        decoder = GdkPixbuf.PixbufLoader.new_with_type("png")
        decoder.write(stream.getvalue())
        decoder.close()
        return decoder.get_pixbuf()

    def _aim(self, x: float, y: float) -> None:
        # Bounded poses keep the idle frame cache useful after the pointer rests.
        self._goal = (round(4 * max(-1, min(x, 1))), round(4 * max(-1, min(y, 1))))

    def _track_pointer(self, _widget, event) -> bool:
        image = self._pet_img or self._header_img
        if image and self._anim_id is not None:
            offset = image.translate_coordinates(self, 0, 0)
            if offset:
                x, y = self.get_position()
                self._aim(2 * (event.x_root - x - offset[0]) / max(image.get_allocated_width(), 1) - 1,
                          2 * (event.y_root - y - offset[1]) / max(image.get_allocated_height(), 1) - 1)
        return False

    def _cancel_hover_timers(self) -> None:
        if self._hover_open_id is not None:
            GLib.source_remove(self._hover_open_id)
            self._hover_open_id = None
        if self._hover_close_id is not None:
            GLib.source_remove(self._hover_close_id)
            self._hover_close_id = None

    def _enter_window(self, _widget, event) -> bool:
        if __name__ == "ward_smoke" or self.preview:
            return False
        if self._hover_close_id is not None:
            GLib.source_remove(self._hover_close_id)
            self._hover_close_id = None
        if self.is_pet_mode and self._hover_open_id is None and not self._drag_pressed:
            def open_island():
                self._hover_open_id = None
                if self.is_pet_mode and not self._drag_pressed:
                    self._hover_expanded = True
                    self.toggle_mode()
                return False
            self._hover_open_id = GLib.timeout_add(160, open_island)
        return False

    def _leave_window(self, _widget, event) -> bool:
        if event.detail != Gdk.NotifyType.INFERIOR:
            self._aim(0, 0)
            if self._hover_open_id is not None:
                GLib.source_remove(self._hover_open_id)
                self._hover_open_id = None
            if (
                __name__ != "ward_smoke"
                and self._hover_expanded
                and not self.is_pet_mode
                and not self._repair_proc
                and self.active_tab == 0
                and not self._looks_open
                and not self._history_open
                and self._hover_close_id is None
            ):
                def fold_island():
                    self._hover_close_id = None
                    if (
                        self._hover_expanded
                        and not self.is_pet_mode
                        and not self._repair_proc
                        and self.active_tab == 0
                        and not self._looks_open
                        and not self._history_open
                    ):
                        self._hover_expanded = False
                        self.toggle_mode()
                    return False
                self._hover_close_id = GLib.timeout_add(360, fold_island)
        return False

    def _refresh_mascot_image(self) -> None:
        mood = self.current_mood()
        if self._pet_img is not None:
            island_actor = 4 if self.header_actor == 4 else 0
            pb = render_mascot_pixbuf(50, mood, self.anim_phase, self.is_petted, self.is_blinking,
                                      self._gaze, self.poses, island_actor, compact=True)
            self._pet_img.set_from_pixbuf(pb)
        if self._header_img is not None:
            pb = render_mascot_pixbuf(24, mood, self.anim_phase, self.is_petted, self.is_blinking,
                                      self._gaze, self.poses, self.header_actor)
            self._header_img.set_from_pixbuf(pb)

    def _motion_changed(self, *_args) -> None:
        animate = self.get_mapped() and not self._iconified and self.get_settings().get_property("gtk-enable-animations")
        if animate and self._anim_id is None:
            self.get_style_context().add_class("wnk-feedback")
            self._anim_id = GLib.timeout_add(110, self._on_anim_tick)
        elif not animate and self._anim_id is not None:
            self.get_style_context().remove_class("wnk-feedback")
            GLib.source_remove(self._anim_id)
            self._anim_id = None
            self._gaze = self._goal = (0, 0)
            self.is_blinking = False
            self.anim_phase = 0.0
            self._refresh_mascot_image()

    def _window_state_changed(self, _widget, event) -> bool:
        iconified = bool(event.new_window_state & Gdk.WindowState.ICONIFIED)
        if iconified != self._iconified:
            self._iconified = iconified
            self._visibility_changed()
        return False

    def _visibility_changed(self, *_args) -> None:
        self._cancel_press()
        if self._iconified or not self.get_mapped():
            self._cancel_repair()
            if self.active_tab:
                self._back_home()
        self._reschedule_poll()
        self._motion_changed()
        if self.get_mapped() and not self._iconified and time.monotonic() - self._last_success > 10:
            self.trigger_refresh()

    def _on_anim_tick(self) -> bool:
        if self._gaze != self._goal:
            self._gaze = tuple(round(a * .4 + b * .6) for a, b in zip(self._gaze, self._goal))
        self.blink_ticks = (self.blink_ticks + 1) % 36
        self.anim_phase = self.blink_ticks * math.tau / 36
        self.is_blinking = self.blink_ticks >= 34
        self._refresh_mascot_image()
        return True

    def poll_seconds(self) -> int:
        return 30 if self.get_mapped() and not self._iconified else 120

    def _reschedule_poll(self) -> None:
        if self._poll_id is not None:
            GLib.source_remove(self._poll_id)
        secs = self.poll_seconds()
        self._poll_id = GLib.timeout_add_seconds(secs, self._on_poll_tick)

    def _on_poll_tick(self) -> bool:
        self.trigger_refresh()
        return True

    def toggle_mode(self) -> None:
        self._release_panel()
        self._cancel_repair()
        self._looks_open = self._history_open = False
        self.active_tab = 0
        self.is_pet_mode = not self.is_pet_mode
        self._save_prefs()
        self._rebuild_view()
        self._position_window(initial=False)

    def open_setup_tab(self) -> None:
        if self.is_pet_mode:
            self.toggle_mode()
        self._open_inside("setup")

    def _back_home(self, *_args) -> None:
        if self._repair_proc:
            return
        if self.active_tab:
            self._release_panel()
            self._shell.set_visible_child_name("home")
            self._setup.hide()
            self._settings.grab_focus()
            self.action_notice = None
        self._looks_open = self._history_open = False
        self.active_tab = 0
        self._update_ui()

    def toggle_pin(self) -> None:
        self.is_pinned = not self.is_pinned
        self.set_keep_above(self.is_pinned)
        self._save_prefs()

    def _clear_notice(self) -> None:
        self.action_notice = None
        self._update_ui()

    def pet_mascot(self) -> None:
        if self._pet_reset_id is not None:
            GLib.source_remove(self._pet_reset_id)
        self.is_petted = True
        mood = self.current_mood()
        summary = (self.report or {}).get("summary", {})
        if (summary.get("presentation") or {}).get("unconfigured", 0) == summary.get("total"):
            self.pet_bubble = "打开「设置」，完成本机配置。"
        elif not self.report and not self.is_refreshing:
            self.pet_bubble = "没有收到检查结果，点刷新再试一次。"
        elif summary.get("offline") and mood != "alert":
            self.pet_bubble = "有设备没有回应，稍后可以再刷新。"
        elif mood == "happy":
            doc_sum = (self.doctor or {}).get("summary") or {}
            if doc_sum and not doc_sum.get("all_ready", True):
                rem = int(doc_sum.get("total", 0)) - int(doc_sum.get("ready", 0))
                self.pet_bubble = f"还有 {rem} 项环境待配置，点「设置」查看。"
            else:
                self.pet_bubble = HAPPY_LINES[self.happy_idx % len(HAPPY_LINES)]
                self.happy_idx += 1
        elif mood == "warn":
            self.pet_bubble = "有一点小提醒喵，点下面看看～"
        elif mood == "alert":
            self.pet_bubble = "有检查未通过，点开看原因。"
        else:
            self.pet_bubble = "还在等检查结果，稍等一下。"
        self._update_ui()
        self._pet_reset_id = GLib.timeout_add(3200, self._reset_pet)

    def _reset_pet(self) -> bool:
        self._pet_reset_id = None
        self.is_petted = False
        self.pet_bubble = None
        self._update_ui()
        return False

    def _register_refresh(self, button: Gtk.Button) -> None:
        self._refresh_button = button
        button.set_sensitive(not self.is_refreshing)
        button.get_accessible().set_name("刷新本机状态")

    def trigger_refresh(self) -> None:
        if self.is_refreshing or self._repair_proc:
            return
        self.is_refreshing = True
        if self._refresh_button is not None:
            self._refresh_button.set_sensitive(False)
            self._update_ui()
        if not self.is_pet_mode and self._card_sub is not None:
            self._card_sub.set_text("正在读取本机状态…")

        def on_local(row):
            if self.is_refreshing and (not self.report or self.report.get("partial")):
                self.report = row
                self._update_ui()
            return False

        def worker():
            script = self.repo_dir / "bin" / "wnk-fleet-probe.py"
            final = partial = None
            try:
                with subprocess.Popen(
                    [sys.executable, "-B", str(script), "--config", str(self.config_path), "--progress"]
                    + ([] if self.preview else ["--dock"]),
                    stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, stdin=subprocess.DEVNULL,
                    text=True, encoding="utf-8",
                ) as proc:
                    # Allow the per-device deadline to report one offline host first.
                    watchdog = threading.Timer(22, proc.kill)
                    watchdog.start()
                    try:
                        for line in proc.stdout:
                            row = json.loads(line)
                            summary = row["summary"]
                            pending = summary.get("pending", 0)
                            if (not row["hosts"] or len(row["hosts"]) + pending != summary["total"]
                                    or bool(row.get("partial")) != (pending > 0) or final is not None):
                                raise ValueError("invalid status frame")
                            if pending:
                                partial = row
                                GLib.idle_add(on_local, row)
                            else:
                                final = row
                        if proc.wait() != 0:
                            final = None
                    except Exception:
                        proc.kill()
                        raise
                    finally:
                        watchdog.cancel()
            except (OSError, ValueError, AttributeError, KeyError, TypeError):
                final = None

            def finish():
                self.is_refreshing = False
                if self._refresh_button is not None:
                    self._refresh_button.set_sensitive(True)
                self.report = final or partial
                if final:
                    self._last_success = time.monotonic()
                    self.last_updated_text = time.strftime("%H:%M:%S") + " 更新"
                    self._record_check(final)
                else:
                    self.last_updated_text = "部分设备未返回，保留本机结果" if partial else "未收到有效报告，请刷新"
                self._update_ui()
                return False

            GLib.idle_add(finish)

        threading.Thread(target=worker, daemon=True).start()

    def trigger_doctor_refresh(self) -> None:
        if self.is_doctor_refreshing:
            return
        self.is_doctor_refreshing = True
        if not self.is_pet_mode and self.active_tab == 1:
            self._update_ui()

        def worker():
            script = self.repo_dir / "bin" / "wnk-env.py"
            parsed = None
            try:
                if script.is_file():
                    res = subprocess.run(
                        [sys.executable, "-B", str(script), "doctor", "--config", str(self.config_path)],
                        capture_output=True,
                        text=True,
                        timeout=15,
                        stdin=subprocess.DEVNULL,
                    )
                    raw = (res.stdout or "").strip()
                    if raw and res.returncode == 0:
                        parsed = json.loads(raw)
            except Exception:
                pass

            def finish():
                self.is_doctor_refreshing = False
                valid = (isinstance(parsed, dict) and isinstance(parsed.get("summary"), dict)
                         and isinstance(parsed.get("items"), list) and parsed["items"]
                         and all(isinstance(item, dict) for item in parsed["items"])
                         and parsed["summary"].get("total") == len(parsed["items"]))
                self.doctor = parsed if valid else None
                self._update_ui()
                return False

            GLib.idle_add(finish)

        threading.Thread(target=worker, daemon=True).start()

    def install_component(self, item: dict) -> None:
        if self.installing_comp is not None:
            return
        plan = item.get("install_plan") or {}
        cmd_disp = plan.get("cmd_display") or ""
        url = plan.get("url") or ""
        if not plan.get("auto_supported"):
            if cmd_disp:
                cb = Gtk.Clipboard.get(Gdk.SELECTION_CLIPBOARD)
                cb.set_text(cmd_disp, -1)
            if url:
                try:
                    webbrowser.open(url)
                except Exception:
                    pass
                self.action_is_error = False
                self.action_notice = f"已打开 {item.get('name')} 官方页面，并复制安装命令到剪贴板"
            else:
                self.action_is_error = False
                self.action_notice = f"已复制安装命令：{cmd_disp}"
            self._update_ui()
            return

        comp = str(item.get("component") or "")
        label = str(item.get("name") or comp)
        self.installing_comp = comp
        self.action_is_error = False
        self.action_notice = f"正在通过官方源安装 {label}…"
        self._update_ui()

        def worker():
            script = self.repo_dir / "bin" / "wnk-env.py"
            ok = False
            msg = ""
            try:
                res = subprocess.run(
                    [sys.executable, "-B", str(script), "install", comp, "--config", str(self.config_path)],
                    capture_output=True,
                    text=True,
                    timeout=300,
                    stdin=subprocess.DEVNULL,
                )
                raw = (res.stdout or "").strip()
                if raw:
                    out = json.loads(raw)
                    ok = bool(out.get("ok"))
                    msg = str(out.get("message") or ("安装完成" if ok else "安装未完成"))
                else:
                    ok = res.returncode == 0
                    msg = (res.stderr or "").strip() or ("安装完成" if ok else "安装失败")
            except Exception as exc:
                ok = False
                msg = str(exc)

            def finish():
                self.installing_comp = None
                self.action_is_error = not ok
                self.action_notice = msg
                self._update_ui()
                self.trigger_doctor_refresh()
                self.trigger_refresh()
                return False

            GLib.idle_add(finish)

        threading.Thread(target=worker, daemon=True).start()

    def _release_panel(self):
        child, self._owner = self._owner, None
        if self._panel_deadline:
            GLib.source_remove(self._panel_deadline)
            self._panel_deadline = None
        if child and child.stdin:
            try:
                child.stdin.close()
            except OSError:
                pass
        if self._browser is not None:
            view, self._browser = self._browser, None
            view.stop_loading()
            view.destroy()

    def _panel_failed(self, child, message="本机面板未能载入，请返回后重试。"):
        if self.active_tab and self._owner is child:
            self._release_panel()
            self.action_notice = message
            self._message.hide()
            self._setup.show()
            self._update_ui()
        return False

    def _open_inside(self, section):
        if self.is_pet_mode or self.active_tab or self._repair_proc:
            return
        self.active_tab = 1
        self._looks_open = self._history_open = False
        self._shell.set_visible_child_name("settings")
        self._setup.hide()
        self._message.show()
        self._back.grab_focus()
        try:
            gi.require_version("WebKit2", "4.1")
            from gi.repository import WebKit2
        except (ValueError, ImportError):
            self._panel_failed(None, "未安装 WebKitGTK 4.1，当前仅显示本机组件。")
            return
        args = [sys.executable, "-B", str(self.repo_dir / "bin/wnk-ui.py"),
                "--embedded", "--config", str(self.config_path)]
        if self.preview:
            args.extend(["--state-dir", str(self.prefs_path.parent / "recovery")])
        try:
            child = self._owner = subprocess.Popen(args, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                                    stderr=subprocess.DEVNULL)
        except OSError:
            self._panel_failed(None)
            return

        def expire():
            self._panel_deadline = None
            return self._panel_failed(child)

        def watch():
            try:
                with child.stdout as stream:
                    line = stream.readline(90).rstrip(b"\r\n")
                reply = re.fullmatch(rb"WNK-EMBED/1 ([1-9][0-9]*) ([1-9][0-9]{0,4})", line)
                if reply and int(reply[1]) == child.pid and int(reply[2]) <= 65535:
                    GLib.idle_add(self._mount_panel, child, WebKit2, int(reply[2]), section)
                else:
                    GLib.idle_add(self._panel_failed, child)
            except OSError:
                GLib.idle_add(self._panel_failed, child)
            child.wait()
            GLib.idle_add(self._panel_failed, child)

        self._panel_deadline = GLib.timeout_add_seconds(18, expire)
        threading.Thread(target=watch, daemon=True).start()

    def _mount_panel(self, child, WebKit2, port, section):
        if child is not self._owner or child.poll() is not None:
            return False
        mode = "light" if self.is_light_theme else "dark"
        url = f"http://127.0.0.1:{port}/?panel=1&role={self.header_actor}&mode={mode}#{section}"

        def policy(view, decision, kind):
            if kind == WebKit2.PolicyDecisionType.RESPONSE:
                return False
            if kind == WebKit2.PolicyDecisionType.NAVIGATION_ACTION and child is self._owner:
                if decision.get_navigation_action().get_request().get_uri() == url:
                    return False
            decision.ignore()
            return True

        def loaded(view, event):
            if child is self._owner and event == WebKit2.LoadEvent.FINISHED and self._panel_deadline:
                GLib.source_remove(self._panel_deadline)
                self._panel_deadline = None

        def failed(*_):
            GLib.idle_add(self._panel_failed, child)
            return True

        try:
            context = WebKit2.WebContext.new_ephemeral()
            context.connect("download-started", lambda _, item: item.cancel())
            view = self._browser = WebKit2.WebView.new_with_context(context)
            prefs = view.get_settings()
            prefs.set_enable_developer_extras(False)
            prefs.set_allow_file_access_from_file_urls(False)
            prefs.set_javascript_can_open_windows_automatically(False)
            view.connect("decide-policy", policy)
            view.connect("permission-request", lambda _, request: (request.deny(), True)[1])
            view.connect("context-menu", lambda *_: True)
            view.connect("load-failed", failed)
            view.connect("web-process-terminated", failed)
            view.connect("load-changed", loaded)
            view.set_background_color(Gdk.RGBA(.949, .949, .929, 1) if self.is_light_theme else Gdk.RGBA(.094, .094, .094, 1))
            self._inside.pack_start(view, True, True, 0)
            self._message.hide()
            view.show()
            view.load_uri(url)
        except (GLib.Error, AttributeError, TypeError, RuntimeError):
            self._panel_failed(child)
        return False

    @staticmethod
    def _signal(host):
        if not host.get("reachable"):
            return 4
        if (host.get("presentation") or {}).get("local") == "unconfigured":
            return 0
        return 3 if not host.get("ok") else 2 if host.get("status") == "warn" else 1

    def _device_row(self, host, picked):
        value = self._signal(host)
        status = ("未配置", "正常", "留意", "故障", "离线")[value]
        access = "本机" if host.get("local") else {"paired": "已配对", "changed": "待核对"}.get(host.get("access"), "只读")
        took = host.get("elapsed_ms") or 0
        delay = "—" if not host.get("reachable") else f"{took} ms" if took < 1000 else f"{took/1000:.2f} s"
        row = Gtk.Box(spacing=9)
        row.set_size_request(324, 39)
        row.get_style_context().add_class("tide-fault-row" if picked and value == 3 else "tide-selected" if picked else "tide-row-tile")
        # Do not depend on a particular desktop theme shipping laptop icons.
        canvas = cairo.ImageSurface(cairo.FORMAT_ARGB32, 14, 14)
        ctx = cairo.Context(canvas)
        ctx.set_source_rgb(*((.97, .44, .44) if value == 3 else (.95, .63, .08) if value == 2 else
                             (.165, .682, .357) if value == 1 else (.66, .64, .61)))
        ctx.set_line_width(1)
        ctx.set_line_join(cairo.LINE_JOIN_ROUND)
        if host.get("platform") == "linux":
            for y in (1.5, 8.5):
                ctx.rectangle(.5, y, 13, 4)
                ctx.move_to(2, y+2)
                ctx.line_to(4, y+2)
        elif host.get("local"):
            ctx.rectangle(.5, 1.5, 13, 9)
            ctx.move_to(7, 10.5)
            ctx.line_to(7, 12.5)
            ctx.move_to(4, 12.5)
            ctx.line_to(10, 12.5)
        else:
            ctx.rectangle(1.5, 1.5, 11, 9)
            ctx.move_to(1.5, 10.5)
            ctx.line_to(.5, 12.5)
            ctx.line_to(13.5, 12.5)
            ctx.line_to(12.5, 10.5)
        ctx.stroke()

        device = Gtk.Image.new_from_pixbuf(self._pixels(canvas))
        device.set_margin_start(10)
        row.pack_start(device, False, False, 0)
        name = Gtk.Label(label=host["name"], xalign=0.)
        name.set_ellipsize(Pango.EllipsizeMode.END)
        name.set_max_width_chars(12)
        name.get_style_context().add_class("tide-ink" if picked else "tide-note")
        row.pack_start(name, False, False, 0)
        badge = Gtk.Label(label=access)
        badge.set_valign(Gtk.Align.CENTER)
        badge.get_style_context().add_class("tide-role-pill")
        row.pack_start(badge, False, False, 0)
        signal = Gtk.Label(label=status)
        signal.set_valign(Gtk.Align.CENTER)
        signal.set_margin_end(10)
        signal.get_style_context().add_class("tide-state-pill")
        signal.get_style_context().add_class(
            "tide-state-alert" if value == 3 else "tide-state-warn" if value == 2 else
            "tide-state-ok" if value == 1 else "tide-state-muted"
        )
        row.pack_end(signal, False, False, 0)
        time_label = Gtk.Label(label=delay, xalign=1.)
        time_label.get_style_context().add_class("tide-low")
        row.pack_end(time_label, False, False, 8)
        title = f"{host['name']} · {access} · {status}"
        return self._key(title, 324, 43, lambda _: self._choose(host["id"]), row)

    def _sync_tide(self):
        if self.active_tab:
            if self._setup.get_visible():
                for old in self._body_box.get_children():
                    old.destroy()
                self._populate_setup_tab(self._body_box)
                self._body_box.show_all()
            return
        report = self.report or {}
        hosts = report.get("hosts", [])
        summary = report.get("summary", {})
        complete = bool(hosts and not report.get("partial"))
        passed = max(0, summary.get("ok", 0) - summary.get("warnings", 0))
        alert = complete and passed < len(hosts)
        current = next((h for h in hosts if h["id"] == self._selected), hosts[0] if hosts else None)
        busy = self._repair_proc is not None
        ready = self._repair_phase == "ready"
        can_repair = any(self._eligible(h) for h in hosts)
        tint = (0x417cdd, 0xf2efe9, 0x2aae5b, 0xea6b17, 0x7a9dff)[self.header_actor]
        sc_shell = self._shell.get_style_context()
        for i in range(len(ACTORS)):
            sc_shell.remove_class(f"sea-{i}")
        sc_shell.add_class(f"sea-{self.header_actor}")
        (sc_shell.add_class if self.is_light_theme else sc_shell.remove_class)("cindy-light")
        self._avatar_key.set_tooltip_text(ACTORS[self.header_actor] + " · 外观")
        if self._brand_dot_img is not None:
            dot_rgb = (0.851, 0.122, 0.216) if alert else (0.918, 0.420, 0.090) if self.current_mood() == "warn" else (0.165, 0.682, 0.357)
            dot_s = cairo.ImageSurface(cairo.FORMAT_ARGB32, 6, 6)
            dc = cairo.Context(dot_s)
            dc.arc(3, 3, 2.3, 0, math.tau)
            dc.set_source_rgb(*dot_rgb)
            dc.fill()
            self._brand_dot_img.set_from_pixbuf(self._pixels(dot_s))
        self._card_sub.set_text(f"{len(hosts)} 台已登记 · {self.last_updated_text}" if complete else
                                f"{len(hosts)} 台已返回" if hosts else "正在读取本机状态…" if self.is_refreshing else "请重新连接")
        if complete and self._hero_ratio is not None:
            self._hero_ratio.set_text(f"{passed}/{len(hosts)}")
            self._hero_ratio.show()
            self._headline.set_text(f"{len(hosts)-passed} 台需处理" if alert else "全部正常")
            hs = self._headline.get_style_context()
            hs.remove_class("tide-headline")
            hs.remove_class("tide-alert")
            hs.remove_class("tide-ok")
            hs.add_class("tide-alert" if alert else "tide-ok")
        else:
            if self._hero_ratio is not None:
                self._hero_ratio.set_text("")
                self._hero_ratio.hide()
            self._headline.set_text("正在连接" if self.is_refreshing else "检查未完成")
            hs = self._headline.get_style_context()
            hs.remove_class("tide-alert")
            hs.remove_class("tide-ok")
            hs.add_class("tide-headline")
        self._coast._optic.coast(bytes(map(self._signal, hosts)), hosts.index(current) if current else -1, tint)
        self._draw_tubes_overlay(hosts, current)
        self._coast.set_tooltip_text(f"{passed} / {len(hosts)} 台检查通过 · 点选设备" if complete else "等待结果")
        self._coast.set_sensitive(bool(hosts) and not busy)
        self._dock_connect.set_sensitive(not self.is_refreshing and not busy)
        for key in (self._dock_looks, self._avatar_key, self._settings, self._add, self._header_theme_btn):
            if key is not None:
                key.set_sensitive(not busy)
        self._dock_repair.set_sensitive(can_repair)
        self._dock_repair.set_tooltip_text("预检并修复选中的设备" if can_repair else
                                            "离线、只读或需人工检查的设备不可自动修复" if alert else "当前无需修复")
        lead = not busy and not can_repair and not self.is_refreshing
        cta_bg = 0x1f1e1c if self.is_light_theme else 0xf2efe9
        bare_tint = 0x26221c if self.is_light_theme else 0xf2efe9
        self._dock_connect._optic.set(1 if lead else 2, cta_bg if lead else bare_tint)
        self._dock_repair._optic.set(1 if can_repair else 2, cta_bg if can_repair else bare_tint)
        if self._repair_muted_bg is not None:
            self._repair_muted_bg.set_visible(not can_repair)

        if self._prior_report is not self.report or len(self._devices.get_children()) != len(hosts):
            self._prior_report = self.report
            for old in self._devices.get_children():
                old.destroy()
            for host in hosts:
                self._devices.pack_start(self._device_row(host, current is host), False, False, 0)
            self._devices.show_all()
        if current:
            os_name = {"windows": "Windows", "win32": "Windows", "darwin": "Mac", "linux": "Linux"}.get(
                current.get("platform"), "设备")
            self._system.set_text(current["name"] + " · " + os_name)
            note = ("未连接，请检查设备状态" if not current.get("reachable") else
                    "请在设置中完成本机配置" if self._signal(current) == 0 else
                    "检查通过，无需修复" if self._signal(current) == 1 else current.get("note") or "需要本机检查")
        else:
            self._system.set_text("本机")
            note = "正在连接设备…" if self.is_refreshing else "检查未完成，请重新连接"
        if not complete and not self.is_refreshing:
            note = self.last_updated_text
        self._dock_note.set_text(self._result or self.action_notice or self.pet_bubble or note)
        self._dock_note.set_tooltip_text(self._dock_note.get_text())
        color = self._dock_note.get_style_context()
        (color.add_class if current and not current.get("ok") else color.remove_class)("tide-alert")
        self._graph.set_visible(self._history_open)
        if self._history_open:
            self._draw_checks()
        if self._looks_open:
            pick_sel = 0xdedbd4 if self.is_light_theme else 0x353432
            for i, key in enumerate(self._looks.get_children()):
                key._optic.set(3 if i == self.header_actor else 2, pick_sel if i == self.header_actor else bare_tint)
        detail = bool(busy or self._history_open or self._looks_open)
        self._device_view.set_visible(not detail)
        self._detail.set_visible(detail)
        self._caption.set_text("确认修复" if ready else "修复设备" if busy else "外观" if self._looks_open else "最近检查")
        self._looks.set_visible(self._looks_open)
        self._theme_btn.set_visible(self._looks_open)
        self._return.set_visible(not busy)
        self._impact.set_visible(busy)
        self._impact.set_text(self._result if busy else "")
        self._log.set_visible(self._history_open)
        self._dock_confirm.set_visible(ready)
        self._dock_cancel.set_visible(busy and self._repair_phase != "sent")
        if self._history_open:
            for old in self._past.get_children():
                old.destroy()
            for i, (ok,total,ms) in enumerate(self._readings):
                title = f"前 {i} 次" if i else "本次检查"
                row = Gtk.Label(label=f"{title}    {ok} / {total} 台通过    ·    {ms} ms", xalign=0)
                row.get_style_context().add_class("tide-note")
                self._past.add(row)
            self._past.show_all()

    def _update_ui(self) -> None:
        mood = self.current_mood()
        badge = self.compact_badge_text()
        if self._indicator is not None:
            try:
                self._indicator.set_label(f" {badge}", "")
            except Exception:
                pass

        if self.is_pet_mode:
            if self._bubble_lbl is not None:
                sc_b = self._bubble_lbl.get_style_context()
                (sc_b.add_class if self.is_light_theme else sc_b.remove_class)("cindy-light")
                if self.pet_bubble:
                    self._bubble_lbl.set_text(self.pet_bubble)
                    self._bubble_lbl.show()
                else:
                    self._bubble_lbl.hide()
            if self._pill_btn is not None:
                self._pill_btn.set_label(badge)
            if self._island_pill is not None:
                sc = self._island_pill.get_style_context()
                (sc.add_class if self.is_light_theme else sc.remove_class)("cindy-light")
                sc.remove_class("wnk-pill-warn")
                sc.remove_class("wnk-pill-alert")
                if mood == "warn":
                    sc.add_class("wnk-pill-warn")
                elif mood == "alert":
                    sc.add_class("wnk-pill-alert")
            if self._island_paws is not None:
                self._island_paws.show()
            self._draw_island_decor(mood)
            self._refresh_mascot_image()
            return

        self._refresh_mascot_image()

        self._sync_tide()

    def _make_chip(self, text: str, kind: str) -> Gtk.Label:
        lbl = Gtk.Label(label=text)
        lbl.set_ellipsize(Pango.EllipsizeMode.END)
        lbl.set_max_width_chars(17)
        lbl.set_tooltip_text(text)
        lbl.get_style_context().add_class(f"wnk-chip-{kind}")
        return lbl

    def _populate_setup_tab(self, parent: Gtk.Box) -> None:
        doc_sum = (self.doctor or {}).get("summary")
        if self.action_notice:
            notice = Gtk.Label(label=self.action_notice, xalign=0)
            notice.set_line_wrap(True)
            notice.set_max_width_chars(26)
            parent.add(notice)
        options=Gtk.Box(spacing=4)
        options.add(self._key("取消置顶" if self.is_pinned else "窗口置顶", 78, 29,
                              lambda *_: (self.toggle_pin(), self._update_ui())))
        options.add(self._key("退出", 52, 29,lambda *_:Gtk.main_quit()))
        parent.pack_end(options,False,False,0)
        top_card = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        top_card.get_style_context().add_class("wnk-host-card")
        left = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        t1 = Gtk.Label(
            label=(
                ("正在检查本机组件…" if self.is_doctor_refreshing else "环境检查未完成")
                if not doc_sum
                else (
                    f"本机环境已全部就绪 ({doc_sum.get('ready')}/{doc_sum.get('total')})"
                    if doc_sum.get("all_ready")
                    else f"本机环境就绪 {doc_sum.get('ready')}/{doc_sum.get('total')}"
                )
            ),
            xalign=0.0,
        )
        t1.get_style_context().add_class("wnk-host-name")
        t2 = Gtk.Label(label="设置只保存至本机。", xalign=0.0)
        t2.get_style_context().add_class("wnk-host-meta")
        left.pack_start(t1, False, False, 0)
        left.pack_start(t2, False, False, 0)
        top_card.pack_start(left, True, True, 0)

        parent.pack_start(top_card, False, False, 0)

        items = (self.doctor or {}).get("items") or []
        if not items:
            lbl = Gtk.Label(label="正在读取组件状态…" if self.is_doctor_refreshing else "未收到环境报告，点右上方刷新重试。")
            lbl.get_style_context().add_class("wnk-sub")
            lbl.set_margin_top(16)
            parent.pack_start(lbl, False, False, 0)
            return

        for item in items:
            row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
            row.get_style_context().add_class("wnk-host-card")
            st = str(item.get("status", "missing"))
            dot = "🟢" if st == "ready" else ("🟠" if st == "warn" else ("⚪" if st == "optional" else "🔴"))
            info = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
            nm = Gtk.Label(label=f"{dot} {item.get('name', item.get('id'))}", xalign=0.0)
            nm.get_style_context().add_class("wnk-host-name")
            det = Gtk.Label(label=str(item.get("detail", "")), xalign=0.0)
            det.set_line_wrap(True)
            det.set_line_wrap_mode(Pango.WrapMode.WORD_CHAR)
            nm.set_ellipsize(Pango.EllipsizeMode.END)
            det.set_max_width_chars(18)
            det.get_style_context().add_class("wnk-host-meta")
            info.pack_start(nm, False, False, 0)
            info.pack_start(det, False, False, 0)
            row.pack_start(info, True, True, 0)

            item_id = item.get("id")
            plan = item.get("install_plan") or {}
            if item_id == "vps_nodes":
                row.pack_end(Gtk.Label(label="已就绪" if item.get("ready") else "待配置"), False, False, 0)
            elif item_id == "verify_gate":
                b = self._key("重新检测",76,28,lambda *_: None)
                b.set_valign(Gtk.Align.CENTER)
                b.connect("clicked", lambda *_: (self.trigger_refresh(), self.trigger_doctor_refresh()))
                row.pack_end(b, False, False, 0)
            elif item.get("ready"):
                chip = self._make_chip("已就绪", "ok")
                chip.set_valign(Gtk.Align.CENTER)
                row.pack_end(chip, False, False, 0)
            elif plan:
                busy = self.installing_comp == item.get("component")
                lbl = "安装中…" if busy else ("一键安装" if plan.get("auto_supported") else ("官方下载" if plan.get("url") else "复制命令"))
                b = self._key(lbl,76,28,lambda *_: None,material=1)
                b.set_sensitive(self.installing_comp is None)
                b.set_valign(Gtk.Align.CENTER)
                b.connect("clicked", lambda *_args, it=item: self.install_component(it))
                row.pack_end(b, False, False, 0)
            else:
                chip = self._make_chip("可选" if st == "optional" else "待配置", "muted" if st == "optional" else "warn")
                chip.set_valign(Gtk.Align.CENTER)
                row.pack_end(chip, False, False, 0)

            parent.pack_start(row, False, False, 0)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Native Linux GTK3+Cairo desktop pet widget for workstation-net-kit.")
    ap.add_argument("--config", default=os.environ.get("WNK_CONFIG") or str(DEFAULT_CONFIG))
    ap.add_argument("--repo", default=os.environ.get("WNK_REPO_DIR") or str(REPO_ROOT))
    ap.add_argument("--lock", default=str(DEFAULT_LOCK))
    ap.add_argument("--side-by-side", action="store_true", help="Use this installation's own profile; no autostart")
    args = ap.parse_args(argv)

    prefs = DEFAULT_PREFS
    if args.side_by_side:
        args.repo = str(REPO_ROOT)
        folder = REPO_ROOT / "app" / "Profile"
        folder.parent.mkdir(mode=0o700, exist_ok=True)
        folder.mkdir(mode=0o700, exist_ok=True)
        args.config = str(folder / "machine.json")
        os.environ["WNK_FLEET"] = str(folder / "fleet.json")
        os.environ["WNK_CONFIG"] = args.config
        os.environ["WNK_REPO_DIR"] = args.repo
        args.lock = str(folder / "window.lock")
        prefs = folder / "preferences.json"

    lock_fp = acquire_single_instance(Path(args.lock).expanduser())
    if lock_fp is None:
        print("[ward_widget] Already running (single-instance lock held).")
        return 0

    provider = Gtk.CssProvider()
    provider.load_from_data(CSS)
    Gtk.StyleContext.add_provider_for_screen(
        Gdk.Screen.get_default(), provider, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION
    )

    GLib.unix_signal_add(GLib.PRIORITY_DEFAULT, signal.SIGINT, Gtk.main_quit)
    GLib.unix_signal_add(GLib.PRIORITY_DEFAULT, signal.SIGTERM, Gtk.main_quit)

    win = LinuxWardWindow(
        repo_dir=Path(args.repo).expanduser().resolve(),
        config_path=Path(args.config).expanduser(),
        prefs_path=prefs, preview=args.side_by_side,
    )
    win.show_all()
    try:
        Gtk.main()
    finally:
        win._release_panel()
        try:
            lock_fp.close()
        except Exception:
            pass
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
