"""Standing instructions. Not model training. No prompts in Command Center exports."""

from __future__ import annotations

from sqlalchemy.orm import Session

from donna_api.models import LibraryItem, Matter, SystemSetting

USER_PREFIX = "memory.user."
MATTER_PREFIX = "memory.matter."
_MAX = 4000


def _get(db: Session, key: str) -> str:
    row = db.get(SystemSetting, key)
    return (row.value or "") if row else ""


def _set(db: Session, key: str, value: str) -> str:
    clean = (value or "").replace("\x00", " ").strip()[:_MAX]
    row = db.get(SystemSetting, key)
    if row is None:
        db.add(SystemSetting(key=key, value=clean))
    else:
        row.value = clean
    db.flush()
    return clean


def user_instructions(db: Session, user_id: str) -> str:
    return _get(db, f"{USER_PREFIX}{user_id}")


def matter_instructions(db: Session, matter_id: str) -> str:
    return _get(db, f"{MATTER_PREFIX}{matter_id}")


def set_user_instructions(db: Session, user_id: str, text: str) -> str:
    return _set(db, f"{USER_PREFIX}{user_id}", text)


def set_matter_instructions(db: Session, matter_id: str, text: str) -> str:
    return _set(db, f"{MATTER_PREFIX}{matter_id}", text)


def standing_block(db: Session, *, user_id: str = "", matter_id: str = "") -> str:
    parts: list[str] = []
    if user_id:
        u = user_instructions(db, user_id)
        if u:
            parts.append(f"User standing instructions: {u}")
    if matter_id:
        m = matter_instructions(db, matter_id)
        if m:
            parts.append(f"Matter standing instructions: {m}")
    org_id = ""
    if matter_id:
        matter = db.get(Matter, matter_id)
        org_id = getattr(matter, "org_id", "") or ""
    try:
        from donna_api.memory_items import memory_system_suffix

        extra = memory_system_suffix(
            db,
            org_id=org_id,
            actor_id=user_id or "",
            matter_id=matter_id or None,
        )
        if extra:
            parts.append(extra)
    except Exception:
        pass
    return "\n".join(parts) if parts else "Standing instructions: (none)"


def index_library_item(db: Session, item: LibraryItem, *, allow: bool) -> LibraryItem:
    if not allow or not item.approved_by:
        item.rag_indexed = False
    else:
        item.rag_indexed = True
    db.flush()
    return item


def library_retrievable(item: LibraryItem, *, library_on: bool) -> bool:
    """L4: Library shelf is opt-in per run.

    Requires the lawyer's Library On toggle and a human-approved shelf row.
    Phase 6 vector RAG may additionally set rag_indexed; until then approved
    shelf text (title/summary/body_text) is searchable when library_on.
    """
    if not library_on:
        return False
    if not (item.approved_by or "").strip():
        return False
    # Prefer rag_indexed when Phase 6 has marked the row; otherwise approved shelf text.
    if item.rag_indexed:
        return True
    return bool((item.title or "").strip() or (item.summary or "").strip() or (item.body_text or "").strip())
