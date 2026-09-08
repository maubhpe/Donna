"""F3: Matter + Library agent context helpers.

Matter vault files are always available to Counsel on an open matter.
When a Library is enabled/selected for the Legal Assistant run, ALL files in
that library (or the whole firm shelf when only the On flag is set) become
available for context packing, list/read tools, and retrieval — not chrome-only.
"""

from __future__ import annotations

from sqlalchemy.orm import Session

from donna_api.memory import library_retrievable
from donna_api.models import LibraryCollection, LibraryItem


def library_opt_in(
    *,
    library_retrieval: bool = False,
    use_libraries: bool = False,
    library_key: str = "",
    library_id: str = "",
) -> bool:
    """True when the run opted into Library enrichment (flag and/or selection)."""
    return bool(
        library_retrieval
        or use_libraries
        or (library_key or "").strip()
        or (library_id or "").strip()
    )


def normalize_library_key(library_key: str = "", library_id: str = "") -> tuple[str, str]:
    """Return (key, id) stripped; empty strings when unset."""
    return (library_key or "").strip(), (library_id or "").strip()


def resolve_library_collection(
    db: Session,
    org_id: str,
    *,
    library_key: str = "",
    library_id: str = "",
) -> LibraryCollection | None:
    """Resolve a selected Library collection by key or id within the org."""
    key, lid = normalize_library_key(library_key, library_id)
    if lid:
        coll = db.get(LibraryCollection, lid)
        if coll is not None and (not org_id or coll.org_id == org_id):
            return coll
    if key and org_id:
        return (
            db.query(LibraryCollection)
            .filter(LibraryCollection.org_id == org_id, LibraryCollection.key == key)
            .first()
        )
    return None


def library_items_for_run(
    db: Session,
    org_id: str,
    *,
    library_on: bool,
    library_key: str = "",
    library_id: str = "",
) -> list[tuple[LibraryItem, LibraryCollection | None]]:
    """ALL retrievable Library files for this run (empty when Library off).

    - Off → [].
    - On + library_key/library_id → that collection only.
    - On without selection → all approved org shelf items (compat until F4 dropdown).
    """
    if not library_on or not (org_id or "").strip():
        return []
    key, lid = normalize_library_key(library_key, library_id)
    q = db.query(LibraryItem).filter(LibraryItem.org_id == org_id)
    coll: LibraryCollection | None = None
    if key or lid:
        coll = resolve_library_collection(db, org_id, library_key=key, library_id=lid)
        if coll is None:
            return []
        q = q.filter(LibraryItem.collection_id == coll.id)
    items = q.order_by(LibraryItem.created_at.desc()).all()
    coll_cache: dict[str, LibraryCollection | None] = {}
    if coll is not None:
        coll_cache[coll.id] = coll
    out: list[tuple[LibraryItem, LibraryCollection | None]] = []
    for item in items:
        if not library_retrievable(item, library_on=True):
            continue
        c = coll_cache.get(item.collection_id)
        if item.collection_id not in coll_cache:
            c = db.get(LibraryCollection, item.collection_id)
            coll_cache[item.collection_id] = c
        out.append((item, c))
    return out


def library_file_rows(
    db: Session,
    org_id: str,
    *,
    library_on: bool,
    library_key: str = "",
    library_id: str = "",
) -> list[dict]:
    """Serializable Library file descriptors for tools / context."""
    rows: list[dict] = []
    for item, coll in library_items_for_run(
        db,
        org_id,
        library_on=library_on,
        library_key=library_key,
        library_id=library_id,
    ):
        fname = (item.filename or "").strip() or (item.title or "library-item")
        rows.append(
            {
                "id": item.id,
                "library_item_id": item.id,
                "filename": fname,
                "title": item.title or fname,
                "byte_size": int(item.byte_size or 0),
                "mime": item.mime or "",
                "source": "library",
                "collection_key": (coll.key if coll else "") or "",
                "collection_name": (coll.name if coll else "") or "",
            }
        )
    return rows


def format_library_context_lines(
    db: Session,
    org_id: str,
    *,
    library_on: bool,
    library_key: str = "",
    library_id: str = "",
) -> list[str]:
    """Human-readable context lines for Counsel system pack."""
    if not library_on:
        return [
            "Library retrieval: off — search_vault/vault_search and list/read use Matter files only "
            "(no firm Library). Chat history is already in the thread."
        ]
    pairs = library_items_for_run(
        db,
        org_id,
        library_on=True,
        library_key=library_key,
        library_id=library_id,
    )
    key, lid = normalize_library_key(library_key, library_id)
    if key or lid:
        coll = resolve_library_collection(db, org_id, library_key=key, library_id=lid)
        label = (coll.name if coll else "") or key or lid
        names = ", ".join(
            ((item.filename or "").strip() or (item.title or "library-item")) for item, _ in pairs
        ) or "(no files)"
        return [
            f"Library retrieval: on — selected Library '{label}' ({coll.key if coll else key or lid}).",
            f"Library files (auto-available with Matter files): {names}",
            "Use list_files / read_file / search_vault to work Matter + this Library. "
            "Chat history is already in the thread.",
        ]
    names = ", ".join(
        ((item.filename or "").strip() or (item.title or "library-item")) for item, _ in pairs
    ) or "(no files)"
    return [
        "Library retrieval: on — firm Library shelf files are auto-available with Matter files.",
        f"Library files: {names}",
        "Use list_files / read_file / search_vault for Matter + Library. "
        "Chat history is already in the thread.",
    ]
