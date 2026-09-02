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
    try:
        client = _client(target, config)
        full = f"{target.prefix.rstrip('/')}/{key}" if target.prefix else key
        client.put_object(Bucket=target.bucket, Key=full, Body=data, ContentType=mime)
        return full
    except EgressDenied:
        raise
    except (BotoCoreError, ClientError, OSError) as exc:
        raise ObjectStoreError(
            f"object store unavailable at configured endpoint; file bytes were not stored in Postgres ({exc})"
        ) from exc


def get_bytes(target: StoreTarget, config: dict, object_key: str) -> bytes:
    try:
        client = _client(target, config)
        return client.get_object(Bucket=target.bucket, Key=object_key)["Body"].read()
    except EgressDenied:
        raise
    except (BotoCoreError, ClientError, OSError) as exc:
        raise ObjectStoreError(f"object store read failed; bytes are not in Postgres ({exc})") from exc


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
