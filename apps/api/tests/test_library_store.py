"""L1: Library object store isolated from Matter vault."""

from __future__ import annotations

import sys
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT.parent.parent / "packages" / "shared-py"))

from donna_api.s3store import (  # noqa: E402
    ObjectStoreError,
    StoreTarget,
    assert_library_object_key,
    is_library_target,
    library_object_key,
    library_target_from_config,
    put_library_bytes,
)


def _cfg(**s3_extra):
    s3 = {
        "endpoint": "http://minio:9000",
        "region": "us-east-1",
        "bucket": "donna",
        "access_key": "donna",
        "secret_key": "donna-donna",
        "secure": False,
        "prefix": "vault",
    }
    s3.update(s3_extra)
    return {"s3": s3}


def test_library_target_uses_distinct_prefix_same_bucket():
    cfg = _cfg()
    target = library_target_from_config(cfg)
    assert target.bucket == "donna"
    assert target.prefix == "library"
    assert target.prefix != "vault"
    assert is_library_target(target, cfg)


def test_library_target_dedicated_bucket():
    cfg = _cfg(library_bucket="donna-library", library_prefix="")
    target = library_target_from_config(cfg)
    assert target.bucket == "donna-library"
    assert target.bucket != "donna"
    assert is_library_target(target, cfg)


def test_library_target_refuses_matter_overlap():
    # Same bucket + same prefix as matter → forced to library / library-store
    cfg = _cfg(library_bucket="donna", library_prefix="vault")
    target = library_target_from_config(cfg)
    assert target.prefix in {"library", "library-store"}
    assert target.prefix != "vault"
    assert is_library_target(target, cfg)


def test_library_object_key_not_matter_scoped():
    key = library_object_key("org-1", "coll-9", "item-3", "body.txt")
    assert key == "org-1/coll-9/item-3-body.txt"
    assert not key.startswith("matter-")
    # matter uploads look like {matter_id}/{hash}-file
    assert "/outputs/" not in key


def test_assert_library_object_key_requires_prefix_and_shape():
    target = StoreTarget(
        endpoint="http://minio:9000",
        region="us-east-1",
        bucket="donna",
        access_key="x",
        secret_key="y",
        secure=False,
        prefix="library",
    )
    assert_library_object_key("library/org/coll/item-body.txt", target)
    with pytest.raises(ObjectStoreError):
        assert_library_object_key("vault/matter-1/abc-file.pdf", target)
    with pytest.raises(ObjectStoreError):
        assert_library_object_key("library/too-short", target)


def test_put_library_bytes_uses_library_prefix_not_matter(monkeypatch):
    cfg = _cfg()
    target = library_target_from_config(cfg)
    recorded = {}

    def fake_ensure(t, c):
        recorded["ensured_bucket"] = t.bucket

    def fake_put(t, c, key, data, mime):
        recorded["bucket"] = t.bucket
        recorded["prefix"] = t.prefix
        recorded["key"] = key
        recorded["data"] = data
        full = f"{t.prefix.rstrip('/')}/{key}" if t.prefix else key
        recorded["full"] = full
        return full

    monkeypatch.setattr("donna_api.s3store.ensure_bucket", fake_ensure)
    monkeypatch.setattr("donna_api.s3store.put_bytes", fake_put)

    full = put_library_bytes(
        target,
        cfg,
        org_id="org-1",
        collection_id="coll-1",
        item_id="item-1",
        data=b"clause text",
        filename="body.txt",
    )
    assert recorded["prefix"] == "library"
    assert recorded["bucket"] == "donna"
    assert recorded["key"].startswith("org-1/coll-1/item-1-")
    assert "vault" not in recorded["full"].split("/")[0]
    assert full.startswith("library/")
    # Must not look like Matter: vault/{matter_id}/...
    assert not full.startswith("vault/")
    parts = full.split("/")
    assert parts[0] == "library"
    assert parts[1] == "org-1"


def test_put_library_bytes_refuses_matter_target(monkeypatch):
    cfg = _cfg()
    matterish = StoreTarget(
        endpoint="http://minio:9000",
        region="us-east-1",
        bucket="donna",
        access_key="x",
        secret_key="y",
        secure=False,
        prefix="vault",
    )
    with pytest.raises(ObjectStoreError, match="Matter-scoped"):
        put_library_bytes(
            matterish,
            cfg,
            org_id="org-1",
            collection_id="coll-1",
            item_id="item-1",
            data=b"nope",
        )


def test_persist_skips_without_endpoint():
    from sqlalchemy import create_engine
    from sqlalchemy.orm import sessionmaker

    from donna_api.library_store import persist_library_item_bytes
    from donna_api.models import Base, LibraryCollection, LibraryItem, Org

    engine = create_engine("sqlite:///:memory:", future=True)
    Base.metadata.create_all(engine)
    SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False, future=True)
    db = SessionLocal()
    db.add(Org(id="org-1", name="T"))
    coll = LibraryCollection(id="coll-1", org_id="org-1", key="precedents", name="Precedents")
    db.add(coll)
    item = LibraryItem(
        id="item-1",
        org_id="org-1",
        collection_id="coll-1",
        title="T",
        body_text="hello",
    )
    db.add(item)
    db.commit()
    # No s3 endpoint → no object write (unit / sqlite path)
    out = persist_library_item_bytes(db, {"s3": {"endpoint": "", "host": "", "bucket": "donna"}}, item, b"hello")
    assert out == ""
    assert item.object_key == ""
    db.close()
