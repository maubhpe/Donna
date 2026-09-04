"""Chief of Staff plans which specialists run. User never chats a worker.

Live Assistant path uses plan_for_assistant (LLM JSON or deterministic default).
plan_turn keyword heuristics are legacy and must not be wired on the live path.

Phase 3: workers include challenger + tabular_extractor; same order → parallel wave.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field

from donna_harness.policy import CLOSED_TOOLS, FORBIDDEN_TOOLS, ToolDenied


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


_REVIEW = ("review", "table", "clause", "playbook", "risk", "issue", "nda")
_DRAFT = ("draft", "memo", "letter", "agreement", "write", "deliverable", "output", "counsel notes", "counsel note")
_RESEARCH = ("research", "further", "investigate", "find more", "additional")
_TABULAR = ("tabular", "extract table", "review table", "grid", "spreadsheet")
_KNOWN = (
    "retriever",
    "reviewer",
    "challenger",
    "drafter",
    "tabular_extractor",
    "researcher",
)

DEFAULT_TOOLS = {
    "retriever": ["vault_search", "cite"],
    "reviewer": ["vault_search", "list_files", "read_file", "cite"],
    "challenger": ["cite"],
    "drafter": ["vault_search", "write_output", "cite"],
    "tabular_extractor": ["vault_search", "read_file", "cite"],
    "researcher": ["vault_search", "cite"],
}

# Closed tools available to the Cos assistant loop after approve.
ASSISTANT_CLOSED_TOOLS = sorted(CLOSED_TOOLS)


def default_tools_for(worker_type: str) -> list[str]:
    return list(DEFAULT_TOOLS.get(worker_type, ["vault_search", "cite"]))


def assert_plan_tools_allowed(tools: list[str] | None) -> list[str]:
    """Fail closed: forbidden or unknown tools are denied, never added."""
    out: list[str] = []
    for raw in tools or []:
        tool = str(raw or "").strip()
        if not tool:
            continue
        if tool in FORBIDDEN_TOOLS:
            raise ToolDenied(
                f"{tool} is off: sandbox network is off; Graph, MCP, generic HTTP, "
                "web_search, fetch_url, and bash_sandbox stay disabled"
            )
        if tool not in CLOSED_TOOLS:
            raise ToolDenied(f"unknown tool {tool}: sandbox only exposes closed tools")
        if tool not in out:
            out.append(tool)
    return out


def _steps_from_workers(workers: list[str], text: str, orders: list[int] | None = None) -> list[PlanStep]:
    steps: list[PlanStep] = []
    for i, w in enumerate(workers):
        order = orders[i] if orders and i < len(orders) else i
        steps.append(
            PlanStep(
                worker_type=w,
                instruction=text or "",
                tools=default_tools_for(w),
                order=order,
            )
        )
    return steps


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
            order = item.get("order")
            steps.append(
                PlanStep(
                    worker_type=w,
                    instruction=str(item.get("instruction") or text or ""),
                    tools=tools or default_tools_for(w),
                    order=int(order) if order is not None else i,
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


def plan_review_and_draft(text: str, available: set[str]) -> Plan | None:
    """NDA review + counsel notes: retriever+reviewer parallel, then drafter, then challenger."""
    avail = {w for w in available if w in _KNOWN}
    q = (text or "").lower()
    wants_review = any(k in q for k in _REVIEW)
    wants_draft = any(k in q for k in _DRAFT)
    if not (wants_review and wants_draft):
        return None
    workers: list[str] = []
    orders: list[int] = []
    # Wave 0 — parallel independent retrieval + review
    if "retriever" in avail:
        workers.append("retriever")
        orders.append(0)
    if "reviewer" in avail:
        workers.append("reviewer")
        orders.append(0)
    if "tabular_extractor" in avail and any(k in q for k in _TABULAR):
        workers.append("tabular_extractor")
        orders.append(0)
    # Wave 1 — draft
    if "drafter" in avail:
        workers.append("drafter")
        orders.append(1)
    # Wave 2 — challenger before lawyer sees draft
    if "challenger" in avail:
        workers.append("challenger")
        orders.append(2)
    if not workers:
        return None
    return Plan(
        workers=workers,
        rationale=(
            "review+draft: retriever and reviewer in parallel, then drafter, "
            "then challenger before counsel sees the draft"
        ),
        steps=_steps_from_workers(workers, text, orders),
    )


def plan_cos_default(text: str, available: set[str]) -> Plan:
    """Deterministic Cos plan for the live path. No keyword heuristics for routing.

    Prefers a review+draft parallel shape when the query asks for both; otherwise
    retriever → drafter → challenger so an approved workforce can search, write,
    and challenge before the lawyer sees output.
    """
    avail = {w for w in available if w in _KNOWN}
    shaped = plan_review_and_draft(text, avail)
    if shaped is not None:
        return shaped
    order: list[str] = []
    orders: list[int] = []
    wave = 0
    for w in ("retriever", "drafter", "challenger", "reviewer", "researcher", "tabular_extractor"):
        if w in avail and w not in order:
            # retriever alone in wave 0; drafter wave 1; challenger wave 2; rest sequential after
            if w == "retriever":
                orders.append(0)
            elif w == "drafter":
                orders.append(1)
            elif w == "challenger":
                orders.append(2)
            else:
                wave = max(orders) + 1 if orders else 0
                orders.append(wave)
            order.append(w)
    if not order:
        return Plan(
            workers=[],
            rationale="no enabled specialists; Cos assistant still loops closed tools after approve",
            steps=[],
        )
    return Plan(
        workers=order,
        rationale="default closed-tool Cos plan (workforce executes after approve; challenger before lawyer)",
        steps=_steps_from_workers(order, text, orders),
    )


def plan_for_assistant(text: str, available: set[str], llm_json: str = "") -> Plan:
    """Live Assistant planner: LLM JSON when provided, else deterministic default."""
    avail = {w for w in available if w in _KNOWN}
    if llm_json:
        try:
            data = json.loads(llm_json)
            planned = _plan_from_llm(data, avail, text)
            if planned is not None:
                # Ensure challenger follows drafter when both present and challenger available
                types = [s.worker_type for s in planned.steps]
                if "drafter" in types and "challenger" in avail and "challenger" not in types:
                    max_order = max((s.order for s in planned.steps), default=0)
                    planned.steps.append(
                        PlanStep(
                            worker_type="challenger",
                            instruction=text or "",
                            tools=default_tools_for("challenger"),
                            order=max_order + 1,
                        )
                    )
                    planned.workers = list(planned.workers) + ["challenger"]
                return planned
        except json.JSONDecodeError:
            pass
    return plan_cos_default(text, available)


def plan_turn(text: str, available: set[str], llm_json: str = "") -> Plan:
    """LEGACY keyword planner. Do not wire on the live Assistant path.

    Kept for offline fixtures / migration; prefer plan_for_assistant.
    """
    avail = {w for w in available if w in _KNOWN}
    if llm_json:
        try:
            data = json.loads(llm_json)
            planned = _plan_from_llm(data, avail, text)
            if planned is not None:
                return planned
        except json.JSONDecodeError:
            pass
    shaped = plan_review_and_draft(text, avail)
    if shaped is not None:
        return shaped
    q = (text or "").lower()
    order: list[str] = []
    orders: list[int] = []
    if "retriever" in avail:
        order.append("retriever")
        orders.append(0)
    if any(k in q for k in _REVIEW) and "reviewer" in avail:
        order.append("reviewer")
        orders.append(0 if "retriever" in order else len(orders))
    if any(k in q for k in _TABULAR) and "tabular_extractor" in avail:
        order.append("tabular_extractor")
        orders.append(0 if "retriever" in order else len(orders))
    if any(k in q for k in _DRAFT) and "drafter" in avail:
        order.append("drafter")
        orders.append(max(orders) + 1 if orders else 0)
    if "challenger" in avail and "drafter" in order:
        order.append("challenger")
        orders.append(max(orders) + 1 if orders else 0)
    if any(k in q for k in _RESEARCH) and "researcher" in avail:
        order.append("researcher")
        orders.append(max(orders) + 1 if orders else 0)
    if not order and "retriever" in avail:
        order = ["retriever"]
        orders = [0]
    rationale = "heuristic plan over enabled, non-idle specialists"
    return Plan(workers=order, rationale=rationale, steps=_steps_from_workers(order, text, orders))
