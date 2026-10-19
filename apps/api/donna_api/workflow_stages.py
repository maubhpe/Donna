"""Workflow stage executor shared by the API run and the background worker (0.5.5).

Research, Draft and Produce stages call the configured local model through the
same closed-tool loop the Legal Assistant uses, steered by the stage's ad-hoc
instructions plus the Tool / Skill picked on that stage:

- Research reads Matter Files (and the Libraries chosen for the run). Web access is
  offered only when an Admin has turned it on (System Tools skill On + connector
  enabled with an endpoint); otherwise it is never advertised and any request for
  it is refused before a network call.
- Research is read-only: a write tool picked on a Research stage is never offered
  and any call to one is refused (only Draft and Produce save Matter Outputs).
- Draft and Produce may also write; files land as Matter Outputs through the
  existing sandbox write lane. Library bytes are never written.
- The reply says plainly when the model made no tool calls (why no file was saved,
  or what Research did / that it found nothing), and a stage that stops partway
  still lists every file it already saved.
- No model configured → the stage fails in plain words; nothing is invented.

Ingest and Review are not run here (Ingest stays record-only; Review keeps its
review-table run).
"""

from __future__ import annotations

import re
from types import SimpleNamespace
from typing import Any

from sqlalchemy.orm import Session

from donna_harness.policy import (
    ADMIN_GATED_TOOLS,
    SKILL_FOR_TOOL,
    ToolDenied,
    _skill_allows,
    resolve_tool,
)

MODEL_STAGE_KINDS = frozenset({"research", "draft", "produce"})

READ_TOOLS = ("list_files", "read_file", "vault_search", "grep_files", "cite")
WRITE_TOOLS = ("write_output", "produce_office")
WEB_TOOLS = ("web_search", "fetch_url")
OUTPUT_TOOLS = frozenset({"write_output", "edit_output", "produce_office", "fill_pdf_form"})
# Only these stages may save Matter Outputs (Research stays read-only).
WRITE_STAGE_KINDS = frozenset({"draft", "produce"})

STAGE_BASE_TOOLS: dict[str, tuple[str, ...]] = {
    "research": READ_TOOLS,
    "draft": READ_TOOLS + WRITE_TOOLS,
    "produce": READ_TOOLS + WRITE_TOOLS,
}

# Which Worker Agent runs each stage (first match wins; then the Legal Assistant).
STAGE_WORKERS: dict[str, tuple[str, ...]] = {
    "research": ("researcher", "retriever", "specialist_worker", "legal_worker"),
    "draft": ("drafter", "specialist_worker", "legal_worker"),
    "produce": ("drafter", "specialist_worker", "legal_worker"),
}

STAGE_ROLE = {
    "research": (
        "Research the matter. Find what the instructions ask for in the Matter Files "
        "(and the chosen Libraries, if any) and report it plainly with the file names."
    ),
    "draft": (
        "Draft the document the instructions ask for, using the Matter Files and any notes "
        "from earlier stages. Save the draft as a Matter Output with write_output or "
        "produce_office. Never change original Matter Files or Library files."
    ),
    "produce": (
        "Produce the final file the instructions ask for (Word, Excel, PowerPoint, CSV or PDF form) "
        "using the Matter Files and any notes from earlier stages. Save it as a Matter Output with "
        "produce_office (or the tool picked for this stage). Never change Library files."
    ),
}

STAGE_LABEL = {"research": "Research", "draft": "Draft", "produce": "Produce"}
# User words for every run step kind (never the internal kind id).
KIND_LABEL = {
    **STAGE_LABEL,
    "ingest": "Ingest",
    "review": "Review",
    "tabular_review": "Review",
    "skill": "Skill",
    "skills": "Skill",
}

NO_MODEL_TEXT = (
    "No model is set up to run this stage. Ask an Admin to choose one under "
    "Administration → Models."
)
MODEL_FAILED_TEXT = "The model could not be reached, so this stage did not run."
PARTWAY_TEXT = "The model stopped responding partway, so this stage did not finish."
READ_ONLY_TEXT = (
    "Research only reads, so it did not save a file. Use a Draft or Produce stage to save one."
)
READ_ONLY_REFUSAL = "Research only reads the files; saving is done by a Draft or Produce stage."
# Why Draft / Produce saved nothing (plain words; keyed by row["no_file_reason"]).
NO_FILE_TEXT = {
    "no_tools": "No file was saved because the model only answered in text and did not use any tool.",
    "not_tried": "No file was saved because the model did not try to save one.",
    "refused": "No file was saved because saving files is turned off for this stage.",
    "failed": "No file was saved because saving the file did not work.",
}
WEB_OFF_TEXT = "Couldn't search: web access is off."
WEB_PICKED_OFF_TEXT = "Web access is off, so the picked web tool was not used."
# 0.5.6: what a Research call actually did (plain verbs; never the tool id).
SEARCH_TOOLS = frozenset({"vault_search", "grep_files"})
READ_OK_TOOLS = frozenset({"read_file", "ocr_document", "cite"})
COULD_NOT = {
    "vault_search": "search the Matter Files",
    "grep_files": "search the Matter Files",
    "read_file": "read a file",
    "ocr_document": "read a scanned document",
    "cite": "quote a source",
    "list_files": "list the Matter Files",
    "inspect_pdf_form": "read a PDF form",
    "render_pdf_page": "show a PDF page",
    "run_sidecar": "convert a file",
}
# A quote whose source could not be found (cite resolved no Matter File / Library passage).
UNRESOLVED_WHY = {"cite": "the passage wasn't found in the Matter Files"}
# Run heading: "completed" only when every stage succeeded.
HEAD_OK = "completed"
HEAD_PROBLEMS = "finished with problems"

# Plain labels for tools when a reply must mention one (never the tool id).
TOOL_LABEL = {
    "vault_search": "Matter search",
    "read_file": "read a file",
    "list_files": "list files",
    "grep_files": "text search",
    "cite": "quote a source",
    "write_output": "save a Matter Output",
    "edit_output": "edit a Matter Output",
    "produce_office": "make an Office file",
    "inspect_pdf_form": "read a PDF form",
    "fill_pdf_form": "fill a PDF form",
    "ocr_document": "read a scanned document",
    "render_pdf_page": "show a PDF page",
    "run_sidecar": "local converter",
    "web_search": "web search",
    "fetch_url": "open a web page",
    "graph": "Microsoft 365",
    "mcp": "connected tool",
    "http": "web request",
}

_MAX_NOTES = 3000
_MAX_SUMMARY = 400


def _clean(text: Any, limit: int) -> str:
    return str(text or "").strip()[:limit]


def plain_text(text: str) -> str:
    """Strip System jargon from text shown to the User (tool ids, vault, keys, ids)."""
    out = str(text or "")
    # Longest names first so e.g. fetch_url wins over a shorter overlap.
    for name in sorted(TOOL_LABEL, key=len, reverse=True):
        out = re.sub(rf"`?\b{re.escape(name)}\b`?", TOOL_LABEL[name], out)
    out = re.sub(r"\[?library_item_id=[^\]\s]*\]?", "", out)
    out = re.sub(r"\b(file_id|output_id|object_key|chunk_id)\b[=:]\s*\S+", "", out)
    out = re.sub(r"\bmatter vault\b", "Matter Files", out, flags=re.I)
    out = re.sub(r"\bvault\b", "Matter Files", out, flags=re.I)
    out = re.sub(r"\bRAG\b", "search", out)
    out = re.sub(r"\bcURL\b", "", out, flags=re.I)
    out = re.sub(r"[ \t]{2,}", " ", out)
    return out.strip()


def _web_ready(db: Session, org_id: str, db_slugs: set[str]) -> set[str]:
    """Web tools an Admin has turned on: skill On + connector enabled + endpoint."""
    from donna_api.models import Connector
    from donna_connectors.policy import endpoint_from_config

    ready: set[str] = set()
    if not org_id:
        return ready
    for tool in WEB_TOOLS:
        if not _skill_allows(tool, db_slugs):
            continue
        row = (
            db.query(Connector)
            .filter(Connector.org_id == org_id, Connector.kind == tool)
            .first()
        )
        if row is None or not row.enabled or not endpoint_from_config(row.config_json):
            continue
        ready.add(tool)
    return ready


def cite_resolved(db: Session, matter_id: str, org_id: str, data: Any) -> bool:
    """True only when a cite result points at a real passage or file this run may read.

    The cite tool always answers ok (it echoes back whatever ids / names it was given),
    so a quote counts as a read only when its chunk is a real Matter File passage, its
    file is a live Matter File, or its locator names a Library item of this firm.
    """
    from donna_api.models import Chunk, File, LibraryItem

    if not isinstance(data, dict):
        return False
    chunk_id = str(data.get("chunk_id") or "").strip()
    if chunk_id:
        ch = db.get(Chunk, chunk_id)
        if ch is not None and ch.matter_id == matter_id:
            f = db.get(File, ch.file_id) if ch.file_id else None
            if f is None or f.deleted_at is None:
                return True
    file_id = str(data.get("file_id") or "").strip()
    if file_id:
        f = db.get(File, file_id)
        if f is not None and f.matter_id == matter_id and f.deleted_at is None:
            return True
    locator = str(data.get("locator") or "").strip()
    if locator.startswith("library:") and org_id:
        item = db.get(LibraryItem, locator.split(":", 1)[1])
        if item is not None and item.org_id == org_id:
            return True
    return False


def stage_tools(
    db: Session, org_id: str, kind: str, bound_tools: list[str], db_slugs: set[str]
) -> tuple[list[str], set[str], list[str]]:
    """(tools offered to the model, skill slugs that gate them, bound tools that are off)."""
    wanted: list[str] = []
    for t in (*STAGE_BASE_TOOLS.get(kind, READ_TOOLS), *bound_tools):
        canon = resolve_tool(t)
        if kind not in WRITE_STAGE_KINDS and canon in OUTPUT_TOOLS:
            # Research is read-only even when a write tool is picked on it.
            continue
        if canon and canon not in wanted:
            wanted.append(canon)
    if kind == "research":
        for t in sorted(_web_ready(db, org_id, db_slugs)):
            if t not in wanted:
                wanted.append(t)
    offered: list[str] = []
    off: list[str] = []
    for t in wanted:
        if t in ADMIN_GATED_TOOLS and t not in _web_ready(db, org_id, db_slugs):
            off.append(t)
            continue
        if not _skill_allows(t, db_slugs):
            off.append(t)
            continue
        offered.append(t)
    slugs = {SKILL_FOR_TOOL.get(t) or t for t in offered}
    return offered, slugs, [t for t in off if t in bound_tools]


def _stage_skills(db: Session, actor: Any, config: dict, actor_id: str, slugs: list[str]) -> tuple[list[Any], list[str]]:
    """Bound Skills that may run (enable / restricted / owner checks), and names refused."""
    from donna_api.models import Skill
    from donna_api.skills_exec import SkillDenied, _scope_of_skill, assert_skill_runnable

    ok: list[Any] = []
    refused: list[str] = []
    for slug in slugs:
        skill = db.query(Skill).filter(Skill.slug == slug).first()
        label = (getattr(skill, "name", "") or slug) if skill is not None else slug
        try:
            assert_skill_runnable(skill, actor, config)
        except SkillDenied:
            refused.append(label)
            continue
        if _scope_of_skill(skill) == "user":
            owner = getattr(skill, "owner_user_id", None)
            if owner is not None and owner != actor_id:
                refused.append(label)
                continue
        ok.append(skill)
    return ok, refused


def _stage_agent(db: Session, org_id: str, kind: str):
    from donna_api.models import Agent
    from donna_api.orchestrate import available_workers

    workers = available_workers(db, org_id) if org_id else {}
    for wtype in STAGE_WORKERS.get(kind, ()):
        agent = workers.get(wtype)
        if agent is not None and (agent.model_name or agent.provider_id):
            return agent
    la = (
        db.query(Agent)
        .filter(
            Agent.org_id == org_id,
            Agent.kind.in_(["legal_assistant", "chief_of_staff"]),
            Agent.enabled.is_(True),
        )
        .first()
    )
    if la is not None:
        return la
    for wtype in STAGE_WORKERS.get(kind, ()):
        if workers.get(wtype) is not None:
            return workers[wtype]
    # No agent row: config inference only (still fail-closed when empty).
    return SimpleNamespace(model_name="", provider_id=None, fallback_provider_id=None, fallback_model_name="")


def _model_caller(db: Session, config: dict, agent: Any):
    from donna_api.llm import complete_chat_tools, provider_pair
    from donna_harness.loop import LlmDecision

    def invoke_llm(messages: list[dict], schemas: list[dict]) -> LlmDecision:
        base, key, model, fb_base, fb_key, fb_model = provider_pair(db, config, agent)
        raw = complete_chat_tools(
            config=config,
            base_url=base,
            api_key=key,
            model=model,
            messages=messages,
            tools=schemas,
            fallback_base_url=fb_base,
            fallback_api_key=fb_key,
            fallback_model=fb_model,
            task_class="chat",
        )
        return LlmDecision(content=str(raw.get("content") or ""), tool_calls=list(raw.get("tool_calls") or []))

    return invoke_llm


def _skill_block(skills: list[Any]) -> str:
    if not skills:
        return ""
    from donna_api.skills_exec import format_skills_for_la

    text = format_skills_for_la(skills)
    return text.replace(
        "Enabled skills (follow when relevant; closed-tool only — no web/HTTP/MCP):",
        "Skills picked for this stage (follow them):",
        1,
    )


def build_stage_messages(
    db: Session,
    *,
    matter: Any,
    org_id: str,
    workflow_name: str,
    step: dict,
    kind: str,
    instructions: str,
    offered: list[str],
    bound_tools: list[str],
    skills: list[Any],
    notes: list[str],
    library_keys: list[str],
) -> list[dict]:
    from donna_api.library_context import format_library_context_lines
    from donna_api.models import File

    files = (
        db.query(File)
        .filter(File.matter_id == matter.id, File.deleted_at.is_(None))
        .order_by(File.filename)
        .all()
    )
    names = ", ".join(f.filename for f in files) or "(no files)"
    web_on = any(t in offered for t in WEB_TOOLS)
    lines = [
        f'You are running the "{step.get("name") or STAGE_LABEL[kind]}" stage ({STAGE_LABEL[kind]}) '
        f'of the workflow "{workflow_name}" on the matter "{matter.title}".',
        STAGE_ROLE[kind],
        f"Matter files: {names}",
        *format_library_context_lines(
            db,
            org_id,
            library_on=bool(library_keys),
            library_keys=library_keys,
        ),
        (
            "Web access is on for this stage (Admin enabled)."
            if web_on
            else "Web access is off. Work only from the Matter Files and the chosen Libraries."
        ),
        "Use only the tools offered. Do not invent facts that are not in the files.",
    ]
    picked = [t for t in bound_tools if t in offered]
    if picked:
        lines.append("Tools picked for this stage (use them): " + ", ".join(picked))
    block = _skill_block(skills)
    if block:
        lines.append(block)
    user_parts = []
    if instructions:
        user_parts.append(f"The User's added instruction for this stage:\n{instructions}")
    else:
        user_parts.append(f"No added instruction; do the usual {STAGE_LABEL[kind]} work for this matter.")
    if notes:
        joined = "\n\n".join(notes)[-_MAX_NOTES:]
        user_parts.append(f"Notes from earlier stages:\n{joined}")
    return [
        {"role": "system", "content": "\n".join(lines)},
        {"role": "user", "content": "\n\n".join(user_parts)},
    ]


def run_model_stage(
    db: Session,
    config: dict,
    *,
    matter: Any,
    org_id: str,
    actor: Any,
    actor_id: str,
    workflow_name: str,
    step: dict,
    tools: list[str],
    skills: list[str],
    instructions: str,
    notes: list[str],
    library_keys: list[str] | None = None,
) -> dict:
    """Run one Research / Draft / Produce stage. Returns a result row (no exceptions)."""
    from donna_api.models import Output
    from donna_api.sandbox import Sandbox, ToolResult, enabled_slugs
    from donna_harness.loop import LoopState, run_tool_loop
    from donna_shared.egress import EgressDenied
    from donna_shared.inference import InferenceNotConfigured

    kind = str(step.get("kind") or "").lower()
    lib_keys = [k for k in (library_keys or []) if str(k or "").strip()]
    db_slugs = enabled_slugs(db)
    offered, stage_slugs, tools_off = stage_tools(db, org_id, kind, tools, db_slugs)
    skill_rows, skills_refused = _stage_skills(db, actor, config, actor_id, skills)
    may_write = kind in WRITE_STAGE_KINDS
    picked_write = [] if may_write else [t for t in (resolve_tool(x) for x in tools) if t in OUTPUT_TOOLS]
    row: dict = {
        "kind": kind,
        "name": step.get("name") or STAGE_LABEL.get(kind, kind),
        "worker_type": step.get("worker_type"),
        "tools": tools,
        "skills": skills,
        "instructions": instructions,
        "tools_used": [],
        "tools_refused": [],
        "skills_used": [getattr(s, "slug", "") for s in skill_rows],
        "skills_refused": skills_refused,
        # Same shape the record-only stages used (run consumers / older tests read it).
        "skill_results": [{"slug": getattr(x, "slug", ""), "ok": True} for x in skill_rows]
        + [{"slug": label, "denied": "turned off"} for label in skills_refused],
        "outputs": [],
        "text": "",
        "tool_calls": 0,
        "library_keys": lib_keys,
    }
    messages = build_stage_messages(
        db,
        matter=matter,
        org_id=org_id,
        workflow_name=workflow_name,
        step=step,
        kind=kind,
        instructions=instructions,
        offered=offered,
        bound_tools=[resolve_tool(t) for t in tools],
        skills=skill_rows,
        notes=notes,
        library_keys=lib_keys,
    )
    box = Sandbox(
        db,
        config,
        matter.id,
        actor_id,
        org_id=org_id,
        library_retrieval=bool(lib_keys),
        library_keys=lib_keys,
    )
    before = {o.id for o in db.query(Output.id).filter(Output.matter_id == matter.id)}
    agent = _stage_agent(db, org_id, kind)
    # Every tool call the loop actually runs: (canonical name, ok).
    ran: list[tuple[str, bool]] = []
    # What each call actually did, for the reply (0.5.6): tool, ok, files listed.
    tool_runs: list[dict] = []

    def invoke_tool(name: str, **kw):
        canon = resolve_tool(name) or name
        if not may_write and canon in OUTPUT_TOOLS:
            # Belt and braces: never offered to Research, and refused if called anyway.
            ran.append((canon, False))
            tool_runs.append({"tool": canon, "ok": False, "refused": True})
            return ToolResult(ok=False, error=READ_ONLY_REFUSAL)
        res = box.invoke(name, **kw)
        if isinstance(res, dict):
            ok, data = not res.get("error"), res
        else:
            ok, data = bool(getattr(res, "ok", True)), (getattr(res, "data", None) or {})
        unresolved = False
        if canon == "cite" and ok and not cite_resolved(db, matter.id, org_id, data):
            # Answered, but pointed at nothing real: not a read.
            ok, unresolved = False, True
        ran.append((canon, ok))
        entry: dict = {"tool": canon, "ok": ok}
        if unresolved:
            entry["unresolved"] = True
        if canon == "list_files" and ok and isinstance(data, dict):
            files = [f for f in (data.get("files") or []) if isinstance(f, dict)]
            entry["matter_files"] = sum(1 for f in files if f.get("source", "matter") == "matter")
            entry["library_files"] = sum(1 for f in files if f.get("source") == "library")
        tool_runs.append(entry)
        return res

    state = LoopState(messages=messages)
    failure = ""
    try:
        run_tool_loop(
            invoke_llm=_model_caller(db, config, agent),
            invoke_tool=invoke_tool,
            state=state,
            enabled_slugs=stage_slugs,
            require_approve_writes=False,
        )
    except InferenceNotConfigured:
        failure = NO_MODEL_TEXT
    except (EgressDenied, ToolDenied, Exception):
        failure = PARTWAY_TEXT if (ran or state.events) else MODEL_FAILED_TEXT
    for ev in state.events:
        name = str(ev.get("name") or "")
        if ev.get("type") == "tool" and name not in row["tools_used"]:
            row["tools_used"].append(name)
        elif ev.get("type") == "tool_denied" and resolve_tool(name) not in row["tools_refused"]:
            row["tools_refused"].append(resolve_tool(name))
    row["tool_calls"] = sum(1 for ev in state.events if ev.get("type") in {"tool", "tool_denied"})
    row["tool_runs"] = tool_runs
    # Files saved by this stage (also when it stopped partway: they are real Matter Outputs).
    try:
        db.flush()
        new_outputs = (
            db.query(Output)
            .filter(Output.matter_id == matter.id)
            .order_by(Output.created_at)
            .all()
        )
    except Exception:
        new_outputs = []
    for o in new_outputs:
        if o.id in before:
            continue
        row["outputs"].append(
            {"output_id": o.id, "id": o.id, "filename": o.filename, "download_url": f"/v1/outputs/{o.id}/download"}
        )
    row["text"] = _clean(state.text, 8000) if not failure else ""
    row["web_refused"] = any(t in ADMIN_GATED_TOOLS for t in row["tools_refused"]) or any(
        t in ADMIN_GATED_TOOLS for t in tools_off
    )
    row["bound_tools_off"] = tools_off
    row["read_only_refused"] = bool(picked_write) or any(
        t in OUTPUT_TOOLS for t in row["tools_refused"]
    ) or any(not ok and t in OUTPUT_TOOLS for t, ok in ran)
    if may_write and not row["outputs"]:
        tried = [(t, ok) for t, ok in ran if t in OUTPUT_TOOLS]
        if row["tool_calls"] == 0:
            reason = "no_tools"
        elif any(t in OUTPUT_TOOLS for t in row["tools_refused"]):
            reason = "refused"
        elif tried:
            reason = "failed"
        else:
            reason = "not_tried"
        row["no_file_reason"] = reason
    if failure:
        row.update(status="failed", ok=False, error=failure)
        return row
    row.update(status="done", ok=True)
    return row


def _plural(n: int, word: str) -> str:
    return f"{n} {word}{'' if n == 1 else 's'}"


def _web_bits(row: dict, runs: list[dict]) -> list[str]:
    """Web line: a web call was refused or failed, or a picked web tool was off and never tried."""
    web_runs = [r for r in runs if r.get("tool") in ADMIN_GATED_TOOLS]
    if row.get("web_refused"):
        called = any(t in ADMIN_GATED_TOOLS for t in row.get("tools_refused") or []) or any(
            not r.get("ok") for r in web_runs
        )
        return [WEB_OFF_TEXT if called else WEB_PICKED_OFF_TEXT]
    if web_runs and not any(r.get("ok") for r in web_runs):
        return ["Couldn't search the web: it did not work."]
    return []


def _research_bits(row: dict, summary: str) -> tuple[list[str], bool]:
    """What Research actually did (searched / read only when that call succeeded).

    Returns (bits, problem): problem is True when a line says a call was refused or
    did not work ("Couldn't …" / web off), or when it only listed the files
    ("Listed N Matter Files but didn't search them").
    """
    runs = [r for r in row.get("tool_runs") or [] if isinstance(r, dict)]
    ok_tools = {r["tool"] for r in runs if r.get("ok")}
    searched = bool(ok_tools & SEARCH_TOOLS)
    read = bool(ok_tools & READ_OK_TOOLS)
    web_ok = bool(ok_tools & ADMIN_GATED_TOOLS)
    lists = [r for r in runs if r.get("tool") == "list_files" and r.get("ok")]
    libs = bool(row.get("library_keys"))
    actions: list[str] = []
    listed_only = False
    if searched or read:
        verb = "Searched and read" if searched and read else ("Searched" if searched else "Read")
        where = "the Matter Files and the chosen Libraries" if (libs and searched) else "the Matter Files"
        actions.append(f"{verb} {where}")
    elif lists:
        n = max(int(r.get("matter_files") or 0) for r in lists)
        lib_n = max(int(r.get("library_files") or 0) for r in lists)
        listed = _plural(n, "Matter File")
        if lib_n:
            listed += f" and {_plural(lib_n, 'Library file')}"
        actions.append(f"Listed {listed} but didn't search {'it' if n + lib_n == 1 else 'them'}")
        listed_only = True  # asked to research, only listed: a problem
    if web_ok:
        actions.append("searched the web" if actions else "Searched the web")
    bits: list[str] = []
    not_libs = " or the chosen Libraries" if libs else ""
    if actions:
        bits.append(", and ".join(actions) + ".")
        bits.append(summary if summary else "It found nothing to report.")
    elif summary:
        bits.append(f"It answered without searching the Matter Files{not_libs}: {summary}")
    else:
        bits.append(f"It didn't search the Matter Files{not_libs}, and found nothing to report.")
    # Calls that were refused or did not work, said plainly (once per kind of call).
    web = _web_bits(row, runs)
    bits.extend(web)
    problem = bool(web) or listed_only
    refused = set(row.get("tools_refused") or [])
    unresolved = {r["tool"] for r in runs if r.get("unresolved")}
    worked = {COULD_NOT.get(t, "use a tool") for t in ok_tools}
    said: set[str] = set()
    for t in [*(row.get("tools_refused") or []), *[r["tool"] for r in runs if not r.get("ok")]]:
        if t in ADMIN_GATED_TOOLS or t in OUTPUT_TOOLS:
            continue  # web said above; writes covered by the read-only line
        what = COULD_NOT.get(t, "use a tool")
        if what in said or what in worked:
            continue  # said once; or a later call of the same kind worked
        said.add(what)
        if t in refused:
            why = "it is turned off for this stage"
        elif t in unresolved:
            why = UNRESOLVED_WHY.get(t, "it did not work")
        else:
            why = "it did not work"
        bits.append(f"Couldn't {what}: {why}.")
        problem = True
    return bits, problem


def stage_note(row: dict) -> str:
    """What a finished model stage hands to the next stage."""
    if row.get("status") != "done":
        if row.get("outputs"):
            return (
                f"{STAGE_LABEL.get(row.get('kind', ''), 'Stage')} — {row.get('name')} stopped partway. "
                "Saved Matter Outputs: " + ", ".join(o["filename"] for o in row["outputs"])
            )
        return ""
    parts = [f"{STAGE_LABEL.get(row.get('kind', ''), 'Stage')} — {row.get('name')}: {row.get('text') or '(no text)'}"]
    if row.get("outputs"):
        parts.append("Saved Matter Outputs: " + ", ".join(o["filename"] for o in row["outputs"]))
    return "\n".join(parts)


def _review_files(rows: list[dict]) -> int:
    ids = {r.get("file_id") for r in rows or [] if isinstance(r, dict) and r.get("file_id")}
    return len(ids)


def _refused_skill_labels(row: dict) -> list[str]:
    """Picked Skills that were refused (names when known, else the stored label)."""
    labels = [str(x) for x in row.get("skills_refused") or [] if str(x or "").strip()]
    if labels:
        return labels
    return [
        str(sr.get("slug") or "")
        for sr in row.get("skill_results") or []
        if isinstance(sr, dict) and sr.get("denied") and str(sr.get("slug") or "").strip()
    ]


def stage_parts(i: int, row: dict) -> tuple[str, bool]:
    """(User-facing line, problem) for one stage result.

    problem is True whenever the line reports something the User asked for that did
    not happen: the stage did not finish, a picked Skill or Tool was refused or off,
    a "Couldn't …" line, or a Draft / Produce "No file was saved …" line. One source
    for the line and the heading, so they cannot disagree.
    """
    kind = str(row.get("kind") or "")
    name = plain_text(str(row.get("name") or KIND_LABEL.get(kind) or "Stage"))
    skill_bits = [
        f"Skill “{plain_text(label)}” is turned off, so it was not used." for label in _refused_skill_labels(row)
    ]
    if kind in MODEL_STAGE_KINDS:
        saved = [plain_text(str(o.get("filename") or "")) for o in row.get("outputs") or []]
        if row.get("status") != "done":
            error = row.get("error") or MODEL_FAILED_TEXT
            if saved:
                return (
                    f"{i}. {name} — stopped partway. {error} "
                    f"Saved to Matter Outputs before it stopped: {', '.join(saved)}.",
                    True,
                )
            if error == PARTWAY_TEXT:
                return f"{i}. {name} — stopped partway. {error} No file was saved.", True
            return f"{i}. {name} — not run. {error}", True
        bits: list[str] = []
        problem = False
        summary = plain_text(_clean(row.get("text"), _MAX_SUMMARY))
        if kind == "research":
            r_bits, r_problem = _research_bits(row, summary)
            bits.extend(r_bits)
            problem = problem or r_problem
        elif summary:
            bits.append(summary)
        if saved:
            bits.append("Saved to Matter Outputs: " + ", ".join(saved) + ".")
        elif kind in WRITE_STAGE_KINDS:
            bits.append(NO_FILE_TEXT.get(str(row.get("no_file_reason") or ""), "No file was saved."))
            problem = True
        if kind == "research" and row.get("read_only_refused"):
            bits.append(READ_ONLY_TEXT)
            problem = True
        if kind != "research":
            web = _web_bits(row, [r for r in row.get("tool_runs") or [] if isinstance(r, dict)])
            bits.extend(web)
            problem = problem or bool(web)
        if skill_bits:
            bits.extend(skill_bits)
            problem = True
        for t in row.get("bound_tools_off") or []:
            problem = True  # a picked tool (web included) was not used
            if t not in ADMIN_GATED_TOOLS:
                bits.append(f"The picked tool ({TOOL_LABEL.get(t, 'tool')}) is turned off, so it was not used.")
        line = f"{i}. {name} — done. " + " ".join(bits) if bits else f"{i}. {name} — done."
        return line, problem
    if kind == "tabular_review":
        if row.get("error"):
            return f"{i}. {name} — not run. The review columns could not be read.", True
        n = _review_files(row.get("rows") or [])
        return f"{i}. {name} — reviewed {n} Matter File{'s' if n != 1 else ''}.", False
    if row.get("denied"):
        return f"{i}. {name} — not allowed.", True
    line = f"{i}. {name} — recorded."
    if skill_bits:
        return line + " " + " ".join(skill_bits), True
    return line, row.get("ok") is False


def stage_line(i: int, row: dict) -> str:
    """One User-facing line for a stage result (no System jargon)."""
    return stage_parts(i, row)[0]


def stage_problem(row: dict) -> bool:
    """True when the stage's line reports a problem (see stage_parts)."""
    return stage_parts(1, row)[1]


# Back-compat name (0.5.6 af05646): a stage "failed" now means any reported problem.
stage_failed = stage_problem


def mark_problems(results: list[dict]) -> list[dict]:
    """Stamp each result row with `problem` (the web fallback reads it)."""
    for r in results or []:
        if isinstance(r, dict):
            r["problem"] = stage_problem(r)
    return results


def run_heading(results: list[dict]) -> str:
    """"completed" only when every stage did what was asked; else "finished with problems"."""
    return HEAD_PROBLEMS if any(stage_problem(r) for r in results or [] if isinstance(r, dict)) else HEAD_OK


def run_reply(workflow_name: str, status: str, results: list[dict]) -> str:
    # `status` is the stored run status; the heading reflects what each stage did.
    head = f"Workflow **{plain_text(workflow_name)}** {run_heading(results)}."
    lines = [stage_line(i + 1, r) for i, r in enumerate(results)]
    return "\n".join([head, "", *lines]) if lines else head
