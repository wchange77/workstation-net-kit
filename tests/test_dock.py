"""Direct desktop actions: no live configuration, network calls or system writes."""
import io
import json
import os
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

from test_safe_apply import load_mod
from test_fleet_control import reply

dock = load_mod("wnk_dock", "bin/wnk-dock.py")
probe = load_mod("dock_probe", "bin/wnk-fleet-probe.py")


class DirectTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.path = self.root / "fleet.json"
        self.cfg = self.root / "machine.json"
        self.controller = dock.control.Fleet(self.cfg, self.root / "state", self.path)
        self.hosts = [
            {"local": True, "id": "work", "platform": "windows", "name": "工作室"},
            {"id": "book", "ssh": "light", "platform": "darwin", "verify_cmd": "do-not-run"},
            {"id": "lab", "ssh": "bench", "platform": "linux", "device": "1"*12},
            {"id": "studio", "ssh": "desk", "platform": "windows"},
        ]
        self.save()
        self.status = reply("1"*12, True)
        self.writes = []
        self.peers = []
        self.mocks = [patch.object(dock.control, "remote", side_effect=self.peer),
                      patch.object(self.controller.local, "inspect", return_value=reply("")),
                      patch.object(probe, "load_dock", return_value=dock),
                      patch.object(dock, "controller", return_value=self.controller)]
        for mock in self.mocks:
            mock.start()
            self.addCleanup(mock.stop)

    def save(self):
        self.path.write_text(json.dumps({"schema_version": 1, "hosts": self.hosts}), encoding="utf-8")

    def peer(self, alias, platform, request=None):
        self.peers.append((alias, platform))
        if alias == "desk":
            raise OSError("private-value")
        if alias != "bench":
            return dict(reply("2"*12, True), system="darwin")
        if request is not None:
            self.assertEqual(request, {"revision": self.status["revision"], "device": self.status["device"]})
            self.writes.append(alias)
            self.status = reply("1"*12)
            return {"outcome": "verified"}
        return dict(self.status)

    def report(self, progress=None):
        return probe.run_fleet_probe(self.path, self.cfg, dock=True, progress=progress)

    def intent(self):
        return self.report()["hosts"][2]["proof"]

    def confirm(self, proof, consent=None, name="lab"):
        with redirect_stdout(io.StringIO()) as lines:
            result = dock.repair(self.controller, name, proof, consent)
        return lines.getvalue(), result

    def test_registered_devices_connect_and_old_roster_is_unchanged(self):
        before = self.path.read_bytes()
        partial = []
        report = self.report(partial.append)
        self.assertEqual(self.path.read_bytes(), before)
        self.assertEqual([h["id"] for h in partial[0]["hosts"]], ["work"])
        self.assertEqual(partial[0]["summary"]["pending"], 3)
        self.assertEqual(report["summary"]["offline"], 1)
        self.assertEqual(report["summary"]["errors"], 3)
        self.assertCountEqual(self.peers, [("light", "posix"), ("desk", "windows"), ("bench", "posix")])
        self.assertNotIn("do-not-run", json.dumps(report))
        self.assertNotIn("private-value", json.dumps(report))
        self.assertNotIn("1"*12, json.dumps(report))
        self.assertFalse(self.writes)
        local, readonly, broken, offline = report["hosts"]
        self.assertTrue(local["local"] and local["ok"])
        self.assertEqual(readonly["action"], "")
        self.assertIn("只读", readonly["note"])
        self.assertEqual(broken["action"], "start")
        self.assertTrue(broken["brief"])
        self.assertRegex(broken["proof"], "^[a-f0-9]{64}$")
        self.assertFalse(offline["reachable"])
        self.assertFalse(offline["proof"])

    def test_cancel_then_confirm_only_named_row_and_reject_replay(self):
        proof = self.intent()
        self.peers.clear()
        self.assertEqual(self.confirm(proof, lambda: "cancelled"), ("ready\n", "cancelled"))
        self.assertEqual(self.confirm(proof, lambda: "expired"), ("ready\n", "expired"))
        self.assertEqual(self.confirm(proof, lambda: "confirm", "book"), ("", "stale"))
        self.assertFalse(self.writes)
        self.peers.clear()
        self.assertEqual(self.confirm(proof, lambda: "confirm"), ("ready\n", "verified"))
        self.assertEqual(self.writes, ["bench"])
        self.assertEqual(set(self.peers), {("bench", "posix")})
        self.assertEqual(self.confirm(proof, lambda: "confirm"), ("", "stale"))
        self.assertEqual(self.writes, ["bench"])

    def test_revocation_and_target_changes_block_even_while_confirming(self):
        proof = self.intent()
        self.status["device"] = "3"*12
        self.assertEqual(self.confirm(proof), ("", "stale"))
        self.status["device"] = "1"*12
        self.status["revision"] = "a"*64
        self.assertEqual(self.confirm(proof), ("", "stale"))
        self.status["revision"] = "b"*64

        def race():
            self.hosts[2]["ssh"] = "elsewhere"
            self.save()
            return "confirm"

        self.assertEqual(self.confirm(proof, race), ("ready\n", "stale"))
        self.assertFalse(self.writes)

    def test_refuse_ambiguous_local_and_platform_and_invalid_proof(self):
        valid = list(self.hosts)
        for bad in ({"id": "other", "local": True, "ssh": "elsewhere"},
                    {"id": "other", "local": True}, {"id": "other", "ssh": "two", "platform": "other"}):
            self.hosts = valid + [bad]
            self.save()
            with self.assertRaises(dock.control.Conflict):
                self.report()
        self.assertEqual(self.confirm("xyz"), ("", "stale"))
        self.assertFalse(self.peers)

    def test_no_device_is_enrolled_by_a_click(self):
        self.hosts = []
        self.save()
        before = self.path.read_bytes()
        self.assertEqual(len(self.report()["hosts"]), 1)
        self.assertEqual(self.path.read_bytes(), before)
        self.assertFalse(self.writes or self.peers)

    def test_local_partial_has_no_button_and_timeout_is_not_success(self):
        stopped = reply("", True)
        self.controller.local.inspect.return_value = stopped
        early = []
        first = self.report(early.append)["hosts"][0]
        self.assertFalse(early[0]["hosts"][0]["proof"])
        self.assertFalse(early[0]["hosts"][0]["action"])
        with patch.object(self.controller.local, "recover", return_value={"outcome": "verified"}) as action:
            # Even a successful return must survive a fresh read of the same target.
            self.assertEqual(self.confirm(first["proof"], lambda: "confirm", "work"), ("ready\n", "incomplete"))
            action.assert_called_once_with({"device": "", "revision": "b"*64}, local=True)
        self.assertFalse(self.writes)

    def test_missing_alias_and_read_only_peer_cannot_request_local_repair(self):
        self.hosts[0].pop("local")
        self.save()
        with self.assertRaises(dock.control.Conflict):
            self.report()
        self.hosts[0]["local"] = True
        self.hosts[2].pop("device")
        self.save()
        row = self.report()["hosts"][2]
        self.assertFalse(row["proof"] or row["action"])
        self.assertEqual(self.confirm("e"*64, lambda: "confirm"), ("", "stale"))
        self.assertFalse(self.writes)

    def test_read_only_connect_never_falls_back_to_a_custom_command(self):
        with patch.object(probe, "probe_remote_ssh", side_effect=AssertionError("legacy command")), \
             patch.object(dock.control, "remote", side_effect=OSError("disconnected")):
            report = self.report()
        self.assertEqual(report["summary"]["offline"], 3)
        self.assertTrue(report["hosts"][0]["ok"])
        self.assertFalse(any(h["action"] or h["proof"] for h in report["hosts"]))
        self.assertNotIn("disconnected", json.dumps(report))

    def test_pipe_framing_and_timeout(self):
        for payload, expected in [(b"confirm\n", "confirm"), (b"confirm\r\n", "confirm"),
                                  (b"\xef\xbb\xbfconfirm\r\n", "confirm"), (b"\xef\xbb\xbf", "cancelled"),
                                  (b" confirm\n", "cancelled"), (b"confirm!\n", "cancelled"),
                                  (b"yes\n", "cancelled"), (b"confirm", "cancelled"),
                                  (b"", "cancelled"), (None, "expired")]:
            rd, wr = os.pipe()
            try:
                if payload is not None:
                    os.write(wr, payload)
                    os.close(wr)
                    wr = None
                self.assertEqual(dock.consent(rd, .2), expected)
            finally:
                if wr is not None:
                    os.close(wr)
                os.close(rd)

    def test_real_empty_install_process_without_network(self):
        # The isolated profile has no inventory and cannot be paired.
        path = Path(probe.__file__)
        env = dict(os.environ, HOME=str(self.root), USERPROFILE=str(self.root),
                   WNK_FLEET="", WNK_CONFIG="", PYTHONUTF8="1")
        cfg = self.root / "isolated" / "machine.json"
        result = subprocess.run([sys.executable, "-B", path, "--config", cfg, "--progress", "--dock"],
                                capture_output=True, env=env, timeout=10, check=True)
        self.assertEqual(json.loads(result.stdout)["hosts"][0]["presentation"]["local"], "unconfigured")
        check = subprocess.run([sys.executable, "-B", dock.__file__, "--config", cfg,
                                "--repair", "local", "0"*64], input=b"confirm\n", capture_output=True,
                               env=env, timeout=10, check=True)
        self.assertEqual(check.stdout.strip(), b"stale")
        self.assertFalse(cfg.exists())
