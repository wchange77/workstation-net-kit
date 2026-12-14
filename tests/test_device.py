"""Real WNK transactions against isolated settings and fake operating-system services."""
from __future__ import annotations

import io
import json
import os
import socket
import subprocess
import sys
import tempfile
import time
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

from test_safe_apply import FakeMacOS, FakeWindows, load_mod

device = load_mod("wnk_device", "bin/wnk-device.py")


def check(*codes):
    return {
        "ok": not codes, "issues": [{"blocking": True, "code": code, "message": "never-forward"} for code in codes],
        "mihomo": {"listening": not codes, "controller_ok": not codes, "controller_loopback": True, "port": 7897},
        "mihomo_config": {"port": 7897}, "machine": "never-forward",
    }


class DeviceTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.config = self.root / "machine.json"
        self.config.write_text('{"proxy":{"enabled":true}}', encoding="utf-8")
        self.state = self.root / "net-fuse"
        self.state.mkdir()
        self.system = "linux"
        self.report = check()
        self.started = False
        self.calls = []
        self.unit = "inactive"
        self.endpoint = device.Device(self.config, self.state, runner=self.run_os)
        for p in (patch.object(device.platform, "system", side_effect=lambda: self.system),
                  patch.object(device.verify, "run_verify", side_effect=lambda cfg, **kw: self.report),
                  patch.object(device.safe, "_refresh_wininet_proxy"),
                  patch.object(device.time, "sleep", return_value=None)):
            p.start()
            self.addCleanup(p.stop)

    def run_os(self, argv):
        self.calls.append(argv)
        if "show" in argv:
            return 0, f"LoadState=loaded\nActiveState={self.unit}", ""
        if "start" in argv:
            self.started = True
            self.unit = "active"
            self.report = check()
            return 0, "", ""
        raise AssertionError(argv)

    def request(self):
        result = self.endpoint.inspect()
        self.assertNotIn("never-forward", json.dumps(result))
        return {key: result[key] for key in ("device", "revision")}

    def test_missing_or_broken_config_is_not_a_repair(self):
        empty = device.Device(self.root / "absent", self.state)
        self.assertEqual(empty.inspect()["state"], "unconfigured")
        self.config.write_text("{", encoding="utf-8")
        self.assertEqual(self.endpoint.inspect()["state"], "unknown")
        self.assertEqual(self.endpoint.inspect()["action"], "")

    def test_stopped_existing_service_only_then_reread(self):
        self.report = check("proxy-down")
        self.assertEqual(self.endpoint.inspect()["action"], "start")
        plan = self.request()
        self.assertFalse(self.started)
        self.assertEqual(self.endpoint.recover(plan, local=True)["outcome"], "verified")
        self.assertTrue(self.started)
        starts = [a for a in self.calls if "start" in a]
        self.assertEqual(len(starts), 1)
        self.assertEqual(starts[0][-2:], ["start", "mihomo.service"])
        self.assertIn("--user", starts[0])
        self.assertEqual(self.endpoint.recover(plan, local=True)["outcome"], "stale")

    def test_no_blind_start_or_restart(self):
        for condition in ["active", "activating", "deactivating", "unknown"]:
            self.unit = condition
            self.report = check("proxy-down")
            self.assertFalse(self.endpoint.inspect()["action"])
        self.unit = "failed"
        self.report = check("proxy-down", "controller-exposed")
        self.assertFalse(self.endpoint.inspect()["action"])
        self.report = check("proxy-down")
        self.report["mihomo_config"]["port"] += 1
        self.assertFalse(self.endpoint.inspect()["action"])
        self.assertFalse(self.started)

    def test_ssh_cannot_write_without_local_consent_or_after_revoke(self):
        self.report = check("proxy-down")
        self.assertEqual(self.endpoint.recover(self.request())["outcome"], "stale")
        before = self.endpoint.set_access(True)
        plan = self.request()
        self.endpoint.set_access(False)
        after = self.endpoint.set_access(True)
        self.assertNotEqual(before, after)
        self.assertEqual(self.endpoint.recover(plan)["outcome"], "stale")
        plan = self.request()
        self.config.write_text('{"proxy":{"enabled":true},"changed":1}', encoding="utf-8")
        self.assertEqual(self.endpoint.recover(plan)["outcome"], "stale")
        self.assertFalse(self.started)
        self.assertEqual(self.endpoint.recover(self.request())["outcome"], "verified")

    def test_new_fault_and_extra_commands_rejected(self):
        self.report = check("proxy-down")
        plan = self.request()
        self.assertEqual(self.endpoint.recover(dict(plan, command="ignored"), local=True)["outcome"], "stale")
        self.report = check("proxy-down", "tailscale-exit-loop")
        self.assertEqual(self.endpoint.recover(plan, local=True)["outcome"], "stale")
        self.assertFalse(self.started)

    def test_process_success_is_not_health(self):
        self.report = check("proxy-down")
        self.endpoint.runner = lambda argv: (0, "LoadState=loaded\nActiveState=inactive", "")
        status = self.endpoint.recover(self.request(), local=True)
        self.assertEqual(status["outcome"], "incomplete")
        self.endpoint.runner = lambda argv: ((1, "", "never-forward") if "start" in argv else self.run_os(argv))
        status = self.endpoint.recover(self.request(), local=True)
        self.assertEqual(status["outcome"], "failed")
        self.assertNotIn("never-forward", json.dumps(status))

    def test_changed_config_or_ambiguous_listener_cannot_confirm_a_start(self):
        for changed in (True, False):
            self.report = check("proxy-down")
            self.unit = "inactive"
            def runner(argv):
                result = self.run_os(argv)
                if "start" in argv:
                    if changed:
                        self.config.write_text('{"proxy":{"enabled":true},"new":1}', encoding="utf-8")
                    else:
                        self.report["mihomo"]["controller_ok"] = False
                return result
            self.endpoint.runner = runner
            self.assertEqual(self.endpoint.recover(self.request(), local=True)["outcome"], "incomplete")

    def test_malformed_snapshot_cannot_redirect_a_write(self):
        _, snap, tx = self.arm("windows")
        snap["items"][0]["enable"] = True
        tx["snapshot_sha256"] = device.safe.snapshot_digest(snap)
        self.save(snap, tx)
        self.assertFalse(self.endpoint.inspect()["action"])
        _, snap, tx = self.arm("windows")
        snap["items"][0]["key"] = "other-settings"
        tx["snapshot_sha256"] = device.safe.snapshot_digest(snap)
        self.save(snap, tx)
        self.assertFalse(self.endpoint.inspect()["action"])
        _, snap, tx = self.arm()
        snap["items"][0]["bypass"] = "not a list"
        tx["snapshot_sha256"] = device.safe.snapshot_digest(snap)
        self.save(snap, tx)
        self.assertFalse(self.endpoint.inspect()["action"])

    def test_known_service_names_only(self):
        for system, probe, expected in [
                ("windows", "STATE              : 1  STOPPED", ["start", "mihomo"]),
                ("darwin", "state = not running", ["kickstart", "gui/501/homebrew.mxcl.mihomo"])]:
            with self.subTest(system=system), patch.object(device.os, "getuid", create=True, return_value=501):
                self.system = system
                self.report = check("proxy-down")
                calls = []

                def runner(argv):
                    calls.append(argv)
                    return 0, probe, ""

                self.endpoint.runner = runner
                self.endpoint.recover(self.request(), local=True)
                self.assertTrue(any(a[-2:] == expected for a in calls))
                self.assertFalse(any("-k" in a for a in calls))

    def test_windows_service_state_uses_only_unambiguous_code_and_word(self):
        for text in ("STATE : 1 STOPPED", "STATE : 1 STOPPED\r\n", "状态 : 1  STOPPED",
                     "状态 : 1  STOPPED".encode("gbk").decode("utf-8", "replace")):
            self.assertTrue(device.service_start("windows", lambda _: (0, text, "")))
        for text in ("STATE: 4 RUNNING", "STATE: 1 STOP_PENDING", "STATE: 10 STOPPED", "STATE: 1 STOPPED BY USER"):
            self.assertFalse(device.service_start("windows", lambda _: (0, text, "")))

    def test_settings_damaged_during_post_check_do_not_mask_a_write(self):
        self.report = check("proxy-down")
        def runner(argv):
            result = self.run_os(argv)
            if "start" in argv:
                self.config.write_text("{", encoding="utf-8")
            return result
        self.endpoint.runner = runner
        self.assertEqual(self.endpoint.recover(self.request(), local=True)["outcome"], "incomplete")
        self.assertTrue(self.started)

    def test_cli_uses_own_profile_and_only_bounded_recovery_requests(self):
        repo = Path(__file__).resolve().parents[1]
        env = dict(os.environ, HOME=str(self.root), USERPROFILE=str(self.root))

        def cli(*args, data=b"", rc=0):
            result = subprocess.run([sys.executable, "-B", str(repo / "bin/wnk-cli.py"), "device", *args],
                                    env=env, input=data, capture_output=True, timeout=15)
            self.assertEqual(result.returncode, rc, result.stderr[:128])
            return json.loads(result.stdout)

        self.assertEqual(cli("status")["state"], "unconfigured")
        code = cli("enable")["device"]
        self.assertEqual(cli("status")["device"], code)
        self.assertEqual(cli("disable")["device"], "")
        for data in (b"", b"{", b"[]", b'{}' + b' ' * 511, b'{}' + b' ' * 512 + b'{}'):
            self.assertIn("error", cli("recover", data=data, rc=2))
        if os.name != "nt":
            help_text = subprocess.check_output(["bash", str(repo / "bin/wnk"), "help"], env=env)
            self.assertIn(b"lock-config", help_text)

    def arm(self, system="darwin", status="armed", seconds=-10):
        self.system = system
        fake = FakeMacOS() if system == "darwin" else FakeWindows()
        self.endpoint.runner = fake
        plan = device.safe.build_plan({}, str(self.state), plat="win32" if system == "windows" else system, runner=fake)
        snap = device.safe.snapshot_current(plan, runner=fake)
        transaction = {"status": status, "deadline": time.time() + seconds, "host": socket.gethostname(),
                       "token": "ab" * 8, "armed_at": time.time() - 60, "snapshot_sha256": device.safe.snapshot_digest(snap)}
        self.save(snap, transaction)
        return fake, snap, transaction

    def save(self, snap, transaction):
        for name, data in (("snapshot.json", snap), ("fuse.json", transaction)):
            (self.state / name).write_text(json.dumps(data), encoding="utf-8")

    def test_recovery_restores_real_fuse_and_checks_again(self):
        for system in ("darwin", "windows"):
            fake, snap, _ = self.arm(system, "rollback_failed")
            if system == "darwin":
                fake.bypass = ["changed"]
            else:
                fake.reg[(snap["items"][0]["key"], "ProxyEnable")] = ("REG_DWORD", "0x1")
            before = self.endpoint.inspect()
            self.assertEqual(before["action"], "restore")
            self.assertNotIn("ab" * 8, json.dumps(before))
            self.assertEqual(self.endpoint.recover(self.request(), local=True)["outcome"], "verified")
            self.assertEqual(json.loads((self.state / "fuse.json").read_bytes())["status"], "rolled_back")
            if system == "darwin":
                self.assertEqual(fake.bypass, ["localhost"])
            else:
                self.assertEqual(fake.reg[(snap["items"][0]["key"], "ProxyEnable")][1], "0x0")

    def test_active_and_tampered_transactions_fail_closed(self):
        self.report = check("proxy-down")
        self.arm(seconds=90)
        self.assertEqual(self.endpoint.inspect()["state"], "waiting")
        _, snap, tx = self.arm()
        ticket = self.request()
        snap["items"][0]["bypass"] = ["changed"]
        self.save(snap, tx)
        self.assertEqual(self.endpoint.recover(ticket, local=True)["outcome"], "stale")
        self.assertFalse(self.endpoint.inspect()["action"])
        for corrupt in ({}, {"status": "armed"}, {"status": "rollback_failed"}, dict(tx, host="different")):
            self.save(snap, corrupt)
            self.assertFalse(self.endpoint.inspect()["action"])
        self.assertFalse(self.started)

    def test_restore_failed_or_unconfirmed_is_not_success(self):
        fake, _, _ = self.arm()
        fake.fail_restore = True
        self.assertEqual(self.endpoint.recover(self.request(), local=True)["outcome"], "failed")
        fake.fail_restore = False
        fake.bypass = ["changed"]
        self.report = check("egress-dead")
        self.assertEqual(self.endpoint.recover(self.request(), local=True)["outcome"], "incomplete")
        self.assertEqual(fake.bypass, ["localhost"])

    def test_applied_snapshot_reaches_recovery_and_checks_live_settings(self):
        path = Path(__file__).resolve().parents[1] / "templates/machine.example.json"
        self.config.write_bytes(path.read_bytes())
        for self.system, plat, fake in (("darwin", "darwin", FakeMacOS()), ("windows", "win32", FakeWindows())):
            with self.subTest(platform=plat), patch.dict(os.environ, {"WNK_SKIP_PORT_CHECK": "1"}), redirect_stdout(io.StringIO()):
                self.endpoint.runner = fake
                rc = device.safe.main(
                    ["apply", "--config", str(self.config), "--state-dir", str(self.state)],
                    runner=fake, plat=plat, spawn_watcher=lambda *a: os.getpid())
                self.assertEqual(rc, 0)
                self.assertEqual(self.endpoint.inspect()["state"], "waiting")
                with patch.object(device.time, "time", return_value=time.time() + 90):
                    self.assertEqual(self.endpoint.inspect()["action"], "restore")
                    self.assertEqual(self.endpoint.recover(self.request(), local=True)["outcome"], "verified")

    def test_silent_os_failure_keeps_retry_visible(self):
        fake, _, _ = self.arm()
        fake.bypass = ["other"]
        self.endpoint.runner = lambda argv: ((0, "", "") if "-setproxybypassdomains" in argv else fake(argv))
        self.assertEqual(self.endpoint.recover(self.request(), local=True)["outcome"], "failed")
        self.assertEqual(self.endpoint.inspect()["reason"], "retry")
