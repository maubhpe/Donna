"""Chief of Staff plans which specialists run. User never chats a worker."""

from __future__ import annotations

import json
from dataclasses import dataclass, field

from donna_harness.policy import CLOSED_TOOLS, FORBIDDEN_TOOLS, ToolDenied, resolve_tool


@dataclass
class PlanStep:
    worker_type: str
    instruction: str = ""
    tools: list[str] = field(default_factory=list)
    order: int = 0


@dataclass
class Plan:
    workers: list[str] = field(default_factory=list)
    rationale: str = ""
    steps: list[PlanStep] = field(default_factory=list)

    def to_dict(self) -> dict:
        return {
            "workers": list(self.workers),
            "rationale": self.rationale,
            "steps": [
                {
                    "worker_type": s.worker_type,
                    "instruction": s.instruction,
                    "tools": list(s.tools),
                    "order": s.order,
                }
                for s in self.steps
            ],
        }


_REVIEW = ("review", "table", "clause", "playbook", "risk", "issue")
_DRAFT = ("draft", "memo", "letter", "agreement", "write", "deliverable", "output")
_RESEARCH = ("research", "further", "investigate", "find more", "additional")
_KNOWN = ("retriever", "reviewer", "drafter", "researcher")

DEFAULT_TOOLS = {
    "retriever": ["vault_search", "cite"],
    "reviewer": ["vault_search", "list_files", "read_file", "cite"],
    "drafter": ["vault_search", "write_output", "cite"],
    "researcher": ["vault_search", "cite"],
}


def default_tools_for(worker_type: str) -> list[str]:
    return list(DEFAULT_TOOLS.get(worker_type, ["vault_search", "cite"]))


def assert_plan_tools_allowed(tools: list[str] | None) -> list[str]:
    """Fail closed: forbidden or unknown tools are denied, never added.

    Skill slugs (read_matter_files, write_deliverable, …) resolve to closed tools.
    """
    out: list[str] = []
    for raw in tools or []:
        name = str(raw or "").strip()
        if not name:
            continue
        if name in FORBIDDEN_TOOLS:
            raise ToolDenied(
                f"{name} is off: sandbox network is off; Graph, MCP, generic HTTP, "
                "web_search, fetch_url, and bash_sandbox stay disabled"
            )
        tool = resolve_tool(name)
        if tool in FORBIDDEN_TOOLS:
            raise ToolDenied(
                f"{name} is off: sandbox network is off; Graph, MCP, generic HTTP, "
                "web_search, fetch_url, and bash_sandbox stay disabled"
            )
        if tool not in CLOSED_TOOLS:
            raise ToolDenied(f"unknown tool {name}: sandbox only exposes closed tools")
        if tool not in out:
            out.append(tool)
    return out


def _steps_from_workers(workers: list[str], text: str) -> list[PlanStep]:
    return [
        PlanStep(
            worker_type=w,
            instruction=text or "",
            tools=default_tools_for(w),
            order=i,
        )
        for i, w in enumerate(workers)
    ]


def _plan_from_llm(data: object, avail: set[str], text: str) -> Plan | None:
    if not isinstance(data, dict):
        return None
    raw_steps = data.get("steps")
    if isinstance(raw_steps, list) and raw_steps:
        steps: list[PlanStep] = []
        workers: list[str] = []
        for i, item in enumerate(raw_steps):
            if not isinstance(item, dict):
                continue
            w = str(item.get("worker_type") or item.get("worker") or "").strip().lower()
            if w not in avail:
                continue
            raw_tools = item.get("tools")
            tools = (
                assert_plan_tools_allowed([str(t) for t in raw_tools])
                if raw_tools
                else default_tools_for(w)
            )
            steps.append(
                PlanStep(
                    worker_type=w,
                    instruction=str(item.get("instruction") or text or ""),
                    tools=tools or default_tools_for(w),
                    order=i,
                )
            )
            if w not in workers:
                workers.append(w)
        if steps:
            return Plan(
                workers=workers,
                rationale=str(data.get("rationale") or "model plan"),
                steps=steps,
            )
    raw = data.get("workers")
    if isinstance(raw, list):
        workers = [str(w) for w in raw if str(w) in avail]
        if workers:
            return Plan(
                workers=workers,
                rationale=str(data.get("rationale") or "model plan"),
                steps=_steps_from_workers(workers, text),
            )
    return None


def plan_turn(text: str, available: set[str], llm_json: str = "") -> Plan:
    avail = {w for w in available if w in _KNOWN}
    if llm_json:
        try:
            data = json.loads(llm_json)
            planned = _plan_from_llm(data, avail, text)
            if planned is not None:
                return planned
        except json.JSONDecodeError:
            pass
    q = (text or "").lower()
    order: list[str] = []
    if "retriever" in avail:
        order.append("retriever")
    if any(k in q for k in _REVIEW) and "reviewer" in avail:
        order.append("reviewer")
    if any(k in q for k in _DRAFT) and "drafter" in avail:
        order.append("drafter")
    if any(k in q for k in _RESEARCH) and "researcher" in avail:
        order.append("researcher")
    if not order and "retriever" in avail:
        order = ["retriever"]
    rationale = "heuristic plan over enabled, non-idle specialists"
    return Plan(workers=order, rationale=rationale, steps=_steps_from_workers(order, text))
