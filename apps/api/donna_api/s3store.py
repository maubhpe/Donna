from __future__ import annotations

from dataclasses import dataclass

import boto3
from botocore.client import Config
from botocore.exceptions import BotoCoreError, ClientError

from donna_api.models import ObjectStoreConfig
from donna_api.runtime import s3_endpoint
from donna_api.security import decrypt_secret
from donna_shared.egress import EgressDenied, assert_allowed


class ObjectStoreError(Exception):
    pass


@dataclass
class StoreTarget:
    endpoint: str
    region: str
    bucket: str
    access_key: str
    secret_key: str
    secure: bool
    prefix: str


def target_from_row(row: ObjectStoreConfig | None, config: dict) -> StoreTarget:
    s3 = config.get("s3") or {}
    if row is None:
        return StoreTarget(
            endpoint=s3_endpoint(config),
            region=str(s3.get("region") or "us-east-1"),
            bucket=str(s3.get("bucket") or "donna"),
            access_key=str(s3.get("access_key") or ""),
            secret_key=str(s3.get("secret_key") or ""),
            secure=bool(s3.get("secure")),
            prefix=str(s3.get("prefix") or ""),
        )
    return StoreTarget(
        endpoint=row.endpoint or s3_endpoint(config),
        region=row.region,
        bucket=row.bucket,
        access_key=decrypt_secret(row.access_key_enc, config),
        secret_key=decrypt_secret(row.secret_key_enc, config),
        secure=row.secure,
        prefix=row.prefix,
    )


def _client(target: StoreTarget, config: dict):
    if not target.endpoint:
        raise ObjectStoreError("object store endpoint is not configured")
    assert_allowed(target.endpoint, config)
    return boto3.client(
        "s3",
        endpoint_url=target.endpoint,
        aws_access_key_id=target.access_key or None,
        aws_secret_access_key=target.secret_key or None,
        region_name=target.region or "us-east-1",
        config=Config(s3={"addressing_style": "path"}, signature_version="s3v4"),
        use_ssl=target.secure,
    )


def put_bytes(target: StoreTarget, config: dict, key: str, data: bytes, mime: str) -> str:
    """Write object bytes to the configured store (Matter vault or Library).

    Ensures the target bucket exists before PutObject (same pattern as Library
    put_library_bytes). File bytes are never written to Postgres — only metadata
    / chunk text live there; Qdrant stays embeddings-only after ingest.
    """
    # Matter uploads previously skipped this and hit NoSuchBucket on fresh MinIO.
    ensure_bucket(target, config)
    try:
        client = _client(target, config)
        full = f"{target.prefix.rstrip('/')}/{key}" if target.prefix else key
        client.put_object(Bucket=target.bucket, Key=full, Body=data, ContentType=mime)
        return full
    except EgressDenied:
        raise
    except (BotoCoreError, ClientError, OSError) as exc:
        raise ObjectStoreError(
            f"object store write failed; bytes are not stored in Postgres by design ({exc})"
        ) from exc


def get_bytes(target: StoreTarget, config: dict, object_key: str) -> bytes:
    try:
        client = _client(target, config)
        return client.get_object(Bucket=target.bucket, Key=object_key)["Body"].read()
    except EgressDenied:
        raise
    except (BotoCoreError, ClientError, OSError) as exc:
        raise ObjectStoreError(
            f"object store read failed; bytes are not stored in Postgres by design ({exc})"
        ) from exc



def delete_objects(target: StoreTarget, config: dict, object_keys: list[str]) -> int:
    """Best-effort removal of stored bytes after their DB rows are gone. Returns count removed."""
    keys = [k for k in object_keys if k]
    if not keys or not target.endpoint:
        return 0
    client = _client(target, config)
    removed = 0
    for i in range(0, len(keys), 1000):
        batch = keys[i : i + 1000]
        resp = client.delete_objects(
            Bucket=target.bucket, Delete={"Objects": [{"Key": k} for k in batch], "Quiet": True}
        )
        removed += len(batch) - len(resp.get("Errors") or [])
    return removed

def signed_get(target: StoreTarget, config: dict, object_key: str, seconds: int = 300) -> str:
    try:
        client = _client(target, config)
        return client.generate_presigned_url(
            "get_object", Params={"Bucket": target.bucket, "Key": object_key}, ExpiresIn=seconds
        )
    except EgressDenied:
        raise
    except (BotoCoreError, ClientError, OSError) as exc:
        raise ObjectStoreError(f"could not sign download ({exc})") from exc


def connectivity_test(target: StoreTarget, config: dict) -> dict:
    key = f"{target.prefix.rstrip('/')}/_donna_probe.txt" if target.prefix else "_donna_probe.txt"
    payload = b"donna-object-store-probe"
    try:
        client = _client(target, config)
        try:
            client.head_bucket(Bucket=target.bucket)
        except ClientError:
            client.create_bucket(Bucket=target.bucket)
        client.put_object(Bucket=target.bucket, Key=key, Body=payload)
        got = client.get_object(Bucket=target.bucket, Key=key)["Body"].read()
        client.delete_object(Bucket=target.bucket, Key=key)
        if got != payload:
            raise ObjectStoreError("PUT/GET round-trip mismatch")
        return {"ok": True, "endpoint": target.endpoint, "bucket": target.bucket}
    except EgressDenied as exc:
        return {"ok": False, "error": str(exc)}
    except (BotoCoreError, ClientError, OSError, ObjectStoreError) as exc:
        return {"ok": False, "error": f"object store connectivity failed: {exc}"}


# --- Library store (L1): isolated from Matter vault ---

DEFAULT_LIBRARY_PREFIX = "library"


def library_target_from_config(
    config: dict,
    matter_row: ObjectStoreConfig | None = None,
) -> StoreTarget:
    """StoreTarget for Library objects — never matter vault prefix/paths.

    Reuses the same MinIO/S3 endpoint and credentials as the Matter store
    (from config and optional org ObjectStoreConfig), but forces a distinct
    bucket and/or key prefix via s3.library_bucket / s3.library_prefix so
    Library bytes never land under Matter object paths.

    Compose/infra recreate is not required: same MinIO service; optional
    library_bucket is created on first write when missing.
    """
    s3 = config.get("s3") or {}
    base = target_from_row(matter_row, config)
    lib_bucket = str(s3.get("library_bucket") or "").strip() or base.bucket
    # Explicit empty string in yaml still means "use default isolation prefix"
    # when sharing the matter bucket.
    if "library_prefix" in s3:
        raw_prefix = s3.get("library_prefix")
        lib_prefix = str(raw_prefix if raw_prefix is not None else DEFAULT_LIBRARY_PREFIX).strip()
    else:
        lib_prefix = DEFAULT_LIBRARY_PREFIX
    matter_prefix = (base.prefix or "").rstrip("/")
    same_bucket = lib_bucket == base.bucket
    if same_bucket and (not lib_prefix or lib_prefix == matter_prefix):
        # Fail closed on accidental overlap with Matter vault layout.
        lib_prefix = DEFAULT_LIBRARY_PREFIX if matter_prefix != DEFAULT_LIBRARY_PREFIX else "library-store"
    if not lib_prefix:
        # Dedicated bucket may use empty prefix; same-bucket already forced above.
        lib_prefix = "" if not same_bucket else DEFAULT_LIBRARY_PREFIX
    return StoreTarget(
        endpoint=base.endpoint,
        region=base.region,
        bucket=lib_bucket,
        access_key=base.access_key,
        secret_key=base.secret_key,
        secure=base.secure,
        prefix=lib_prefix,
    )


def library_object_key(org_id: str, collection_id: str, item_id: str, filename: str = "body.txt") -> str:
    """Relative key (prefix applied by put_bytes). Never matter_id-scoped."""
    safe = (filename or "body.txt").replace("/", "_").replace("\\", "_").strip() or "body.txt"
    oid = (org_id or "org").strip() or "org"
    cid = (collection_id or "collection").strip() or "collection"
    iid = (item_id or "item").strip() or "item"
    return f"{oid}/{cid}/{iid}-{safe}"


def ensure_bucket(target: StoreTarget, config: dict) -> None:
    """Create bucket if missing (reuse existing MinIO; no Compose volume changes).

    Shared by Matter vault put_bytes and Library put_library_bytes so a missing
    bucket does not surface as NoSuchBucket / confusing Postgres wording.
    """
    try:
        client = _client(target, config)
        try:
            client.head_bucket(Bucket=target.bucket)
        except ClientError:
            client.create_bucket(Bucket=target.bucket)
    except EgressDenied:
        raise
    except (BotoCoreError, ClientError, OSError) as exc:
        raise ObjectStoreError(f"could not ensure object-store bucket {target.bucket!r}: {exc}") from exc


def put_library_bytes(
    target: StoreTarget,
    config: dict,
    *,
    org_id: str,
    collection_id: str,
    item_id: str,
    data: bytes,
    mime: str = "text/plain; charset=utf-8",
    filename: str = "body.txt",
    matter_row: ObjectStoreConfig | None = None,
) -> str:
    """Write Library item bytes into the Library store (not Matter vault)."""
    if not is_library_target(target, config, matter_row):
        raise ObjectStoreError("refusing to write Library bytes to a Matter-scoped store target")
    ensure_bucket(target, config)
    key = library_object_key(org_id, collection_id, item_id, filename)
    full = put_bytes(target, config, key, data, mime)
    assert_library_object_key(full, target)
    return full


def is_library_target(target: StoreTarget, config: dict, matter_row: ObjectStoreConfig | None = None) -> bool:
    """True when target differs from the Matter vault bucket+prefix pair."""
    matter = target_from_row(matter_row, config)
    matter_bucket = matter.bucket
    matter_prefix = (matter.prefix or "").rstrip("/")
    lib_prefix = (target.prefix or "").rstrip("/")
    if target.bucket != matter_bucket:
        return True
    return bool(lib_prefix) and lib_prefix != matter_prefix


def assert_library_object_key(object_key: str, target: StoreTarget) -> None:
    """Ensure stored key is under the Library prefix (when set) and org/collection shaped."""
    key = (object_key or "").lstrip("/")
    if not key:
        raise ObjectStoreError("Library object_key is empty")
    prefix = (target.prefix or "").rstrip("/")
    if prefix:
        if key != prefix and not key.startswith(prefix + "/"):
            raise ObjectStoreError(
                f"Library object_key {key!r} is not under library prefix {prefix!r}"
            )
        rest = key[len(prefix) + 1 :] if key.startswith(prefix + "/") else ""
    else:
        rest = key
    parts = [p for p in rest.split("/") if p]
    if len(parts) < 3:
        raise ObjectStoreError(
            "Library object_key must be org_id/collection_id/item-file (not Matter-scoped)"
        )
