from __future__ import annotations

import json
import re

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import StreamingResponse
from pydantic import BaseModel
from sqlalchemy.orm import Session

from donna_api.audit import audit
from donna_api.usage import estimate_tokens, record_usage, resolve_group_id
from donna_api.db import get_db, session_factory
from donna_api.deps import Actor, get_actor, settings_dep
from donna_api.models import (
    Agent,
    AgentRun,
    Citation,
    Conversation,
    File,
    Message,
    Output,
    Provider,
)
from donna_api.orchestrate import (
    PlanDenied,
    approve_plan,
    persist_plan,
    plan_from_request,
    plan_from_run,
    plan_view,
    reject_plan,
    synthesize,
    tasks_for_run,
)
from donna_api.journal import (
    approve_run as journal_approve_run,
    find_by_agent_run,
    mirror_agent_plan,
    reject_run as journal_reject_run,
)
from donna_api.citations import citation_row_values, emit_cite, pin_from_citation
from donna_api.retrieve import hybrid_retrieve
from donna_api.routers.matters import _can_edit, _get_matter
from donna_api.security import decrypt_secret
from donna_api.tools import ToolDenied, assert_tool_allowed
from donna_shared.egress import EgressDenied
from donna_shared.inference import InferenceNotConfigured

router = APIRouter(tags=["chat"])


class PlanStepIn(BaseModel):
    worker_type: str
    instruction: str = ""
    tools: list[str] = []


class ChatIn(BaseModel):
    text: str
    conversation_id: str | None = None
    assign: list[str] = []
    action: str = ""
    run_id: str | None = None
    run: bool = True
    step_ids: list[str] = []
    steps: list[PlanStepIn] = []
    # LF1: lawyer LA model override — picker id ``providerId::modelName`` (or bare name).
    # Empty keeps Legal Assistant agent binding. Invalid selection → 400 (not ignored).
    model_name: str = ""
    # cw-6 / B5: Team = specialist plan path; Single (default) = Counsel tool loop
    workforce: bool = False
    # L4/F3/U1: Library shelf opt-in for this run (Legal Assistant Library multi-select).
    # Prefer library_retrieval; use_libraries is an accepted alias.
    # library_keys / library_ids select one or more collections (single key/id still accepted).
    library_retrieval: bool = False
    use_libraries: bool = False
    library_key: str = ""
    library_id: str = ""
    library_keys: list[str] = []
    library_ids: list[str] = []

    def wants_library(self) -> bool:
        from donna_api.library_context import library_opt_in

        return library_opt_in(
            library_retrieval=self.library_retrieval,
            use_libraries=self.use_libraries,
            library_key=self.library_key,
            library_id=self.library_id,
            library_keys=self.library_keys,
            library_ids=self.library_ids,
        )

    def selected_library_key(self) -> str:
        keys = self.selected_library_keys()
        return keys[0] if keys else ""

    def selected_library_id(self) -> str:
        ids = self.selected_library_ids()
        return ids[0] if ids else ""

    def selected_library_keys(self) -> list[str]:
        from donna_api.library_context import normalize_library_keys

        keys, _ids = normalize_library_keys(
            self.library_key,
            self.library_id,
            library_keys=list(self.library_keys or []),
            library_ids=list(self.library_ids or []),
        )
        return keys

    def selected_library_ids(self) -> list[str]:
        from donna_api.library_context import normalize_library_keys

        _keys, ids = normalize_library_keys(
            self.library_key,
            self.library_id,
            library_keys=list(self.library_keys or []),
            library_ids=list(self.library_ids or []),
        )
        return ids


class PlanIn(BaseModel):
    text: str = ""
    conversation_id: str | None = None
    assign: list[str] = []
    steps: list[PlanStepIn] = []
    run: bool = True


class ApproveIn(BaseModel):
    step_ids: list[str] = []
    run: bool = True


class RejectIn(BaseModel):
    reason: str = ""


class RetrieveIn(BaseModel):
    query: str
    k: int = 8
    library_retrieval: bool = False
    use_libraries: bool = False
    library_key: str = ""
    library_id: str = ""
    library_keys: list[str] = []
    library_ids: list[str] = []

    def wants_library(self) -> bool:
        from donna_api.library_context import library_opt_in

        return library_opt_in(
            library_retrieval=self.library_retrieval,
            use_libraries=self.use_libraries,
            library_key=self.library_key,
            library_id=self.library_id,
            library_keys=self.library_keys,
            library_ids=self.library_ids,
        )


class ToolIn(BaseModel):
    name: str
    matter_id: str | None = None
    query: str = ""
    file_id: str | None = None
    pattern: str = ""
    filename: str = ""
    content: str = ""
    output_id: str | None = None
    locator: str = ""
    quote: str = ""
    chunk_id: str | None = None
    ordinal: int | None = None
    start: int | None = None
    end: int | None = None
    # U4 office produce
    format: str = ""
    title: str = ""
    source: str = "content"
    template_item_id: str = ""
    template_name: str = ""
    template_filename: str = ""
    fields: dict = {}
    conversation_id: str | None = None
    library_retrieval: bool = False
    use_libraries: bool = False
    library_key: str = ""
    library_id: str = ""
    library_keys: list[str] = []
    library_ids: list[str] = []

    def wants_library(self) -> bool:
        from donna_api.library_context import library_opt_in

        return library_opt_in(
            library_retrieval=self.library_retrieval,
            use_libraries=self.use_libraries,
            library_key=self.library_key,
            library_id=self.library_id,
            library_keys=self.library_keys,
            library_ids=self.library_ids,
        )


def _inf(config: dict) -> dict:
    return config.get("inference") or {}


def _cos(db: Session, org_id: str) -> Agent:
    agent = (
        db.query(Agent)
        .filter(Agent.org_id == org_id, Agent.kind.in_(["legal_assistant", "chief_of_staff"]), Agent.enabled.is_(True))
        .first()
    )
    if agent is None:
        raise HTTPException(status_code=500, detail="Legal Assistant is not configured")
    return agent


def _provider_pair(
    db: Session,
    config: dict,
    agent: Agent,
    *,
    model_override: str = "",
    provider_id_override: str = "",
) -> tuple[str, str, str, str, str, str]:
    inf = _inf(config)
    base = str(inf.get("base_url") or "")
    key = str(inf.get("api_key") or "")
    model = (model_override or "").strip() or agent.model_name or str(inf.get("chat_model") or inf.get("model") or "")
    fb_base = fb_key = fb_model = ""
    primary_id = (provider_id_override or "").strip() or agent.provider_id
    if primary_id:
        p = db.get(Provider, primary_id)
        if p and p.enabled:
            base = p.base_url or base
            key = decrypt_secret(p.api_key_enc, config) or key
    if agent.fallback_provider_id:
        fp = db.get(Provider, agent.fallback_provider_id)
        if fp and fp.enabled:
            fb_base = fp.base_url
            fb_key = decrypt_secret(fp.api_key_enc, config)
            fb_model = agent.fallback_model_name
    return base, key, model, fb_base, fb_key, fb_model


def _grep(db: Session, matter_id: str, pattern: str) -> list[dict]:
    files = db.query(File).filter(File.matter_id == matter_id, File.deleted_at.is_(None)).all()
    try:
        rx = re.compile(pattern, re.I)
    except re.error:
        rx = re.compile(re.escape(pattern), re.I)
    from donna_api.models import Chunk

    hits = []
    ids = [f.id for f in files]
    if not ids:
        return []
    chunks = db.query(Chunk).filter(Chunk.file_id.in_(ids)).all()
    for ch in chunks:
        if rx.search(ch.text or ""):
            f = db.get(File, ch.file_id)
            snippet = (ch.text or "")[:400]
            hits.append(
                {
                    "file_id": ch.file_id,
                    "chunk_id": ch.id,
                    "filename": f.filename if f else "",
                    "locator": ch.locator,
                    "ordinal": ch.ordinal or 0,
                    "quote": snippet,
                    "snippet": snippet,
                    "start": getattr(ch, "char_start", None),
                    "end": getattr(ch, "char_end", None),
                }
            )
            if len(hits) >= 20:
                break
    return hits


def _raise_plan(exc: Exception) -> None:
    if isinstance(exc, PlanDenied):
        raise HTTPException(status_code=int(exc.status_code or 403), detail=str(exc)) from exc
    if isinstance(exc, ToolDenied):
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    raise exc


def _step_dicts(steps: list[PlanStepIn]) -> list[dict]:
    return [
        {"worker_type": s.worker_type, "instruction": s.instruction, "tools": list(s.tools or [])}
        for s in steps
    ]


def _latest_plan(db: Session, matter_id: str, conversation_id: str | None = None) -> AgentRun | None:
    q = db.query(AgentRun).filter(AgentRun.matter_id == matter_id, AgentRun.kind == "plan")
    if conversation_id:
        q = q.filter(AgentRun.conversation_id == conversation_id)
    return q.order_by(AgentRun.created_at.desc()).first()


def _require_plan_run(db: Session, actor: Actor, run_id: str) -> AgentRun:
    run = db.get(AgentRun, run_id)
    if run is None or run.kind != "plan":
        raise HTTPException(status_code=404, detail="plan not found")
    _get_matter(db, actor, run.matter_id)
    return run


@router.post("/tools/invoke")
def invoke_closed_tool(
    body: ToolIn,
    db: Session = Depends(get_db),
    actor: Actor = Depends(get_actor),
    config: dict = Depends(settings_dep),
) -> dict:
    try:
        name = assert_tool_allowed(body.name)
    except ToolDenied as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    if not body.matter_id:
        raise HTTPException(status_code=400, detail="matter_id required")
    matter = _get_matter(db, actor, body.matter_id)
    if name == "vault_search":
        hits = hybrid_retrieve(
            db,
            config,
            matter.id,
            body.query or "",
            8,
            org_id=actor.org_id,
            library_retrieval=body.wants_library(),
            library_key=getattr(body, "library_key", "") or "",
            library_id=getattr(body, "library_id", "") or "",
            library_keys=list(getattr(body, "library_keys", None) or []),
            library_ids=list(getattr(body, "library_ids", None) or []),
        )
        mode = "fts"
        if hits:
            src = hits[0].get("source")
            if src == "hybrid":
                mode = "hybrid"
            elif src == "library":
                mode = "library"
            elif any(h.get("source") == "library" for h in hits):
                mode = "matter+library"
        return {
            "tool": name,
            "hits": hits,
            "mode": mode,
            "library_retrieval": body.wants_library(),
        }
    if name == "list_files":
        from donna_api.library_context import library_file_rows

        files = db.query(File).filter(File.matter_id == matter.id, File.deleted_at.is_(None)).all()
        rows = [{"id": f.id, "filename": f.filename, "source": "matter"} for f in files]
        if body.wants_library():
            rows.extend(
                library_file_rows(
                    db,
                    actor.org_id,
                    library_on=True,
                    library_key=getattr(body, "library_key", "") or "",
                    library_id=getattr(body, "library_id", "") or "",
                    library_keys=list(getattr(body, "library_keys", None) or []),
                    library_ids=list(getattr(body, "library_ids", None) or []),
                )
            )
        return {
            "tool": name,
            "files": rows,
            "library_retrieval": body.wants_library(),
            "library_key": getattr(body, "library_key", "") or "",
            "library_keys": list(getattr(body, "library_keys", None) or []),
        }
    if name == "read_file":
        if not body.file_id:
            raise HTTPException(status_code=400, detail="file_id required")
        f = db.get(File, body.file_id)
        if f is None or f.matter_id != matter.id or f.deleted_at is not None:
            raise HTTPException(status_code=404, detail="file not found")
        from donna_api.models import Chunk

        chunks = db.query(Chunk).filter(Chunk.file_id == f.id).all()
        return {"tool": name, "filename": f.filename, "content": "\n".join(c.text for c in chunks[:12])}
    if name == "grep_files":
        return {"tool": name, "hits": _grep(db, matter.id, body.pattern or body.query)}
    if name in {"write_output", "edit_output", "produce_office", "inspect_pdf_form", "fill_pdf_form"}:
        from donna_api.sandbox import Sandbox

        write_tools = {"write_output", "edit_output", "produce_office", "fill_pdf_form"}
        if name in write_tools and not _can_edit(db, actor, matter):
            raise HTTPException(status_code=403, detail="cannot write outputs")
        box = Sandbox(
            db,
            config,
            matter.id,
            actor.id,
            org_id=actor.org_id,
            conversation_id=body.conversation_id or "",
            library_retrieval=body.wants_library(),
            library_key=body.library_key or "",
            library_id=body.library_id or "",
            library_keys=list(body.library_keys or []),
            library_ids=list(body.library_ids or []),
        )
        if name == "edit_output":
            result = box.edit_output(output_id=body.output_id or "", content=body.content or "")
        elif name == "produce_office":
            result = box.produce_office(
                format=body.format or "docx",
                filename=body.filename or "",
                title=body.title or "",
                content=body.content or "",
                fields=dict(body.fields or {}),
                template_item_id=body.template_item_id or "",
                template_name=body.template_name or body.template_filename or "",
                source=body.source or "content",
            )
        elif name == "inspect_pdf_form":
            fid = (body.file_id or body.template_item_id or "").strip()
            if not fid:
                raise HTTPException(status_code=400, detail="file_id or template_item_id required")
            result = box.inspect_pdf_form(file_id=fid)
        elif name == "fill_pdf_form":
            fid = (body.file_id or body.template_item_id or "").strip()
            if not fid:
                raise HTTPException(status_code=400, detail="file_id or template_item_id required")
            result = box.fill_pdf_form(
                file_id=fid,
                fields=dict(body.fields or {}),
                filename=body.filename or "",
            )
        else:
            result = box.write_output(
                filename=body.filename or "deliverable.md",
                content=body.content or "",
                mime="text/markdown" if (body.filename or "").endswith(".md") else "text/plain",
            )
        if not result.ok:
            raise HTTPException(status_code=400, detail=result.error or "tool failed")
        if name in write_tools:
            db.commit()
        return {"tool": name, "output": result.data, "artifact": result.data, "result": result.data}
    if name == "cite":
        pin = emit_cite(
            db,
            matter_id=matter.id,
            file_id=body.file_id or "",
            chunk_id=body.chunk_id or "",
            filename=body.filename,
            locator=body.locator,
            quote=body.quote or body.query,
            ordinal=body.ordinal,
            start=body.start,
            end=body.end,
        )
        return {"tool": name, "ok": True, "pin": pin, **pin}
    raise HTTPException(status_code=400, detail="unknown closed tool")


@router.post("/matters/{matter_id}/retrieve")
def retrieve(
    matter_id: str,
    body: RetrieveIn,
    db: Session = Depends(get_db),
    actor: Actor = Depends(get_actor),
    config: dict = Depends(settings_dep),
) -> dict:
    _get_matter(db, actor, matter_id)
    hits = hybrid_retrieve(
        db,
        config,
        matter_id,
        body.query,
        body.k,
        org_id=actor.org_id,
        library_retrieval=body.wants_library(),
        library_key=getattr(body, "library_key", "") or "",
        library_id=getattr(body, "library_id", "") or "",
        library_keys=list(getattr(body, "library_keys", None) or []),
        library_ids=list(getattr(body, "library_ids", None) or []),
    )
    mode = "fts"
    if any(h.get("source") == "hybrid" for h in hits):
        mode = "hybrid"
    elif any(h.get("source") == "library" for h in hits):
        mode = "matter+library" if any(h.get("source") != "library" for h in hits) else "library"
    return {"hits": hits, "mode": mode, "library_retrieval": body.wants_library()}


@router.get("/conversations")
def search_conversations(
    q: str = "",
    matter_id: str | None = None,
    db: Session = Depends(get_db),
    actor: Actor = Depends(get_actor),
) -> dict:
    from donna_api.routers.matters import _visible_ids

    visible = _visible_ids(db, actor)
    if not visible:
        return {"conversations": [], "q": q}
    query = db.query(Conversation).filter(Conversation.matter_id.in_(visible))
    if matter_id:
        _get_matter(db, actor, matter_id)
        query = query.filter(Conversation.matter_id == matter_id)
    needle = (q or "").strip().lower()
    rows = query.order_by(Conversation.created_at.desc()).all()
    out = []
    for c in rows:
        if needle:
            blob = (c.title or "").lower()
            msgs = db.query(Message).filter(Message.conversation_id == c.id).all()
            blob += " " + " ".join((m.content or "").lower() for m in msgs)
            if needle not in blob:
                continue
        out.append(
            {
                "id": c.id,
                "matter_id": c.matter_id,
                "title": c.title,
                "model_name": c.model_name,
                "created_at": c.created_at.isoformat() if c.created_at else "",
            }
        )
    return {"conversations": out, "q": q}


@router.get("/matters/{matter_id}/conversations")
def list_convos(matter_id: str, db: Session = Depends(get_db), actor: Actor = Depends(get_actor)) -> dict:
    _get_matter(db, actor, matter_id)
    rows = db.query(Conversation).filter(Conversation.matter_id == matter_id).all()
    return {"conversations": [{"id": c.id, "title": c.title, "model_name": c.model_name} for c in rows]}


@router.get("/conversations/{conversation_id}/messages")
def list_messages(conversation_id: str, db: Session = Depends(get_db), actor: Actor = Depends(get_actor)) -> dict:
    convo = db.get(Conversation, conversation_id)
    if convo is None:
        raise HTTPException(status_code=404, detail="conversation not found")
    _get_matter(db, actor, convo.matter_id)
    msgs = db.query(Message).filter(Message.conversation_id == convo.id).order_by(Message.created_at).all()
    from donna_api.message_artifacts import artifact_payload, split_artifacts

    out = []
    for m in msgs:
        cites = db.query(Citation).filter(Citation.message_id == m.id).all()
        display, arts = split_artifacts(m.content or "")
        out.append(
            {
                "id": m.id,
                "role": m.role,
                "content": display if m.role == "assistant" else m.content,
                "citations": [pin_from_citation(c) for c in cites],
                "artifacts": [artifact_payload(a) for a in arts],
            }
        )
    return {"messages": out, "model_name": convo.model_name}


class ConversationNoteIn(BaseModel):
    content: str
    role: str = "assistant"


@router.post("/conversations/{conversation_id}/messages")
def append_conversation_message(
    conversation_id: str,
    body: ConversationNoteIn,
    db: Session = Depends(get_db),
    actor: Actor = Depends(get_actor),
) -> dict:
    """Append a short assistant note (U2 ingest/promote status) into an existing thread."""
    convo = db.get(Conversation, conversation_id)
    if convo is None:
        raise HTTPException(status_code=404, detail="conversation not found")
    _get_matter(db, actor, convo.matter_id)
    role = (body.role or "assistant").strip().lower()
    if role != "assistant":
        raise HTTPException(status_code=400, detail="only assistant notes are allowed")
    content = (body.content or "").strip()
    if not content:
        raise HTTPException(status_code=400, detail="content required")
    if len(content) > 2000:
        content = content[:2000]
    msg = Message(conversation_id=convo.id, role="assistant", content=content)
    db.add(msg)
    db.flush()
    audit(db, actor.id, actor.org_id, "conversation.note", "message", msg.id)
    db.commit()
    db.refresh(msg)
    return {"message": {"id": msg.id, "role": msg.role, "content": msg.content, "citations": []}}



def _ensure_convo(db: Session, matter, actor: Actor, body_convo_id: str | None, title: str, agent_id: str, model: str):
    if body_convo_id:
        convo = db.get(Conversation, body_convo_id)
        if convo is None or convo.matter_id != matter.id:
            raise HTTPException(status_code=404, detail="conversation not found")
        return convo
    convo = Conversation(
        matter_id=matter.id,
        user_id=actor.id,
        title=(title[:60] or "Thread"),
        agent_id=agent_id,
        model_name=model or "unconfigured",
    )
    db.add(convo)
    db.flush()
    return convo



def _journal_mirror_plan(
    db: Session,
    *,
    actor: Actor,
    matter_id: str,
    conversation_id: str | None,
    agent_run: AgentRun,
    plan_obj,
    model_name: str = "",
    config: dict | None = None,
) -> None:
    """Persist ids-only journal row for an AgentRun plan (cw-1 audit)."""
    if find_by_agent_run(db, agent_run.id) is not None:
        return
    steps = []
    if plan_obj is not None:
        for i, s in enumerate(getattr(plan_obj, "steps", None) or []):
            steps.append(
                {
                    "worker_type": getattr(s, "worker_type", "") or "",
                    "order": int(getattr(s, "order", i) or i),
                }
            )
    if not steps:
        payload_steps = []
        try:
            import json as _json
            payload_steps = (_json.loads(agent_run.payload_json or "{}").get("plan") or {}).get("steps") or []
        except Exception:
            payload_steps = []
        for i, item in enumerate(payload_steps):
            if isinstance(item, dict):
                steps.append(
                    {
                        "worker_type": str(item.get("worker_type") or ""),
                        "order": int(item.get("order") if item.get("order") is not None else i),
                    }
                )
    mirror_agent_plan(
        db,
        matter_id=matter_id,
        org_id=actor.org_id,
        created_by=actor.id,
        conversation_id=conversation_id,
        agent_run_id=agent_run.id,
        plan_steps=steps,
        model_name=model_name or "",
        title=(agent_run.summary or "Plan")[:300],
        config=config,
    )


def _journal_sync_status(db: Session, agent_run: AgentRun, *, approved: bool, execute_stub: bool = False) -> None:
    jrun = find_by_agent_run(db, agent_run.id)
    if jrun is None:
        return
    if approved:
        journal_approve_run(db, jrun, execute_stub=execute_stub)
    else:
        journal_reject_run(db, jrun, reason="Rejected")


@router.post("/matters/{matter_id}/plan")
def create_plan(
    matter_id: str,
    body: PlanIn,
    db: Session = Depends(get_db),
    actor: Actor = Depends(get_actor),
    config: dict = Depends(settings_dep),
) -> dict:
    matter = _get_matter(db, actor, matter_id)
    if not actor.has("reviewer"):
        raise HTTPException(status_code=403, detail="viewers cannot plan")
    cos = _cos(db, actor.org_id)
    _, _, model, _, _, _ = _provider_pair(db, config, cos)
    convo = None
    if body.conversation_id or body.text:
        # CH2: title is optional History summary — do not seed from plan text.
        convo = _ensure_convo(
            db, matter, actor, body.conversation_id, "", cos.id, model or "unconfigured"
        )
    try:
        plan = plan_from_request(
            db,
            actor.org_id,
            body.text,
            config,
            assign=body.assign,
            steps=_step_dicts(body.steps) if body.steps else None,
        )
        run, _tasks = persist_plan(
            db,
            matter_id=matter.id,
            org_id=actor.org_id,
            actor_id=actor.id,
            conversation_id=convo.id if convo else None,
            agent_id=cos.id,
            query=body.text,
            plan=plan,
        )
        _journal_mirror_plan(
            db,
            actor=actor,
            matter_id=matter.id,
            conversation_id=convo.id if convo else None,
            agent_run=run,
            plan_obj=plan,
            model_name=model or "",
            config=config,
        )
        view = plan_view(run, _tasks)
        if body.run:
            view = approve_plan(db, config, run, actor, run_now=True)
            _journal_sync_status(db, run, approved=True, execute_stub=False)
    except (PlanDenied, ToolDenied) as exc:
        _raise_plan(exc)
    audit(db, actor.id, actor.org_id, "plan.create", "agent_run", run.id)
    db.commit()
    return view


@router.get("/matters/{matter_id}/plans")
def list_plans(matter_id: str, db: Session = Depends(get_db), actor: Actor = Depends(get_actor)) -> dict:
    _get_matter(db, actor, matter_id)
    runs = (
        db.query(AgentRun)
        .filter(AgentRun.matter_id == matter_id, AgentRun.kind == "plan")
        .order_by(AgentRun.created_at.desc())
        .all()
    )
    return {"plans": [plan_view(r, tasks_for_run(db, r)) for r in runs]}


@router.get("/runs/{run_id}")
def get_plan_run(run_id: str, db: Session = Depends(get_db), actor: Actor = Depends(get_actor)) -> dict:
    run = _require_plan_run(db, actor, run_id)
    return plan_view(run, tasks_for_run(db, run))


@router.post("/runs/{run_id}/approve")
def approve_plan_run(
    run_id: str,
    body: ApproveIn | None = None,
    db: Session = Depends(get_db),
    actor: Actor = Depends(get_actor),
    config: dict = Depends(settings_dep),
) -> dict:
    if not actor.has("reviewer"):
        raise HTTPException(status_code=403, detail="viewers cannot approve")
    run = _require_plan_run(db, actor, run_id)
    body = body or ApproveIn()
    try:
        view = approve_plan(
            db,
            config,
            run,
            actor,
            step_ids=list(body.step_ids or []),
            run_now=bool(body.run),
        )
    except (PlanDenied, ToolDenied) as exc:
        _raise_plan(exc)
    _journal_sync_status(db, run, approved=True, execute_stub=False)
    audit(db, actor.id, actor.org_id, "plan.approve", "agent_run", run.id)
    db.commit()
    return view


@router.post("/runs/{run_id}/reject")
def reject_plan_run(
    run_id: str,
    body: RejectIn | None = None,
    db: Session = Depends(get_db),
    actor: Actor = Depends(get_actor),
) -> dict:
    if not actor.has("reviewer"):
        raise HTTPException(status_code=403, detail="viewers cannot reject")
    run = _require_plan_run(db, actor, run_id)
    body = body or RejectIn()
    try:
        view = reject_plan(db, run, reason=body.reason)
    except PlanDenied as exc:
        _raise_plan(exc)
    _journal_sync_status(db, run, approved=False)
    audit(db, actor.id, actor.org_id, "plan.reject", "agent_run", run.id)
    db.commit()
    return view


@router.post("/matters/{matter_id}/chat")
def chat_stream(
    matter_id: str,
    body: ChatIn,
    db: Session = Depends(get_db),
    actor: Actor = Depends(get_actor),
    config: dict = Depends(settings_dep),
):
    matter = _get_matter(db, actor, matter_id)
    if not actor.has("reviewer"):
        raise HTTPException(status_code=403, detail="viewers cannot chat")
    cos = _cos(db, actor.org_id)
    override_provider_id = ""
    override_model = ""
    display_model = ""
    raw_pick = (body.model_name or "").strip()
    if raw_pick:
        from donna_api.role_models import ModelsError, picker_id_for, resolve_assistant_chat_model

        try:
            resolved = resolve_assistant_chat_model(db, actor.org_id, raw_pick)
        except ModelsError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        if resolved:
            override_provider_id = str(resolved["provider_id"] or "")
            override_model = str(resolved["model_name"] or "")
            display_model = str(resolved["picker_id"] or picker_id_for(override_provider_id, override_model))
    base, key, model, fb_base, fb_key, fb_model = _provider_pair(
        db,
        config,
        cos,
        model_override=override_model,
        provider_id_override=override_provider_id,
    )
    if not display_model:
        from donna_api.role_models import picker_id_for

        # Prefer picker id so the robot Select can show the model that actually ran.
        display_model = picker_id_for(
            override_provider_id or cos.provider_id,
            model or cos.model_name,
        )
    # CH2: do not seed title from first user query — History cards use summary||Matter+time.
    convo = _ensure_convo(db, matter, actor, body.conversation_id, "", cos.id, display_model)
    user_msg = Message(conversation_id=convo.id, role="user", content=body.text)
    db.add(user_msg)
    chat_run = AgentRun(
        matter_id=matter.id,
        conversation_id=convo.id,
        agent_id=cos.id,
        status="running",
        summary="Legal Assistant turn",
        kind="chat",
    )
    db.add(chat_run)
    db.flush()

    action = (body.action or "").strip().lower()
    # Single (default): Counsel closed-tool loop so QUICK_ACTIONS skill slugs are callable.
    # Team (workforce=true): specialist plan + synthesize (existing path).
    use_counsel = not bool(body.workforce) and action not in {"approve", "reject"}

    plan_run: AgentRun | None = None
    plan_obj = None
    notes: list[dict] = []
    events: list[dict] = []
    counsel_view: dict | None = None

    if use_counsel:
        from donna_api.assistant import run_assistant_turn

        try:
            counsel_view = run_assistant_turn(
                db,
                config,
                matter=matter,
                org_id=actor.org_id,
                actor_id=actor.id,
                query=body.text,
                conversation_id=convo.id,
                require_approve_writes=False,
                library_retrieval=body.wants_library(),
                library_key=body.selected_library_key(),
                library_id=body.selected_library_id(),
                library_keys=body.selected_library_keys(),
                library_ids=body.selected_library_ids(),
                model_name=override_model,
                provider_id=override_provider_id,
            )
        except (InferenceNotConfigured, EgressDenied) as exc:
            counsel_view = {
                "run_id": "",
                "status": "completed",
                "text": str(exc),
                "citations": [],
                "artifacts": [],
                "events": [{"type": "error", "error": str(exc)}],
                "pending_writes": [],
                "planner": "run_tool_loop",
            }
        except Exception as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        chat_run.status = "completed"
        chat_run.summary = ((counsel_view or {}).get("text") or "Counsel turn")[:240]
        if counsel_view and counsel_view.get("run_id"):
            # Link chat audit to the assistant AgentRun when present
            plan_run_id_hint = str(counsel_view.get("run_id") or "")
        else:
            plan_run_id_hint = ""
        audit(db, actor.id, actor.org_id, "chat.counsel", "conversation", convo.id)
    else:
        plan_run_id_hint = ""
        try:
            if action in {"approve", "reject"}:
                plan_run = db.get(AgentRun, body.run_id) if body.run_id else _latest_plan(db, matter.id, convo.id)
                if plan_run is None or plan_run.kind != "plan" or plan_run.matter_id != matter.id:
                    raise HTTPException(status_code=404, detail="plan not found")
                if action == "reject":
                    reject_plan(db, plan_run, reason=body.text or "")
                    _journal_sync_status(db, plan_run, approved=False)
                    audit(db, actor.id, actor.org_id, "plan.reject", "agent_run", plan_run.id)
                else:
                    view = approve_plan(
                        db,
                        config,
                        plan_run,
                        actor,
                        step_ids=list(body.step_ids or []),
                        run_now=bool(body.run),
                    )
                    notes = view.get("notes") or []
                    events = view.get("events") or []
                    _journal_sync_status(db, plan_run, approved=True, execute_stub=False)
                    audit(db, actor.id, actor.org_id, "plan.approve", "agent_run", plan_run.id)
                plan_obj = plan_from_run(plan_run, tasks_for_run(db, plan_run))
            else:
                plan_obj = plan_from_request(
                    db,
                    actor.org_id,
                    body.text,
                    config,
                    assign=body.assign,
                    steps=_step_dicts(body.steps) if body.steps else None,
                )
                plan_run, _tasks = persist_plan(
                    db,
                    matter_id=matter.id,
                    org_id=actor.org_id,
                    actor_id=actor.id,
                    conversation_id=convo.id,
                    agent_id=cos.id,
                    query=body.text,
                    plan=plan_obj,
                )
                _journal_mirror_plan(
                    db,
                    actor=actor,
                    matter_id=matter.id,
                    conversation_id=convo.id,
                    agent_run=plan_run,
                    plan_obj=plan_obj,
                    model_name=display_model,
                    config=config,
                )
                if body.run:
                    view = approve_plan(db, config, plan_run, actor, run_now=True)
                    notes = view.get("notes") or []
                    events = view.get("events") or []
                    _journal_sync_status(db, plan_run, approved=True, execute_stub=False)
                audit(db, actor.id, actor.org_id, "plan.create", "agent_run", plan_run.id)
        except HTTPException:
            raise
        except (PlanDenied, ToolDenied) as exc:
            _raise_plan(exc)

    hits = []
    if counsel_view and counsel_view.get("citations"):
        hits = list(counsel_view.get("citations") or [])
    else:
        # Fallback retrieve: Matter always; Library only when Library chip is on (L4).
        hits = hybrid_retrieve(
            db,
            config,
            matter.id,
            body.text,
            6,
            org_id=actor.org_id,
            library_retrieval=body.wants_library(),
            library_key=body.selected_library_key(),
            library_id=body.selected_library_id(),
            library_keys=body.selected_library_keys(),
            library_ids=body.selected_library_ids(),
        )
    prior = (
        db.query(Message)
        .filter(Message.conversation_id == convo.id)
        .order_by(Message.created_at)
        .all()
    )
    history = [{"role": m.role, "content": m.content} for m in prior if m.role in {"user", "assistant"}]
    db.commit()

    convo_id = convo.id
    chat_run_id = chat_run.id
    plan_run_id = (
        str((counsel_view or {}).get("run_id") or plan_run_id_hint or "")
        if use_counsel
        else (plan_run.id if plan_run is not None else "")
    )
    plan_view_payload = plan_view(plan_run, tasks_for_run(db, plan_run)) if plan_run is not None else {}
    matter_pk = matter.id
    user_text = body.text
    stored_events = list(events)
    stored_notes = list(notes)
    stored_plan = plan_obj
    stored_hits = hits
    stored_history = history
    stored_cos_id = cos.id
    stored_counsel = counsel_view
    stored_use_counsel = use_counsel
    stored_model_override = override_model
    stored_provider_override = override_provider_id

    def gen():
        yield _sse(
            {
                "type": "meta",
                "conversation_id": convo_id,
                "model": display_model,
                "agent": "Legal Assistant",
                "run_id": plan_run_id,
            }
        )
        if plan_view_payload:
            plan_steps = list((plan_view_payload.get("plan") or {}).get("steps") or [])
            yield _sse(
                {
                    "type": "plan",
                    **plan_view_payload,
                    "steps": plan_steps,
                    "status": (plan_view_payload.get("run") or {}).get("status") or "",
                }
            )
        # Skip user-visible citation payloads when LA counsel finished with empty prose
        # (keeps LoopState citations for non-chat consumers; avoids stub-only chat bubbles).
        counsel_text_for_cite = (
            str((stored_counsel or {}).get("text") or "").strip()
            if stored_use_counsel and stored_counsel is not None
            else None
        )
        counsel_empty_prose = (
            stored_use_counsel
            and stored_counsel is not None
            and not counsel_text_for_cite
            and not (stored_counsel or {}).get("pending_writes")
        )
        if stored_hits and not counsel_empty_prose:
            yield _sse({"type": "citations", "citations": stored_hits})
        for ev in stored_events:
            yield _sse(ev)
        parts: list[str] = []
        usage_out: dict = {}
        if stored_use_counsel and stored_counsel is not None:
            # Counsel tool loop already ran; stream final text (+ any tool events).
            for ev in list(stored_counsel.get("events") or []):
                yield _sse(ev if isinstance(ev, dict) else {"type": "tool", "raw": str(ev)})
            from donna_api.message_artifacts import artifact_payload as _art_payload

            for art in list(stored_counsel.get("artifacts") or []):
                if isinstance(art, dict):
                    yield _sse({"type": "artifact", "artifact": _art_payload(art)})
            counsel_text = str(stored_counsel.get("text") or "")
            if counsel_text:
                parts.append(counsel_text)
                yield _sse({"type": "token", "text": counsel_text})
            elif stored_counsel.get("pending_writes"):
                msg = "Counsel drafted an output and is awaiting write approval."
                parts.append(msg)
                yield _sse({"type": "token", "text": msg})
            text = "".join(parts)
        else:
            db3 = session_factory()()
            try:
                cos_row = db3.get(Agent, stored_cos_id)
                if cos_row is None:
                    text = "Legal Assistant is not configured"
                    parts.append(text)
                    yield _sse({"type": "error", "error": text})
                else:
                    try:
                        for token in synthesize(
                            db3,
                            config,
                            cos=cos_row,
                            query=user_text,
                            plan=stored_plan,
                            notes=stored_notes,
                            history=stored_history,
                            usage_out=usage_out,
                            model_override=stored_model_override,
                            provider_id_override=stored_provider_override,
                        ):
                            parts.append(token)
                            yield _sse({"type": "token", "text": token})
                    except InferenceNotConfigured as exc:
                        msg = str(exc)
                        parts.append(msg)
                        yield _sse({"type": "error", "error": msg})
                    except EgressDenied as exc:
                        msg = str(exc)
                        parts.append(msg)
                        yield _sse({"type": "error", "error": msg})
                    except Exception as exc:
                        msg = f"model call failed: {exc}"
                        parts.append(msg)
                        yield _sse({"type": "error", "error": msg})
            finally:
                db3.close()
            text = "".join(parts)
        prompt_tokens = int(usage_out.get("prompt_tokens") or 0)
        completion_tokens = int(usage_out.get("completion_tokens") or 0)
        tokens_estimated = bool(usage_out.get("estimated", True))
        if prompt_tokens == 0 and completion_tokens == 0:
            hist_parts = [str(m.get("content") or "") for m in stored_history]
            prompt_tokens = estimate_tokens(user_text, *hist_parts)
            completion_tokens = estimate_tokens(text)
            tokens_estimated = True
        db2 = session_factory()()
        try:
            from donna_api.message_artifacts import attach_artifacts, artifact_payload

            counsel_arts = []
            if stored_use_counsel and stored_counsel is not None:
                counsel_arts = [
                    artifact_payload(a)
                    for a in list(stored_counsel.get("artifacts") or [])
                    if isinstance(a, dict)
                ]
            assistant = Message(
                conversation_id=convo_id,
                role="assistant",
                content=attach_artifacts(text, counsel_arts),
            )
            db2.add(assistant)
            db2.flush()
            if stored_hits:
                for h in stored_hits:
                    db2.add(Citation(message_id=assistant.id, **citation_row_values(h)))
            r = db2.get(AgentRun, chat_run_id)
            if r:
                r.status = "completed"
            c = db2.get(Conversation, convo_id)
            if c:
                c.model_name = display_model
            audit(db2, actor.id, actor.org_id, "chat.turn", "conversation", convo_id)
            record_usage(
                db2,
                org_id=actor.org_id,
                user_id=actor.id,
                group_id=resolve_group_id(db2, actor.id),
                business_unit_id=None,
                matter_id=matter_pk,
                conversation_id=convo_id,
                agent_run_id=chat_run_id,
                model_name=display_model,
                prompt_tokens=prompt_tokens,
                completion_tokens=completion_tokens,
                event_type="chat.turn",
                tokens_estimated=tokens_estimated,
            )
            db2.commit()
        finally:
            db2.close()
        yield _sse(
            {
                "type": "done",
                "conversation_id": convo_id,
                "model": display_model,
                "run_id": plan_run_id,
                "status": (plan_view_payload.get("run") or {}).get("status") or "",
            }
        )

    return StreamingResponse(gen(), media_type="text/event-stream")


def _sse(payload: dict) -> str:
    return f"data: {json.dumps(payload)}\n\n"
