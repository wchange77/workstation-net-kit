#!/usr/bin/env python3
"""Device-side offline checks and two fixed recovery actions. No listener or command input."""
from __future__ import annotations

import argparse
import importlib.util
import json
import math
import os
import platform
import re
import secrets
import socket
import sys
import time
from pathlib import Path


def sibling(name):
    spec = importlib.util.spec_from_file_location(name, Path(__file__).resolve().with_name(name.replace("_", "-") + ".py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


safe = sibling("wnk_safe_apply")
verify = sibling("wnk_verify")
DEVICE_ID = re.compile("[0-9a-f]{12}")


def read_file(path, default=None):
    try:
        data = json.loads(path.read_text(encoding="utf-8-sig"))
    except FileNotFoundError:
        return default
    if not isinstance(data, dict):
        raise ValueError("expected object")
    return data


def service_start(system, runner):
    """Return a fixed idempotent start, never an install, stop, restart or elevation."""
    if system == "linux":
        ctl = ["/usr/bin/systemctl", "--user", "--no-ask-password"]
        rc, out, _ = runner(ctl + ["show", "-p", "LoadState,ActiveState", "mihomo.service"])
        lines = set(out.splitlines())
        if not rc and "LoadState=loaded" in lines and lines & {"ActiveState=inactive", "ActiveState=failed"}:
            return ctl + ["start", "mihomo.service"]
    elif system == "darwin":
        target = f"gui/{os.getuid()}/homebrew.mxcl.mihomo"
        rc, out, _ = runner(["/bin/launchctl", "print", target])
        if not rc and re.search(r"(?m)^\s*state = (not running|exited)\s*$", out):
            return ["/bin/launchctl", "kickstart", target]
    elif system == "windows":
        ctl = str(Path(os.environ.get("SystemRoot", r"C:\Windows")) / "System32" / "sc.exe")
        rc, out, _ = runner([ctl, "query", "mihomo"])
        # sc.exe localizes the field label using the console code page.
        if not rc and re.search(r"(?m)^[^:\r\n]+:[ \t]*1[ \t]+STOPPED[ \t]*\r?$", out):
            return [ctl, "start", "mihomo"]
    return None


def matching_snapshot(system, fuse, snap):
    if (not snap or fuse.get("host") != socket.gethostname()
            or fuse.get("snapshot_sha256") != safe.snapshot_digest(snap)):
        return False
    items = snap.get("items")
    if not isinstance(items, list) or not items or not all(isinstance(i, dict) for i in items):
        return False
    kinds = [item.get("kind") for item in items]
    if system == "windows":
        if kinds != ["win_sysproxy", "win_browser_policy"]:
            return False
    elif system == "darwin":
        if kinds != ["mac_sysproxy"] * (len(items) - 1) + ["mac_browser_policy"]:
            return False
        for item in items[:-1]:
            svc = item.get("service")
            if not isinstance(svc, str) or not svc or svc.startswith("-") or not svc.isprintable():
                return False
            if not isinstance(item.get("bypass"), list) or not all(isinstance(v, str) for v in item["bypass"]):
                return False
            for field in ("web", "sec"):
                if type(item.get(field + "_on")) is not bool or not all(
                    isinstance(item.get(field + key), str) for key in ("_host", "_port")
                ):
                    return False
    else:
        return False
    # Only the same OS settings WNK normally captures. Never let a registry
    # path or browser domain in a damaged file choose a new write target.
    shape = safe.snapshot_current({"actions": items}, runner=lambda _: (1, "", ""))["items"]
    if len(shape) != len(items):
        return False
    for item, expected in zip(items, shape):
        if set(item) != set(expected) or item.get("key") != expected.get("key"):
            return False
        if item["kind"] == "win_sysproxy" and (type(item["enable"]) not in (int, type(None))
                or item["enable"] not in (0, 1, None)
                or any(v is not None and not isinstance(v, str) for v in (item["server"], item["override"]))):
            return False
        if "prev" in item:
            if not isinstance(item["prev"], dict) or item["prev"].keys() != expected["prev"].keys():
                return False
            if not all(isinstance(p, dict) and set(p) == {"webrtc", "doh"} for p in item["prev"].values()):
                return False
            if not all(v is None or isinstance(v, str) for p in item["prev"].values() for v in p.values()):
                return False
    return True


class Device:
    def __init__(self, config, state, runner=safe.run_cmd):
        self.config = Path(config).expanduser()
        self.state = Path(state).expanduser()
        self.link = self.state / "device-link.json"
        self.runner = runner

    def access(self):
        # This is a public pairing identifier, not an authentication secret.
        # SSH authenticates the OS account. Disable rotates its binding.
        value = read_file(self.link, {}).get("device", "")
        if value != "" and (not isinstance(value, str) or not DEVICE_ID.fullmatch(value)):
            raise ValueError("invalid device identity")
        return value

    def set_access(self, enabled):
        with safe.tx_lock(str(self.state), timeout=2):
            code = (self.access() or secrets.token_hex(6)) if enabled else ""
            safe.atomic_write_json(str(self.link), {"device": code})
            return code

    def _observe(self):
        system = platform.system().lower()
        status = {"version": 1, "system": system, "state": "unknown", "device": self.access(),
                  "reason": "check", "action": "", "issues": 0}
        cfg = read_file(self.config)
        fuse = read_file(self.state / "fuse.json")
        current = fuse.get("status") if fuse is not None else None
        snap = start = None
        proxy = {}
        if fuse is not None and current not in ("confirmed", "rolled_back"):
            if current not in ("armed", "rollback_failed"):
                raise ValueError("invalid transaction")
            deadline = fuse.get("deadline")
            if type(deadline) not in (int, float) or not math.isfinite(deadline) or deadline <= 0:
                raise ValueError("invalid deadline")
            if current == "armed" and deadline > time.time():
                status.update(state="waiting", reason="armed")
            else:
                snap = read_file(self.state / "snapshot.json")
                status.update(state="blocked", reason="snapshot")
                if matching_snapshot(system, fuse, snap):
                    status.update(action="restore", reason="expired" if current == "armed" else "retry")
        elif not cfg:
            status.update(state="unconfigured", reason="setup")
        else:
            report = verify.run_verify(cfg, offline=True, live=False)
            proxy = report.get("mihomo") or {}
            errors = [i["code"] for i in report["issues"] if i["blocking"]]
            status["issues"] = len(report["issues"])
            if report["ok"] is True and not errors:
                status.update(state="warning" if report["issues"] else "ok", reason="")
            else:
                status.update(state="blocked", reason="manual")
                if (errors == ["proxy-down"] and proxy.get("listening") is False
                        and proxy.get("controller_loopback") is True and not proxy.get("controller_ok")
                        and (report.get("mihomo_config") or {}).get("port") == proxy.get("port")):
                    start = service_start(system, self.runner)
                    status.update(reason="service" if start else "unmanaged", action="start" if start else "")
        if cfg != read_file(self.config) or fuse != read_file(self.state / "fuse.json"):
            raise ValueError("changed")
        status["revision"] = safe.snapshot_digest([cfg, fuse, snap, status])
        return status, fuse, snap, start, cfg, proxy

    def inspect(self):
        try:
            return self._observe()[0]
        except Exception:
            # Older/malformed configurations do not prevent the other devices loading.
            return {"version": 1, "system": platform.system().lower(), "state": "unknown", "device": "",
                    "reason": "check", "action": "", "issues": 0, "revision": ""}

    def recover(self, request, *, local=False):
        with safe.tx_lock(str(self.state), timeout=2):
            current, fuse, snap, start, cfg, _ = self._observe()
            expected = {key: current[key] for key in ("device", "revision")}
            if request != expected or not current["action"] or (not local and not current["device"]):
                return {"outcome": "stale"}
            if start:
                success = self.runner(start)[0] == 0
            else:
                success, _ = safe._do_rollback(str(self.state), fuse, "device_recovery", self.runner,
                                                checked_snapshot=snap)
            if not success:
                return {"outcome": "failed"}
            for delay in ([0, .4, 1.2] if start else [0]):
                if delay:
                    time.sleep(delay)
                try:
                    after, _, _, _, after_cfg, proxy = self._observe()
                except Exception:
                    # The OS accepted the change, but its effect cannot be verified.
                    return {"outcome": "incomplete"}
                if cfg != after_cfg or after["device"] != current["device"]:
                    return {"outcome": "incomplete"}
                if after["state"] in ("ok", "warning") and (
                        not start or (proxy.get("listening") is True and proxy.get("controller_ok") is True)):
                    return {"outcome": "verified"}
            return {"outcome": "incomplete"}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("verb", choices=("status", "enable", "disable", "recover"))
    args = parser.parse_args(argv)
    target = Device(safe.DEFAULT_CONFIG, safe.DEFAULT_STATE)
    try:
        if args.verb == "status":
            result = target.inspect()
        elif args.verb == "recover":
            raw = sys.stdin.buffer.read(513)
            if len(raw) > 512:
                raise ValueError("oversize")
            request = json.loads(raw)
            if not isinstance(request, dict) or set(request) != {"device", "revision"}:
                raise ValueError("expected device and revision")
            result = target.recover(request)
        else:
            result = {"device": target.set_access(args.verb == "enable")}
        print(json.dumps(result))
        return 0
    except Exception:
        print('{"error":"device unavailable"}')
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
