#!/usr/bin/env python3
"""Pure, secret-free presentation summary for workstation status payloads."""
from __future__ import annotations

import re
from typing import Any

_CODE = re.compile(r"^[a-z0-9][a-z0-9-]{0,63}$")
_EXIT_CHECKS = {"egress-trace-fail", "egress-country-mismatch", "fail-closed-probe-leaked"}


def _sampled_at(value: Any) -> int | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    if not 0 < value < 253402300800:
        return None
    return int(value)


def _issue_rows(report: dict[str, Any]) -> tuple[list[str], list[str]] | None:
    issues = report.get("issues")
    if not isinstance(issues, list):
        return None
    blocked: list[str] = []
    warnings: list[str] = []
    for issue in issues:
        if not isinstance(issue, dict) or not isinstance(issue.get("blocking"), bool):
            return None
        code = issue.get("code")
        if not isinstance(code, str) or not _CODE.fullmatch(code):
            return None
        (blocked if issue["blocking"] else warnings).append(code)
    return blocked, warnings


def _live(report: dict[str, Any]) -> str:
    sample = report.get("live_egress")
    if sample is None:
        return "not_run"
    if not isinstance(sample, dict) or not isinstance(sample.get("ok"), bool):
        return "unknown"
    if sample.get("ok") is not True:
        return "failed"
    if sample.get("fail_closed_ok") is not True:
        return "failed" if sample.get("fail_closed_ok") is False else "unknown"
    expected = sample.get("expected_country")
    country = sample.get("country")
    if not isinstance(country, str) or not country.strip() or (expected is not None and not isinstance(expected, str)):
        return "unknown"
    if expected and country != expected:
        return "failed"
    return "pass"


def build_presentation(payload: dict[str, Any]) -> dict[str, Any]:
    """Return the additive v1 summary. Invalid evidence is never upgraded to pass."""
    sampled = _sampled_at(payload.get("timestamp")) if isinstance(payload, dict) else None
    base = {"version": 1, "sampled_at": sampled, "local": "unknown", "live": "unknown", "warnings": 0, "primary_issue": None}
    if not isinstance(payload, dict):
        return base
    if payload.get("configured") is False and payload.get("report") is None:
        base["local"], base["live"] = "unconfigured", "not_run"
        return base
    report = payload.get("report")
    if sampled is None or payload.get("configured") is not True or not isinstance(report, dict) or not isinstance(report.get("ok"), bool):
        return base
    rows = _issue_rows(report)
    if rows is None:
        return base
    blocked, warnings = rows
    base["live"] = _live(report)
    local_blocks = [code for code in blocked if code not in _EXIT_CHECKS]
    explained_by_live = bool(blocked) and not local_blocks and base["live"] == "failed"
    base["warnings"] = len(warnings)
    base["primary_issue"] = next(iter(local_blocks or blocked or warnings), None)
    if local_blocks or (not explained_by_live and (blocked or not report["ok"])):
        base["local"] = "blocked"
    else:
        base["local"] = "warning" if warnings else "pass"
    return base


def presentation_for_unreachable(configured: bool = True) -> dict[str, Any]:
    return build_presentation({"configured": configured, "timestamp": None, "report": None})
