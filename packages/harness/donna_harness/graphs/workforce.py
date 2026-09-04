"""Workforce graph: parallel specialist tool-loop nodes + explicit merge + challenger.

Lawyer never chats a specialist. CoS plans; independent steps (same order) fan out
in parallel; merge is explicit (conflicts surface to CoS, never last-write-wins);
challenger runs on draft before the lawyer sees it.
"""

from __future__ import annotations

import json
import operator
import uuid
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor, as_completed
from typing import Annotated, Any, TypedDict

from langgraph.graph import END, START, StateGraph

from donna_harness.challenger import challenge_draft
from donna_harness.events import (
    citation_event,
    error_event,
    plan_event,
    tool_end_event,
    tool_start_event,
    token_event,
)
from donna_harness.graphs.assistant import run_assistant_loop
from donna_harness.plan import DEFAULT_TOOLS, Plan, PlanStep, default_tools_for
from donna_harness.policy import CLOSED_TOOLS, FORBIDDEN_TOOLS

# WorkerFn(worker_type, instruction, tools, context) ->
#   {"text": str, "citations": list, "artifacts": list, "summary": str, "events": list}
WorkerFn = Callable[[str, str, list[str], dict[str, Any]], dict[str, Any]]
ModelFn = Callable[[list[dict[str, Any]], list[str]], dict[str, Any]]
ToolFn = Callable[[str, dict[str, Any]], dict[str, Any]]

KNOWN_WORKERS = (
    "retriever",
    "reviewer",
    "challenger",
    "drafter",
    "tabular_extractor",
    "researcher",
)

WORKER_SYSTEM = {
    "retriever": (
        "You are Donna's Retriever. Use only closed vault tools. "
        "Return cited passages. Never invent locators."
    ),
    "reviewer": (
        "You are Donna's Reviewer. Use closed read/search tools. "
        "Flag risks and issues with citations."
    ),
    "challenger": (
        "You are Donna's Challenger. Attack assumptions, demand citations, "
        "reject unverified claims. Prefer flagging or stripping unverified sentences."
    ),
    "drafter": (
        "You are Donna's Drafter. Draft deliverables from retrieved context. "
        "Cite vault locators as [n]. Write outputs only, never original vault files."
    ),
    "tabular_extractor": (
        "You are Donna's Tabular Extractor. Extract structured answers per document "
        "with citations. Return not found when the vault has no support."
    ),
    "researcher": (
        "You are Donna's Researcher. Vault-only until online skills are admin-gated. "
        "Web search stays off."
    ),
}


class WorkforceState(TypedDict, total=False):
    query: str
    run_id: str
    approved: bool
    plan_steps: list[dict[str, Any]]
    waves: list[list[dict[str, Any]]]
    wave_index: int
    worker_outputs: Annotated[list[dict[str, Any]], operator.add]
    conflicts: Annotated[list[dict[str, Any]], operator.add]
    events: Annotated[list[dict[str, Any]], operator.add]
    draft_text: str
    challenged_text: str
    challenge: dict[str, Any]
    final_text: str
    notes: list[dict[str, Any]]
    status: str


def worker_start_event(
    run_id: str,
    worker_type: str,
    *,
    step_id: str = "",
    label: str = "",
) -> dict[str, Any]:
    out: dict[str, Any] = {
        "type": "worker_start",
        "run_id": run_id,
        "worker_type": worker_type,
        "label": label or worker_type.replace("_", " ").title(),
    }
    if step_id:
        out["step_id"] = step_id
    return out


def worker_end_event(
    run_id: str,
    worker_type: str,
    *,
    ok: bool = True,
    step_id: str = "",
    summary: str = "",
    **extra: Any,
) -> dict[str, Any]:
    out: dict[str, Any] = {
        "type": "worker_end",
        "run_id": run_id,
        "worker_type": worker_type,
        "ok": ok,
        "summary": summary,
        **extra,
    }
    if step_id:
        out["step_id"] = step_id
    return out


def conflict_event(run_id: str, conflict: dict[str, Any]) -> dict[str, Any]:
    return {"type": "conflict", "run_id": run_id, "conflict": conflict}


def plan_steps_to_waves(steps: list[PlanStep] | list[dict[str, Any]]) -> list[list[dict[str, Any]]]:
    """Group steps by order. Same order → parallel wave. Challenger deferred to end."""
    rows: list[dict[str, Any]] = []
    for i, s in enumerate(steps or []):
        if isinstance(s, PlanStep):
            row = {
                "id": getattr(s, "id", None) or f"step-{i}",
                "worker_type": s.worker_type,
                "instruction": s.instruction or "",
                "tools": list(s.tools or default_tools_for(s.worker_type)),
                "order": int(s.order if s.order is not None else i),
            }
        else:
            row = {
                "id": str(s.get("id") or f"step-{i}"),
                "worker_type": str(s.get("worker_type") or ""),
                "instruction": str(s.get("instruction") or ""),
                "tools": list(s.get("tools") or default_tools_for(str(s.get("worker_type") or ""))),
                "order": int(s.get("order") if s.get("order") is not None else i),
            }
        if row["worker_type"]:
            rows.append(row)

    # Pull challenger out — always runs after draft, before lawyer sees output
    challengers = [r for r in rows if r["worker_type"] == "challenger"]
    others = [r for r in rows if r["worker_type"] != "challenger"]
    by_order: dict[int, list[dict[str, Any]]] = {}
    for r in others:
        by_order.setdefault(int(r["order"]), []).append(r)
    waves = [by_order[k] for k in sorted(by_order.keys())]
    if challengers:
        # One challenger wave at the end (first challenger step wins if many)
        waves.append([challengers[0]])
    return waves


def _deterministic_worker(
    worker_type: str,
    instruction: str,
    tools: list[str],
    context: dict[str, Any],
    *,
    tool_fn: ToolFn | None,
) -> dict[str, Any]:
    """Closed-tool deterministic specialist (no GPU). Used when no model_fn / worker_fn."""
    run_id = str(context.get("run_id") or "")
    step_id = str(context.get("step_id") or "")
    events: list[dict[str, Any]] = []
    citations: list[dict[str, Any]] = []
    text = ""
    summary = f"{worker_type} completed"
    artifacts: list[dict[str, Any]] = []

    def _invoke(name: str, **args: Any) -> dict[str, Any]:
        events.append(tool_start_event(run_id, name, args, step_id=step_id))
        if name in FORBIDDEN_TOOLS:
            err = f"{name} is off"
            events.append(tool_end_event(run_id, name, ok=False, step_id=step_id, error=err))
            return {"ok": False, "error": err, "data": {}}
        if tool_fn is None:
            events.append(tool_end_event(run_id, name, ok=False, step_id=step_id, error="no tool_fn"))
            return {"ok": False, "error": "no tool_fn", "data": {}}
        result = tool_fn(name, args)
        ok = bool(result.get("ok", True))
        data = result.get("data") if isinstance(result.get("data"), dict) else {}
        hits = data.get("hits") if isinstance(data, dict) else None
        hit_n = len(hits) if isinstance(hits, list) else None
        events.append(tool_end_event(run_id, name, ok=ok, hits=hit_n, step_id=step_id))
        if isinstance(hits, list):
            for pin in hits:
                if isinstance(pin, dict):
                    events.append(citation_event(run_id, pin))
                    citations.append(pin)
        return result

    w = (worker_type or "").lower()
    query = instruction or str(context.get("query") or "")

    if w == "challenger":
        draft = str(context.get("draft_text") or context.get("prior_text") or "")
        mode = str(context.get("challenge_mode") or "flag")
        result = challenge_draft(draft, mode=mode)
        text = result.cleaned
        summary = (
            f"challenger: {result.verified_count} verified, "
            f"{result.unverified_count} unverified ({mode})"
        )
        return {
            "worker_type": w,
            "text": text,
            "summary": summary,
            "citations": citations,
            "artifacts": artifacts,
            "events": events,
            "challenge": result.to_dict(),
            "ok": True,
        }

    if w in {"retriever", "researcher", "reviewer", "tabular_extractor"} and "vault_search" in (
        tools or DEFAULT_TOOLS.get(w, ["vault_search"])
    ):
        if "list_files" in (tools or []) and w == "reviewer":
            _invoke("list_files")
        res = _invoke("vault_search", query=query, k=8)
        hits = (res.get("data") or {}).get("hits") or []
        lines = []
        for i, h in enumerate(hits, start=1):
            if isinstance(h, dict):
                lines.append(
                    f"[{i}] {h.get('filename') or ''} {h.get('locator') or ''}: "
                    f"{h.get('quote') or h.get('snippet') or ''}"
                )
        text = "\n".join(lines) or f"{w}: no vault passages matched."
        if w == "researcher":
            text = f"Researcher stayed in-vault (web_search off).\n{text}"
        if w == "tabular_extractor":
            text = f"Tabular extract (vault-backed):\n{text}"
        summary = f"{w}: {len(hits)} hits"
    elif w == "drafter":
        prior = str(context.get("prior_text") or "")
        res = _invoke("vault_search", query=query, k=6)
        hits = (res.get("data") or {}).get("hits") or []
        body_lines = ["# Deliverable", ""]
        if prior:
            body_lines.append(prior[:2000])
            body_lines.append("")
        for i, h in enumerate(hits, start=1):
            if isinstance(h, dict):
                body_lines.append(
                    f"- [{i}] {h.get('filename') or ''} {h.get('locator') or ''}: "
                    f"{(h.get('quote') or h.get('snippet') or '')[:240]}"
                )
                citations.append(h)
        body = "\n".join(body_lines) if hits or prior else "# Deliverable\n\nNo vault context."
        written = _invoke("write_output", filename="counsel_notes.md", content=body)
        data = written.get("data") or {}
        if written.get("ok"):
            artifacts.append(
                {"filename": data.get("filename") or "counsel_notes.md", "id": data.get("id") or ""}
            )
        text = body
        summary = "drafter: wrote counsel notes"
    else:
        text = f"{w}: no-op"
        summary = text

    return {
        "worker_type": w,
        "text": text,
        "summary": summary,
        "citations": citations,
        "artifacts": artifacts,
        "events": events,
        "ok": True,
    }


def make_tool_loop_worker(
    *,
    model_fn: ModelFn | None,
    tool_fn: ToolFn | None,
    max_turns: int = 4,
) -> WorkerFn:
    """Build a WorkerFn: real assistant tool-loop when model_fn set, else deterministic."""

    def worker_fn(
        worker_type: str,
        instruction: str,
        tools: list[str],
        context: dict[str, Any],
    ) -> dict[str, Any]:
        w = (worker_type or "").lower()
        if w == "challenger" or model_fn is None:
            return _deterministic_worker(w, instruction, tools, context, tool_fn=tool_fn)

        run_id = str(context.get("run_id") or "")
        step_id = str(context.get("step_id") or "")
        system = WORKER_SYSTEM.get(w, f"You are Donna's {w}. Closed tools only.")
        prior = str(context.get("prior_text") or "")
        user = instruction or str(context.get("query") or "")
        if prior:
            user = f"{user}\n\nPrior specialist notes:\n{prior[:4000]}"
        allowed = [t for t in (tools or default_tools_for(w)) if t in CLOSED_TOOLS and t not in FORBIDDEN_TOOLS]
        final, events = run_assistant_loop(
            model_fn=model_fn,
            tool_fn=tool_fn or (lambda n, a: {"ok": False, "error": "no tool_fn", "data": {}}),
            user_text=user,
            run_id=run_id,
            approved=True,
            max_turns=max_turns,
            allowed_tools=allowed or default_tools_for(w),
            system_prompt=system,
            thread_id=f"{run_id}:{step_id or w}",
        )
        # Tag events with step_id
        tagged = []
        for ev in events:
            if isinstance(ev, dict):
                row = dict(ev)
                if step_id and "step_id" not in row:
                    row["step_id"] = step_id
                tagged.append(row)
        text = str(final.get("final_text") or "")
        citations = [e.get("pin") for e in tagged if e.get("type") == "citation" and e.get("pin")]
        return {
            "worker_type": w,
            "text": text,
            "summary": f"{w} tool-loop done",
            "citations": citations,
            "artifacts": [],
            "events": tagged,
            "ok": True,
        }

    return worker_fn


def _merge_wave_outputs(
    outputs: list[dict[str, Any]],
    *,
    run_id: str,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]], list[dict[str, Any]]]:
    """Explicit merge. Conflicts surface; never last-write-wins overwrite of peer notes."""
    notes: list[dict[str, Any]] = []
    conflicts: list[dict[str, Any]] = []
    events: list[dict[str, Any]] = []
    # Group by worker_type — two peers of same type with divergent text → conflict
    by_type: dict[str, list[dict[str, Any]]] = {}
    for o in outputs:
        w = str(o.get("worker_type") or "")
        by_type.setdefault(w, []).append(o)
        notes.append(
            {
                "worker_type": w,
                "agent_name": w.replace("_", " ").title(),
                "text": str(o.get("text") or "")[:4000],
                "summary": str(o.get("summary") or w),
                "citations": list(o.get("citations") or []),
                "step_id": o.get("step_id") or "",
            }
        )
    for w, rows in by_type.items():
        if len(rows) < 2:
            continue
        texts = [str(r.get("text") or "").strip() for r in rows]
        if len(set(texts)) > 1:
            conflict = {
                "worker_type": w,
                "reason": "parallel specialists produced divergent outputs",
                "candidates": [
                    {"step_id": r.get("step_id"), "summary": r.get("summary"), "text": (r.get("text") or "")[:500]}
                    for r in rows
                ],
            }
            conflicts.append(conflict)
            events.append(conflict_event(run_id, conflict))
    # Cross-type soft conflict: reviewer text that explicitly contradicts retriever claims
    # is left for CoS — we only flag when both present and one contains "CONFLICT:"
    for o in outputs:
        if "CONFLICT:" in str(o.get("text") or ""):
            conflict = {
                "worker_type": o.get("worker_type"),
                "reason": "worker reported CONFLICT marker",
                "candidates": [{"step_id": o.get("step_id"), "text": (o.get("text") or "")[:500]}],
            }
            conflicts.append(conflict)
            events.append(conflict_event(run_id, conflict))
    return notes, conflicts, events


def build_workforce_graph(
    *,
    worker_fn: WorkerFn | None = None,
    model_fn: ModelFn | None = None,
    tool_fn: ToolFn | None = None,
    checkpointer: Any = None,
    max_worker_turns: int = 4,
    max_parallel: int = 4,
) -> Any:
    """Compile the workforce graph with parallel waves + merge + challenger."""

    run_worker = worker_fn or make_tool_loop_worker(
        model_fn=model_fn, tool_fn=tool_fn, max_turns=max_worker_turns
    )

    def propose(state: WorkforceState) -> dict[str, Any]:
        run_id = str(state.get("run_id") or "")
        if not state.get("approved"):
            return {
                "status": "awaiting_approval",
                "events": [error_event("workforce blocked: plan is not approved", run_id=run_id)],
                "final_text": "Plan is awaiting approval. No workers ran.",
            }
        steps = list(state.get("plan_steps") or [])
        waves = plan_steps_to_waves(steps)
        step_payload = []
        for wave in waves:
            for s in wave:
                step_payload.append(
                    {
                        "id": s["id"],
                        "worker_type": s["worker_type"],
                        "label": str(s["worker_type"]).replace("_", " ").title(),
                        "status": "planned",
                        "tools": list(s.get("tools") or []),
                        "order": s.get("order"),
                    }
                )
        return {
            "status": "running",
            "waves": waves,
            "wave_index": 0,
            "events": [plan_event(run_id, step_payload)],
            "worker_outputs": [],
            "conflicts": [],
            "notes": [],
            "draft_text": "",
            "challenged_text": "",
            "final_text": "",
        }

    def run_wave(state: WorkforceState) -> dict[str, Any]:
        run_id = str(state.get("run_id") or "")
        waves = list(state.get("waves") or [])
        idx = int(state.get("wave_index") or 0)
        if idx >= len(waves):
            return {"events": [], "wave_index": idx}

        wave = waves[idx]
        prior_notes = list(state.get("notes") or [])
        prior_text = "\n\n".join(
            f"## {n.get('worker_type')}\n{n.get('text')}" for n in prior_notes if n.get("text")
        )
        draft_text = str(state.get("draft_text") or "")
        # Prefer latest drafter output as draft
        for n in reversed(prior_notes):
            if n.get("worker_type") == "drafter" and n.get("text"):
                draft_text = str(n["text"])
                break

        events: list[dict[str, Any]] = []
        outputs: list[dict[str, Any]] = []

        def _one(step: dict[str, Any]) -> dict[str, Any]:
            wtype = str(step.get("worker_type") or "")
            step_id = str(step.get("id") or "")
            ctx = {
                "run_id": run_id,
                "step_id": step_id,
                "query": state.get("query") or "",
                "prior_text": prior_text,
                "draft_text": draft_text,
                "challenge_mode": "flag",
            }
            local_events = [
                worker_start_event(run_id, wtype, step_id=step_id),
            ]
            try:
                result = run_worker(
                    wtype,
                    str(step.get("instruction") or state.get("query") or ""),
                    list(step.get("tools") or default_tools_for(wtype)),
                    ctx,
                )
            except Exception as exc:  # noqa: BLE001 — surface to CoS, do not crash wave
                result = {
                    "worker_type": wtype,
                    "text": "",
                    "summary": f"{wtype} failed: {exc}",
                    "citations": [],
                    "artifacts": [],
                    "events": [error_event(str(exc), run_id=run_id)],
                    "ok": False,
                }
            for ev in result.get("events") or []:
                if isinstance(ev, dict):
                    local_events.append(ev)
            local_events.append(
                worker_end_event(
                    run_id,
                    wtype,
                    ok=bool(result.get("ok", True)),
                    step_id=step_id,
                    summary=str(result.get("summary") or ""),
                )
            )
            out = dict(result)
            out["step_id"] = step_id
            out["_events"] = local_events
            return out

        # Independent steps in this wave run in parallel
        if len(wave) == 1:
            outputs.append(_one(wave[0]))
        else:
            with ThreadPoolExecutor(max_workers=min(max_parallel, len(wave))) as pool:
                futs = {pool.submit(_one, step): step for step in wave}
                for fut in as_completed(futs):
                    outputs.append(fut.result())

        for o in outputs:
            for ev in o.pop("_events", []) or []:
                events.append(ev)

        notes, conflicts, merge_events = _merge_wave_outputs(outputs, run_id=run_id)
        events.extend(merge_events)

        update: dict[str, Any] = {
            "events": events,
            "worker_outputs": outputs,
            "conflicts": conflicts,
            "wave_index": idx + 1,
        }
        # Accumulate notes (operator.add on worker_outputs; notes replaced with extend via state)
        all_notes = list(prior_notes) + notes
        update["notes"] = all_notes

        # Track draft from drafter / challenged text from challenger
        for o in outputs:
            if o.get("worker_type") == "drafter" and o.get("text"):
                update["draft_text"] = str(o["text"])
            if o.get("worker_type") == "challenger":
                update["challenged_text"] = str(o.get("text") or "")
                if o.get("challenge"):
                    update["challenge"] = o["challenge"]
                update["draft_text"] = str(o.get("text") or draft_text)

        return update

    def route_after_wave(state: WorkforceState) -> str:
        if not state.get("approved"):
            return END
        waves = list(state.get("waves") or [])
        idx = int(state.get("wave_index") or 0)
        if idx < len(waves):
            return "run_wave"
        return "finalize"

    def finalize(state: WorkforceState) -> dict[str, Any]:
        run_id = str(state.get("run_id") or "")
        challenged = str(state.get("challenged_text") or "")
        draft = str(state.get("draft_text") or "")
        notes = list(state.get("notes") or [])
        conflicts = list(state.get("conflicts") or [])

        # If plan had a drafter but no challenger step, still challenge before lawyer sees it
        had_challenger = any(n.get("worker_type") == "challenger" for n in notes)
        events: list[dict[str, Any]] = []
        challenge_meta: dict[str, Any] = dict(state.get("challenge") or {})
        if draft and not had_challenger:
            events.append(worker_start_event(run_id, "challenger", step_id="auto-challenger"))
            result = challenge_draft(draft, mode="flag")
            challenged = result.cleaned
            challenge_meta = result.to_dict()
            events.append(
                worker_end_event(
                    run_id,
                    "challenger",
                    ok=True,
                    step_id="auto-challenger",
                    summary=(
                        f"challenger: {result.verified_count} verified, "
                        f"{result.unverified_count} unverified (flag)"
                    ),
                )
            )
            notes = notes + [
                {
                    "worker_type": "challenger",
                    "agent_name": "Challenger",
                    "text": challenged[:4000],
                    "summary": (
                        f"challenger: {result.verified_count} verified, "
                        f"{result.unverified_count} unverified"
                    ),
                    "citations": [],
                    "step_id": "auto-challenger",
                }
            ]

        final_body = challenged or draft
        if not final_body:
            # Synthesize from notes
            blocks = [f"## {n.get('worker_type')}\n{n.get('text')}" for n in notes if n.get("text")]
            final_body = "\n\n".join(blocks) or "Workforce completed with no specialist text."

        if conflicts:
            conflict_block = "\n".join(
                f"- CONFLICT ({c.get('worker_type')}): {c.get('reason')}" for c in conflicts
            )
            final_body = (
                f"{final_body}\n\n## Conflicts for Chief of Staff\n{conflict_block}\n"
                "(Conflicts are not auto-resolved; last-write-wins is forbidden.)"
            )

        events.append(token_event(final_body, run_id=run_id))
        return {
            "status": "completed",
            "final_text": final_body,
            "challenged_text": challenged or draft,
            "challenge": challenge_meta,
            "notes": notes,
            "events": events,
        }

    g = StateGraph(WorkforceState)
    g.add_node("propose", propose)
    g.add_node("run_wave", run_wave)
    g.add_node("finalize", finalize)
    g.add_edge(START, "propose")

    def route_after_propose(state: WorkforceState) -> str:
        if not state.get("approved"):
            return END
        if state.get("waves"):
            return "run_wave"
        return "finalize"

    g.add_conditional_edges(
        "propose",
        route_after_propose,
        {"run_wave": "run_wave", "finalize": "finalize", END: END},
    )
    g.add_conditional_edges(
        "run_wave",
        route_after_wave,
        {"run_wave": "run_wave", "finalize": "finalize", END: END},
    )
    g.add_edge("finalize", END)
    return g.compile(checkpointer=checkpointer)


def run_workforce(
    *,
    query: str,
    run_id: str,
    plan: Plan | None = None,
    plan_steps: list[dict[str, Any]] | None = None,
    approved: bool = True,
    worker_fn: WorkerFn | None = None,
    model_fn: ModelFn | None = None,
    tool_fn: ToolFn | None = None,
    checkpointer: Any = None,
    thread_id: str = "",
    max_worker_turns: int = 4,
) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    """Run workforce graph to completion. Returns (final_state, events)."""
    steps: list[dict[str, Any]] = []
    if plan_steps:
        steps = list(plan_steps)
    elif plan is not None:
        for i, s in enumerate(plan.steps or []):
            steps.append(
                {
                    "id": getattr(s, "id", None) or f"step-{i}",
                    "worker_type": s.worker_type,
                    "instruction": s.instruction or query,
                    "tools": list(s.tools or default_tools_for(s.worker_type)),
                    "order": s.order if s.order is not None else i,
                }
            )
        if not steps and plan.workers:
            for i, w in enumerate(plan.workers):
                steps.append(
                    {
                        "id": f"step-{i}",
                        "worker_type": w,
                        "instruction": query,
                        "tools": default_tools_for(w),
                        "order": i,
                    }
                )

    graph = build_workforce_graph(
        worker_fn=worker_fn,
        model_fn=model_fn,
        tool_fn=tool_fn,
        checkpointer=checkpointer,
        max_worker_turns=max_worker_turns,
    )
    tid = thread_id or run_id or str(uuid.uuid4())
    config = {"configurable": {"thread_id": tid}}
    init: WorkforceState = {
        "query": query,
        "run_id": run_id,
        "approved": bool(approved),
        "plan_steps": steps,
        "events": [],
        "worker_outputs": [],
        "conflicts": [],
        "notes": [],
        "wave_index": 0,
        "status": "planned",
        "draft_text": "",
        "challenged_text": "",
        "final_text": "",
    }
    events: list[dict[str, Any]] = []
    final: dict[str, Any] = {}
    for chunk in graph.stream(init, config=config, stream_mode="updates"):
        if not isinstance(chunk, dict):
            continue
        for _node, update in chunk.items():
            if not isinstance(update, dict):
                continue
            for ev in update.get("events") or []:
                if isinstance(ev, dict):
                    events.append(ev)
            for k, v in update.items():
                if k == "events":
                    continue
                if k in {"worker_outputs", "conflicts"} and isinstance(v, list):
                    # Annotated add — stream gives deltas; accumulate
                    existing = list(final.get(k) or [])
                    existing.extend(v)
                    final[k] = existing
                else:
                    final[k] = v
    try:
        snap = graph.get_state(config)
        values = getattr(snap, "values", None) or {}
        if values:
            for k, v in values.items():
                if k == "events":
                    for ev in v or []:
                        if isinstance(ev, dict) and ev not in events:
                            events.append(ev)
                else:
                    final[k] = v
    except Exception:
        pass
    return final, events
