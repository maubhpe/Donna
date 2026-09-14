"""Closed-tool sandbox. Local tools offline; Admin-gated egress when enabled."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field

from sqlalchemy.orm import Session

from donna_api.citations import emit_cite
from donna_api.models import Chunk, File, LibraryItem, Output, Skill
from donna_api.retrieve import hybrid_retrieve
from donna_harness.policy import (
    ADMIN_GATED_TOOLS,
    CONNECTOR_KIND_FOR_TOOL,
    FOREVER_FORBIDDEN_TOOLS,
    ToolDenied,
    assert_closed_tool,
)


def enabled_slugs(db: Session) -> set[str]:
    return {s.slug for s in db.query(Skill).filter(Skill.enabled.is_(True)).all()}


@dataclass
class ToolResult:
    ok: bool
    data: dict = field(default_factory=dict)
    error: str = ""


class Sandbox:
    def __init__(
        self,
        db: Session,
        config: dict,
        matter_id: str,
        actor_id: str = "",
        *,
        org_id: str = "",
        conversation_id: str = "",
        library_retrieval: bool = False,
        library_key: str = "",
        library_id: str = "",
        library_keys: list[str] | None = None,
        library_ids: list[str] | None = None,
    ):
        from donna_api.library_context import library_opt_in, normalize_library_keys

        self.db = db
        self.config = config
        self.matter_id = matter_id
        self.actor_id = actor_id
        self.org_id = org_id or ""
        self.conversation_id = conversation_id or ""
        # F3/L4/U1: Library shelf opt-in + selected collection(s) for this run.
        self.library_keys, self.library_ids = normalize_library_keys(
            library_key, library_id, library_keys=library_keys, library_ids=library_ids
        )
        self.library_key = self.library_keys[0] if self.library_keys else ""
        self.library_id = self.library_ids[0] if self.library_ids else ""
        self.library_retrieval = library_opt_in(
            library_retrieval=library_retrieval,
            library_key=self.library_key,
            library_id=self.library_id,
            library_keys=self.library_keys,
            library_ids=self.library_ids,
        )
        self.citations: list[dict] = []
        self._slugs = enabled_slugs(db)

    def invoke(self, name: str, **kwargs) -> ToolResult:
        try:
            if name in FOREVER_FORBIDDEN_TOOLS:
                raise ToolDenied(
                    f"{name} is off forever: bash and bash_sandbox stay disabled"
                )
            tool = assert_closed_tool(name, self._slugs)
            if tool in ADMIN_GATED_TOOLS:
                self._assert_egress_ready(tool)
        except ToolDenied as exc:
            return ToolResult(ok=False, error=str(exc))
        fn = getattr(self, tool, None)
        if fn is None:
            return ToolResult(ok=False, error=f"tool not implemented: {tool}")
        return fn(**kwargs)

    def _connector_row(self, kind: str):
        from donna_api.models import Connector

        org_id = self.org_id or ""
        if not org_id:
            return None
        return (
            self.db.query(Connector)
            .filter(Connector.org_id == org_id, Connector.kind == kind)
            .first()
        )

    def _assert_egress_ready(self, tool: str) -> None:
        """Fail closed: connector enabled + endpoint required for Admin-gated tools."""
        from donna_connectors.policy import endpoint_from_config

        kind = CONNECTOR_KIND_FOR_TOOL.get(tool) or tool
        row = self._connector_row(kind)
        if row is None or not row.enabled:
            raise ToolDenied(
                f"{tool} is off: Admin must enable the {kind} connector "
                "(System Tools) with an endpoint configured"
            )
        endpoint = endpoint_from_config(row.config_json)
        if not endpoint:
            raise ToolDenied(
                f"{tool} requires an Admin-configured endpoint before use"
            )

    def _egress_request(
        self,
        *,
        tool: str,
        url: str,
        method: str = "GET",
        json_body: dict | None = None,
        data: str | None = None,
        headers: dict | None = None,
    ) -> ToolResult:
        """HTTP helper for Admin-gated tools. Destination must pass fail-closed egress."""
        import httpx
        from donna_shared.egress import EgressDenied, assert_allowed, rewrite_loopback_url

        dest = rewrite_loopback_url((url or "").strip())
        if not dest:
            return ToolResult(ok=False, error=f"{tool}: empty URL")
        try:
            assert_allowed(dest, self.config)
        except EgressDenied as exc:
            return ToolResult(ok=False, error=str(exc))
        hdrs = dict(headers or {})
        # Optional API key from connector config (never logged).
        kind = CONNECTOR_KIND_FOR_TOOL.get(tool) or tool
        row = self._connector_row(kind)
        if row is not None:
            from donna_connectors.policy import parse_config

            cfg = parse_config(row.config_json)
            key = str(cfg.get("api_key") or cfg.get("token") or "").strip()
            if key and "Authorization" not in hdrs:
                hdrs["Authorization"] = f"Bearer {key}"
        try:
            req_kwargs: dict = {"headers": hdrs or None}
            if json_body is not None:
                req_kwargs["json"] = json_body
            elif data is not None:
                req_kwargs["content"] = data.encode("utf-8") if isinstance(data, str) else data
            with httpx.Client(timeout=20.0, follow_redirects=False) as client:
                resp = client.request(method.upper(), dest, **req_kwargs)
        except Exception as exc:
            return ToolResult(ok=False, error=f"{tool} request failed: {exc}")
        if resp.status_code in (301, 302, 303, 307, 308):
            return ToolResult(ok=False, error=f"{tool}: redirects denied")
        body_text = (resp.text or "")[:50000]
        return ToolResult(
            ok=resp.is_success,
            data={
                "status_code": resp.status_code,
                "url": dest,
                "body": body_text,
                "content_type": resp.headers.get("content-type", ""),
            },
            error="" if resp.is_success else f"{tool} HTTP {resp.status_code}",
        )

    def web_search(self, query: str = "", k: int = 8, **_kwargs) -> ToolResult:
        from urllib.parse import quote

        from donna_connectors.policy import endpoint_from_config, parse_config

        row = self._connector_row("web_search")
        endpoint = endpoint_from_config(row.config_json if row else None)
        cfg = parse_config(row.config_json if row else None)
        # Default: GET endpoint?q=… ; optional {q} template.
        q = (query or "").strip()
        if "{q}" in endpoint:
            url = endpoint.replace("{q}", quote(q, safe=""))
        else:
            sep = "&" if "?" in endpoint else "?"
            url = f"{endpoint}{sep}q={quote(q, safe='')}&k={int(k or 8)}"
        result = self._egress_request(tool="web_search", url=url, method=str(cfg.get("method") or "GET"))
        if result.ok:
            result.data["query"] = q
        return result

    def fetch_url(self, url: str = "", **_kwargs) -> ToolResult:
        target = (url or str(_kwargs.get("uri") or "")).strip()
        if not target:
            return ToolResult(ok=False, error="fetch_url: url required")
        # Relative paths are resolved against connector base endpoint.
        if not target.startswith("http://") and not target.startswith("https://"):
            from donna_connectors.policy import endpoint_from_config

            row = self._connector_row("fetch_url")
            base = endpoint_from_config(row.config_json if row else None).rstrip("/")
            if not base:
                return ToolResult(ok=False, error="fetch_url: absolute url or connector endpoint required")
            target = f"{base}/{target.lstrip('/')}"
        return self._egress_request(tool="fetch_url", url=target, method="GET")

    def http(self, url: str = "", method: str = "GET", body: str = "", **_kwargs) -> ToolResult:
        target = (url or "").strip()
        if not target:
            return ToolResult(ok=False, error="http: url required")
        if not target.startswith("http://") and not target.startswith("https://"):
            from donna_connectors.policy import endpoint_from_config

            row = self._connector_row("http")
            base = endpoint_from_config(row.config_json if row else None).rstrip("/")
            if not base:
                return ToolResult(ok=False, error="http: absolute url or connector endpoint required")
            target = f"{base}/{target.lstrip('/')}"
        json_body = _kwargs.get("json") if isinstance(_kwargs.get("json"), dict) else None
        return self._egress_request(
            tool="http",
            url=target,
            method=(method or "GET").upper(),
            json_body=json_body,
            data=body or None,
        )

    def graph(self, path: str = "", method: str = "GET", body: str = "", **_kwargs) -> ToolResult:
        from donna_connectors.policy import endpoint_from_config

        row = self._connector_row("graph")
        base = endpoint_from_config(row.config_json if row else None).rstrip("/")
        if not base:
            return ToolResult(ok=False, error="graph: connector endpoint required")
        rel = (path or "/").strip() or "/"
        url = rel if rel.startswith("http://") or rel.startswith("https://") else f"{base}/{rel.lstrip('/')}"
        json_body = _kwargs.get("json") if isinstance(_kwargs.get("json"), dict) else None
        return self._egress_request(
            tool="graph",
            url=url,
            method=(method or "GET").upper(),
            json_body=json_body,
            data=body or None,
        )

    def mcp(self, method: str = "", params: dict | None = None, **_kwargs) -> ToolResult:
        from donna_connectors.policy import endpoint_from_config

        row = self._connector_row("mcp")
        endpoint = endpoint_from_config(row.config_json if row else None)
        if not endpoint:
            return ToolResult(ok=False, error="mcp: connector endpoint required")
        payload = {
            "jsonrpc": "2.0",
            "id": 1,
            "method": (method or str(_kwargs.get("name") or "")).strip(),
            "params": params if isinstance(params, dict) else (_kwargs.get("params") or {}),
        }
        if not payload["method"]:
            return ToolResult(ok=False, error="mcp: method required")
        return self._egress_request(tool="mcp", url=endpoint, method="POST", json_body=payload)

    def list_files(self, **_kwargs) -> ToolResult:
        from donna_api.library_context import library_file_rows

        # F3: Matter files always; selected/enabled Library files auto-appended.
        files = (
            self.db.query(File)
            .filter(File.matter_id == self.matter_id, File.deleted_at.is_(None))
            .all()
        )
        rows = [
            {
                "id": f.id,
                "filename": f.filename,
                "byte_size": f.byte_size,
                "mime": f.mime,
                "source": "matter",
            }
            for f in files
        ]
        if self.library_retrieval:
            rows.extend(
                library_file_rows(
                    self.db,
                    self.org_id,
                    library_on=True,
                    library_key=self.library_key,
                    library_id=self.library_id,
                    library_keys=self.library_keys,
                    library_ids=self.library_ids,
                )
            )
        return ToolResult(
            ok=True,
            data={
                "files": rows,
                "library_retrieval": self.library_retrieval,
                "library_key": self.library_key,
                "library_keys": self.library_keys,
            },
        )

    def read_file(self, file_id: str = "", **_kwargs) -> ToolResult:
        from donna_api.library_context import library_items_for_run
        from donna_api.memory import library_retrievable

        f = self.db.get(File, file_id) if file_id else None
        if f is not None and f.matter_id == self.matter_id and f.deleted_at is None:
            chunks = (
                self.db.query(Chunk)
                .filter(Chunk.file_id == f.id)
                .order_by(Chunk.ordinal, Chunk.locator)
                .all()
            )
            text = "\n\n".join(c.text for c in chunks) if chunks else ""
            locator = chunks[0].locator if chunks else ""
            # OF1: lazy-extract when chunks missing but object bytes exist.
            if not (text or "").strip() and (f.object_key or "").strip():
                text, locator = self._lazy_matter_text(f)
            return ToolResult(
                ok=True,
                data={
                    "file_id": f.id,
                    "filename": f.filename,
                    "locator": locator,
                    "text": (text or "")[:20000],
                    "source": "matter",
                },
            )
        # F3: when Library is on, read selected/enabled Library shelf items by id.
        if self.library_retrieval and file_id:
            allowed = {
                item.id
                for item, _ in library_items_for_run(
                    self.db,
                    self.org_id,
                    library_on=True,
                    library_key=self.library_key,
                    library_id=self.library_id,
                    library_keys=self.library_keys,
                    library_ids=self.library_ids,
                )
            }
            item = self.db.get(LibraryItem, file_id)
            if item is not None and item.id in allowed and library_retrievable(item, library_on=True):
                body = (item.body_text or "").strip()
                # OF1: empty body_text + object bytes → lazy extract (avoid metadata-only summary).
                if not body:
                    body = self._lazy_library_text(item)
                if not body:
                    body = (item.summary or item.title or "")
                fname = (item.filename or "").strip() or (item.title or "library-item")
                return ToolResult(
                    ok=True,
                    data={
                        "file_id": item.id,
                        "library_item_id": item.id,
                        "filename": fname,
                        "locator": f"library:{item.id}",
                        "text": body[:20000],
                        "source": "library",
                    },
                )
        return ToolResult(ok=False, error="file not found")

    def _lazy_matter_text(self, f: File) -> tuple[str, str]:
        """OF1: pull Matter object bytes and ingest when chunk text is empty."""
        from donna_api.ingest import ingest_bytes, text_from_bytes
        from donna_api.models import ObjectStoreConfig
        from donna_api.s3store import ObjectStoreError, get_bytes, target_from_row

        try:
            store = (
                self.db.query(ObjectStoreConfig)
                .filter(ObjectStoreConfig.org_id == f.org_id, ObjectStoreConfig.is_active.is_(True))
                .first()
            )
            target = target_from_row(store, self.config)
            data = get_bytes(target, self.config, f.object_key)
        except Exception:
            return "", ""
        if not data:
            return "", ""
        text = text_from_bytes(f.filename or "upload", f.mime or "", data)
        if not text:
            return "", ""
        # Persist chunks so later search/read hit DB.
        from donna_api.retrieval.fts import index_chunk_text

        ingested = ingest_bytes(f.filename or "upload", f.mime or "", data)
        stored_locator = ""
        for i, piece in enumerate(ingested.chunks):
            body = (piece.text or "").strip()
            if not body:
                continue
            ch = Chunk(
                file_id=f.id,
                matter_id=f.matter_id,
                ordinal=i,
                locator=piece.locator,
                text=body,
                tsv=index_chunk_text(body),
                char_start=piece.char_start,
                char_end=piece.char_end,
            )
            self.db.add(ch)
            if not stored_locator:
                stored_locator = piece.locator
        try:
            self.db.flush()
        except Exception:
            self.db.rollback()
            return text[:20000], stored_locator or "c.1"
        return text[:20000], stored_locator or "c.1"

    def _lazy_library_text(self, item: LibraryItem) -> str:
        """OF1: pull Library object bytes and fill body_text when empty."""
        from donna_api.ingest import text_from_bytes
        from donna_api.library_store import read_library_item_bytes

        try:
            data = read_library_item_bytes(self.db, self.config, item)
        except Exception:
            return ""
        if not data:
            return ""
        text = text_from_bytes(
            item.filename or item.title or "library-item",
            item.mime or "",
            data,
        )
        if not text:
            return ""
        item.body_text = text
        if not (item.summary or "").strip() or " bytes)" in (item.summary or ""):
            item.summary = text[:800]
        try:
            self.db.flush()
        except Exception:
            self.db.rollback()
        return text[:20000]

    def vault_search(self, query: str = "", k: int = 8, **_kwargs) -> ToolResult:
        # Matter vault always; Library shelf only when library_retrieval is on (F3/L4).
        hits = hybrid_retrieve(
            self.db,
            self.config,
            self.matter_id,
            query,
            k=k,
            org_id=self.org_id,
            library_retrieval=self.library_retrieval,
            library_key=self.library_key,
            library_id=self.library_id,
            library_keys=self.library_keys,
            library_ids=self.library_ids,
        )
        self.citations.extend(hits)
        return ToolResult(
            ok=True,
            data={
                "hits": hits,
                "library_retrieval": self.library_retrieval,
                "library_key": self.library_key,
                "library_keys": self.library_keys,
                "sources": sorted({str(h.get("source") or "") for h in hits if h.get("source")}),
            },
        )

    def grep_files(self, pattern: str = "", k: int = 20, **_kwargs) -> ToolResult:
        try:
            rx = re.compile(pattern, re.I)
        except re.error:
            rx = re.compile(re.escape(pattern), re.I)
        chunks = (
            self.db.query(Chunk)
            .join(File, File.id == Chunk.file_id)
            .filter(Chunk.matter_id == self.matter_id, File.deleted_at.is_(None))
            .all()
        )
        hits = []
        for ch in chunks:
            if rx.search(ch.text or ""):
                f = self.db.get(File, ch.file_id)
                snippet = (ch.text or "")[:400]
                hits.append(
                    {
                        "chunk_id": ch.id,
                        "file_id": ch.file_id,
                        "filename": f.filename if f else "",
                        "locator": ch.locator,
                        "ordinal": ch.ordinal or 0,
                        "quote": snippet,
                        "snippet": snippet,
                        "start": getattr(ch, "char_start", None),
                        "end": getattr(ch, "char_end", None),
                        "source": "grep",
                    }
                )
                if len(hits) >= k:
                    break
        self.citations.extend(hits)
        return ToolResult(ok=True, data={"hits": hits})

    def cite(
        self,
        filename: str = "",
        locator: str = "",
        quote: str = "",
        file_id: str = "",
        chunk_id: str = "",
        ordinal=None,
        start=None,
        end=None,
        **_kwargs,
    ) -> ToolResult:
        item = emit_cite(
            self.db,
            matter_id=self.matter_id,
            file_id=file_id or "",
            chunk_id=chunk_id or "",
            filename=filename,
            locator=locator,
            quote=quote,
            ordinal=None if ordinal in (None, "") else int(ordinal),
            start=start,
            end=end,
        )
        self.citations.append(item)
        return ToolResult(ok=True, data=item)

    def _store_output_bytes(self, rec: Output, data: bytes, filename: str, mime: str) -> str:
        """Best-effort put into the allowlisted object store; local file fallback when store is down."""
        from pathlib import Path as _Path

        from donna_api.models import ObjectStoreConfig
        from donna_api.s3store import ObjectStoreError, put_bytes, target_from_row
        from donna_shared.egress import EgressDenied

        store = (
            self.db.query(ObjectStoreConfig)
            .filter(ObjectStoreConfig.org_id == self.org_id, ObjectStoreConfig.is_active.is_(True))
            .first()
        )
        object_key = ""
        try:
            target = target_from_row(store, self.config)
            key = f"{rec.matter_id}/outputs/{rec.id}/{filename}"
            object_key = put_bytes(target, self.config, key, data, mime)
        except (EgressDenied, ObjectStoreError, Exception):
            object_key = ""
        if not object_key:
            # Local-only fallback so form-fill / pptx bytes survive without MinIO.
            root = _Path(str((self.config.get("paths") or {}).get("data") or "./data"))
            if not root.is_absolute():
                root = _Path.cwd() / root
            dest = root / "outputs" / rec.matter_id / rec.id / filename
            try:
                dest.parent.mkdir(parents=True, exist_ok=True)
                dest.write_bytes(data)
                object_key = "local:" + str(dest)
            except OSError:
                object_key = ""
        if object_key:
            rec.object_key = object_key
        rec.byte_size = len(data)
        rec.mime = mime
        rec.filename = filename
        return object_key

    def _artifact_view(self, rec: Output) -> dict:
        download = f"/v1/outputs/{rec.id}/download"
        if not (rec.object_key or "").strip():
            # Docx can still be rebuilt from text_body via the docx route.
            name = (rec.filename or "").lower()
            if name.endswith(".docx") or (rec.mime or "").endswith("wordprocessingml.document"):
                download = f"/v1/outputs/{rec.id}/docx"
        return {
            "id": rec.id,
            "output_id": rec.id,
            "filename": rec.filename,
            "mime": rec.mime,
            "byte_size": rec.byte_size,
            "download_url": download,
            "object_key": rec.object_key or "",
        }

    def write_output(self, filename: str = "deliverable.md", content: str = "", mime: str = "text/markdown", **_kwargs) -> ToolResult:
        from donna_api.office_produce import normalize_kind, produce_office

        fname = filename or "deliverable.md"
        kind = normalize_kind("", filename=fname, mime=mime or "")
        if kind:
            return self.produce_office(
                format=kind,
                filename=fname,
                title=fname.rsplit(".", 1)[0],
                content=content or "",
                **{k: v for k, v in _kwargs.items() if k in {"fields", "template_item_id", "source", "pins", "rows", "headers", "slides"}},
            )
        rec = Output(
            matter_id=self.matter_id,
            filename=fname,
            mime=mime or "text/markdown",
            text_body=content or "",
            byte_size=len((content or "").encode("utf-8")),
            created_by=self.actor_id,
        )
        self.db.add(rec)
        self.db.flush()
        return ToolResult(ok=True, data=self._artifact_view(rec))

    def edit_output(self, output_id: str = "", content: str = "", **_kwargs) -> ToolResult:
        rec = self.db.get(Output, output_id)
        if rec is None or rec.matter_id != self.matter_id:
            return ToolResult(ok=False, error="output not found")
        rec.text_body = content
        rec.byte_size = len((content or "").encode("utf-8"))
        return ToolResult(ok=True, data=self._artifact_view(rec))


    def _matter_template_fields(self) -> dict[str, str]:
        """OF2: default Form-Template fields from the open Matter (agent fields override)."""
        from donna_api.models import Matter

        matter = self.db.get(Matter, self.matter_id) if self.matter_id else None
        if matter is None:
            return {}
        title = (matter.title or "").strip()
        client = (matter.client_name or "").strip()
        desc = (matter.description or "").strip()
        out = {
            "matter_id": matter.id,
            "matter_title": title,
            "Matter": title,
            "matter": title,
            "title": title,
            "client_name": client,
            "Client": client,
            "client": client,
            "Party": client,
            "party_name": client,
            "Plaintiff": client,
            "plaintiff": client,
            "description": desc,
        }
        return {k: v for k, v in out.items() if v}

    def _resolve_library_template(self, name: str):
        """Resolve a Library Form-Template by filename/title (NL form_f8 style)."""
        from donna_api.library_context import library_items_for_run
        from donna_api.models import LibraryCollection, LibraryItem

        needle = (name or "").strip().lower()
        if not needle:
            return None
        needle_stem = needle.rsplit(".", 1)[0]

        def _match(item: LibraryItem) -> bool:
            fname = ((item.filename or "").strip() or "").lower()
            title = ((item.title or "").strip() or "").lower()
            for cand in (fname, title):
                if not cand:
                    continue
                if cand == needle or cand.rsplit(".", 1)[0] == needle_stem:
                    return True
                if needle_stem and needle_stem in cand:
                    return True
            return False

        candidates: list = []
        if self.library_retrieval:
            for item, _coll in library_items_for_run(
                self.db,
                self.org_id or "",
                library_on=True,
                library_key=self.library_key,
                library_id=self.library_id,
                library_keys=self.library_keys,
                library_ids=self.library_ids,
            ):
                candidates.append(item)
        if self.org_id:
            # Prefer Forms shelf, then any org library item.
            forms = (
                self.db.query(LibraryCollection)
                .filter(LibraryCollection.org_id == self.org_id, LibraryCollection.key == "forms")
                .first()
            )
            q = self.db.query(LibraryItem).filter(LibraryItem.org_id == self.org_id)
            if forms is not None:
                for item in q.filter(LibraryItem.collection_id == forms.id).all():
                    candidates.append(item)
            for item in q.all():
                candidates.append(item)

        seen: set[str] = set()
        for item in candidates:
            if item is None or item.id in seen:
                continue
            seen.add(item.id)
            if _match(item):
                return item
        return None

    def produce_office(
        self,
        format: str = "docx",
        filename: str = "",
        title: str = "",
        content: str = "",
        fields: dict | None = None,
        template_item_id: str = "",
        template_name: str = "",
        template_filename: str = "",
        source: str = "content",
        pins: list | None = None,
        rows: list | None = None,
        headers: list | None = None,
        slides: list | None = None,
        **_kwargs,
    ) -> ToolResult:
        """Draft / form-fill / export-last-answer into a matter Office artifact."""
        from donna_api.models import Conversation, LibraryItem, Message
        from donna_api.office_produce import normalize_kind, produce_office
        from donna_api.library_store import read_library_item_bytes

        kind = normalize_kind(format or _kwargs.get("kind") or "docx", filename=filename) or "docx"
        body = content or str(_kwargs.get("body") or "")
        heading = (title or "").strip()
        src = (source or "content").strip().lower()
        if src in {"last_answer", "answer", "last_reply", "export_answer"}:
            convo_id = self.conversation_id or ""
            msg = None
            if convo_id:
                msg = (
                    self.db.query(Message)
                    .filter(Message.conversation_id == convo_id, Message.role == "assistant")
                    .order_by(Message.created_at.desc())
                    .first()
                )
            if msg is None:
                convo = (
                    self.db.query(Conversation)
                    .filter(Conversation.matter_id == self.matter_id)
                    .order_by(Conversation.created_at.desc())
                    .first()
                )
                if convo is not None:
                    msg = (
                        self.db.query(Message)
                        .filter(Message.conversation_id == convo.id, Message.role == "assistant")
                        .order_by(Message.created_at.desc())
                        .first()
                    )
            if msg is None or not (msg.content or "").strip():
                return ToolResult(ok=False, error="no assistant reply to export")
            from donna_api.message_artifacts import split_artifacts

            body, _ = split_artifacts(msg.content or "")
            heading = heading or "Cited answer"

        # OF2: Matter context fields first; explicit tool fields win.
        field_map: dict[str, str] = dict(self._matter_template_fields())
        raw_fields = fields if isinstance(fields, dict) else _kwargs.get("fields")
        if isinstance(raw_fields, dict):
            for k, v in raw_fields.items():
                field_map[str(k)] = str(v)

        template_bytes = None
        template_note = ""
        template_item_id_used = ""
        library_object_key_before = ""
        item_id = (template_item_id or str(_kwargs.get("library_item_id") or "")).strip()
        template_name = str(
            template_name
            or template_filename
            or _kwargs.get("template_name")
            or _kwargs.get("template_filename")
            or _kwargs.get("template")
            or ""
        ).strip()
        item = None
        if item_id:
            item = self.db.get(LibraryItem, item_id)
            if item is None or (self.org_id and item.org_id != self.org_id):
                return ToolResult(ok=False, error="library template not found")
        elif template_name:
            item = self._resolve_library_template(template_name)
            if item is None:
                return ToolResult(ok=False, error=f"library template not found: {template_name}")
        if item is not None:
            library_object_key_before = (item.object_key or "").strip()
            try:
                template_bytes = read_library_item_bytes(self.db, self.config, item)
            except Exception as exc:
                return ToolResult(ok=False, error=f"could not read library template: {exc}")
            if not template_bytes and (item.body_text or "").strip():
                # Text-only shelf row: synthesize a thin DOCX from body then fill.
                from donna_api.office_produce import produce_docx

                template_bytes = produce_docx(title=item.filename or "template", body=item.body_text or "")
            if not template_bytes:
                return ToolResult(ok=False, error="library template has no bytes")
            kind = "docx"
            template_note = (item.filename or "").strip() or item.id
            template_item_id_used = item.id
            if not heading:
                heading = (item.filename or "Form").rsplit(".", 1)[0]

        if not heading:
            heading = (filename or "Donna deliverable").rsplit(".", 1)[0] or "Donna deliverable"

        try:
            data, mime, safe_name = produce_office(
                kind=kind,
                title=heading,
                body=body,
                filename=filename or heading,
                pins=list(pins or []),
                rows=list(rows or []) if rows else None,
                headers=list(headers or []) if headers else None,
                slides=list(slides or []) if slides else None,
                template_bytes=template_bytes,
                fields=field_map or None,
            )
        except Exception as exc:
            return ToolResult(ok=False, error=f"office produce failed: {exc}")

        # OF2 lock: outputs land on Matter lane only ({matter_id}/outputs/…).
        rec = Output(
            matter_id=self.matter_id,
            filename=safe_name,
            mime=mime,
            text_body=body or "",
            byte_size=len(data),
            created_by=self.actor_id,
            object_key="",
        )
        self.db.add(rec)
        self.db.flush()
        stored_key = self._store_output_bytes(rec, data, safe_name, mime)
        if stored_key and not stored_key.startswith("local:"):
            # Refuse accidental Library-prefix writes.
            if "/library/" in stored_key.replace("\\", "/") or stored_key.startswith("library/"):
                return ToolResult(ok=False, error="refused to write Office bytes outside Matter outputs")
            expected_prefix = f"{self.matter_id}/outputs/"
            # object_key may include s3 prefix; require matter outputs segment
            if "/outputs/" not in stored_key.replace("\\", "/") and expected_prefix not in stored_key:
                return ToolResult(ok=False, error="Office artifact must use Matter outputs object key")

        # OF2: never mutate Library template bytes / keys.
        if template_item_id_used:
            item_after = self.db.get(LibraryItem, template_item_id_used)
            if item_after is not None and (item_after.object_key or "").strip() != library_object_key_before:
                item_after.object_key = library_object_key_before
                self.db.flush()

        view = self._artifact_view(rec)
        view["format"] = kind
        view["library_mutated"] = False
        if template_note:
            view["template"] = template_note
            view["template_filename"] = template_note
            view["filled"] = True
            view["cite_template"] = (
                f"Filled Library template {template_note}; saved as Matter Output {safe_name}."
            )
        if src in {"last_answer", "answer", "last_reply", "export_answer"}:
            view["source"] = "last_answer"
        return ToolResult(ok=True, data=view)

    # --- CONST-T2 closed PDF / sidecar tools ---------------------------------

    def _load_pdf_bytes(self, file_id: str = "", **_kwargs) -> tuple[bytes, str]:
        """Load PDF bytes from Matter file or opted-in Library item."""
        from donna_api.library_context import library_items_for_run
        from donna_api.library_store import read_library_item_bytes
        from donna_api.memory import library_retrievable
        from donna_api.models import ObjectStoreConfig
        from donna_api.pdf_closed import is_library_path
        from donna_api.s3store import get_bytes, target_from_row

        fid = (file_id or str(_kwargs.get("id") or "")).strip()
        raw_b64 = _kwargs.get("pdf_base64") or _kwargs.get("bytes_base64")
        if raw_b64:
            import base64

            try:
                return base64.b64decode(str(raw_b64)), "inline.pdf"
            except Exception as exc:
                raise ValueError(f"invalid pdf_base64: {exc}") from exc
        raw_bytes = _kwargs.get("pdf_bytes") or _kwargs.get("data")
        if isinstance(raw_bytes, (bytes, bytearray)):
            return bytes(raw_bytes), "inline.pdf"
        if not fid:
            raise ValueError("file_id required")
        f = self.db.get(File, fid)
        if f is not None and f.matter_id == self.matter_id and f.deleted_at is None:
            if is_library_path(f.object_key):
                raise ValueError("refused Library-path object key on Matter file")
            store = (
                self.db.query(ObjectStoreConfig)
                .filter(ObjectStoreConfig.org_id == f.org_id, ObjectStoreConfig.is_active.is_(True))
                .first()
            )
            target = target_from_row(store, self.config)
            data = get_bytes(target, self.config, f.object_key) if f.object_key else b""
            if not data:
                raise ValueError("matter PDF has no bytes")
            return data, (f.filename or "document.pdf")
        if self.library_retrieval and fid:
            allowed = {
                item.id
                for item, _ in library_items_for_run(
                    self.db,
                    self.org_id,
                    library_on=True,
                    library_key=self.library_key,
                    library_id=self.library_id,
                    library_keys=self.library_keys,
                    library_ids=self.library_ids,
                )
            }
            item = self.db.get(LibraryItem, fid)
            if item is not None and item.id in allowed and library_retrievable(item, library_on=True):
                data = read_library_item_bytes(self.db, self.config, item)
                if not data:
                    raise ValueError("library PDF has no bytes")
                return data, (item.filename or item.title or "library.pdf")
        raise ValueError("file not found")

    def inspect_pdf_form(self, file_id: str = "", **kwargs) -> ToolResult:
        from donna_api.pdf_closed import inspect_pdf_bytes

        try:
            data, fname = self._load_pdf_bytes(file_id, **kwargs)
            info = inspect_pdf_bytes(data)
        except Exception as exc:
            return ToolResult(ok=False, error=f"inspect_pdf_form: {exc}")
        info["filename"] = fname
        return ToolResult(ok=True, data=info)

    def fill_pdf_form(
        self,
        file_id: str = "",
        fields: dict | None = None,
        filename: str = "",
        dest_path: str = "",
        **kwargs,
    ) -> ToolResult:
        """Fill AcroForm PDF; persist under Matter Outputs only."""
        from donna_api.pdf_closed import assert_not_library_path, fill_pdf_bytes, is_library_path

        dest = (dest_path or str(kwargs.get("output_path") or kwargs.get("path") or "")).strip()
        try:
            assert_not_library_path(dest, label="dest_path")
        except ValueError as exc:
            return ToolResult(ok=False, error=str(exc))
        try:
            data, src_name = self._load_pdf_bytes(file_id, **kwargs)
            filled = fill_pdf_bytes(data, fields if isinstance(fields, dict) else kwargs.get("fields"))
        except Exception as exc:
            return ToolResult(ok=False, error=f"fill_pdf_form: {exc}")
        safe_name = (filename or "").strip() or src_name.rsplit(".", 1)[0] + "-filled.pdf"
        if not safe_name.lower().endswith(".pdf"):
            safe_name = f"{safe_name}.pdf"
        if is_library_path(safe_name):
            return ToolResult(ok=False, error="filename rejects Library lane path")
        rec = Output(
            matter_id=self.matter_id,
            filename=safe_name,
            mime="application/pdf",
            text_body="",
            byte_size=len(filled),
            created_by=self.actor_id,
            object_key="",
        )
        self.db.add(rec)
        self.db.flush()
        stored_key = self._store_output_bytes(rec, filled, safe_name, "application/pdf")
        key_norm = (stored_key or "").replace("\\", "/")
        if is_library_path(key_norm):
            return ToolResult(ok=False, error="refused to write PDF outside Matter outputs (Library path)")
        if stored_key and not stored_key.startswith("local:"):
            if "/outputs/" not in key_norm and f"{self.matter_id}/outputs/" not in key_norm:
                return ToolResult(ok=False, error="PDF fill must use Matter outputs object key")
        view = self._artifact_view(rec)
        view["filled"] = True
        view["format"] = "pdf"
        view["library_mutated"] = False
        return ToolResult(ok=True, data=view)

    def ocr_document(self, file_id: str = "", **kwargs) -> ToolResult:
        _ = file_id, kwargs
        return ToolResult(ok=False, error="OCR worker not configured")

    def render_pdf_page(
        self,
        file_id: str = "",
        page_index: int = 0,
        scale: float = 1.5,
        filename: str = "",
        **kwargs,
    ) -> ToolResult:
        import base64

        from donna_api.pdf_closed import PNG_MIME, render_pdf_page_bytes

        try:
            data, src_name = self._load_pdf_bytes(file_id, **kwargs)
            png = render_pdf_page_bytes(data, page_index=int(page_index or 0), scale=float(scale or 1.5))
        except Exception as exc:
            return ToolResult(ok=False, error=f"render_pdf_page: {exc}")
        name = (filename or "").strip() or f"{src_name.rsplit('.', 1)[0]}-p{int(page_index or 0)}.png"
        if not name.lower().endswith(".png"):
            name = f"{name}.png"
        return ToolResult(
            ok=True,
            data={
                "filename": name,
                "mime": PNG_MIME,
                "byte_size": len(png),
                "page_index": int(page_index or 0),
                "image_base64": base64.b64encode(png).decode("ascii"),
            },
        )

    def run_sidecar(
        self,
        binary: str = "",
        args: list | None = None,
        stdin_text: str = "",
        **kwargs,
    ) -> ToolResult:
        """Allowlisted subprocess only; no shell string; network intentionally unused."""
        import os
        import shutil
        import subprocess

        name = (binary or str(kwargs.get("name") or "")).strip()
        cfg = self.config.get("sidecar") if isinstance(self.config.get("sidecar"), dict) else {}
        # Default allowlist starts with docling; explicit empty list = deny all.
        if "allowlist" in cfg:
            raw = cfg.get("allowlist")
            if raw is None:
                allow = []
            elif isinstance(raw, str):
                allow = [p.strip() for p in raw.split(",") if p.strip()]
            else:
                allow = [str(p).strip() for p in list(raw) if str(p).strip()]
        else:
            allow = ["docling"]
        if not allow:
            return ToolResult(ok=False, error="run_sidecar: empty allowlist = deny")
        if not name or name not in allow:
            return ToolResult(
                ok=False,
                error=f"run_sidecar: binary not allowlisted (allowed={allow})",
            )
        base = os.path.basename(name)
        if base != name or "/" in name or "\\" in name or name in {".", ".."}:
            return ToolResult(ok=False, error="run_sidecar: path-like binary rejected")
        exe = shutil.which(base)
        if not exe:
            return ToolResult(ok=False, error=f"run_sidecar: {base} not found on PATH")
        argv = [exe]
        extra = args if isinstance(args, list) else kwargs.get("args")
        if isinstance(extra, list):
            for a in extra:
                s = str(a)
                if any(ch in s for ch in "\n;|&`$"):
                    return ToolResult(ok=False, error="run_sidecar: unsafe argument rejected")
                argv.append(s)
        env = {
            "PATH": os.environ.get("PATH", ""),
            "HOME": os.environ.get("HOME", ""),
            "LANG": os.environ.get("LANG", "C.UTF-8"),
        }
        try:
            completed = subprocess.run(
                argv,
                input=(stdin_text or "") or None,
                capture_output=True,
                text=True,
                timeout=float((cfg or {}).get("timeout_sec") or 60),
                env=env,
                shell=False,
                check=False,
            )
        except Exception as exc:
            return ToolResult(ok=False, error=f"run_sidecar failed: {exc}")
        return ToolResult(
            ok=completed.returncode == 0,
            data={
                "binary": base,
                "returncode": completed.returncode,
                "stdout": (completed.stdout or "")[:50000],
                "stderr": (completed.stderr or "")[:20000],
            },
            error="" if completed.returncode == 0 else f"run_sidecar exit {completed.returncode}",
        )
