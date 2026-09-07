"""B1: Matter vault put_bytes ensures bucket before PutObject; clear errors."""

from __future__ import annotations

import sys
from pathlib import Path
from unittest.mock import MagicMock

import pytest
from botocore.exceptions import ClientError

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT.parent.parent / "packages" / "shared-py"))

from donna_api.s3store import (  # noqa: E402
    ObjectStoreError,
    StoreTarget,
    ensure_bucket,
    put_bytes,
)


def _matter_target(**overrides) -> StoreTarget:
    base = dict(
        endpoint="http://minio:9000",
        region="us-east-1",
        bucket="donna",
        access_key="donna",
        secret_key="donna-donna",
        secure=False,
        prefix="vault",
    )
    base.update(overrides)
    return StoreTarget(**base)


def _cfg():
    return {
        "s3": {
            "endpoint": "http://minio:9000",
            "region": "us-east-1",
            "bucket": "donna",
            "access_key": "donna",
            "secret_key": "donna-donna",
            "secure": False,
            "prefix": "vault",
        },
        # egress allowlist for assert_allowed
        "egress": {"allow": ["http://minio:9000", "minio:9000", "minio"]},
    }


def test_put_bytes_ensures_bucket_before_put(monkeypatch):
    """Matter path must call ensure_bucket (Library already did; vault did not)."""
    order: list[str] = []
    target = _matter_target()
    cfg = _cfg()

    def fake_ensure(t, c):
        assert t is target
        order.append("ensure")

    client = MagicMock()

    def fake_client(t, c):
        order.append("client")
        return client

    monkeypatch.setattr("donna_api.s3store.ensure_bucket", fake_ensure)
    monkeypatch.setattr("donna_api.s3store._client", fake_client)

    full = put_bytes(target, cfg, "matter-1/abc-doc.pdf", b"%PDF-1.4", "application/pdf")
    assert order[0] == "ensure"
    assert "client" in order
    client.put_object.assert_called_once()
    kwargs = client.put_object.call_args.kwargs
    assert kwargs["Bucket"] == "donna"
    assert kwargs["Key"] == "vault/matter-1/abc-doc.pdf"
    assert kwargs["Body"] == b"%PDF-1.4"
    assert full == "vault/matter-1/abc-doc.pdf"


def test_ensure_bucket_creates_when_missing(monkeypatch):
    target = _matter_target(bucket="donna-matter")
    cfg = _cfg()
    client = MagicMock()
    client.head_bucket.side_effect = ClientError(
        {"Error": {"Code": "404", "Message": "Not Found"}},
        "HeadBucket",
    )

    monkeypatch.setattr("donna_api.s3store._client", lambda t, c: client)

    ensure_bucket(target, cfg)
    client.head_bucket.assert_called_once_with(Bucket="donna-matter")
    client.create_bucket.assert_called_once_with(Bucket="donna-matter")


def test_ensure_bucket_noop_when_exists(monkeypatch):
    target = _matter_target()
    cfg = _cfg()
    client = MagicMock()
    monkeypatch.setattr("donna_api.s3store._client", lambda t, c: client)

    ensure_bucket(target, cfg)
    client.head_bucket.assert_called_once_with(Bucket="donna")
    client.create_bucket.assert_not_called()


def test_put_bytes_error_clarifies_not_postgres_by_design(monkeypatch):
    target = _matter_target()
    cfg = _cfg()
    monkeypatch.setattr("donna_api.s3store.ensure_bucket", lambda t, c: None)

    client = MagicMock()
    client.put_object.side_effect = ClientError(
        {"Error": {"Code": "NoSuchBucket", "Message": "The specified bucket does not exist"}},
        "PutObject",
    )
    monkeypatch.setattr("donna_api.s3store._client", lambda t, c: client)

    with pytest.raises(ObjectStoreError) as ei:
        put_bytes(target, cfg, "matter-1/x.pdf", b"data", "application/pdf")
    msg = str(ei.value)
    assert "object store write failed" in msg
    assert "not stored in Postgres by design" in msg
    # Must not imply a Postgres fallback / missing DB storage
    assert "were not stored in Postgres" not in msg
    assert "unavailable at configured endpoint" not in msg


def test_put_bytes_does_not_write_bytes_to_postgres(monkeypatch):
    """Regression: failure path must not stash file bytes in DB (by design)."""
    target = _matter_target()
    cfg = _cfg()
    monkeypatch.setattr("donna_api.s3store.ensure_bucket", lambda t, c: None)
    client = MagicMock()
    client.put_object.side_effect = OSError("minio down")
    monkeypatch.setattr("donna_api.s3store._client", lambda t, c: client)

    with pytest.raises(ObjectStoreError) as ei:
        put_bytes(target, cfg, "m/f.bin", b"SECRET-BYTES", "application/octet-stream")
    # Error surfaces store failure; payload must not be echoed as a DB write hint
    assert "by design" in str(ei.value)
    assert "SECRET-BYTES" not in str(ei.value)
