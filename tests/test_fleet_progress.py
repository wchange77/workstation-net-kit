import importlib.util
import io
import json
import tempfile
import threading
import time
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest.mock import patch


ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("wnk_fleet_progress", ROOT / "bin" / "wnk-fleet-probe.py")
F = importlib.util.module_from_spec(spec)
assert spec and spec.loader
spec.loader.exec_module(F)


def host(name, ssh=None):
    out = {
        "id": name, "name": name, "reachable": True, "ok": True,
        "status": "ok", "presentation": {"local": "pass"},
    }
    if ssh:
        out["ssh"] = ssh
    return out


class FleetProgressTests(unittest.TestCase):
    def test_progress_is_local_first_and_final_is_unchanged(self):
        with tempfile.TemporaryDirectory() as td:
            fleet = Path(td) / "fleet.json"
            fleet.write_text(json.dumps({"hosts": [
                {"id": "remote", "ssh": "slow"}, {"id": "local"}, {"id": "remote2", "ssh": "slow2"},
            ]}), encoding="utf8")
            partial = []

            def fake(entry, default_config, live=False):
                if entry.get("ssh"):
                    time.sleep(0.02)
                return host(entry["id"], entry.get("ssh"))

            with patch.object(F, "probe_local", side_effect=lambda entry, default_config, live=False: fake(entry, default_config, live)), \
                 patch.object(F, "probe_remote_ssh", side_effect=lambda entry, live=False: fake(entry, None, live)):
                final = F.run_fleet_probe(fleet, Path(td) / "machine.json", progress=partial.append)

            self.assertEqual(len(partial), 1)
            self.assertTrue(partial[0]["partial"])
            self.assertEqual(partial[0]["pending"], 2)
            self.assertEqual(partial[0]["hosts"][0]["id"], "local")
            self.assertNotIn("partial", final)
            # The new display order must not change the regular fleet payload.
            self.assertEqual([h["id"] for h in final["hosts"]], ["remote", "local", "remote2"])
            self.assertEqual(final["summary"]["total"], 3)

    def test_no_head_of_line_blocking_or_false_all_clear(self):
        with tempfile.TemporaryDirectory() as td:
            fleet = Path(td) / "fleet.json"
            entries = [{"id": n, "ssh": n} for n in ("slow", "warn", "blocked")] + [{"id": "desk"}]
            fleet.write_text(json.dumps({"hosts": entries}), encoding="utf8")
            started = threading.Event()
            received = threading.Event()
            def local(entry, **kwargs):
                self.assertTrue(started.wait(1), "waiting for local delayed all the peers")
                return host(entry["id"])
            def remote(entry, **kwargs):
                started.set()
                if entry["id"] == "slow":
                    self.assertTrue(received.wait(1), "a slow peer hid the local result")
                    return F.unreachable_host("slow", "Slow", "timeout", 300)
                if entry["id"] == "warn":
                    return {**host("warn"), "status": "warn", "presentation":{"local":"warning"}}
                return {**host("blocked"), "ok": False, "status": "error", "presentation":{"local":"blocked"}}
            def early(value):
                self.assertTrue(value["partial"])
                self.assertEqual(value["summary"]["pending"], 3)
                self.assertEqual(value["summary"]["total"], 4)
                self.assertEqual(value["summary"]["ok"], 1)
                self.assertEqual(value["hosts"][0]["id"], "desk")
                self.assertIn("elapsed_ms", value)
                self.assertIn("collected_at", value)
                received.set()
            with patch.object(F, "probe_local", side_effect=local) as l, patch.object(F, "probe_remote_ssh", side_effect=remote) as r:
                final = F.run_fleet_probe(fleet, progress=early)
            self.assertTrue(received.is_set())
            self.assertEqual((l.call_count,r.call_count),(1,3))
            self.assertEqual([h["id"] for h in final["hosts"]], ["slow", "warn", "blocked", "desk"])
            summary = final["summary"]
            self.assertEqual((summary["ok"], summary["warnings"], summary["errors"], summary["offline"]), (2,1,2,1))
            self.assertEqual(sum(summary["presentation"].values()), 4)

    def test_cli_has_one_final_json_and_an_opt_in_stream(self):
        with tempfile.TemporaryDirectory() as td:
            fleet = Path(td) / "fleet.json"
            fleet.write_text(json.dumps({"hosts": [{"id":"desk"},{"id":"peer","ssh":"peer"}]}), encoding="utf8")
            args = ["--fleet",str(fleet),"--gate"]
            with patch.object(F, "probe_local", return_value=host("desk")), \
                 patch.object(F, "probe_remote_ssh", return_value=F.unreachable_host("peer","Peer","timeout",300)):
                for stream in (False,True):
                    out = io.StringIO()
                    with redirect_stdout(out):
                        self.assertEqual(F.main(args + (["--progress"] if stream else [])), 2)
                    rows = [json.loads(line) for line in out.getvalue().splitlines()]
                    self.assertEqual(len(rows), 2 if stream else 1)
                    self.assertNotIn("partial", rows[-1])
                    self.assertEqual(rows[-1]["summary"]["errors"], 1)
                    if stream:
                        self.assertEqual(rows[0]["summary"]["pending"], 1)

    def test_negative_or_incomplete_evidence_is_not_healthy(self):
        for report in [{"ok": "true"}, {"ok": True, "issues": None},
                       {"ok": True, "issues": [{"code":"other","blocking": True}]}]:
            self.assertFalse(F.summarize_verify_report("demo","Demo",report,1)["ok"])

    def test_single_host_does_not_emit_partial(self):
        with tempfile.TemporaryDirectory() as td:
            fleet = Path(td) / "fleet.json"
            fleet.write_text(json.dumps({"hosts": [{"id": "local"}]}), encoding="utf8")
            partial = []
            with patch.object(F, "probe_local", return_value=host("local")):
                final = F.run_fleet_probe(fleet, Path(td) / "machine.json", progress=partial.append)
            self.assertEqual(partial, [])
            self.assertEqual(final["summary"]["total"], 1)

    def test_progress_never_changes_gate_counts(self):
        with tempfile.TemporaryDirectory() as td:
            fleet = Path(td) / "fleet.json"
            fleet.write_text(json.dumps({"hosts": [{"id": "local"}, {"id": "remote", "ssh": "x"}]}), encoding="utf8")
            partial = []
            with patch.object(F, "probe_local", return_value=host("local")), patch.object(F, "probe_remote_ssh", return_value=host("remote", "x")):
                final = F.run_fleet_probe(fleet, Path(td) / "machine.json", progress=partial.append)
            self.assertEqual(final["summary"]["errors"], 0)
            self.assertEqual(final["summary"]["ok"], 2)
            self.assertEqual(partial[0]["summary"]["errors"], 0)

    def test_no_local_result_and_no_mixed_stream_formats(self):
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / "fleet.json"
            path.write_text(json.dumps({"hosts": [{"id": h, "ssh": h} for h in ("peer-a","peer-b")]}))
            partial = []
            with patch.object(F, "probe_remote_ssh", side_effect=lambda e, live: host(e["id"], e["ssh"])):
                result = F.run_fleet_probe(path, progress=partial.append)
            self.assertFalse(partial)
            self.assertEqual(result["summary"]["total"], 2)
            with redirect_stderr(io.StringIO()), self.assertRaises(SystemExit) as failure:
                F.main(["--progress", "--pretty", "--fleet", str(path)])
            self.assertEqual(failure.exception.code, 2)


if __name__ == "__main__":
    unittest.main()
