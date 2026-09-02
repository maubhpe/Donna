from __future__ import annotations

import hashlib
import hmac
import os
import secrets
from datetime import datetime, timedelta, timezone

import bcrypt

from donna_api.runtime import data_dir

ROLES = ("app_admin", "matter_admin", "lawyer", "reviewer", "viewer")
ROLE_RANK = {"viewer": 1, "reviewer": 2, "lawyer": 3, "matter_admin": 4, "app_admin": 5}


def hash_password(password: str) -> str:
    raw = password.encode("utf-8")[:72]
    return bcrypt.hashpw(raw, bcrypt.gensalt()).decode("utf-8")


def verify_password(password: str, hashed: str) -> bool:
    if not hashed:
        return False
    try:
        return bcrypt.checkpw(password.encode("utf-8")[:72], hashed.encode("utf-8"))
    except Exception:
        return False


def hash_token(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def new_token(nbytes: int = 32) -> str:
    return secrets.token_urlsafe(nbytes)


def _secret_bytes(config: dict) -> bytes:
    auth = config.get("auth") or {}
    configured = str(auth.get("session_secret") or "").strip()
    if configured:
        return hashlib.sha256(configured.encode("utf-8")).digest()
    path = data_dir(config) / "session.key"
    if path.is_file():
        return path.read_bytes()
    key = secrets.token_bytes(32)
    path.write_bytes(key)
    try:
        os.chmod(path, 0o600)
    except OSError:
        pass
    return key


def encrypt_secret(plaintext: str, config: dict) -> str:
    if not plaintext:
        return ""
    key = _secret_bytes(config)
    stream = hashlib.sha256(key + b"enc").digest()
    raw = plaintext.encode("utf-8")
    out = bytes(b ^ stream[i % len(stream)] for i, b in enumerate(raw))
    return hmac.new(key, raw, hashlib.sha256).hexdigest()[:16] + out.hex()


def decrypt_secret(blob: str, config: dict) -> str:
    if not blob:
        return ""
    key = _secret_bytes(config)
    raw = bytes.fromhex(blob[16:])
    stream = hashlib.sha256(key + b"enc").digest()
    return bytes(b ^ stream[i % len(stream)] for i, b in enumerate(raw)).decode("utf-8")


def session_expiry(config: dict) -> datetime:
    hours = int((config.get("auth") or {}).get("session_hours") or 12)
    return datetime.now(timezone.utc) + timedelta(hours=hours)


def highest_role(names: list[str]) -> str:
    best = "viewer"
    for n in names:
        if ROLE_RANK.get(n, 0) > ROLE_RANK.get(best, 0):
            best = n
    return best


def has_at_least(names: list[str], needed: str) -> bool:
    return ROLE_RANK.get(highest_role(names), 0) >= ROLE_RANK[needed]


def cookie_name(config: dict) -> str:
    return str((config.get("auth") or {}).get("cookie_name") or "donna_session")


def csrf_cookie_name(config: dict) -> str:
    return cookie_name(config) + "_csrf"
