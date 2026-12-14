#!/usr/bin/env python3
from __future__ import annotations

import importlib.util
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent.parent


def load(name: str, path: str):
    spec = importlib.util.spec_from_file_location(name, ROOT / path)
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


P = load("wnk_presentation", "bin/wnk-presentation.py")
F = load("wnk_fleet_probe", "bin/wnk-fleet-probe.py")


class TestPresentation(unittest.TestCase):
    def test_independent_views_agree_on_the_same_fixture(self):
        ui = load("check_ui", "bin/wnk-ui.py")
        verify = ui._load_sibling("wnk_verify", "wnk-verify.py")
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            config = root / "fixture.json"
            config.write_text("{}", encoding="utf8")
            for report in ({"ok": True, "issues": []}, {"ok": True},
                           {"ok": True, "issues": [{"code": "per-app-router-inactive", "blocking": False}]},
                           {"ok": False, "issues": [{"code": "notice", "blocking": False},
                                                    {"code": "proxy-down", "blocking": True}]}):
                with patch.object(verify, "run_verify", return_value=report) as run, \
                        patch.object(F, "_load_verify", return_value=SimpleNamespace(run_verify=run)), \
                        patch.object(ui.time, "time", return_value=1000):
                    web = ui.build_status_payload(str(config), td)
                    fleet = F.run_fleet_probe(root / "empty.json", config)
                self.assertEqual(web["presentation"], fleet["hosts"][0]["presentation"])
                self.assertEqual(run.call_count, 2)
                for call in run.call_args_list:
                    self.assertTrue(call.kwargs["offline"] and not call.kwargs["live"])

    def test_malformed_expected_country_is_never_positive_exit_evidence(self):
        for invalid in (False, 0, [], {}):
            probe = {"ok": True, "country": "US", "expected_country": invalid, "fail_closed_ok": True}
            proposal = {"timestamp": 1000, "configured": True,
                        "report": {"ok": True, "issues": [], "live_egress": probe}}
            self.assertEqual(P.build_presentation(proposal)["live"], "unknown")
    def test_unconfigured(self):
        got = P.build_presentation({"configured": False, "timestamp": 10, "report": None})
        self.assertEqual(got, {"version": 1, "sampled_at": 10, "local": "unconfigured", "live": "not_run", "warnings": 0, "primary_issue": None})

    def test_pass_warning_blocked_and_live(self):
        base = {"timestamp": 20, "configured": True, "report": {"ok": True, "issues": []}}
        self.assertEqual(P.build_presentation(base)["local"], "pass")
        warning = {**base, "report": {"ok": True, "issues": [{"code": "tailscale-exit-active", "blocking": False}]}}
        p = P.build_presentation(warning)
        self.assertEqual((p["local"], p["warnings"], p["primary_issue"]), ("warning", 1, "tailscale-exit-active"))
        blocked = {**base, "report": {"ok": False, "issues": [{"code": "proxy-down", "blocking": True}]}}
        self.assertEqual(P.build_presentation(blocked)["local"], "blocked")
        live = {**base, "report": {"ok": True, "issues": [], "live_egress": {"ok": True, "fail_closed_ok": True, "country": "US", "expected_country": "US"}}}
        self.assertEqual(P.build_presentation(live)["live"], "pass")
        self.assertEqual(P.build_presentation({**base, "report": {"ok": True, "issues": [], "live_egress": {"ok": False}}})["live"], "failed")

    def test_malformed_is_unknown_and_safe_issue_code(self):
        got = P.build_presentation({"configured": True, "timestamp": "bad", "report": {"ok": "yes", "issues": [{"code": "../../secret", "blocking": True}]}})
        self.assertEqual((got["local"], got["sampled_at"], got["primary_issue"]), ("unknown", None, None))

    def test_failed_exit_sample_is_not_a_local_service_failure(self):
        issue = {"code": "egress-country-mismatch", "blocking": True}
        report = {"ok": False, "issues": [issue], "live_egress": {
            "ok": True, "country": "CA", "expected_country": "US", "fail_closed_ok": True}}
        payload = {"configured": True, "timestamp": 999, "report": report}
        summary = P.build_presentation(payload)
        self.assertEqual((summary["local"], summary["live"]), ("pass", "failed"))
        report["issues"].append({"code": "proxy-down", "blocking": True})
        summary = P.build_presentation(payload)
        self.assertEqual((summary["local"], summary["primary_issue"]), ("blocked", "proxy-down"))
        self.assertFalse(report["ok"])  # keep the original gate unchanged

    def test_incomplete_fleet_reports_do_not_count_as_healthy(self):
        host = F.summarize_verify_report("test", "example", {"ok":True}, 5)
        self.assertNotEqual(host["presentation"]["local"], "pass")

    def test_fleet_unconfigured_state_is_explicit_and_counts_are_disjoint(self):
        with tempfile.TemporaryDirectory() as td:
            report = F.run_fleet_probe(Path(td) / "missing-fleet.json", Path(td) / "no-machine.json")
        self.assertEqual(report["hosts"][0]["presentation"]["local"], "unconfigured")
        states = report["summary"]["presentation"]
        self.assertEqual(sum(states.values()), report["summary"]["total"])

    def test_incomplete_report_cannot_be_green(self):
        data = {"timestamp": 1000, "configured": True, "report": {"ok": True}}
        self.assertEqual(P.build_presentation(data)["local"], "unknown")
        data["report"].update(issues=[], live_egress={"ok": True, "fail_closed_ok": True})
        self.assertEqual(P.build_presentation(data)["live"], "unknown")
        self.assertEqual(P.build_presentation({**data, "timestamp": 10**500})["local"], "unknown")


if __name__ == "__main__":
    unittest.main()
