"""Direct native device actions. No listener, stored tickets or shell commands."""
from __future__ import annotations

import argparse
import importlib.util
import os
import re
import sys
import threading
import time
from pathlib import Path

spec = importlib.util.spec_from_file_location("wnk_control", Path(__file__).with_name("wnk-fleet-control.py"))
control = importlib.util.module_from_spec(spec)
spec.loader.exec_module(control)

NOTES = {
    "service": "代理服务已停止", "unmanaged": "请在这台设备打开代理",
    "expired": "上次变更已超时", "retry": "上次恢复未完成",
    "armed": "正在等待本机确认", "snapshot": "请在本机检查恢复记录",
    "manual": "需要本机处理", "setup": "还未设置", "check": "检查未完成",
    "offline": "未连接，检查设备和连接",
}


def controller(config, fleet):
    return control.Fleet(config, control.safe.DEFAULT_STATE, fleet)


def proof(row, revision, plan):
    # Not a ticket. Re-observe this exact row before starting a private confirmation.
    if not plan:
        return ""
    return control.safe.snapshot_digest([row["id"], revision, row["action"], plan])


def observe(panel, entry, revision, empty_host):
    start = time.monotonic()
    row, plan = panel._probe(entry)
    state = row["state"]
    note = NOTES.get(row["reason"], "检查通过" if state == "ok" else f'{row["issues"]} 项提醒')
    if row["access"] == "changed":
        note = "设备已更换，请重新配对"
    elif row["access"] == "read" and state == "blocked":
        note += " · 只读"
    elif row["local"] and state == "ok":
        note = "本机 · 检查通过"
    # Keep the established report shape for the three renderers. The compact
    # device endpoint does not disclose node names, routing rules or profiles.
    ms = round((time.monotonic() - start) * 1000)
    name = "".join(ch for ch in row["name"] if ch.isprintable()).strip() or row["id"]
    item = empty_host(row["id"], name, note, ms, configured=state != "unconfigured")
    ok = state in ("ok", "warning")
    item.update(local=row["local"], brief=True, access=row["access"], action=row["action"],
                proof=proof(row, revision, plan), note=note, platform=row["system"] or row["platform"],
                reachable=state != "offline", ok=ok, status="warn" if state == "warning" else "ok" if ok else "error",
                blocking_count=0 if ok else max(1, row["issues"]), warning_count=row["issues"] if state == "warning" else 0,
                issues=[] if state == "ok" else [note])
    item["presentation"]["local"] = {"ok": "pass", "offline": "unknown"}.get(state, state)
    return item


def consent(fd, timeout):
    # An undecided UI must not leave a waiting process behind. Read the pipe
    # directly: a daemon blocked in a buffered stream can stall interpreter exit.
    answer = bytearray()

    def read():
        try:
            while len(answer) < 12 and not answer.endswith(b"\n"):
                byte = os.read(fd, 1)
                if not byte:
                    return
                answer.extend(byte)
        except OSError:
            return

    reader = threading.Thread(target=read, daemon=True)
    reader.start()
    reader.join(timeout)
    if reader.is_alive():
        return "expired"
    # .NET Framework's redirected StreamWriter may emit its UTF-8 preamble
    # even when the user cancels. A preamble by itself never means consent.
    line = answer.removeprefix(b"\xef\xbb\xbf")
    return "confirm" if line in (b"confirm\n", b"confirm\r\n") else "cancelled"


def repair(panel, identifier, expected, decide):
    if not control.ALIAS.fullmatch(identifier) or not re.fullmatch("[0-9a-f]{64}", expected):
        return "stale"
    try:
        data, _, revision = panel._read()
        entry = next((h for h in data["hosts"] if h["id"] == identifier), None)
        if not entry:
            return "stale"
        row, plan = panel._probe(entry)
        if not plan or proof(row, revision, plan) != expected:
            return "stale"
        with panel.lock:
            panel._expect(revision)
            ticket = panel.issue(row, revision, plan)
        print("ready", flush=True)
        answer = decide()
        if answer != "confirm":
            return "expired" if answer == "expired" else "cancelled"
        return panel.repair({"id": identifier, "ticket": ticket})["outcome"]
    except control.Conflict:
        return "stale"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, required=True)
    parser.add_argument("--fleet", default=os.environ.get("WNK_FLEET"))
    parser.add_argument("--repair", nargs=2, metavar=("ID", "PROOF"), required=True)
    args = parser.parse_args()
    config = args.config.expanduser()
    panel = controller(config, args.fleet or config.with_name("fleet.json"))
    try:
        result = repair(panel, *args.repair, lambda: consent(sys.stdin.fileno(), control.TTL))
    except (OSError, RuntimeError, TypeError, ValueError, KeyError):
        result = "unconfirmed"
    print(result, flush=True)


if __name__ == "__main__":
    main()
