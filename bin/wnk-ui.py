#!/usr/bin/env python3
"""wnk-ui.py — Compact loopback anime mini-widget server for workstation-net-kit (stdlib only).

Binds STRICTLY to 127.0.0.1 (works 100% offline with zero external CDN requests).
Features:
  - Cross-platform single-instance lock (flock on POSIX / msvcrt on Windows):
    prevents launching duplicate widget processes; reuses the live instance URL.
  - Compact standalone window launch (`--app`) via Chromium/Edge/Brave `--app=` mode
    with graceful fallback to default browser (`--open`).
  - Local setup and device recovery require a session. Do not forward secrets,
    private service output or recovery snapshots to the browser.

Usage:
  wnk-ui.py [--port 8788] [--config FILE] [--state-dir DIR] [--open] [--app]
"""
from __future__ import annotations

import argparse
import copy
import hashlib
import importlib.util
import json
import math
import os
import platform
import secrets
import shutil
import socket
import subprocess
import sys
import threading
import time
import urllib.parse
import urllib.request
import webbrowser
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from socketserver import TCPServer

HERE = Path(__file__).resolve().parent
REPO_ROOT = HERE.parent
UI_DIR = REPO_ROOT / "ui"
DEFAULT_CONFIG = os.path.join(os.path.expanduser("~"), ".config", "workstation-net-kit", "machine.json")
DEFAULT_CACHE = os.path.join(os.path.expanduser("~"), ".cache", "workstation-net-kit")
DEFAULT_STATE = os.path.join(DEFAULT_CACHE, "net-fuse")

STATIC_ALLOWLIST: dict[str, tuple[str, str]] = {
    "/": ("index.html", "text/html; charset=utf-8"),
    "/index.html": ("index.html", "text/html; charset=utf-8"),
    "/style.css": ("style.css", "text/css; charset=utf-8"),
    "/app.js": ("app.js", "application/javascript; charset=utf-8"),
    "/ward.svg": ("ward.svg", "image/svg+xml"),
    "/coast.webp": ("coast.webp", "image/webp"),
    "/ward-state.js": ("ward-state.js", "application/javascript; charset=utf-8"),
    "/ward-text.js": ("ward-text.js", "application/javascript; charset=utf-8"),
    "/ward-evidence.js": ("ward-evidence.js", "application/javascript; charset=utf-8"),
    "/ward-motion.css": ("ward-motion.css", "text/css; charset=utf-8"),
    "/ward-fleet.css": ("ward-fleet.css", "text/css; charset=utf-8"),
    "/ward-inside.css": ("ward-inside.css", "text/css; charset=utf-8"),
    "/ward-agent.css": ("ward-agent.css", "text/css; charset=utf-8"),
    "/ward-fleet.js": ("ward-fleet.js", "application/javascript; charset=utf-8"),
    "/ward-agent.js": ("ward-agent.js", "application/javascript; charset=utf-8"),
    "/ward-pilot.js": ("ward-pilot.js", "application/javascript; charset=utf-8"),
    "/rowan.k2d": ("rowan.k2d", "application/octet-stream"),
    "/rowan-pin.webp": ("rowan-pin.webp", "image/webp"),
    "/ward-actions.png": ("ward-actions.png", "image/png"),
    "/ward-clips.js": ("ward-clips.js", "application/javascript; charset=utf-8"),
    "/ward-motion.js": ("ward-motion.js", "application/javascript; charset=utf-8"),
    "/ward-mesh.js": ("ward-mesh.js", "application/javascript; charset=utf-8"),
    "/ward-paint.js": ("ward-paint.js", "application/javascript; charset=utf-8"),
    "/ward-scene.js": ("ward-scene.js", "application/javascript; charset=utf-8"),
    "/ward-controls.js": ("ward-controls.js", "application/javascript; charset=utf-8"),
}


def _load_sibling(name: str, filename: str):
    if name in sys.modules:
        return sys.modules[name]
    spec = importlib.util.spec_from_file_location(name, HERE / filename)
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


def _sanitize_cfg(cfg: dict) -> dict:
    clean = copy.deepcopy(cfg)
    proxy = clean.get("proxy")
    if isinstance(proxy, dict):
        if proxy.get("controller_secret"):
            proxy["controller_secret"] = "***REDACTED***"
        # Never expose local private node or overlay paths/contents to browser preview
        proxy.pop("nodes_file", None)
        proxy.pop("overlay_file", None)
    return clean


def _probe_existing_health(url: str, timeout: float = 1.5) -> bool:
    parsed = urllib.parse.urlsplit(url)
    if parsed.scheme != "http" or parsed.hostname not in ("127.0.0.1", "localhost"):
        return False
    health_url = f"http://127.0.0.1:{parsed.port}/api/health"
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    try:
        with opener.open(health_url, timeout=timeout) as resp:
            data = json.loads(resp.read().decode("utf-8", errors="replace"))
            return bool(resp.status == 200 and data.get("ok") and data.get("service") == "wnk-ui")
    except Exception:
        return False


def profile_id(config_path, state_dir, fleet_path):
    paths = [os.path.normcase(str(Path(p).expanduser().resolve())) for p in (config_path, state_dir, fleet_path)]
    return hashlib.sha256(json.dumps(paths).encode()).hexdigest()


class LoopbackServer(ThreadingHTTPServer):
    def __init__(self, port, handler):
        super().__init__(("127.0.0.1", port), handler)

    def server_bind(self):
        # HTTPServer's reverse lookup may block for tens of seconds offline.
        # The only permitted address already gives us the exact name to use.
        TCPServer.server_bind(self)
        self.server_name, self.server_port = self.server_address


class SingleInstanceLock:
    """Cross-platform non-blocking file lock + instance metadata registry."""

    def __init__(self, lock_dir: Path) -> None:
        self.lock_dir = Path(lock_dir).expanduser()
        self.lock_file = self.lock_dir / "ui-instance.lock"
        self.meta_file = self.lock_dir / "ui-instance.json"
        self._fh = None
        self.locked = False

    def acquire(self) -> tuple[bool, dict | None]:
        self.lock_dir.mkdir(parents=True, exist_ok=True)
        fh = open(self.lock_file, "a+b")
        try:
            if os.name == "nt":
                import msvcrt
                fh.seek(0)
                if fh.read(1) == b"":
                    fh.write(b"0")
                    fh.flush()
                fh.seek(0)
                msvcrt.locking(fh.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.flock(fh.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
            self._fh = fh
            self.locked = True
            return True, None
        except OSError:
            fh.close()
            existing = self.read_existing()
            return False, existing

    def read_existing(self) -> dict | None:
        if not self.meta_file.is_file():
            return None
        try:
            info = json.loads(self.meta_file.read_text(encoding="utf-8-sig"))
        except (OSError, ValueError):
            return None
        if isinstance(info, dict) and isinstance(info.get("url"), str):
            info["alive"] = _probe_existing_health(info["url"])
            return info
        return None

    def write_metadata(self, port: int, url: str, profile: str = "") -> None:
        if not self.locked:
            return
        payload = {
            "pid": os.getpid(),
            "port": int(port),
            "url": url,
            "profile": profile,
            "started_at": int(time.time()),
        }
        tmp = self.lock_dir / f"ui-instance.{os.getpid()}.tmp"
        tmp.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
        os.replace(tmp, self.meta_file)

    def release(self) -> None:
        if self.locked:
            try:
                if self.meta_file.is_file():
                    self.meta_file.unlink()
            except OSError:
                pass
        if self._fh is not None:
            try:
                if os.name == "nt":
                    import msvcrt
                    self._fh.seek(0)
                    msvcrt.locking(self._fh.fileno(), msvcrt.LK_UNLCK, 1)
                else:
                    import fcntl
                    fcntl.flock(self._fh.fileno(), fcntl.LOCK_UN)
            except OSError:
                pass
            try:
                self._fh.close()
            except OSError:
                pass
            self._fh = None
        self.locked = False


def _find_app_browser() -> str | None:
    """Locate a Chromium-family browser supporting compact frameless `--app=` windows."""
    if sys.platform == "darwin":
        cands = [
            "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
            "/Applications/Brave Browser.app/Contents/MacOS/Brave Browser",
            "/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge",
            "/Applications/Chromium.app/Contents/MacOS/Chromium",
        ]
        for p in cands:
            if os.path.isfile(p) and os.access(p, os.X_OK):
                return p
        return None
    if os.name == "nt":
        roots = [
            os.environ.get("PROGRAMFILES", ""),
            os.environ.get("PROGRAMFILES(X86)", ""),
            os.environ.get("LOCALAPPDATA", ""),
        ]
        rels = [
            r"Google\Chrome\Application\chrome.exe",
            r"Microsoft\Edge\Application\msedge.exe",
            r"BraveSoftware\Brave-Browser\Application\brave.exe",
        ]
        for r in roots:
            if not r:
                continue
            for rel in rels:
                p = os.path.join(r, rel)
                if os.path.isfile(p):
                    return p
        return None
    for name in ("google-chrome", "chromium", "chromium-browser", "brave-browser", "microsoft-edge"):
        found = shutil.which(name)
        if found:
            return found
    return None


def open_widget_window(url: str, prefer_app: bool = False) -> str:
    """Open the widget either in compact `--app=` window mode or default browser."""
    if prefer_app:
        browser = _find_app_browser()
        if browser:
            try:
                kw: dict = {
                    "stdin": subprocess.DEVNULL,
                    "stdout": subprocess.DEVNULL,
                    "stderr": subprocess.DEVNULL,
                }
                if os.name == "nt":
                    kw["creationflags"] = 0x00000008 | 0x00000200  # DETACHED_PROCESS | CREATE_NEW_PROCESS_GROUP
                else:
                    kw["start_new_session"] = True
                subprocess.Popen([browser, f"--app={url}", "--window-size=420,660"], **kw)
                return "app-window"
            except OSError:
                pass
    webbrowser.open(url)
    return "browser-tab"


def read_fuse_summary(state_dir: str) -> dict:
    """Read only public recovery state, never exception text or confirmation data."""
    state_f = Path(state_dir).expanduser() / "fuse.json"
    base = {"remaining_sec": 0, "reason": None, "errors": []}
    damaged = {**base, "status": "corrupted"}
    try:
        st = json.loads(state_f.read_text(encoding="utf-8-sig"))
    except FileNotFoundError:
        return {**base, "status": "idle"}
    except (OSError, ValueError):
        return damaged
    if not isinstance(st, dict) or st.get("status") not in ("idle", "armed", "confirmed", "rolled_back", "rollback_failed"):
        return damaged
    base["status"] = st["status"]
    if st["status"] == "armed":
        deadline = st.get("deadline")
        if type(deadline) not in (float, int) or not 0 < deadline < 253402300800:
            return damaged
        base["remaining_sec"] = max(0, math.ceil(deadline - time.time()))
    duration = st.get("fuse_secs")
    if type(duration) in (float, int) and 0 < duration < 253402300800:
        base["fuse_secs"] = duration
    return base


def _config_revision(path: Path) -> str:
    info = path.stat()
    stamp = (info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns, info.st_ctime_ns)
    return hashlib.sha256(repr(stamp).encode()).hexdigest()


def read_peers_summary(cfg: dict) -> dict:
    mesh = cfg.get("mesh") or {}
    if not mesh.get("enabled"):
        return {"enabled": False, "count": 0, "peers": []}
    pf = os.path.expanduser(str(mesh.get("peers_file") or "~/.config/workstation-net-kit/peers.conf"))
    if not os.path.isfile(pf):
        return {"enabled": True, "count": 0, "peers": [], "missing_file": pf}
    mesh_mod = _load_sibling("wnk_mesh", "wnk-mesh.py")
    try:
        peers = mesh_mod.parse_peers(Path(pf).read_text(encoding="utf-8-sig"))
    except (OSError, ValueError) as exc:
        return {"enabled": True, "count": 0, "peers": [], "error": str(exc)}
    return {
        "enabled": True,
        "count": len(peers),
        "peers": [
            {"name": p.name, "lan_ip": p.lan_ip, "ts_ip": p.ts_ip, "port": p.port, "shell": p.shell}
            for p in peers
        ],
    }


presentation = _load_sibling("wnk_presentation", "wnk-presentation.py")


def build_status_payload(config_path: str, state_dir: str, live: bool = False) -> dict:
    cfg_p = Path(config_path).expanduser()
    if not cfg_p.is_file():
        payload = {
            "configured": False,
            "config_path": str(cfg_p),
            "platform": platform.system().lower(),
            "host": socket.gethostname(),
            "timestamp": int(time.time()),
            "fuse": read_fuse_summary(state_dir),
            "mesh": {"enabled": False, "count": 0, "peers": []},
            "report": None,
        }
        payload["presentation"] = presentation.build_presentation(payload)
        return payload
    revision = _config_revision(cfg_p)
    cfg = json.loads(cfg_p.read_text(encoding="utf-8-sig"))
    verify_mod = _load_sibling("wnk_verify", "wnk-verify.py")
    report = verify_mod.run_verify(cfg, offline=not live, live=live)
    if revision != _config_revision(cfg_p):
        raise ValueError("settings changed during check")
    payload = {
        "config_revision": revision,
        "configured": True,
        "config_path": str(cfg_p),
        "platform": platform.system().lower(),
        "host": socket.gethostname(),
        "timestamp": int(time.time()),
        "machine_config": _sanitize_cfg(cfg),
        "fuse": read_fuse_summary(state_dir),
        "mesh": read_peers_summary(cfg),
        "report": report,
    }
    payload["presentation"] = presentation.build_presentation(payload)
    return payload


def build_preview_payload(config_path: str, target: str) -> dict:
    cfg_p = Path(config_path).expanduser()
    if cfg_p.is_file():
        cfg = json.loads(cfg_p.read_text(encoding="utf-8-sig"))
        source = str(cfg_p)
    else:
        cfg = json.loads((REPO_ROOT / "templates/machine.example.json").read_text(encoding="utf-8-sig"))
        source = "templates/machine.example.json (example)"

    safe_cfg = _sanitize_cfg(cfg)
    render_mod = _load_sibling("wnk_render", "wnk-render.py")
    apply_mod = _load_sibling("wnk_safe_apply", "wnk-safe-apply.py")

    if target == "mihomo":
        content = render_mod.render_mihomo_yaml(safe_cfg)
        filename = "mihomo-config.yaml"
    elif target == "proxybridge":
        content = json.dumps(render_mod.render_proxybridge_profile(safe_cfg), ensure_ascii=False, indent=2)
        filename = "safe-failclosed.pbprofile"
    elif target == "antify":
        content = json.dumps(render_mod.render_antify_guide(safe_cfg), ensure_ascii=False, indent=2)
        filename = "antify-profile.json"
    elif target == "shell-env":
        content = render_mod.render_shell_env(safe_cfg)
        os_name = (safe_cfg.get("machine") or {}).get("os", "")
        filename = "proxy-env.ps1" if str(os_name).startswith("win") else "proxy-env.sh"
    elif target == "chrome-policy":
        content = json.dumps(apply_mod.build_chrome_hygiene_policy(safe_cfg), ensure_ascii=False, indent=2)
        filename = "chrome-managed-policy.json"
    else:
        raise ValueError(f"unsupported preview target: {target}")

    return {"ok": True, "target": target, "filename": filename, "source": source, "content": content}


def make_handler(config_path: str, state_dir: str, ui_dir: Path = UI_DIR):
    csrf_token = secrets.token_urlsafe(24)

    class WnkUIHandler(BaseHTTPRequestHandler):
        server_version = "wnk-ui/2.1"
        timeout = 5  # bound header/body reads, including incomplete loopback requests
        # One handler class per server, shared by that server's request threads.
        setup_lock = threading.Lock()
        fleet_lock = threading.Lock()
        ui_fuse_handles: dict[str, tuple[str, float]] = {}
        fleet = None
        fleet_path = os.environ.get("WNK_FLEET") or Path(config_path).expanduser().with_name("fleet.json")

        def log_message(self, fmt: str, *args) -> None:
            if os.environ.get("WNK_UI_VERBOSE") == "1":
                super().log_message(fmt, *args)

        def _send_bytes(self, status: int, content_type: str, body: bytes) -> None:
            self.send_response(status)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("X-Frame-Options", "DENY")
            self.send_header(
                "Content-Security-Policy",
                "default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self' data:; connect-src 'self'; frame-ancestors 'none'",
            )
            self.end_headers()
            self.wfile.write(body)

        def _send_json(self, status: int, obj: dict) -> None:
            raw = json.dumps(obj, ensure_ascii=False).encode("utf-8")
            self._send_bytes(status, "application/json; charset=utf-8", raw)

        def _loopback_origin(self) -> bool:
            host = (self.headers.get("Host") or "").strip().lower()
            port = self.server.server_port
            suffix = "" if port == 80 else f":{port}"
            origin = (self.headers.get("Origin") or "").strip().lower()
            return (host in {"127.0.0.1" + suffix, "localhost" + suffix}
                    and (not origin or origin == "http://" + host))

        def _check_csrf_and_origin(self) -> bool:
            tok = (self.headers.get("X-WNK-Token") or "").strip()
            return self._loopback_origin() and tok.isascii() and secrets.compare_digest(tok, csrf_token)

        def _fleet_request(self, path, body=None):
            if not self._check_csrf_and_origin():
                self._send_json(403, {"ok": False, "error": "session required"})
                return
            if not self.fleet_lock.acquire(blocking=False):
                self._send_json(409, {"ok": False, "error": "busy"})
                return
            try:
                # Optional: a missing device tool must not break the local dashboard.
                module = _load_sibling("wnk_fleet_control", "wnk-fleet-control.py")
                if self.fleet is None:
                    type(self).fleet = module.Fleet(config_path, state_dir, self.fleet_path)
                fleet = self.fleet
                actions = {"/api/fleet/add": fleet.add, "/api/fleet/pair": fleet.pair,
                           "/api/fleet/access": fleet.access, "/api/fleet/repair": fleet.repair}
                try:
                    if path == "/api/fleet" and body is None:
                        result = fleet.snapshot()
                    elif path == "/api/fleet/repair" and body is not None:
                        with self.setup_lock:
                            result = fleet.repair(body)
                    elif path in actions and body is not None:
                        result = actions[path](body)
                    else:
                        self._send_json(404, {"ok": False, "error": "not found"})
                        return
                except module.Conflict:
                    self._send_json(409, {"ok": False, "error": "changed"})
                    return
                except ValueError:
                    self._send_json(400, {"ok": False, "error": "invalid input"})
                    return
            except Exception:
                self._send_json(503, {"ok": False, "error": "unavailable"})
                return
            finally:
                self.fleet_lock.release()
            self._send_json(200, {"ok": True, **result})

        def do_GET(self) -> None:
            if not self._loopback_origin():
                self._send_json(HTTPStatus.FORBIDDEN, {"ok": False, "error": "invalid local origin"})
                return
            parsed = urllib.parse.urlsplit(self.path)
            path = parsed.path
            qs = urllib.parse.parse_qs(parsed.query)

            if path in STATIC_ALLOWLIST:
                fn, ctype = STATIC_ALLOWLIST[path]
                base = REPO_ROOT / "widgets" if path == "/ward-actions.png" else ui_dir
                asset = (base / fn).resolve()
                if not asset.is_file() or base.resolve() not in asset.parents:
                    self._send_json(HTTPStatus.NOT_FOUND, {"ok": False, "error": "UI asset missing"})
                    return
                self._send_bytes(HTTPStatus.OK, ctype, asset.read_bytes())
                return

            if path == "/api/health":
                self._send_json(
                    HTTPStatus.OK,
                    {"ok": True, "service": "wnk-ui", "loopback": True, "pid": os.getpid()},
                )
                return

            if path == "/api/session":
                self._send_json(HTTPStatus.OK, {"ok": True, "csrf_token": csrf_token})
                return

            if path == "/api/fleet":
                self._fleet_request(path)
                return

            if path == "/api/setup/plan":
                if not self._check_csrf_and_origin():
                    self._send_json(HTTPStatus.FORBIDDEN, {"ok": False, "error": "session required"})
                    return
                try:
                    with self.setup_lock:
                        env_mod = _load_sibling("wnk_env", "wnk-env.py")
                        plan = env_mod.setup_file_plan(Path(config_path))
                except (OSError, ValueError):
                    self._send_json(HTTPStatus.CONFLICT, {"ok": False, "error": "plan unavailable"})
                    return
                self._send_json(HTTPStatus.OK, {"ok": True, **plan})
                return

            if path == "/api/doctor":
                try:
                    env_mod = _load_sibling("wnk_env", "wnk-env.py")
                    payload = env_mod.run_doctor(Path(config_path))
                except Exception:
                    self._send_json(HTTPStatus.INTERNAL_SERVER_ERROR, {"ok": False, "error": "doctor unavailable"})
                    return
                self._send_json(HTTPStatus.OK, payload)
                return

            if path == "/api/agent/inspect":
                try:
                    agent_mod = _load_sibling("wnk_setup_agent", "wnk-setup-agent.py")
                    payload = agent_mod.inspect_environment(Path(config_path), Path(state_dir))
                except Exception:
                    self._send_json(HTTPStatus.INTERNAL_SERVER_ERROR, {"ok": False, "error": "agent unavailable"})
                    return
                self._send_json(HTTPStatus.OK, payload)
                return

            if path == "/api/status":
                live = qs.get("live", ["0"])[0] in ("1", "true", "yes")
                try:
                    payload = build_status_payload(config_path, state_dir, live=live)
                except Exception:
                    # A failed health check must not hide an armed or failed recovery.
                    self._send_json(HTTPStatus.INTERNAL_SERVER_ERROR, {
                        "ok": False, "error": "status unavailable",
                        "timestamp": int(time.time()), "fuse": read_fuse_summary(state_dir),
                    })
                    return
                self._send_json(HTTPStatus.OK, payload)
                return

            if path == "/api/preview":
                target = qs.get("target", ["mihomo"])[0]
                try:
                    payload = build_preview_payload(config_path, target)
                except ValueError:
                    self._send_json(HTTPStatus.BAD_REQUEST, {"ok": False, "error": "invalid preview"})
                    return
                except Exception:
                    self._send_json(HTTPStatus.INTERNAL_SERVER_ERROR, {"ok": False, "error": "preview unavailable"})
                    return
                self._send_json(HTTPStatus.OK, payload)
                return

            self._send_json(HTTPStatus.NOT_FOUND, {"ok": False, "error": "Not found"})

        def do_POST(self) -> None:
            parsed = urllib.parse.urlsplit(self.path)
            path = parsed.path
            try:
                length = int(self.headers.get("Content-Length") or "0")
            except ValueError:
                length = 0
            bounded = 0 < length <= 65536
            if not self._check_csrf_and_origin():
                # A Windows close with an unread request body can discard the 403.
                if bounded:
                    try:
                        self.rfile.read(length)
                    except OSError:
                        return
                self._send_json(HTTPStatus.FORBIDDEN, {"ok": False, "error": "CSRF or origin check failed"})
                return
            try:
                if not bounded:
                    self._send_json(HTTPStatus.BAD_REQUEST, {"ok": False, "error": "Invalid JSON body size"})
                    return
                body = json.loads(self.rfile.read(length).decode("utf-8"))
                if not isinstance(body, dict):
                    raise ValueError("JSON body must be an object")
            except (ValueError, RecursionError):
                self._send_json(HTTPStatus.BAD_REQUEST, {"ok": False, "error": "Invalid setup request"})
                return

            if path.startswith("/api/fleet/"):
                self._fleet_request(path, body)
                return

            env_mod = _load_sibling("wnk_env", "wnk-env.py")
            if path == "/api/setup/install":
                comp = str(body.get("component") or "").strip().lower()
                dry = bool(body.get("dry_run", False))
                try:
                    if comp == "init" and not dry:
                        with self.setup_lock:
                            res = env_mod.run_install(comp, config_path=Path(config_path))
                    else:
                        res = env_mod.run_install(comp, dry_run=dry, config_path=Path(config_path))
                except ValueError:
                    self._send_json(HTTPStatus.BAD_REQUEST, {"ok": False, "error": "invalid component"})
                    return
                except Exception:
                    self._send_json(HTTPStatus.INTERNAL_SERVER_ERROR, {"ok": False, "error": "install unavailable"})
                    return
                self._send_json(HTTPStatus.OK, {"ok": res.get("ok") is True, "dry_run": dry})
                return

            if path == "/api/setup/vps":
                try:
                    if not isinstance(body.get("revision"), str):
                        raise env_mod.SetupChanged()
                    with self.setup_lock:
                        res = env_mod.save_local_vps_nodes(body, config_path=Path(config_path))
                except env_mod.SetupChanged:
                    self._send_json(HTTPStatus.CONFLICT, {"ok": False, "error": "review required"})
                    return
                except (TypeError, ValueError):
                    self._send_json(HTTPStatus.BAD_REQUEST, {"ok": False, "error": "invalid settings"})
                    return
                except Exception:
                    self._send_json(HTTPStatus.INTERNAL_SERVER_ERROR, {"ok": False, "error": "save not confirmed"})
                    return
                self._send_json(HTTPStatus.OK, {"ok": True, "node_count": res["node_count"]})
                return

            if path.startswith("/api/agent/"):
                agent_mod = _load_sibling("wnk_setup_agent", "wnk-setup-agent.py")
                if path == "/api/agent/parse":
                    raw_text = body.get("text")
                    draft = body.get("draft") if isinstance(body.get("draft"), dict) else None
                    if not isinstance(raw_text, str):
                        self._send_json(HTTPStatus.BAD_REQUEST, {"ok": False, "error": "invalid input"})
                        return
                    try:
                        parsed = agent_mod.parse_node_input(raw_text, draft=draft, include_internal=False)
                    except Exception:
                        self._send_json(HTTPStatus.BAD_REQUEST, {"ok": False, "error": "parse failed"})
                        return
                    self._send_json(HTTPStatus.OK, {"ok": True, **parsed})
                    return

                if path == "/api/agent/save":
                    try:
                        if not isinstance(body.get("revision"), str):
                            raise env_mod.SetupChanged()
                        with self.setup_lock:
                            res = agent_mod.save_agent_setup(body, config_path=Path(config_path))
                    except env_mod.SetupChanged:
                        self._send_json(HTTPStatus.CONFLICT, {"ok": False, "error": "review required"})
                        return
                    except (TypeError, ValueError):
                        self._send_json(HTTPStatus.BAD_REQUEST, {"ok": False, "error": "invalid settings"})
                        return
                    except Exception:
                        self._send_json(HTTPStatus.INTERNAL_SERVER_ERROR, {"ok": False, "error": "save not confirmed"})
                        return
                    self._send_json(HTTPStatus.OK, res)
                    return

                if path == "/api/agent/install-mihomo":
                    try:
                        with self.setup_lock:
                            res = agent_mod.install_mihomo_official(Path(config_path))
                    except Exception:
                        self._send_json(HTTPStatus.INTERNAL_SERVER_ERROR, {"ok": False, "error": "install unavailable"})
                        return
                    self._send_json(HTTPStatus.OK, res)
                    return

                if path == "/api/agent/deploy":
                    try:
                        with self.setup_lock:
                            res = agent_mod.deploy_and_start_mihomo(Path(config_path), Path(state_dir))
                    except Exception:
                        self._send_json(HTTPStatus.INTERNAL_SERVER_ERROR, {"ok": False, "error": "deploy unavailable"})
                        return
                    self._send_json(HTTPStatus.OK, res)
                    return

                if path == "/api/agent/apply":
                    fuse_secs = body.get("fuse_secs", 60)
                    if type(fuse_secs) not in (int, float) or not (20 <= fuse_secs <= 120):
                        fuse_secs = 60
                    try:
                        with self.setup_lock:
                            now_m = time.monotonic()
                            for k in [k for k, (_, exp) in self.ui_fuse_handles.items() if exp <= now_m]:
                                self.ui_fuse_handles.pop(k, None)
                            res, secret_pair = agent_mod.apply_proxy_from_ui(Path(config_path), Path(state_dir), fuse_secs=int(fuse_secs))
                            if res.get("ok") and secret_pair:
                                handle = secrets.token_urlsafe(18)
                                self.ui_fuse_handles[handle] = (secret_pair[0], now_m + int(fuse_secs) + 30)
                                res = {**res, "confirm_handle": handle}
                    except Exception:
                        self._send_json(HTTPStatus.INTERNAL_SERVER_ERROR, {"ok": False, "error": "apply unavailable"})
                        return
                    self._send_json(HTTPStatus.OK, res)
                    return

                if path == "/api/agent/confirm":
                    handle = body.get("confirm_handle")
                    if not isinstance(handle, str) or not handle:
                        self._send_json(HTTPStatus.BAD_REQUEST, {"ok": False, "error": "invalid handle"})
                        return
                    try:
                        with self.setup_lock:
                            entry = self.ui_fuse_handles.get(handle)
                            if not entry or time.monotonic() >= entry[1]:
                                self.ui_fuse_handles.pop(handle, None)
                                self._send_json(HTTPStatus.CONFLICT, {"ok": False, "error": "expired"})
                                return
                            res = agent_mod.confirm_proxy_from_ui(Path(config_path), Path(state_dir), entry[0])
                            if res.get("ok") or res.get("reason") != "blocked":
                                self.ui_fuse_handles.pop(handle, None)
                    except Exception:
                        self._send_json(HTTPStatus.INTERNAL_SERVER_ERROR, {"ok": False, "error": "confirm unavailable"})
                        return
                    self._send_json(HTTPStatus.OK, res)
                    return

                if path == "/api/agent/rollback":
                    try:
                        with self.setup_lock:
                            self.ui_fuse_handles.clear()
                            res = agent_mod.rollback_proxy_from_ui(Path(state_dir))
                    except Exception:
                        self._send_json(HTTPStatus.INTERNAL_SERVER_ERROR, {"ok": False, "error": "rollback unavailable"})
                        return
                    self._send_json(HTTPStatus.OK, res)
                    return

            self._send_json(HTTPStatus.NOT_FOUND, {"ok": False, "error": "Not found"})

    return WnkUIHandler


def main(argv: list[str] | None = None) -> int:
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            try:
                stream.reconfigure(encoding="utf-8", errors="replace")
            except (OSError, ValueError):
                pass

    ap = argparse.ArgumentParser(description="Compact loopback anime mini-widget server for workstation-net-kit.")
    ap.add_argument("--port", type=int, default=8788, help="Loopback port on 127.0.0.1 (default: 8788)")
    ap.add_argument("--config", default=os.environ.get("WNK_CONFIG") or DEFAULT_CONFIG, help="Path to machine.json")
    ap.add_argument("--fleet", help="Optional fleet.json path (defaults to WNK_FLEET or beside machine.json)")
    ap.add_argument("--state-dir", default=DEFAULT_STATE, help="Path to net-fuse state directory")
    ap.add_argument("--lock-dir", default=DEFAULT_CACHE, help="Directory for single-instance lock file")
    ap.add_argument("--allow-multiple", action="store_true", help="Bypass single-instance lock (for tests/demos only)")
    ap.add_argument("--exit-on-eof", action="store_true", help="Close an app-owned server when its parent closes stdin")
    ap.add_argument("--embedded", action="store_true", help="Serve the native widget on an owner-bound loopback port")
    ap.add_argument("--open", dest="open_browser", action="store_true", help="Open widget in browser automatically")
    ap.add_argument("--app", dest="app_window", action="store_true", help="Open widget in compact frameless --app popup window when Chromium/Edge/Brave is available")
    section = ap.add_mutually_exclusive_group()
    section.add_argument("--open-setup", action="store_const", dest="section", const="#setup", help="Open the local setup drawer")
    section.add_argument("--open-looks", action="store_const", dest="section", const="#looks", help="Open appearance settings")
    section.add_argument("--open-fleet", action="store_const", dest="section", const="#fleet", help="Open devices and emergency recovery")
    args = ap.parse_args(argv)
    if args.embedded:
        if args.app_window or args.open_browser or args.section or args.allow_multiple:
            ap.error("--embedded is only for an in-window view")
        args.port = 0
        args.exit_on_eof = True

    if not (0 <= args.port <= 65535):
        print(f"error: invalid port {args.port}", file=sys.stderr)
        return 2

    args.fleet = args.fleet or os.environ.get("WNK_FLEET") or Path(args.config).expanduser().with_name("fleet.json")
    profile = profile_id(args.config, args.state_dir, args.fleet)
    lock: SingleInstanceLock | None = None
    # The native instance already owns its window. Its child must never
    # attach to a pre-existing stand-alone browser or share its registry.
    if not args.embedded and not args.allow_multiple:
        lock = SingleInstanceLock(Path(args.lock_dir))
        acquired, existing = lock.acquire()
        if not acquired:
            if existing and existing.get("url"):
                if ((args.section == "#fleet" or existing.get("profile"))
                        and (not existing.get("alive") or existing.get("profile") != profile)):
                    print("[wnk-ui] Another profile is active; reopen with its configuration or use a separate lock directory.",
                          file=sys.stderr)
                    return 1
                url = existing["url"]
                status = "alive" if existing.get("alive") else "locked"
                print(f"[wnk-ui] Single-instance active (PID {existing.get('pid', '?')}, {status}) at {url}")
                if args.open_browser or args.app_window:
                    target_url = url + (args.section or "")
                    open_widget_window(target_url, prefer_app=args.app_window)
                return 0
            print("[wnk-ui] Another wnk-ui instance already holds the single-instance lock.", file=sys.stderr)
            return 1

    try:
        handler = make_handler(args.config, args.state_dir)
        handler.fleet_path = args.fleet
        if args.embedded:
            handler.timeout = 10
        server = LoopbackServer(args.port, handler)
        if args.embedded:
            server.daemon_threads = False  # Finish accepted requests before disposing the server.
    except OSError as exc:
        if lock is not None:
            lock.release()
        print(f"[wnk-ui] Failed to bind 127.0.0.1:{args.port}: {exc}", file=sys.stderr)
        return 1

    actual_port = server.server_address[1]
    url = f"http://127.0.0.1:{actual_port}/"
    if lock is not None:
        lock.write_metadata(actual_port, url, profile)

    if args.embedded:
        print(f"WNK-EMBED/1 {os.getpid()} {actual_port}", flush=True)
    else:
        print(f"[wnk-ui] Compact widget ready on {url} (loopback-only, setup requires confirmation, Ctrl+C to stop)")
    if args.open_browser or args.app_window:
        target_url = url + (args.section or "")
        open_widget_window(target_url, prefer_app=args.app_window)
    if args.exit_on_eof:
        def follow_owner():
            try:
                while os.read(sys.stdin.fileno(), 1):
                    pass
            finally:
                server.shutdown()

        threading.Thread(target=follow_owner, daemon=True).start()
    try:
        server.serve_forever(poll_interval=0.15 if args.embedded else 0.5)
    except KeyboardInterrupt:
        print("\n[wnk-ui] Shutting down cleanly.")
    finally:
        server.server_close()
        if lock is not None:
            lock.release()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
