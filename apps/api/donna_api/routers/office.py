"""Serve the Word add-in from the local API. No Graph. No Microsoft 365 cloud."""

from __future__ import annotations

from pathlib import Path
from xml.sax.saxutils import escape

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, Response
from pydantic import BaseModel
from sqlalchemy.orm import Session

from donna_api.citations import emit_cite, pin_from_citation, resolve_span
from donna_api.db import get_db
from donna_api.deps import Actor, get_actor
from donna_api.models import Citation, Conversation, Message, Output
from donna_api.routers.matters import _get_matter
from donna_shared.config import api_url, load_config

router = APIRouter(prefix="/office", tags=["office"])

_STATIC_NAMES = {
    "taskpane.html",
    "taskpane.js",
    "taskpane.css",
    "office-local.js",
    "sideload.html",
    "sideload.ps1",
    "README.md",
    "icon-32.png",
    "icon-64.png",
    "manifest.xml",
}


def _office_dir() -> Path:
    here = Path(__file__).resolve()
    candidates = [
        here.parents[4] / "apps" / "web" / "office",
        here.parents[3] / "web" / "office",
        Path("/app/apps/web/office"),
        Path.cwd() / "apps" / "web" / "office",
    ]
    for path in candidates:
        if path.is_dir():
            return path
    raise HTTPException(status_code=500, detail="office add-in files are not installed")


def _origin(cfg: dict) -> str:
    return api_url(cfg)


def _manifest_xml(origin: str) -> str:
    src = escape(origin.rstrip("/") + "/office/taskpane.html")
    icon32 = escape(origin.rstrip("/") + "/office/icon-32.png")
    icon64 = escape(origin.rstrip("/") + "/office/icon-64.png")
    help_url = escape(origin.rstrip("/") + "/office/sideload.html")
    orig = escape(origin.rstrip("/"))
    static = _office_dir() / "manifest.xml"
    text = static.read_text(encoding="utf-8")
    text = text.replace("http://127.0.0.1:8080/office/taskpane.html", src)
    text = text.replace("http://127.0.0.1:8080/office/icon-32.png", icon32)
    text = text.replace("http://127.0.0.1:8080/office/icon-64.png", icon64)
    text = text.replace("http://127.0.0.1:8080/office/sideload.html", help_url)
    text = text.replace("http://127.0.0.1:8080", orig)
    return text


@router.get("/config.json")
def office_config() -> JSONResponse:
    cfg = load_config()
    origin = _origin(cfg)
    app = cfg.get("app") or {}
    return JSONResponse(
        {
            "api_origin": origin,
            "bind": str(app.get("bind") or ""),
            "api_port": app.get("api_port"),
            "graph": False,
            "microsoft_365": False,
            "connectors": {"graph": False, "mcp": False, "http": False, "web_search": False, "fetch_url": False},
        }
    )


@router.get("/manifest.xml")
def office_manifest() -> Response:
    cfg = load_config()
    xml = _manifest_xml(_origin(cfg))
    return Response(content=xml, media_type="application/xml")


@router.get("/{name}")
def office_static(name: str):
    if name not in _STATIC_NAMES:
        raise HTTPException(status_code=404, detail="not found")
    path = _office_dir() / name
    if not path.is_file():
        raise HTTPException(status_code=404, detail="not found")
    if name.endswith(".html"):
        return HTMLResponse(path.read_text(encoding="utf-8"))
    if name.endswith(".xml"):
        return Response(path.read_text(encoding="utf-8"), media_type="application/xml")
    return FileResponse(path)


@router.get("")
def office_index() -> HTMLResponse:
    path = _office_dir() / "sideload.html"
    return HTMLResponse(path.read_text(encoding="utf-8"))

v1_router = APIRouter(prefix="/v1/office", tags=["office-v1"])

_GRAPH_HOSTS = (
    "graph.microsoft.com",
    "appsforoffice.microsoft.com",
    "login.microsoftonline.com",
    "cdn.office.net",
)


class OfficeInsertIn(BaseModel):
    matter_id: str
    mode: str = "output"
    output_id: str | None = None
    conversation_id: str | None = None
    message_id: str | None = None


class OfficeCiteIn(BaseModel):
    matter_id: str
    file_id: str | None = None
    chunk_id: str | None = None
    ordinal: int | None = None
    locator: str | None = None
    start: int | None = None
    end: int | None = None
    filename: str = ""
    quote: str = ""


def refuse_graph_host(request: Request) -> None:
    """Fail closed if the caller claims a Graph / Office CDN origin."""
    from urllib.parse import urlparse

    for header in ("origin", "referer", "x-donna-api-origin"):
        raw = (request.headers.get(header) or "").strip()
        if not raw:
            continue
        host = (urlparse(raw).hostname or raw).lower()
        if host.startswith("["):
            host = host.strip("[]")
        if any(host == h or host.endswith("." + h) for h in _GRAPH_HOSTS):
            raise HTTPException(status_code=403, detail="graph host refused")
        if "graph.microsoft" in host:
            raise HTTPException(status_code=403, detail="graph host refused")


def format_pin_line(pin: dict) -> str:
    loc = pin.get("locator") or ""
    loc_s = (" @ " + loc) if loc else ""
    if pin.get("start") is not None and pin.get("end") is not None:
        span = " chars " + str(pin["start"]) + "-" + str(pin["end"])
    elif pin.get("ordinal") is not None:
        span = " chunk " + str(pin.get("ordinal"))
    else:
        span = ""
    quote = pin.get("snippet") or pin.get("quote") or pin.get("span") or ""
    quote_s = (' "' + quote + '"') if quote else ""
    fid = pin.get("file_id") or ""
    fid_s = (" file_id=" + fid) if fid else ""
    return "[" + (pin.get("filename") or "vault") + loc_s + span + fid_s + "]" + quote_s


def format_citation_block(pins: list[dict]) -> str:
    if not pins:
        return ""
    lines = [format_pin_line(p) for p in pins]
    return "Citations (Donna vault):\n" + "\n".join(lines)


def _live_pin(db: Session, matter_id: str, pin: dict) -> dict:
    fid = pin.get("file_id") or ""
    if not fid:
        return dict(pin)
    payload = resolve_span(
        db,
        file_id=fid,
        matter_id=matter_id,
        chunk_id=pin.get("chunk_id"),
        ordinal=pin.get("ordinal"),
        locator=pin.get("locator") or None,
        start=pin.get("start"),
        end=pin.get("end"),
    )
    if not payload:
        return dict(pin)
    live = dict(pin)
    live.update(payload.get("pin") or {})
    live["span"] = payload.get("span") or live.get("snippet") or ""
    live["text"] = payload.get("text") or ""
    live["file_id"] = payload.get("file_id") or live.get("file_id")
    live["chunk_id"] = payload.get("chunk_id") or live.get("chunk_id")
    live["ordinal"] = payload.get("ordinal") if payload.get("ordinal") is not None else live.get("ordinal")
    live["start"] = payload.get("start") if payload.get("start") is not None else live.get("start")
    live["end"] = payload.get("end") if payload.get("end") is not None else live.get("end")
    live["filename"] = payload.get("filename") or live.get("filename")
    live["locator"] = payload.get("locator") or live.get("locator")
    return live


def _pins_for_messages(db: Session, matter_id: str, messages: list[Message]) -> list[dict]:
    pins: list[dict] = []
    for m in messages:
        cites = db.query(Citation).filter(Citation.message_id == m.id).all()
        for c in cites:
            pins.append(_live_pin(db, matter_id, pin_from_citation(c)))
    return pins


def _pin_payload(pin: dict) -> dict:
    return {
        "file_id": pin.get("file_id"),
        "chunk_id": pin.get("chunk_id"),
        "ordinal": int(pin.get("ordinal") or 0),
        "locator": pin.get("locator") or "",
        "filename": pin.get("filename") or "",
        "start": pin.get("start"),
        "end": pin.get("end"),
        "snippet": pin.get("snippet") or pin.get("quote") or pin.get("span") or "",
        "span": pin.get("span") or "",
    }


@v1_router.post("/insert")
def office_insert(
    body: OfficeInsertIn,
    request: Request,
    db: Session = Depends(get_db),
    actor: Actor = Depends(get_actor),
) -> dict:
    """Return Word-insertable body + live vault pins. No Graph. No object-store fetch."""
    refuse_graph_host(request)
    matter = _get_matter(db, actor, body.matter_id)
    mode = (body.mode or "output").strip().lower()
    if mode not in {"output", "answer", "citations"}:
        raise HTTPException(status_code=400, detail="mode must be output, answer, or citations")
    pins: list[dict] = []
    text = ""
    if mode == "output":
        row = None
        if body.output_id:
            row = db.get(Output, body.output_id)
        else:
            row = (
                db.query(Output)
                .filter(Output.matter_id == matter.id)
                .order_by(Output.created_at.desc())
                .first()
            )
        if row is None or row.matter_id != matter.id:
            raise HTTPException(status_code=404, detail="output not found")
        text = row.text_body or row.filename or ""
        return {"mode": mode, "text": text, "pins": [], "output_id": row.id, "filename": row.filename}
    convo = None
    if body.conversation_id:
        convo = db.get(Conversation, body.conversation_id)
        if convo is None or convo.matter_id != matter.id:
            raise HTTPException(status_code=404, detail="conversation not found")
    else:
        convo = (
            db.query(Conversation)
            .filter(Conversation.matter_id == matter.id)
            .order_by(Conversation.created_at.desc())
            .first()
        )
    if convo is None:
        raise HTTPException(status_code=404, detail="conversation not found")
    msgs = (
        db.query(Message)
        .filter(Message.conversation_id == convo.id)
        .order_by(Message.created_at)
        .all()
    )
    if mode == "citations":
        pins = _pins_for_messages(db, matter.id, msgs)
        if not pins:
            raise HTTPException(status_code=404, detail="No citations on this thread")
        text = format_citation_block(pins)
        return {
            "mode": mode,
            "text": text,
            "pins": [_pin_payload(p) for p in pins],
            "conversation_id": convo.id,
        }
    # answer
    chosen = None
    if body.message_id:
        chosen = db.get(Message, body.message_id)
        if chosen is None or chosen.conversation_id != convo.id:
            raise HTTPException(status_code=404, detail="message not found")
    else:
        assistants = [m for m in msgs if m.role == "assistant"]
        chosen = assistants[-1] if assistants else None
    if chosen is None:
        raise HTTPException(status_code=404, detail="No assistant message yet")
    pins = _pins_for_messages(db, matter.id, [chosen])
    text = chosen.content or ""
    block = format_citation_block(pins)
    if block:
        text = text + "\n\n" + block
    return {
        "mode": mode,
        "text": text,
        "pins": [_pin_payload(p) for p in pins],
        "conversation_id": convo.id,
        "message_id": chosen.id,
    }


@v1_router.post("/cite")
def office_cite(
    body: OfficeCiteIn,
    request: Request,
    db: Session = Depends(get_db),
    actor: Actor = Depends(get_actor),
) -> dict:
    """Closed cite for Word: live vault pin, no HTTP, no Graph."""
    refuse_graph_host(request)
    matter = _get_matter(db, actor, body.matter_id)
    pin = emit_cite(
        db,
        matter_id=matter.id,
        file_id=body.file_id or "",
        chunk_id=body.chunk_id or "",
        filename=body.filename,
        locator=body.locator or "",
        quote=body.quote,
        ordinal=body.ordinal,
        start=body.start,
        end=body.end,
    )
    live = _live_pin(db, matter.id, pin)
    payload = _pin_payload(live)
    return {
        "ok": True,
        "text": format_pin_line(live),
        "pin": payload,
        "span": live.get("span") or payload.get("snippet") or "",
        **payload,
    }
