"""SSE / UI stream event helpers for LangGraph runs (plan, tools, workers, citations)."""

from __future__ import annotations

from typing import Any


def plan_event(run_id: str, steps: list[dict[str, Any]], **extra: Any) -> dict[str, Any]:
    return {"type": "plan", "run_id": run_id, "steps": steps, **extra}


def tool_start_event(
    run_id: str,
    tool: str,
    args: dict[str, Any] | None = None,
    *,
    step_id: str = "",
) -> dict[str, Any]:
    out: dict[str, Any] = {"type": "tool_start", "run_id": run_id, "tool": tool, "args": args or {}}
    if step_id:
        out["step_id"] = step_id
    return out


def tool_end_event(
    run_id: str,
    tool: str,
    *,
    ok: bool = True,
    hits: int | None = None,
    step_id: str = "",
    **extra: Any,
) -> dict[str, Any]:
    out: dict[str, Any] = {"type": "tool_end", "run_id": run_id, "tool": tool, "ok": ok, **extra}
    if hits is not None:
        out["hits"] = hits
    if step_id:
        out["step_id"] = step_id
    return out


def citation_event(run_id: str, pin: dict[str, Any]) -> dict[str, Any]:
    return {"type": "citation", "run_id": run_id, "pin": pin}


def artifact_event(
    run_id: str,
    filename: str,
    *,
    media_type: str = "text/markdown",
    artifact_id: str = "",
) -> dict[str, Any]:
    out: dict[str, Any] = {
        "type": "artifact",
        "run_id": run_id,
        "filename": filename,
        "media_type": media_type,
    }
    if artifact_id:
        out["id"] = artifact_id
    return out


def token_event(text: str, *, run_id: str = "") -> dict[str, Any]:
    out: dict[str, Any] = {"type": "token", "text": text}
    if run_id:
        out["run_id"] = run_id
    return out


def error_event(message: str, *, run_id: str = "") -> dict[str, Any]:
    out: dict[str, Any] = {"type": "error", "message": message}
    if run_id:
        out["run_id"] = run_id
    return out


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
