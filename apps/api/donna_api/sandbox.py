"""Closed-tool sandbox. No network. Documents read-only; outputs writable."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field

from sqlalchemy.orm import Session

from donna_api.citations import emit_cite
from donna_api.models import Chunk, File, Output, Skill
from donna_api.retrieve import hybrid_retrieve
from donna_harness.policy import FORBIDDEN_TOOLS, ToolDenied, assert_closed_tool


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
        library_on: bool = False,
        org_id: str = "",
    ):
        self.db = db
        self.config = config
        self.matter_id = matter_id
        self.actor_id = actor_id
        self.library_on = bool(library_on)
        self.org_id = org_id or ""
        self.citations: list[dict] = []
        self._slugs = enabled_slugs(db)

    def invoke(self, name: str, **kwargs) -> ToolResult:
        try:
            if name in FORBIDDEN_TOOLS:
                raise ToolDenied(
                    f"{name} is disabled: sandbox is network-off; Graph, MCP, and generic HTTP stay off"
                )
            tool = assert_closed_tool(name, self._slugs)
        except ToolDenied as exc:
            return ToolResult(ok=False, error=str(exc))
        fn = getattr(self, tool)
        return fn(**kwargs)

    def list_files(self, **_kwargs) -> ToolResult:
        files = (
            self.db.query(File)
            .filter(File.matter_id == self.matter_id, File.deleted_at.is_(None))
            .all()
        )
        return ToolResult(
            ok=True,
            data={
                "files": [
                    {"id": f.id, "filename": f.filename, "byte_size": f.byte_size, "mime": f.mime}
                    for f in files
                ]
            },
        )

    def read_file(self, file_id: str = "", **_kwargs) -> ToolResult:
        f = self.db.get(File, file_id)
        if f is None or f.matter_id != self.matter_id or f.deleted_at is not None:
            return ToolResult(ok=False, error="file not found")
        chunks = (
            self.db.query(Chunk)
            .filter(Chunk.file_id == f.id)
            .order_by(Chunk.ordinal, Chunk.locator)
            .all()
        )
        text = "\n\n".join(c.text for c in chunks) if chunks else ""
        return ToolResult(
            ok=True,
            data={"file_id": f.id, "filename": f.filename, "locator": chunks[0].locator if chunks else "", "text": text[:20000]},
        )

    def vault_search(self, query: str = "", k: int = 8, **_kwargs) -> ToolResult:
        hits = hybrid_retrieve(
            self.db,
            self.config,
            self.matter_id,
            query,
            k=k,
            library_on=self.library_on,
            org_id=self.org_id or None,
        )
        self.citations.extend(hits)
        return ToolResult(ok=True, data={"hits": hits, "library_on": self.library_on})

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


    def glob_files(self, pattern: str = "*", **_kwargs) -> ToolResult:
        """Match matter filenames against a simple glob (fnmatch)."""
        import fnmatch

        pat = (pattern or "*").strip() or "*"
        files = (
            self.db.query(File)
            .filter(File.matter_id == self.matter_id, File.deleted_at.is_(None))
            .all()
        )
        matched = [
            {"id": f.id, "filename": f.filename, "byte_size": f.byte_size, "mime": f.mime}
            for f in files
            if fnmatch.fnmatch(f.filename or "", pat)
        ]
        return ToolResult(ok=True, data={"files": matched, "pattern": pat})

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

    def write_output(self, filename: str = "deliverable.md", content: str = "", mime: str = "text/markdown", **_kwargs) -> ToolResult:
        rec = Output(
            matter_id=self.matter_id,
            filename=filename or "deliverable.md",
            mime=mime,
            text_body=content or "",
            byte_size=len((content or "").encode("utf-8")),
            created_by=self.actor_id,
        )
        self.db.add(rec)
        self.db.flush()
        return ToolResult(ok=True, data={"id": rec.id, "filename": rec.filename, "byte_size": rec.byte_size})

    def edit_output(self, output_id: str = "", content: str = "", **_kwargs) -> ToolResult:
        rec = self.db.get(Output, output_id)
        if rec is None or rec.matter_id != self.matter_id:
            return ToolResult(ok=False, error="output not found")
        rec.text_body = content
        rec.byte_size = len((content or "").encode("utf-8"))
        return ToolResult(ok=True, data={"id": rec.id, "filename": rec.filename})



    def extract_field(self, file_id: str = "", prompt: str = "", column_key: str = "", **_kwargs) -> ToolResult:
        """Closed tool: extract one field from a vault file with verify_span."""
        from donna_api.review_tables import extract_field as _extract_field, file_source_text

        source, _ = file_source_text(self.db, file_id)
        f = self.db.get(File, file_id)
        filename = f.filename if f is not None else ""
        column = {
            "key": column_key or "extract",
            "label": column_key or "extract",
            "prompt": prompt or "",
            "type": "text",
        }
        result = _extract_field(
            self.db,
            matter_id=self.matter_id,
            file_id=file_id,
            column=column,
            source_text=source,
            filename=filename,
            config=self.config,
        )
        return ToolResult(ok=True, data=result if isinstance(result, dict) else {"value": result})

    def verify_span(self, file_id: str = "", quote: str = "", **_kwargs) -> ToolResult:
        """Closed tool: prove a quote exists in the file text."""
        from donna_api.review_tables import file_source_text, verify_span as _verify_span

        source, _ = file_source_text(self.db, file_id)
        span = _verify_span(source, quote or "")
        if span is None:
            return ToolResult(ok=True, data={"ok": False, "start": None, "end": None})
        start, end = span
        return ToolResult(ok=True, data={"ok": True, "start": start, "end": end})

    def extract_clauses(self, playbook_key: str = "nda", **_kwargs) -> ToolResult:
        """Closed tool: extract playbook issues vs matter contract into a review grid."""
        from donna_api.playbooks import get_playbook
        from donna_api.playbook_runtime import run_playbook_pipeline

        pb = get_playbook(playbook_key or "nda", self.config)
        if pb is None:
            return ToolResult(ok=False, error="playbook not found")
        if not pb.issues:
            return ToolResult(ok=False, error="playbook has no issues")
        artifacts = run_playbook_pipeline(
            self.db,
            matter_id=self.matter_id,
            playbook=pb,
            source_docx=None,
            actor_id=self.actor_id,
        )
        return ToolResult(
            ok=True,
            data={
                "playbook_key": pb.key,
                "issues": [i.to_dict() for i in artifacts.issues],
                "review_rows": artifacts.review_rows,
                "source_filename": artifacts.source_filename,
            },
        )

    def redline_docx(
        self,
        playbook_key: str = "nda",
        find: str = "",
        replace: str = "",
        **_kwargs,
    ) -> ToolResult:
        """Closed tool: build OOXML redline with tracked changes."""
        import base64

        from donna_api.playbooks import get_playbook
        from donna_api.playbook_runtime import propose_redline_edits, run_playbook_pipeline
        from donna_api.redline import RedlineEdit, build_redline_docx, has_tracked_changes

        edits: list[RedlineEdit] = []
        if find:
            edits.append(RedlineEdit(find=find, replace=replace or "", author="Donna"))
        else:
            pb = get_playbook(playbook_key or "nda", self.config)
            if pb is None:
                return ToolResult(ok=False, error="playbook not found")
            artifacts = run_playbook_pipeline(
                self.db,
                matter_id=self.matter_id,
                playbook=pb,
                source_docx=None,
                actor_id=self.actor_id,
            )
            edits = propose_redline_edits(artifacts.issues)
            if artifacts.redline_docx:
                rec = self.write_output(
                    filename="redline.docx",
                    content=base64.b64encode(artifacts.redline_docx).decode("ascii"),
                    mime="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
                )
                return ToolResult(
                    ok=True,
                    data={
                        "output_id": (rec.data or {}).get("id"),
                        "has_tracked_changes": artifacts.redline_has_tracked_changes,
                        "edit_count": len(edits),
                    },
                )
        data = build_redline_docx(title="Redline", body=find or " ", edits=edits)
        rec = self.write_output(
            filename="redline.docx",
            content=base64.b64encode(data).decode("ascii"),
            mime="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        )
        return ToolResult(
            ok=True,
            data={
                "output_id": (rec.data or {}).get("id"),
                "has_tracked_changes": has_tracked_changes(data),
                "edit_count": len(edits),
            },
        )

    def draft_counsel_memo(self, playbook_key: str = "nda", **_kwargs) -> ToolResult:
        """Closed tool: compile counsel_memo.docx with verified pins or counsel inference."""
        import base64

        from donna_api.docx_export import DOCX_MIME
        from donna_api.playbooks import get_playbook
        from donna_api.playbook_runtime import run_playbook_pipeline, store_playbook_outputs

        pb = get_playbook(playbook_key or "nda", self.config)
        if pb is None:
            return ToolResult(ok=False, error="playbook not found")
        artifacts = run_playbook_pipeline(
            self.db,
            matter_id=self.matter_id,
            playbook=pb,
            source_docx=None,
            actor_id=self.actor_id,
        )
        outs = store_playbook_outputs(
            self.db,
            matter_id=self.matter_id,
            actor_id=self.actor_id,
            artifacts=artifacts,
        )
        memo = next((o for o in outs if o.filename == "counsel_memo.docx"), None)
        return ToolResult(
            ok=True,
            data={
                "output_id": memo.id if memo else None,
                "filename": "counsel_memo.docx",
                "byte_size": len(artifacts.counsel_memo_docx),
                "verified_pins": sum(1 for i in artifacts.issues if i.assertion_kind == "verified_pin"),
                "counsel_inferences": sum(
                    1 for i in artifacts.issues if i.assertion_kind == "counsel_inference"
                ),
                "promoted": False,
                "mime": DOCX_MIME,
                "preview": (artifacts.counsel_memo_text or "")[:2000],
            },
        )
