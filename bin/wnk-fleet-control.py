"""Private controller for the loopback UI. Aliases come from explicit enrollment, never discovery."""
from __future__ import annotations

import concurrent.futures
import importlib.util
import json
import os
import re
import secrets
import subprocess
import tempfile
import threading
import time
from pathlib import Path

spec = importlib.util.spec_from_file_location("wnk_device", Path(__file__).resolve().with_name("wnk-device.py"))
device = importlib.util.module_from_spec(spec)
spec.loader.exec_module(device)
safe = device.safe

ALIAS = re.compile(r"[a-zA-Z0-9][a-zA-Z0-9_.-]{0,62}")
PROGRAM = {"windows": r".\.config\workstation-net-kit\cli\wnk.cmd", "posix": "~/.local/bin/wnk"}
TTL = 60


class Conflict(Exception):
    """A newer configuration or different host requires a new check."""


class Unavailable(Exception):
    """A response could not be confirmed. Never forward process output."""


def remote(alias, platform, request=None):
    if not isinstance(alias, str) or not ALIAS.fullmatch(alias) or platform not in PROGRAM:
        raise ValueError("invalid endpoint")
    # The command is constant. No paths, custom verify_cmd, identifiers or
    # other user input enter the peer's shell. SSH remains the only transport.
    verb = "status" if request is None else "recover"
    argv = ["ssh", "-T", "-o", "BatchMode=yes", "-o", "StrictHostKeyChecking=yes",
            "-o", "ForwardAgent=no", "-o", "ForwardX11=no", "-o", "ClearAllForwardings=yes",
            "-o", "PermitLocalCommand=no", "-o", "ControlPath=none", "-o", "ConnectTimeout=4",
            alias, PROGRAM[platform] + " device " + verb]
    # Windows OpenSSH Match exec can keep anonymous pipes open after ssh exits.
    with tempfile.TemporaryFile() as src, tempfile.TemporaryFile() as dest:
        if request is not None:
            src.write(json.dumps(request).encode())
            src.seek(0)
        result = subprocess.run(argv, stdin=src, stdout=dest, stderr=subprocess.DEVNULL,
                                timeout=16 if request is None else 40, creationflags=safe.NO_WINDOW)
        dest.seek(0)
        raw = dest.read(8193)
    if result.returncode or len(raw) > 8192:
        raise Unavailable()
    try:
        return json.loads(raw)
    except (ValueError, RecursionError) as exc:
        raise Unavailable() from exc


def fields(body, *keys):
    if set(body) != set(keys) or not all(isinstance(body[k], str) for k in keys if k != "enabled"):
        raise ValueError("invalid fields")


def checked(raw):
    if not isinstance(raw, dict) or raw.get("version") != 1:
        raise ValueError("invalid peer")
    reason, action = raw["reason"], raw["action"]
    if (raw["system"] not in ("linux", "windows", "darwin") or type(raw["issues"]) is not int
            or not 0 <= raw["issues"] < 10000 or raw["state"] not in ("ok", "warning", "blocked", "waiting", "unconfigured", "unknown")
            or reason not in ("", "check", "setup", "manual", "snapshot", "armed", "service", "unmanaged", "expired", "retry")
            or action != {"expired": "restore", "retry": "restore", "service": "start"}.get(reason, "")
            or (action and raw["state"] != "blocked")
            or (raw["device"] != "" and not device.DEVICE_ID.fullmatch(raw["device"]))
            or (raw["state"] != "unknown" and not re.fullmatch("[0-9a-f]{64}", raw["revision"]))):
        raise ValueError("invalid peer fields")
    return raw


def preset(entry):
    # Old hand-written Windows paths help pick a platform, not a command.
    if entry.get("platform") in ("darwin", "linux"):
        return "posix"
    return entry.get("platform") or ("windows" if ".cmd" in str(entry.get("verify_cmd")).lower() else "posix")


class Fleet:
    def __init__(self, config, state, path):
        self.local = device.Device(config, state)
        self.path = Path(path).expanduser()
        self.lock = threading.Lock()
        self.tickets = {}

    def _read(self):
        try:
            if self.path.is_symlink():
                raise Conflict()
            data = device.read_file(self.path, {"schema_version": 1, "hosts": []})
            hosts = data["hosts"]
            if data.get("schema_version", 1) != 1 or not isinstance(hosts, list) or len(hosts) > 64:
                raise Conflict()
            if not hosts:
                hosts.append({"id": "local", "name": "Local", "ssh": None})
            ids = [h["id"] for h in hosts]
            if (not all(isinstance(i, str) and ALIAS.fullmatch(i) for i in ids)
                    or len(set(ids)) != len(ids) or sum(not h.get("ssh") for h in hosts) > 1):
                raise Conflict()
            for entry in hosts:
                alias = entry.get("ssh")
                # Early desktop rosters identify this machine by local:true and its
                # own id. Never reinterpret an ambiguous remote entry as this host.
                if "local" in entry and entry["local"] is not (alias is None):
                    raise Conflict()
                if alias is None:
                    if "ssh" not in entry and entry["id"] != "local" and entry.get("local") is not True:
                        raise Conflict()
                elif not isinstance(alias, str) or not ALIAS.fullmatch(alias):
                    raise Conflict()
                if "platform" in entry and entry["platform"] not in ("windows", "posix", "darwin", "linux"):
                    raise Conflict()
            code = self.local.access()
            return data, code, safe.snapshot_digest([data, code])
        except (ValueError, OSError, TypeError, KeyError, AttributeError, RecursionError) as exc:
            raise Conflict() from exc

    def _expect(self, revision):
        data, _, now = self._read()
        if now != revision:
            raise Conflict()
        return data["hosts"]

    def _status(self, entry):
        if entry.get("ssh"):
            return checked(remote(entry["ssh"], preset(entry)))
        if entry.get("config") and Path(entry["config"]).expanduser() != self.local.config:
            raise ValueError("custom local profile")
        return checked(self.local.inspect())

    def _probe(self, entry):
        local = not entry.get("ssh")
        row = {"id": entry["id"], "name": str(entry.get("name") or entry["id"])[:64],
               "local": local, "access": "local" if local else "read", "platform": preset(entry),
               "system": "", "state": "unknown", "reason": "check", "issues": 0, "action": ""}
        try:
            status = self._status(entry)
        except (Unavailable, OSError, subprocess.TimeoutExpired):
            row.update(state="offline", reason="offline")
            return row, None
        except (KeyError, ValueError, TypeError, AttributeError):
            return row, None
        row.update({key: status[key] for key in ("system", "state", "reason", "issues")})
        if not local and entry.get("device"):
            row["access"] = "paired" if status["device"] == entry["device"] else "changed"
        if not status["action"] or row["access"] not in ("local", "paired"):
            return row, None
        row["action"] = status["action"]
        return row, {key: status[key] for key in ("device", "revision")}

    def issue(self, row, revision, plan):
        """Call under the controller lock, with a plan from _probe only."""
        ticket = secrets.token_urlsafe(18)
        self.tickets[ticket] = (row["id"], revision, plan, time.monotonic() + TTL)
        return ticket

    def snapshot(self):
        data, code, revision = self._read()
        with concurrent.futures.ThreadPoolExecutor(max_workers=6) as pool:
            rows = list(pool.map(self._probe, data["hosts"]))
        with self.lock:
            self._expect(revision)
            self.tickets.clear()
            for row, plan in rows:
                if plan:
                    row["ticket"] = self.issue(row, revision, plan)
        return {"revision": revision, "code": code, "hosts": [row for row, _ in rows],
                "ttl": TTL, "sampled_at": int(time.time())}

    def access(self, body):
        fields(body, "enabled", "revision")
        if type(body["enabled"]) is not bool:
            raise ValueError("invalid access")
        with self.lock:
            self._expect(body["revision"])
            return {"code": self.local.set_access(body["enabled"])}

    def add(self, body):
        fields(body, "revision", "name", "ssh", "platform", "code")
        name, alias = body["name"].strip(), body["ssh"]
        if not name or not name.isprintable() or len(name) > 40 or not ALIAS.fullmatch(alias):
            raise ValueError("invalid name or alias")
        return self._link(body, {"id": "peer-" + secrets.token_hex(6), "name": name, "ssh": alias})

    def pair(self, body):
        fields(body, "revision", "id", "platform", "code")
        if not body["code"]:
            raise ValueError("pairing code required")
        return self._link(body)

    def _link(self, body, new=None):
        code, target = body["code"].lower(), body["platform"]
        if target not in PROGRAM or (code and not device.DEVICE_ID.fullmatch(code)):
            raise ValueError("invalid enrollment")
        hosts = self._expect(body["revision"])
        if new:
            if len(hosts) >= 64 or any(
                (h.get("ssh") or "").lower() == new["ssh"].lower()
                or str(h.get("name") or h["id"]).casefold() == new["name"].casefold() for h in hosts
            ):
                raise Conflict()
            entry = new
        else:
            entry = next((h for h in hosts if h["id"] == body["id"] and h.get("ssh")), None)
            if not entry:
                raise Conflict()
        try:
            peer = checked(remote(entry["ssh"], target))
        except (KeyError, OSError, TypeError, ValueError, subprocess.TimeoutExpired) as exc:
            raise Unavailable() from exc
        if (target == "windows") != (peer["system"] == "windows") or (code and (
                code != peer["device"] or code == self.local.access()
                or any(h.get("device") == code and h["id"] != entry["id"] for h in hosts))):
            raise Conflict()
        with self.lock, safe.tx_lock(str(self.local.state), timeout=2):
            data, _, revision = self._read()
            if revision != body["revision"]:
                raise Conflict()
            if new:
                data["hosts"].append(entry)
            else:
                entry = next(h for h in data["hosts"] if h["id"] == body["id"])
            entry.update(platform=target)
            if code:
                entry["device"] = code
            safe.atomic_write_json(str(self.path), data)
        return {"id": entry["id"]}

    def repair(self, body):
        fields(body, "id", "ticket")
        with self.lock:
            item = self.tickets.pop(body["ticket"], None)
            if not item or body["id"] != item[0] or time.monotonic() >= item[3]:
                raise Conflict()
            identifier, revision, plan, _ = item
            entry = next(h for h in self._expect(revision) if h["id"] == identifier)
            try:
                if entry.get("ssh"):
                    result = remote(entry["ssh"], preset(entry), plan)
                else:
                    result = self.local.recover(plan, local=True)
                outcome = result["outcome"]
                if outcome == "verified":
                    after = self._status(entry)
                    if after["device"] != plan["device"] or after["state"] not in ("ok", "warning"):
                        outcome = "incomplete"
                if outcome in ("verified", "incomplete", "failed", "stale"):
                    return {"outcome": outcome}
            except (KeyError, OSError, ValueError, TypeError, RuntimeError, Unavailable, subprocess.TimeoutExpired):
                pass
            # A lost connection after submission is not evidence of failure or
            # permission to repeat. Require a fresh snapshot and another click.
            return {"outcome": "unconfirmed"}
