"""Run only with an isolated Xvfb display, synthetic bin/ children and fresh HOME."""
import os
import resource
import runpy
import sys
import time
from pathlib import Path

root = Path.cwd()
assert (root / "fixture-only").is_file() and Path.home() == root / "home"
assert os.environ["DISPLAY"].startswith(":")
ward = runpy.run_path(sys.argv[1], run_name="ward_smoke")
Gtk, GLib, Gdk = (ward[k] for k in ("Gtk", "GLib", "Gdk"))
css = Gtk.CssProvider()
css.load_from_data(ward["CSS"])
Gtk.StyleContext.add_provider_for_screen(Gdk.Screen.get_default(), css, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)
win = ward["LinuxWardWindow"](root, root / "fixture.json", root / "prefs.json")
assert win.poses is not None and ward["pose_sheet"](root / "missing") is None
win.show_all()
seen = []
errors = []
start = time.monotonic()
inside = {}
windows = lambda: [w for w in Gtk.Window.list_toplevels() if w.get_visible() and isinstance(w, type(win))]


def inspect_panel(view, result):
    try:
        inside["result"] = view.evaluate_javascript_finish(result).to_string()
    except GLib.Error as exc:
        inside["result"] = str(exc)


def check_panel(section):
    if win._setup.get_visible():
        assert os.environ.get("WNK_REQUIRE_INSIDE") != "1", win.action_notice
        assert win._body_box.get_children()
        return True
    if win._panel_deadline or not (root / "overview-read").exists():
        return False
    assert win.active_tab and windows() == [win]
    view = win._browser
    assert view and view.is_ephemeral() and view.get_toplevel() is win, "settings must be private and inside"
    assert view.get_uri().endswith("#"+section) and win._shell.get_visible_child_name() == "settings"
    if not inside.get("started"):
        inside["started"] = time.monotonic()
        return False
    if time.monotonic() - inside["started"] < .5:
        return False
    if not inside.get("checking"):
        capture("settings" if section == "overview" else "devices")
        script = """(()=>{
          const root=document.documentElement, id=k=>document.getElementById(k);
          if(root.dataset.panel!=='inside'||root.dataset.screen!=='SECTION'||!id('looks').hidden) return 'entry';
          if(document.querySelectorAll('.hud-row').length<6||document.body.scrollWidth>innerWidth+1) return 'readings';
          const url=location.href;
          for(const k of ['inspect','setup','fleet','overview']){
            document.querySelector('[data-view='+k+']').click();
            if(id('view-'+k).hidden||root.dataset.screen!==k||location.href!==url) return k;
          }
          return 'ok';
        })()""".replace("SECTION", section)
        inside["checking"] = True
        view.evaluate_javascript(script, -1, None, None, None, inspect_panel)
    if "result" not in inside:
        return False
    assert inside["result"] == "ok", inside
    inside.clear()
    return True


def capture(name):
    w, h = win.get_size()
    assert 0 < w <= 1200 and 0 < h <= 1000
    pix = Gdk.pixbuf_get_from_window(win.get_window(), 0, 0, w, h)
    assert pix is not None and (pix.get_width(), pix.get_height()) == (w, h), f"{name} clipped"
    if name in ("direct", "repaired"):
        raw = pix.get_pixels()
        start = pix.get_rowstride()*80 + 28*pix.get_n_channels()
        assert min(raw[start:start+3]) > 22, "the tray lost its background"
    pix.savev(str(root / (name + ".png")), "png", [], [])


def tick():
    try:
        assert time.monotonic() - start < 55, f"GTK timeout: {seen}; {win.get_size()} vs {win.get_size_request()}"
        # show_all() asks the compositor to resize, it doesn't synchronously
        # deliver the new allocation. Keep the original size bounds below.
        if seen and seen[-1] in ("card", "connect", "check", "commit", "setup") and not win.is_pet_mode:
            if tuple(win.get_size()) != tuple(win.get_size_request()):
                return True
            if win._coast._optic.timer is not None or win._dock_repair._optic.timer is not None:
                return True
        if win.report and win.report.get("partial") and not seen:
            assert win.is_refreshing and "待返回" in win.compact_badge_text()
            assert not win._refresh_button.get_sensitive()
            assert win.current_mood() != "happy"
            seen.append("local")
            (root / "painted").touch()
        elif not win.is_refreshing and not win.is_doctor_refreshing:
            assert seen, "missing local result"
            if len(seen) == 1:
                assert len(win.report["hosts"]) == 2 and win._refresh_button.get_sensitive()
                assert "离线" in win.compact_badge_text()
                capture("pet")
                win._aim(3, -4)
                win._on_anim_tick()
                assert 0 < win._gaze[0] <= 4 and -4 <= win._gaze[1] < 0
                base=ward["render_mascot_pixbuf"](118,"happy",0,False,False,(0,0),win.poses)
                turned=ward["render_mascot_pixbuf"](118,"happy",0,False,False,(4,-4),win.poses)
                assert base.get_pixels() != turned.get_pixels()
                turned.savev(str(root / "gaze.png"), "png", [], [])
                assert win._on_pet_key(None, type("Key", (), {"keyval": Gdk.KEY_Return})())
                seen.append("card")
            elif len(seen) == 2:
                assert not win.is_pet_mode
                assert tuple(win.get_size()) == (356, 530), 'wrong optical tray dimensions'
                capture("card")
                if os.environ.get("WNK_REQUIRE_3D"):
                    assert win.surface and win._coast._optic.pixels, "missing optical controls"
                assert win._coast.get_tooltip_text().startswith("1 / 2"), "wrong share"
                assert not win._dock_repair.get_sensitive(), "offline action"
                chosen = set()
                for actor in (0,2,3,4,1):
                    win._dock_looks.clicked()
                    assert win._looks.get_visible() and len(win._looks.get_children()) == 5
                    win._looks.get_children()[actor].clicked()
                    assert not win._looks.get_visible() and win.header_actor == actor
                    chosen.add(bytes(win._header_img.get_pixbuf().get_pixels()))
                assert len(chosen) == 5
                win.header_actor = 4
                win._load_prefs()
                assert win.header_actor == 1
                win._devices.get_children()[1].clicked()
                assert "连接" in win._dock_note.get_text()
                win._trace.clicked()
                assert win._history_open
                win._return.clicked()
                assert win._on_pet_key(None, type("Key", (), {"keyval": Gdk.KEY_Return})())
                assert win.is_petted
                win._reset_pet()
                (root / "fault").touch()
                (root / "four").touch()
                win._dock_connect.clicked()
                seen.append("connect")
            elif seen[-1] == "connect":
                assert len(win.report["hosts"]) == 4 and win._dock_repair.get_sensitive()
                assert win._coast.get_tooltip_text().startswith("3 / 4")
                capture("direct")
                win._dock_repair.clicked()
                seen.append("check")
            elif seen[-1] == "check" and win._dock_confirm.get_visible():
                assert "笔记本" in win._dock_note.get_text()
                capture("confirm")
                win._dock_cancel.clicked()
                seen.append("cancel")
            elif seen[-1] == "cancel" and (root / "cancelled").exists():
                assert not (root / "repaired").exists()
                win._devices.get_children()[1].clicked()
                win._dock_repair.clicked()
                seen.append("second")
            elif seen[-1] == "second" and win._dock_confirm.get_visible():
                win._dock_confirm.clicked()
                win._dock_confirm.clicked()
                seen.append("commit")
            elif seen[-1] == "commit" and win.report["summary"]["ok"] == 4:
                assert (root / "repaired").exists() and "笔记本" in win._dock_note.get_text()
                assert not (root / "open-looks").exists() and not (root / "open-fleet").exists()
                capture("repaired")
                win._settings.clicked()
                seen.append("setup")
            elif seen[-1] == "setup":
                if not check_panel("overview"):
                    return True
                owner, selected = win._owner, win._selected
                win._back.clicked()
                assert not win.active_tab and win._browser is None and win._selected == selected
                inside["closing"] = owner
                seen.append("return")
            elif seen[-1] == "return":
                if inside["closing"] and not (root / ("closed-"+str(inside["closing"].pid))).exists():
                    return True
                win._add.clicked()
                seen.append("devices")
            elif seen[-1] == "devices":
                if not check_panel("fleet"):
                    return True
                inside["closing"] = win._owner
                old_id = win._poll_id
                win.hide()
                assert win.poll_seconds() == 120 and win._poll_id != old_id
                assert win._anim_id is None
                assert win._gaze == (0,0)
                seen.append("hidden")
            elif seen[-1] == "hidden":
                if inside["closing"] and not (root / ("closed-"+str(inside["closing"].pid))).exists():
                    return True
                assert not win.active_tab and win._owner is None and win._browser is None
                win.show()
                assert win.poll_seconds() == 30
                assert not win.is_refreshing, "duplicate read on fresh resume"
                settings = win.get_settings()
                settings.set_property("gtk-enable-animations", False)
                assert win._anim_id is None
                settings.set_property("gtk-enable-animations", True)
                assert win._anim_id is not None
                if (root / "embedded").exists():
                    win._settings.clicked()
                    inside["closing"] = win._owner
                    win._back.clicked()
                    seen.append("rapid")
                else:
                    seen.append("fallback")
            elif seen[-1] == "rapid":
                if not (root / ("closed-"+str(inside["closing"].pid))).exists():
                    return True
                (root / "bad-handshake").touch()
                win._settings.clicked()
                seen.append("fallback")
            elif seen[-1] == "fallback":
                if (root / "bad-handshake").exists():
                    if not win._setup.get_visible():
                        return True
                    assert win._owner is None and win._browser is None, "accepted unverified panel"
                    win._back.clicked()
                win.toggle_mode()
                assert win.is_pet_mode
                (root / "fail-read").touch()
                win.trigger_refresh()
                win.trigger_doctor_refresh()
                seen.append("no-report")
            elif seen[-1] == "no-report":
                assert win.compact_badge_text() == "检查未完成"
                assert win.doctor is None, "stale environment check"
                win.destroy()
                return False
    except Exception as error:
        errors.append(error)
        Gtk.main_quit()
        return False
    return True


if "--idle" in sys.argv:
    (root / "painted").touch()
    def measure():
        first, cpu = time.monotonic(), time.process_time()

        def stop():
            elapsed, used = time.monotonic() - first, time.process_time() - cpu
            rss = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
            print(f"GTK elapsed={elapsed:.2f}s cpu={used:.3f}s one_core={used*100/elapsed:.3f}% peak={rss}KB")
            win.destroy()
            return False

        GLib.timeout_add(300000, stop)
        return False

    GLib.timeout_add(3000, measure)
    Gtk.main()
else:
    GLib.timeout_add(100, tick)
    Gtk.main()
    if errors:
        raise errors[0]
    assert seen[-1] == "no-report" and "commit" in seen
    print("PASS GTK: partial/final, tap, dock art, inline looks, four peers, cancel, repair, in-window settings, back, hide/resume")
