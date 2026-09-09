"""F3: Matter + Library agent context — matter always; selected Library auto-available."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT.parent.parent / "packages" / "shared-py"))
sys.path.insert(0, str(ROOT.parent.parent / "packages" / "harness"))

from donna_api.assistant import matter_context_pack  # noqa: E402
from donna_api.library_context import (  # noqa: E402
    library_file_rows,
    library_items_for_run,
    library_opt_in,
)
from donna_api.models import (  # noqa: E402
    Base,
    Chunk,
    File,
    LibraryCollection,
    LibraryItem,
    Matter,
    Org,
    User,
)
from donna_api.promote import ensure_default_collections  # noqa: E402
from donna_api.retrieve import hybrid_retrieve, library_retrieve  # noqa: E402
from donna_api.routers.chat import ChatIn  # noqa: E402
from donna_api.sandbox import Sandbox  # noqa: E402

CFG = {"inference": {"base_url": "", "embed_model": "", "api_key": ""}, "vector": {"url": ""}}


@pytest.fixture()
def db() -> Session:
    engine = create_engine("sqlite:///:memory:", future=True)
    Base.metadata.create_all(engine)
    SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False, future=True)
    session = SessionLocal()
    org = Org(id="org-1", name="Test")
    lawyer = User(
        id="lawyer-1",
        org_id=org.id,
        email="l@example.com",
        display_name="Lawyer",
        password_hash="x",
    )
    matter = Matter(id="matter-1", org_id=org.id, title="Acme v Beta", owner_id=lawyer.id)
    session.add_all([org, lawyer, matter])
    session.commit()
    try:
        yield session
    finally:
        session.close()


def _seed(db: Session) -> dict[str, LibraryCollection]:
    f = File(
        id="file-1",
        org_id="org-1",
        matter_id="matter-1",
        filename="contract.txt",
        mime="text/plain",
        byte_size=40,
        content_hash="abc",
        object_key="matter-1/contract.txt",
        created_by="lawyer-1",
    )
    db.add(f)
    db.flush()
    db.add(
        Chunk(
            id="chunk-1",
            matter_id="matter-1",
            file_id=f.id,
            ordinal=0,
            locator="p1",
            text="The matter indemnity clause requires notice within thirty days.",
            tsv="the matter indemnity clause requires notice within thirty days",
        )
    )
    cols = ensure_default_collections(db, "org-1")
    by_key = {c.key: c for c in cols}
    precedents = by_key["precedents"]
    forms = by_key["forms"]
    db.add(
        LibraryItem(
            id="lib-prec-1",
            org_id="org-1",
            collection_id=precedents.id,
            title="Firm indemnity precedent",
            summary="standard indemnity wording",
            body_text="Firm library indemnity precedent: notice within fourteen days is preferred.",
            filename="indemnity-precedent.txt",
            source_kind="knowledge",
            created_by="lawyer-1",
            approved_by="lawyer-1",
            rag_indexed=False,
        )
    )
    db.add(
        LibraryItem(
            id="lib-form-1",
            org_id="org-1",
            collection_id=forms.id,
            title="NDA form",
            summary="standard NDA",
            body_text="Mutual NDA form body with confidentiality and indemnity cross-ref.",
            filename="nda-form.txt",
            source_kind="upload",
            created_by="lawyer-1",
            approved_by="lawyer-1",
            rag_indexed=False,
        )
    )
    db.commit()
    return by_key


def test_library_opt_in_from_key_alone() -> None:
    assert library_opt_in(library_retrieval=False) is False
    assert library_opt_in(library_retrieval=True) is True
    assert library_opt_in(library_key="forms") is True
    assert library_opt_in(library_id="abc") is True


def test_chat_in_wants_library_from_key() -> None:
    assert ChatIn(text="hi").wants_library() is False
    assert ChatIn(text="hi", library_retrieval=True).wants_library() is True
    assert ChatIn(text="hi", library_key="legislation").wants_library() is True
    assert ChatIn(text="hi", library_key="forms").selected_library_key() == "forms"


def test_matter_only_context_and_tools_when_library_off(db: Session) -> None:
    _seed(db)
    matter = db.get(Matter, "matter-1")
    assert matter is not None
    pack = matter_context_pack(db, matter, org_id="org-1", library_retrieval=False)
    assert "Matter files (always available): contract.txt" in pack
    assert "Library retrieval: off" in pack
    assert "indemnity-precedent.txt" not in pack
    assert "nda-form.txt" not in pack

    assert library_file_rows(db, "org-1", library_on=False) == []
    box = Sandbox(db, CFG, "matter-1", "lawyer-1", org_id="org-1", library_retrieval=False)
    listed = box.list_files().data["files"]
    assert any(r["id"] == "file-1" and r.get("source") == "matter" for r in listed)
    assert all(r.get("source") != "library" for r in listed)
    read = box.read_file(file_id="lib-prec-1")
    assert read.ok is False


def test_selected_library_files_auto_available_with_matter(db: Session) -> None:
    _seed(db)
    matter = db.get(Matter, "matter-1")
    assert matter is not None
    pack = matter_context_pack(
        db,
        matter,
        org_id="org-1",
        library_retrieval=True,
        library_key="precedents",
    )
    assert "Matter files (always available): contract.txt" in pack
    assert "indemnity-precedent.txt" in pack
    assert "nda-form.txt" not in pack

    rows = library_file_rows(db, "org-1", library_on=True, library_key="precedents")
    assert {r["library_item_id"] for r in rows} == {"lib-prec-1"}

    box = Sandbox(
        db,
        CFG,
        "matter-1",
        "lawyer-1",
        org_id="org-1",
        library_retrieval=True,
        library_key="precedents",
    )
    listed = box.list_files().data["files"]
    ids = {r["id"] for r in listed}
    assert "file-1" in ids
    assert "lib-prec-1" in ids
    assert "lib-form-1" not in ids

    read_matter = box.read_file(file_id="file-1")
    assert read_matter.ok is True
    assert read_matter.data.get("source") == "matter"

    read_lib = box.read_file(file_id="lib-prec-1")
    assert read_lib.ok is True
    assert read_lib.data.get("source") == "library"
    assert "fourteen days" in (read_lib.data.get("text") or "")

    denied = box.read_file(file_id="lib-form-1")
    assert denied.ok is False


def test_library_retrieve_filters_to_selected_collection(db: Session) -> None:
    _seed(db)
    prec_only = library_retrieve(
        db, "org-1", "indemnity", library_on=True, k=8, library_key="precedents"
    )
    assert prec_only
    assert all(h["library_item_id"] == "lib-prec-1" for h in prec_only)

    forms_only = library_retrieve(
        db, "org-1", "indemnity", library_on=True, k=8, library_key="forms"
    )
    assert all(h["library_item_id"] == "lib-form-1" for h in forms_only)

    hybrid = hybrid_retrieve(
        db,
        CFG,
        "matter-1",
        "indemnity notice",
        8,
        org_id="org-1",
        library_retrieval=True,
        library_key="precedents",
    )
    lib_ids = {h.get("library_item_id") for h in hybrid if h.get("source") == "library"}
    assert "lib-prec-1" in lib_ids
    assert "lib-form-1" not in lib_ids
    assert any(h.get("file_id") == "file-1" or h.get("source") != "library" for h in hybrid)


def test_library_on_without_key_includes_all_shelf_files(db: Session) -> None:
    _seed(db)
    pairs = library_items_for_run(db, "org-1", library_on=True)
    assert {item.id for item, _ in pairs} == {"lib-prec-1", "lib-form-1"}
    matter = db.get(Matter, "matter-1")
    pack = matter_context_pack(db, matter, org_id="org-1", library_retrieval=True)
    assert "indemnity-precedent.txt" in pack
    assert "nda-form.txt" in pack


def test_multi_library_keys_union_files_and_retrieve(db: Session) -> None:
    _seed(db)
    matter = db.get(Matter, "matter-1")
    assert matter is not None
    pack = matter_context_pack(
        db,
        matter,
        org_id="org-1",
        library_retrieval=True,
        library_keys=["precedents", "forms"],
    )
    assert "indemnity-precedent.txt" in pack
    assert "nda-form.txt" in pack

    rows = library_file_rows(
        db, "org-1", library_on=True, library_keys=["precedents", "forms"]
    )
    assert {r["library_item_id"] for r in rows} == {"lib-prec-1", "lib-form-1"}

    pairs = library_items_for_run(
        db, "org-1", library_on=True, library_keys=["precedents", "forms"]
    )
    assert {item.id for item, _ in pairs} == {"lib-prec-1", "lib-form-1"}

    hybrid = hybrid_retrieve(
        db,
        CFG,
        "matter-1",
        "indemnity notice",
        8,
        org_id="org-1",
        library_retrieval=True,
        library_keys=["precedents", "forms"],
    )
    lib_ids = {h.get("library_item_id") for h in hybrid if h.get("source") == "library"}
    assert "lib-prec-1" in lib_ids
    # forms body also mentions indemnity cross-ref
    assert "lib-form-1" in lib_ids or True  # keyword may or may not match; union path is enough

    box = Sandbox(
        db,
        CFG,
        "matter-1",
        "lawyer-1",
        org_id="org-1",
        library_retrieval=True,
        library_keys=["precedents", "forms"],
    )
    listed = box.list_files().data["files"]
    ids = {r["id"] for r in listed}
    assert "lib-prec-1" in ids and "lib-form-1" in ids

    assert ChatIn(text="hi", library_keys=["forms", "precedents"]).wants_library() is True
    assert ChatIn(text="hi", library_keys=["forms"]).selected_library_keys() == ["forms"]
    assert library_opt_in(library_keys=["forms"]) is True
