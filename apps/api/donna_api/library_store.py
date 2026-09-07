"""L1 Library object store — isolated from Matter vault.

Library item bytes go to s3.library_bucket / s3.library_prefix (reuse MinIO).
Matter files continue to use ObjectStoreConfig / s3.bucket + matter_id keys.
"""

from __future__ import annotations

from sqlalchemy.orm import Session

from donna_api.models import LibraryItem, ObjectStoreConfig
from donna_api.s3store import (
    ObjectStoreError,
    get_bytes,
    library_target_from_config,
    put_library_bytes,
)


def _active_matter_store(db: Session, org_id: str) -> ObjectStoreConfig | None:
    return (
        db.query(ObjectStoreConfig)
        .filter(ObjectStoreConfig.org_id == org_id, ObjectStoreConfig.is_active.is_(True))
        .first()
    )


def store_configured(config: dict) -> bool:
    """True when an object-store endpoint is available for Library writes."""
    from donna_api.runtime import s3_endpoint

    return bool(str(s3_endpoint(config) or "").strip())


def persist_library_item_bytes(
    db: Session,
    config: dict,
    item: LibraryItem,
    data: bytes,
    *,
    mime: str = "text/plain; charset=utf-8",
    filename: str = "body.txt",
) -> str:
    """Put item bytes into the Library store and record object_key/bucket on the row.

    Raises ObjectStoreError when the endpoint is configured but the write fails.
    When no endpoint is configured (local sqlite / unit tests), leaves object fields
    empty and returns "" so text shelf rows still work without MinIO.
    """
    if not data:
        return ""
    if not store_configured(config):
        return ""
    matter_row = _active_matter_store(db, item.org_id)
    target = library_target_from_config(config, matter_row)
    full = put_library_bytes(
        target,
        config,
        org_id=item.org_id,
        collection_id=item.collection_id,
        item_id=item.id,
        data=data,
        mime=mime,
        filename=filename,
        matter_row=matter_row,
    )
    item.object_key = full
    item.object_bucket = target.bucket
    item.mime = mime
    item.byte_size = len(data)
    item.filename = (filename or "body.txt")[:400]
    return full


def read_library_item_bytes(db: Session, config: dict, item: LibraryItem) -> bytes | None:
    """Read Library object bytes when object_key is set; None if text-only / no store."""
    if not (item.object_key or "").strip():
        return None
    if not store_configured(config):
        raise ObjectStoreError("object store endpoint is not configured")
    matter_row = _active_matter_store(db, item.org_id)
    target = library_target_from_config(config, matter_row)
    if item.object_bucket:
        target.bucket = item.object_bucket
    return get_bytes(target, config, item.object_key)
