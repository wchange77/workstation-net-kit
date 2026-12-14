"""One controller, four independent simulated endpoints. No real SSH or network changes."""
from __future__ import annotations

import concurrent.futures
import json
import os
import shutil
import subprocess
import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import patch

from test_safe_apply import load_mod

fleet = load_mod("wnk_fleet_control", "bin/wnk-fleet-control.py")


def reply(code, broken=False):
    return {"version": 1, "system": "linux", "state": "blocked" if broken else "ok",
            "reason": "service" if broken else "", "action": "start" if broken else "",
            "device": code, "revision": ("b" if broken else "c") * 64, "issues": int(broken)}


class FleetControlTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.path = self.root / "fleet.json"
        self.manager = fleet.Fleet(self.root / "machine.json", self.root / "state", self.path)
        self.peers = {f"desk-{i}": reply(str(i) * 12, i == 2) for i in (1, 2, 3)}
        self.probes = []
        self.writes = []
        mock = patch.object(fleet, "remote", side_effect=self.fake)
        self.remote = mock.start()
        self.addCleanup(mock.stop)

    def fake(self, alias, platform, request=None):
        self.probes.append(alias)
        if alias not in self.peers:
            raise OSError("private-value")
        peer = self.peers[alias]
        if request is not None:
            if request != {key: peer[key] for key in ("device", "revision")}:
                return {"outcome": "stale"}
            self.writes.append(alias)
            self.peers[alias] = reply(peer["device"])
            return {"outcome": "verified"}
        return dict(peer)

    def add(self, i=2, code=None, revision=None):
        return self.manager.add({"revision": revision or self.manager.snapshot()["revision"],
                                 "name": f"Studio {i}", "ssh": f"desk-{i}", "platform": "posix",
                                 "code": str(i) * 12 if code is None else code})

    def action(self):
        self.add()
        row = self.manager.snapshot()["hosts"][1]
        self.assertTrue(row["ticket"])
        return {"id": row["id"], "ticket": row["ticket"]}

    def test_empty_controller_and_three_adds_only_act_on_selected_host(self):
        before = self.manager.snapshot()
        self.assertEqual(len(before["hosts"]), 1)
        self.assertEqual(before["hosts"][0]["state"], "unconfigured")
        self.assertFalse(self.path.exists())
        for i in (1, 2, 3):
            self.add(i)
        if os.name != "nt":
            self.assertEqual(self.path.stat().st_mode & 0o777, 0o600)
        hosts = self.manager.snapshot()["hosts"]
        self.assertEqual([h["state"] for h in hosts], ["unconfigured", "ok", "blocked", "ok"])
        self.assertEqual([bool(h.get("ticket")) for h in hosts], [False, False, True, False])
        self.assertNotIn("2" * 12, json.dumps(hosts))
        request = {"id": hosts[2]["id"], "ticket": hosts[2]["ticket"]}
        self.probes.clear()
        result = self.manager.repair(request)
        self.assertEqual(result["outcome"], "verified")
        self.assertEqual(set(self.probes), {"desk-2"})
        self.assertEqual(self.writes, ["desk-2"])
        with self.assertRaises(fleet.Conflict):
            self.manager.repair(request)
        self.assertEqual(self.writes, ["desk-2"])

    def test_public_roster_is_four_devices_and_read_only_by_default(self):
        template = Path(__file__).resolve().parents[1] / "templates/fleet.example.json"
        self.path.write_bytes(template.read_bytes())
        entries = json.loads(self.path.read_bytes())["hosts"]
        self.assertEqual(len(entries), 4)
        self.assertEqual(sum(h.get("ssh") is None for h in entries), 1)
        self.assertFalse(any({"verify_cmd", "device"} & h.keys() for h in entries))
        for i, entry in enumerate(entries[1:], 1):
            status = reply(str(i) * 12, True)
            if entry["platform"] == "windows":
                status["system"] = "windows"
            self.peers[entry["ssh"]] = status
        items = self.manager.snapshot()["hosts"]
        self.assertEqual([row["access"] for row in items], ["local", "read", "read", "read"])
        self.assertFalse(any(row.get("ticket") for row in items))

    def test_read_only_upgrade_and_changed_device(self):
        self.add(code="")
        self.assertFalse(self.manager.snapshot()["hosts"][1].get("ticket"))
        data = json.loads(self.path.read_bytes())
        alias = data["hosts"][1]
        alias["verify_cmd"] = "private-value"
        data["note"] = "keep exact value"
        self.path.write_text(json.dumps(data), encoding="utf-8")
        view = self.manager.snapshot()
        with self.assertRaises(fleet.Conflict):
            self.add()
        self.manager.pair({"id": alias["id"], "revision": view["revision"], "code": "2" * 12,
                           "platform": "posix"})
        saved = json.loads(self.path.read_bytes())
        self.assertEqual(saved["note"], data["note"])
        self.assertEqual(saved["hosts"][1]["verify_cmd"], "private-value")
        self.assertTrue(self.manager.snapshot()["hosts"][1]["ticket"])
        self.peers["desk-2"]["device"] = "1" * 12
        row = self.manager.snapshot()["hosts"][1]
        self.assertFalse(row.get("ticket"))
        self.assertEqual(row["access"], "changed")
        self.assertNotIn("private-value", json.dumps(row))

    def test_remote_mismatch_rechecked_on_device(self):
        action = self.action()
        self.peers["desk-2"]["device"] = "a" * 12
        self.assertEqual(self.manager.repair(action)["outcome"], "stale")
        self.assertFalse(self.writes)

    def test_revision_race_and_malformed_input_never_replace_existing_data(self):
        stale = self.manager.snapshot()["revision"]
        self.add()
        before = self.path.read_bytes()
        with self.assertRaises(fleet.Conflict):
            self.add(1, revision=stale)
        self.assertEqual(before, self.path.read_bytes())
        for data in (b"wrong", b"[]", b'{"hosts":[{},{}]}', b'{"hosts":"no"}',
                     b'{"hosts":[{"id":"a"},{"id":"a","ssh":"desk-3"}]}',
                     b'{"hosts":[{"id":"desk","ssh":false}]}',
                     b'{"hosts":[{"id":"desk","ssh":""}]}',
                     b'{"hosts":[{"id":"desk","ssh":"desk-1","platform":{"unexpected":true}}]}',
                     b'{"schema_version":2,"hosts":[]}'):
            self.path.write_bytes(data)
            with self.assertRaises(fleet.Conflict):
                self.manager.snapshot()
            with self.assertRaises(fleet.Conflict):
                self.add(1, revision=stale)
            self.assertEqual(data, self.path.read_bytes())

    def test_unpaired_and_invalid_names_never_enrolled(self):
        with self.assertRaises(fleet.Conflict):
            self.add(1, code="2" * 12)
        with self.assertRaises(fleet.Unavailable):
            self.add(4)
        self.probes.clear()
        for entry in ({"name": "\n"}, {"name": "ab\u202ec"}, {"ssh": "-oX"}, {"ssh": "x@host"},
                      {"ssh": "two;args"}, {"ssh": "desk-1 "}, {"platform": "custom"},
                      {"command": "arbitrary"}, {"code": "x" * 12}, {"verify_cmd": "never"}, {"ssh": []}):
            body = dict(name="Mac", ssh="desk-1", platform="posix", code="", revision=self.manager.snapshot()["revision"])
            with self.subTest(entry=entry), self.assertRaises(ValueError):
                self.manager.add({**body, **entry})
        self.assertFalse(self.probes)
        self.assertFalse(self.path.exists())

    def test_broken_peer_does_not_hide_healthy_or_create_actions(self):
        self.add(1)
        self.add(2)
        self.add(3)
        self.peers["desk-2"]["reason"] = "private-value"
        self.peers.pop("desk-3")
        hosts = self.manager.snapshot()["hosts"]
        self.assertEqual([h["state"] for h in hosts], ["unconfigured", "ok", "unknown", "offline"])
        self.assertFalse(any(h.get("ticket") for h in hosts))
        self.assertNotIn("private-value", json.dumps(hosts))

    def test_stale_target_expired_plan_and_wrong_id(self):
        action = self.action()
        with self.assertRaises(fleet.Conflict):
            self.manager.repair(dict(action, id="local"))
        action["ticket"] = self.manager.snapshot()["hosts"][1]["ticket"]
        with self.assertRaises(ValueError):
            self.manager.repair(dict(action, command="ignored"))
        with patch.object(fleet.time, "monotonic", return_value=fleet.time.monotonic() + 90):
            with self.assertRaises(fleet.Conflict):
                self.manager.repair(action)
        action["ticket"] = self.manager.snapshot()["hosts"][1]["ticket"]
        self.path.write_text(self.path.read_text(encoding="utf-8").replace("desk-2", "desk-3"), encoding="utf-8")
        with self.assertRaises(fleet.Conflict):
            self.manager.repair(action)
        self.assertFalse(self.writes)

    def test_timeout_must_not_claim_success_or_retry(self):
        action = self.action()
        self.remote.side_effect = subprocess.TimeoutExpired("ssh", 1)
        self.assertEqual(self.manager.repair(action)["outcome"], "unconfirmed")
        with self.assertRaises(fleet.Conflict):
            self.manager.repair(action)
        self.assertFalse(self.writes)

    def test_false_success_requires_new_inspection(self):
        action = self.action()
        self.remote.side_effect = lambda a, p, request=None: (
            {"outcome": "verified"} if request else self.peers[a])
        self.assertEqual(self.manager.repair(action)["outcome"], "incomplete")

    def test_simultaneous_replay_writes_once(self):
        action = self.action()
        start = threading.Barrier(2)
        def recover(_):
            start.wait(3)
            try:
                return self.manager.repair(action)["outcome"]
            except fleet.Conflict:
                return "refused"
        with concurrent.futures.ThreadPoolExecutor(2) as pool:
            self.assertCountEqual(pool.map(recover, [1, 2]), ["verified", "refused"])
        self.assertEqual(self.writes, ["desk-2"])

    def test_access_toggle_requires_fresh_revision(self):
        req = {"enabled": True, "revision": self.manager.snapshot()["revision"]}
        code = self.manager.access(req)["code"]
        self.assertRegex(code, "^[0-9a-f]{12}$")
        with self.assertRaises(fleet.Conflict):
            self.manager.access(dict(req, enabled=False))
        with self.assertRaises(ValueError):
            self.manager.access(dict(req, enabled="yes"))
        current = self.manager.snapshot()
        self.assertEqual(current["code"], code)
        self.assertFalse(self.manager.access({"enabled": False, "revision": current["revision"]})["code"])

    def test_corrupted_remote_code_is_not_a_local_device_or_a_button(self):
        self.add()
        data = json.loads(self.path.read_bytes())
        data["hosts"][1]["device"] = ""
        self.path.write_text(json.dumps(data), encoding="utf-8")
        self.assertFalse(self.manager.snapshot()["hosts"][1].get("ticket"))
        self.assertFalse(self.writes)

    def test_orphaned_ticket_is_rejected_after_access_is_revoked(self):
        action = self.action()
        self.peers["desk-2"]["device"] = ""
        self.assertEqual(self.manager.repair(action)["outcome"], "stale")
        self.assertFalse(self.writes)


class FixedTransportTests(unittest.TestCase):
    def test_enrolled_windows_peers_work_in_the_existing_desktop_probe(self):
        probe = load_mod("enrolled_probe", "bin/wnk-fleet-probe.py")
        with patch.object(subprocess, "run", return_value=subprocess.CompletedProcess([], 1)) as run:
            probe.probe_remote_ssh({"ssh": "desk-1", "platform": "windows"})
            self.assertEqual(run.call_args.args[0][-1], fleet.PROGRAM["windows"] + " verify --offline")
            self.assertIn("StrictHostKeyChecking=yes", run.call_args.args[0])
            probe.probe_remote_ssh({"ssh": "desk-2", "platform": "posix"}, live=True)
            self.assertEqual(run.call_args.args[0][-1], "~/.local/bin/wnk verify --live")

    def test_static_target_no_agent_forwarding_no_shell_or_secrets(self):
        request = {"device": "1" * 12, "revision": "f" * 64}
        for platform, command in (("posix", "~/.local/bin/wnk"),
                                  ("windows", r".\.config\workstation-net-kit\cli\wnk.cmd")):
            def run(argv, **kw):
                self.assertEqual(argv[-2:], ["desk-1", command + " device recover"])
                self.assertIn("StrictHostKeyChecking=yes", argv)
                self.assertIn("ClearAllForwardings=yes", argv)
                self.assertIn("ForwardAgent=no", argv)
                self.assertIn("BatchMode=yes", argv)
                self.assertNotIn(request["device"], " ".join(argv))
                self.assertFalse(kw.get("shell"))
                self.assertEqual(json.load(kw["stdin"]), request)
                kw["stdout"].write(b'{"outcome":"verified"}')
                return subprocess.CompletedProcess(argv, 0)
            with patch.object(subprocess, "run", side_effect=run):
                self.assertEqual(fleet.remote("desk-1", platform, request), {"outcome": "verified"})

    @unittest.skipUnless(os.name == "nt", "Windows bootstrap and OpenSSH login shells")
    def test_setup_exposes_a_fixed_entry_under_the_login_directory(self):
        repo = Path(__file__).resolve().parents[1]
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            source, profile = root / "project copy", root / "test user"
            profile.mkdir()
            for folder in ("bin", "bootstrap", "templates"):
                shutil.copytree(repo / folder, source / folder)
            env = dict(os.environ, USERPROFILE=str(profile), HOME=str(profile))
            setup = ["powershell.exe", "-NoProfile", "-NonInteractive", "-File",
                     str(source / "bootstrap/setup-windows.ps1"), "-Name", "example", "-RemoteDesktop", "none"]
            for _ in range(2):
                subprocess.run(setup, cwd=root, env=env, check=True, capture_output=True, timeout=25)
            program = fleet.PROGRAM["windows"]
            self.assertTrue((profile / program).samefile(source / "bin/wnk.cmd"))
            line = program + " device --help"
            for command in ("cmd.exe /d /c " + line, ["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", line]):
                result = subprocess.run(command, cwd=profile, env=env, capture_output=True, timeout=15)
                self.assertEqual(result.returncode, 0)
                self.assertIn(b"recover", result.stdout)

    def test_bad_transport_data_exits_closed(self):
        for raw, rc in ((b'{"outcome":"verified"}', 1), (b"garbled", 0), (b" " * 8193 + b"{}", 0)):
            def run(argv, **kw):
                kw["stdout"].write(raw)
                return subprocess.CompletedProcess(argv, rc)
            with patch.object(subprocess, "run", side_effect=run), self.assertRaises(fleet.Unavailable):
                fleet.remote("desk-1", "posix")
