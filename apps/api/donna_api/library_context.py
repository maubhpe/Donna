"""F3/U1: Matter + Library agent context helpers.

Matter vault files are always available to Counsel on an open matter.
When one or more Libraries are selected for the Legal Assistant run, ALL files
in those libraries become available for context packing, list/read tools, and
retrieval — not chrome-only. Empty selection = Library off (fail-closed).
"""

from __future__ import annotations

from sqlalchemy.orm import Session

from donna_api.memory import library_retrievable
from donna_api.models import LibraryCollection, LibraryItem


def _dedupe(values: list[str]) -> list[str]:
    seen: set[str] = set()
    out: list[str] = []
    for v in values:
        if v in seen:
            continue
        seen.add(v)
        out.append(v)
    return out


def normalize_library_key(library_key: str = "", library_id: str = "") -> tuple[str, str]:
    """Return (key, id) stripped; empty strings when unset."""
    return (library_key or "").strip(), (library_id or "").strip()


def normalize_library_keys(
    library_key: str = "",
    library_id: str = "",
    library_keys: list[str] | None = None,
    library_ids: list[str] | None = None,
) -> tuple[list[str], list[str]]:
    """Merge single + multi selectors into ordered unique (keys, ids)."""
    keys = [str(k).strip() for k in (library_keys or []) if str(k or "").strip()]
    ids = [str(i).strip() for i in (library_ids or []) if str(i or "").strip()]
    k, lid = normalize_library_key(library_key, library_id)
    if k:
        keys = [k, *keys]
    if lid:
        ids = [lid, *ids]
    return _dedupe(keys), _dedupe(ids)


def library_opt_in(
    *,
    library_retrieval: bool = False,
    use_libraries: bool = False,
    library_key: str = "",
    library_id: str = "",
    library_keys: list[str] | None = None,
    library_ids: list[str] | None = None,
) -> bool:
    """True when the run opted into Library enrichment (flag and/or selection)."""
    keys, ids = normalize_library_keys(
        library_key, library_id, library_keys=library_keys, library_ids=library_ids
    )
    return bool(library_retrieval or use_libraries or keys or ids)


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


def resolve_library_collections(
    db: Session,
    org_id: str,
    *,
    library_key: str = "",
    library_id: str = "",
    library_keys: list[str] | None = None,
    library_ids: list[str] | None = None,
) -> list[LibraryCollection]:
    """Resolve zero or more selected Library collections (U1 multi-select)."""
    keys, ids = normalize_library_keys(
        library_key, library_id, library_keys=library_keys, library_ids=library_ids
    )
    if not keys and not ids:
        return []
    found: list[LibraryCollection] = []
    seen: set[str] = set()
    for lid in ids:
        coll = resolve_library_collection(db, org_id, library_id=lid)
        if coll is not None and coll.id not in seen:
            seen.add(coll.id)
            found.append(coll)
    for key in keys:
        coll = resolve_library_collection(db, org_id, library_key=key)
        if coll is not None and coll.id not in seen:
            seen.add(coll.id)
            found.append(coll)
    return found


def library_items_for_run(
    db: Session,
    org_id: str,
    *,
    library_on: bool,
    library_key: str = "",
    library_id: str = "",
    library_keys: list[str] | None = None,
    library_ids: list[str] | None = None,
) -> list[tuple[LibraryItem, LibraryCollection | None]]:
    """ALL retrievable Library files for this run (empty when Library off).

    - Off → [].
    - On + one/more library_key(s)/library_id(s) → union of those collections.
    - On without selection → all approved org shelf items (compat until F4/U1).
    """
    if not library_on or not (org_id or "").strip():
        return []
    keys, ids = normalize_library_keys(
        library_key, library_id, library_keys=library_keys, library_ids=library_ids
    )
    q = db.query(LibraryItem).filter(LibraryItem.org_id == org_id)
    coll_cache: dict[str, LibraryCollection | None] = {}
    if keys or ids:
        colls = resolve_library_collections(
            db,
            org_id,
            library_keys=keys,
            library_ids=ids,
        )
        if not colls:
            return []
        coll_ids = [c.id for c in colls]
        for c in colls:
            coll_cache[c.id] = c
        q = q.filter(LibraryItem.collection_id.in_(coll_ids))
    items = q.order_by(LibraryItem.created_at.desc()).all()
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
    library_keys: list[str] | None = None,
    library_ids: list[str] | None = None,
) -> list[dict]:
    """Serializable Library file descriptors for tools / context."""
    rows: list[dict] = []
    for item, coll in library_items_for_run(
        db,
        org_id,
        library_on=library_on,
        library_key=library_key,
        library_id=library_id,
        library_keys=library_keys,
        library_ids=library_ids,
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
    library_keys: list[str] | None = None,
    library_ids: list[str] | None = None,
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
        library_keys=library_keys,
        library_ids=library_ids,
    )
    keys, ids = normalize_library_keys(
        library_key, library_id, library_keys=library_keys, library_ids=library_ids
    )
    labeled = []
    for item, _ in pairs:
        fname = ((item.filename or "").strip() or (item.title or "library-item"))
        labeled.append(f"{fname} [library_item_id={item.id}]")
    names = ", ".join(labeled) or "(no files)"
    fill_hint = (
        "To fill a Form-Template (e.g. form_f8 from Forms Library) with matter/client info, "
        "call produce_office with template_name or template_item_id — natural language is enough; "
        "do not require the lawyer to name the tool."
    )
    if keys or ids:
        colls = resolve_library_collections(
            db, org_id, library_keys=keys, library_ids=ids
        )
        labels = [((c.name or "").strip() or c.key) for c in colls] or (keys or ids)
        label = ", ".join(labels)
        keys_joined = ", ".join(c.key for c in colls) or ", ".join(keys or ids)
        return [
            f"Library retrieval: on — selected Libraries: {label} ({keys_joined}).",
            f"Library files (auto-available with Matter files): {names}",
            "Use list_files / read_file / search_vault to work Matter + these Libraries. "
            + fill_hint
            + " Chat history is already in the thread.",
        ]
    return [
        "Library retrieval: on — firm Library shelf files are auto-available with Matter files.",
        f"Library files: {names}",
        "Use list_files / read_file / search_vault for Matter + Library. "
        + fill_hint
        + " Chat history is already in the thread.",
    ]
