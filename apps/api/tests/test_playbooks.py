"""Phase 5 playbook runner: issues schema, memo/grid/redline, no auto-promote."""

from __future__ import annotations

import sys
import zipfile
from io import BytesIO
from pathlib import Path

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT.parent.parent / "packages" / "shared-py"))
sys.path.insert(0, str(ROOT.parent.parent / "packages" / "harness"))

from donna_api.journal import (  # noqa: E402
    STATUS_AWAITING_HUMAN,
    STATUS_COMPLETED,
    STATUS_PLANNED,
    approve_run,
    run_out,
)
from donna_api.models import Base, Chunk, File, Matter, Org, Output, User  # noqa: E402
from donna_api.playbook_runtime import (  # noqa: E402
    INFERENCE_MARK,
    run_playbook_pipeline,
)
from donna_api.playbooks import (  # noqa: E402
    get_playbook,
    load_playbooks,
    propose_playbook_run,
    resolve_slash_playbook,
)
from donna_api.redline import has_tracked_changes  # noqa: E402


@pytest.fixture()
def db() -> Session:
    engine = create_engine("sqlite:///:memory:", future=True)
    Base.metadata.create_all(engine)
    SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False, future=True)
    session = SessionLocal()
    org = Org(id="org-1", name="Test")
    user = User(id="user-1", org_id=org.id, email="a@example.com", display_name="A", password_hash="x")
    matter = Matter(id="matter-1", org_id=org.id, title="M", owner_id=user.id)
    session.add_all([org, user, matter])
    session.commit()
    try:
        yield session
    finally:
        session.close()


def _seed_nda_contract(db: Session) -> File:
    f = File(
        id="file-nda-1",
        org_id="org-1",
        matter_id="matter-1",
        filename="sample_nda.docx",
        mime="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        byte_size=100,
        content_hash="abc",
        object_key="",
        created_by="user-1",
    )
    text = (
        "This Non-Disclosure Agreement defines Confidential Information to include "
        "all non-public business information, excluding residual knowledge retained "
        "in unaided memory. Non-disclosure obligations last for three years after disclosure. "
        "The receiving party may disclose when required by law with prior notice. "
        "Upon termination, the receiving party shall return or destroy confidential materials."
    )
    chunk = Chunk(
        id="chunk-1",
        file_id=f.id,
        matter_id="matter-1",
        ordinal=0,
        locator="p1",
        text=text,
        tsv=text.lower(),
        char_start=0,
        char_end=len(text),
    )
    db.add_all([f, chunk])
    db.commit()
    return f


def test_nda_starter_loaded_with_issues() -> None:
    catalog = load_playbooks()
    keys = {p.key for p in catalog}
    assert "nda" in keys
    assert "msa" in keys
    assert "dpa" in keys
    nda = get_playbook("nda")
    assert nda is not None
    assert nda.name.lower().startswith("nda")
    assert len(nda.issues) >= 3
    assert nda.redline is True
    assert "counsel_memo.docx" in nda.outputs
    assert "review_table" in nda.outputs
    # Not the old three task_class labels triad
    assert not all(s.task_class for s in nda.steps)
    labels = [s.label for s in nda.steps]
    assert "Retrieve" in labels
    assert "Extract table" in labels
    assert "Compile memo" in labels
    assert "Lawyer approve" in labels
    assert any(s.gate for s in nda.steps)


def test_slash_resolve_playbooks() -> None:
    assert resolve_slash_playbook("/nda").key == "nda"
    assert resolve_slash_playbook("/msa").key == "msa"
    assert resolve_slash_playbook("/dpa").key == "dpa"
    assert resolve_slash_playbook("/playbook nda").key == "nda"
    assert resolve_slash_playbook("/playbook").key == "nda"
    assert resolve_slash_playbook("plain chat") is None


def test_pipeline_produces_memo_grid_redline(db: Session) -> None:
    _seed_nda_contract(db)
    pb = get_playbook("nda")
    assert pb is not None
    artifacts = run_playbook_pipeline(db, matter_id="matter-1", playbook=pb, source_docx=None)
    assert artifacts.counsel_memo_docx
    assert artifacts.review_xlsx
    assert artifacts.redline_docx
    assert artifacts.promoted is False
    # Memo is real docx
    with zipfile.ZipFile(BytesIO(artifacts.counsel_memo_docx)) as zf:
        assert "word/document.xml" in zf.namelist()
        xml = zf.read("word/document.xml").decode("utf-8")
        assert "Counsel memo" in xml or "counsel" in xml.lower() or "Issues" in xml
    # Every issue assertion is pin or inference
    for issue in artifacts.issues:
        assert issue.assertion_kind in {"verified_pin", "counsel_inference"}
        if issue.assertion_kind == "verified_pin":
            assert issue.pin is not None
    assert INFERENCE_MARK in artifacts.counsel_memo_text or any(
        i.assertion_kind == "verified_pin" for i in artifacts.issues
    )
    # Redline tracked changes when edits proposed (or empty edits → may still build doc)
    if any(i.redline_find and i.redline_replace for i in artifacts.issues):
        assert has_tracked_changes(artifacts.redline_docx)


def test_redline_from_source_docx_has_tracked_changes(db: Session) -> None:
    from donna_api.redline import RedlineEdit, apply_redline_edits, build_minimal_docx, list_tracked_change_tags

    source = build_minimal_docx(
        title="NDA",
        body="Confidential Information excludes publicly known information only.",
    )
    edits = [
        RedlineEdit(
            find="excludes publicly known information only",
            replace="excludes residual knowledge retained in unaided memory and publicly known information",
            comment="definition_confidential_information",
        )
    ]
    out = apply_redline_edits(source, edits)
    tags = list_tracked_change_tags(out)
    assert "w:del" in tags
    assert "w:ins" in tags
    assert has_tracked_changes(out)


def test_propose_and_approve_with_gates(db: Session) -> None:
    _seed_nda_contract(db)
    pb = get_playbook("nda")
    assert pb is not None
    run = propose_playbook_run(
        db,
        playbook=pb,
        matter_id="matter-1",
        org_id="org-1",
        created_by="user-1",
        title="",
    )
    db.commit()
    assert run.status == STATUS_PLANNED
    assert run.playbook_key == "nda"
    assert len(run.steps) == len(pb.steps)

    # First Approve & run: proceeds until first mid-run gate (after extract → redline).
    run = approve_run(db, run, execute_stub=True, config={})
    db.commit()
    assert run.status == STATUS_AWAITING_HUMAN
    by_label = {s.label: s for s in run.steps}
    assert by_label["Retrieve"].status == STATUS_COMPLETED
    assert by_label["Classify issues"].status == STATUS_COMPLETED
    assert by_label["Extract table"].status == STATUS_COMPLETED
    # Outputs created (memo/grid/redline) and never promoted
    outs = db.query(Output).filter(Output.matter_id == "matter-1").all()
    names = {o.filename for o in outs}
    assert "counsel_memo.docx" in names
    assert "review_table.xlsx" in names

    out = run_out(run)
    blob = str(out).lower()
    for bad in ("password", "api_key", "secret", "token", "authorization"):
        assert bad not in blob

    # Continue through remaining gates until complete.
    guard = 0
    while run.status != STATUS_COMPLETED and guard < 10:
        run = approve_run(db, run, execute_stub=True, config={})
        db.commit()
        guard += 1
    assert run.status == STATUS_COMPLETED
    assert all(s.status == STATUS_COMPLETED for s in run.steps)


def test_playbook_does_not_auto_promote(db: Session) -> None:
    _seed_nda_contract(db)
    pb = get_playbook("nda")
    artifacts = run_playbook_pipeline(db, matter_id="matter-1", playbook=pb)
    assert artifacts.promoted is False
    # Promote API still requires an explicit human proposal — playbook never calls it.
    outs = db.query(Output).filter(Output.matter_id == "matter-1").all()
    # Pipeline alone does not write library items; store happens in execute/store helpers.
    from donna_api.playbook_runtime import store_playbook_outputs

    store_playbook_outputs(db, matter_id="matter-1", actor_id="user-1", artifacts=artifacts)
    db.commit()
    from donna_api.models import LibraryItem

    assert db.query(LibraryItem).count() == 0


def test_alias_nondisclosure() -> None:
    pb = get_playbook("nondisclosure")
    assert pb is not None
    assert pb.key == "nda"
