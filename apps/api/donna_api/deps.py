from __future__ import annotations

import hmac
from datetime import datetime, timezone

from fastapi import Depends, Header, HTTPException, Request
from sqlalchemy.orm import Session

from donna_api.db import get_db
from donna_api.models import ApiToken, Role, Session as Sess, User, UserRole
from donna_api.runtime import cfg
from donna_api.security import cookie_name, hash_token, has_at_least

SAFE_METHODS = {"GET", "HEAD", "OPTIONS"}


class Actor:
    def __init__(self, user: User, roles: list[str], csrf_ok: bool):
        self.user = user
        self.roles = roles
        self.csrf_ok = csrf_ok

    @property
    def id(self) -> str:
        return self.user.id

    @property
    def org_id(self) -> str:
        return self.user.org_id

    def has(self, role: str) -> bool:
        return has_at_least(self.roles, role)


def settings_dep() -> dict:
    return cfg()


def roles_for(db: Session, user: User) -> list[str]:
    rows = (
        db.query(Role.name)
        .join(UserRole, UserRole.role_id == Role.id)
        .filter(UserRole.user_id == user.id)
        .all()
    )
    return [r[0] for r in rows]


def get_actor(
    request: Request,
    db: Session = Depends(get_db),
    config: dict = Depends(settings_dep),
    authorization: str | None = Header(default=None),
    x_csrf_token: str | None = Header(default=None),
) -> Actor:
    user = None
    csrf_ok = False
    if authorization and authorization.lower().startswith("bearer "):
        raw = authorization.split(" ", 1)[1].strip()
        tok = db.query(ApiToken).filter(ApiToken.token_hash == hash_token(raw)).first()
        if tok:
            user = db.get(User, tok.user_id)
            csrf_ok = True
    if user is None:
        cookie = request.cookies.get(cookie_name(config))
        if cookie:
            sess = db.query(Sess).filter(Sess.token_hash == hash_token(cookie)).first()
            if sess:
                exp = sess.expires_at
                if exp.tzinfo is None:
                    exp = exp.replace(tzinfo=timezone.utc)
                if exp > datetime.now(timezone.utc):
                    user = db.get(User, sess.user_id)
                    if request.method in SAFE_METHODS:
                        csrf_ok = True
                    else:
                        csrf_ok = bool(x_csrf_token and hmac.compare_digest(x_csrf_token, sess.csrf_token))
    if user is None or not user.is_active:
        raise HTTPException(status_code=401, detail="authentication required")
    if not csrf_ok:
        raise HTTPException(status_code=403, detail="CSRF token missing or invalid")
    return Actor(user, roles_for(db, user), csrf_ok)


def require_role(*needed: str):
    def _inner(actor: Actor = Depends(get_actor)) -> Actor:
        if any(has_at_least(actor.roles, n) for n in needed):
            return actor
        raise HTTPException(status_code=403, detail="insufficient role")

    return _inner
