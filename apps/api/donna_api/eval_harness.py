"""Local eval runner. No network. No model host."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

CASES = Path(__file__).resolve().parents[3] / "eval" / "cases.json"


def normalize(text: str) -> str:
    return " ".join((text or "").split()).lower()


def score_case(case: dict[str, Any]) -> dict[str, Any]:
    route = str(case.get("route") or "extract")
    source = str(case.get("source") or "")
    claim = str(case.get("claim") or "")
    expect = str(case.get("expect") or "pass")
    if route == "cite":
        ok = normalize(claim) in normalize(source)
    elif route == "draft":
        ok = bool(claim.strip())
    else:
        ok = normalize(claim) in normalize(source)
    passed = ok if expect == "pass" else (not ok)
    return {
        "id": case.get("id"),
        "route": route,
        "expect": expect,
        "ok": ok,
        "passed": passed,
    }


def load_cases(path: Path | None = None) -> list[dict[str, Any]]:
    raw = (path or CASES).read_text(encoding="utf-8")
    data = json.loads(raw)
    return list(data) if isinstance(data, list) else []


def run_suite(path: Path | None = None) -> dict[str, Any]:
    results = [score_case(c) for c in load_cases(path)]
    by_route: dict[str, list[bool]] = {}
    for row in results:
        by_route.setdefault(str(row["route"]), []).append(bool(row["passed"]))
    scores = {
        route: {
            "n": len(vals),
            "pass": sum(vals),
            "fail": len(vals) - sum(vals),
        }
        for route, vals in by_route.items()
    }
    return {
        "phone_home": False,
        "live_ollama": "Test Pending / Not Performed",
        "results": results,
        "scores": scores,
        "passed": all(r["passed"] for r in results),
    }
