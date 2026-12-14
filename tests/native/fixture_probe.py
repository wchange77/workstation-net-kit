"""Synthetic native-widget child process. Copy into the isolated smoke-test directory only."""
import json
import os
import sys
import time
from pathlib import Path

base = Path(__file__).resolve().parents[1]
if not (base / "fixture-only").is_file() or Path(sys.argv[sys.argv.index("--config")+1]).resolve().parent != base:
    raise SystemExit("requires an isolated fixture")
if Path(__file__).name == "wnk-dock.py":
    assert os.environ.get("WNK_TEST_PREVIEW") != "1" and (base / "fault").is_file()
    assert sys.argv[sys.argv.index("--repair")+1:] == ["other", "a"*64]
    if (base / "stale").is_file():
        print("stale", flush=True)
    else:
        print("ready", flush=True)
        request = sys.stdin.buffer.readline(16).removeprefix(b"\xef\xbb\xbf")
        if request in (b"confirm\n", b"confirm\r\n"):
            (base / "repaired").touch(exist_ok=False)
            print("verified", flush=True)
        elif not request:
            (base / "cancelled").touch()
            print("cancelled", flush=True)
        else:
            (base / "framing-error").write_text(request.hex(), encoding="ascii")
            print("unconfirmed", flush=True)
    raise SystemExit(0)
if Path(__file__).name == "wnk-ui.py":
    import runpy
    from types import SimpleNamespace

    assert "--embedded" in sys.argv and "--app" not in sys.argv
    assert not any(arg.startswith("--open") for arg in sys.argv)
    if os.environ.get("WNK_TEST_PREVIEW") == "1":
        assert Path(sys.argv[sys.argv.index("--state-dir")+1]).parent == base
    if (base / "bad-handshake").exists():
        print("WNK-EMBED/1 0 80", flush=True)
        sys.stdin.buffer.read()
        raise SystemExit(0)

    def status(*args, **kwargs):
        report = dict(ok=True, issues=[], machine="Studio-01", platform="Windows",
                      mihomo=dict(port=7897, listening=True, controller_ok=True, pinned_group="MAIN",
                                  runtime_mode="rule", pinned_now="Harbor A", pinned_ok=True),
                      tailscale=dict(installed=True, status_ok=True, exit_active=False),
                      per_app_router=dict(kind="ProxyBridge", state="active"))
        payload = dict(configured=True, config_revision="fixture", timestamp=int(time.time()), report=report,
                       host="Studio-01", platform="Windows", fuse=dict(status="idle"))
        payload["presentation"] = server["presentation"].build_presentation(payload)
        (base / "overview-read").touch()
        return payload

    # Real loopback server and production assets, but no machine readers, installers or writes.
    server = runpy.run_path(str(Path(os.environ["WNK_TEST_CODE"]) / "bin/wnk-ui.py"))["main"].__globals__
    server["build_status_payload"] = status
    doctor = SimpleNamespace(run_doctor=lambda path: dict(summary=dict(total=0, ready=0, all_ready=True), items=[]))
    hosts = [dict(id=f"desk-{i}", name=title, access="read" if i else "local",
                  state="ok", system=system, reason="ok")
             for i, (title, system) in enumerate((("台式机", "windows"), ("笔记本", "windows"),
                                                  ("Ubuntu", "linux"), ("Mac", "darwin")))]
    fleet = SimpleNamespace(snapshot=lambda: dict(hosts=hosts, sampled_at=int(time.time()), revision="fixture"),
                            add=None, pair=None, access=None, repair=None)
    modules = {"wnk_env": doctor, "wnk_fleet_control": SimpleNamespace(Fleet=lambda *_: fleet)}
    server["_load_sibling"] = lambda name, file: modules[name]
    (base / "embedded").touch()
    try:
        raise SystemExit(server["main"]())
    finally:
        (base / ("closed-" + str(os.getpid()))).touch()
if (base / "fail-read").exists():
    raise SystemExit(1)
if "doctor" in sys.argv:
    print(json.dumps({"schema_version": 1, "host": "Desk", "platform": sys.platform, "summary": {
        "total": 1, "ready": 1, "all_ready": True, "missing_installs": [], "needs_vps": False},
        "items": [{"id": "demo", "name": "Demo", "component": "demo", "installed": True,
                   "status": "ready", "ready": True, "detail": "test fixture"}]}))
    raise SystemExit(0)

host = dict(id="desk", name="Desk", platform=sys.platform, reachable=True, ok=True, status="ok",
            blocking_count=0, warning_count=0, port=7897, listening=True, controller_ok=True,
            runtime_mode="rule", pinned_group="MAIN", pinned_now="Harbor", pinned_target="Harbor",
            pinned_ok=True, alive_nodes=1, fail_closed_groups=True, router_kind="demo", router_state="active",
            tailscale_installed=False, tailscale_source="not-installed", tailscale_exit=False,
            remote_bypass_ok=True, ipv6_off=True, expected_country="", issues=[], elapsed_ms=3)
partial = dict(schema_version=1, mode="fleet", elapsed_ms=3, collected_at=time.time(), partial=True,
               pending=1, hosts=[host], summary={"total": 2, "ok": 1, "warnings": 0, "errors": 0, "pending": 1})
final = dict(schema_version=1, mode="fleet", elapsed_ms=35, collected_at=time.time(),
             hosts=[host, dict(host, id="other", name="Other", ok=False, reachable=False,
                               status="error", issues=["timed out"])],
             summary={"total": 2, "ok": 1, "warnings": 0, "errors": 1, "offline": 1})
if (base / "fault").is_file():
    assert "--dock" in sys.argv
    done = (base / "repaired").is_file()
    host.update(name="台式机", local=True, brief=True, note="本机 · 检查通过", access="local", action="", proof="")
    final["hosts"][1].update(name="笔记本", platform="windows", elapsed_ms=1530, reachable=True,
                             local=False, brief=True, access="paired",
                             ok=done, status="ok" if done else "error",
                             action="" if done else "start", proof="" if done else "a"*64,
                             note="检查通过" if done else "代理服务已停止",
                             issues=[] if done else ["代理服务已停止"], blocking_count=int(not done))
    final["summary"].update(offline=0, ok=1+int(done), errors=int(not done))
    if (base / "four").is_file():
        final["hosts"].extend([dict(host, name=name, id=ident, platform=system, local=False,
                                    access="read", note="检查通过") for name, ident, system in
                               (("Ubuntu", "shore", "linux"), ("Mac", "book", "darwin"))])
        final["summary"].update(total=4, ok=3+int(done))
        partial["pending"] = partial["summary"]["pending"] = 3
        partial["summary"]["total"] = 4
if "--progress" in sys.argv:
    print(json.dumps(partial), flush=True)
    # The first paint must occur before the child releases its final line.
    for _ in range(250):
        if (base / "painted").exists():
            break
        time.sleep(.02)
    else:
        raise SystemExit("no early presentation")
print(json.dumps(final), flush=True)
