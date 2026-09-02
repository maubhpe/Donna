from __future__ import annotations

from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from donna_api.audit import audit
from donna_api.db import get_db
from donna_api.deps import Actor, get_actor, settings_dep, roles_for
from donna_api.models import ApiToken, Org, Role, Session as Sess, User, UserRole
from donna_api.security import (
    cookie_name,
    csrf_cookie_name,
    hash_password,
    hash_token,
    new_token,
    session_expiry,
    verify_password,
)

router = APIRouter(prefix="/auth", tags=["auth"])


class RegisterIn(BaseModel):
    email: str
    password: str = Field(min_length=8)
    display_name: str = ""


class LoginIn(BaseModel):
    email: str
    password: str


class TokenIn(BaseModel):
    email: str
    password: str
    label: str = "api"


def _set_session_cookies(resp: Response, config: dict, raw: str, csrf: str) -> None:
    auth = config.get("auth") or {}
    hours = int(auth.get("session_hours") or 12)
    secure = bool(auth.get("cookie_secure"))
    resp.set_cookie(
        cookie_name(config),
        raw,
        httponly=True,
        samesite=str(auth.get("cookie_samesite") or "lax"),
        secure=secure,
        max_age=hours * 3600,
        path="/",
    )
    resp.set_cookie(
        csrf_cookie_name(config),
        csrf,
        httponly=False,
        samesite=str(auth.get("cookie_samesite") or "lax"),
        secure=secure,
        max_age=hours * 3600,
        path="/",
    )


def _user_payload(db: Session, user: User) -> dict:
    return {
        "id": user.id,
        "email": user.email,
        "display_name": user.display_name,
        "org_id": user.org_id,
        "roles": roles_for(db, user),
    }


@router.post("/register")
def register(
    body: RegisterIn,
    response: Response,
    db: Session = Depends(get_db),
    config: dict = Depends(settings_dep),
) -> dict:
    email = body.email.lower()
    if db.query(User).filter(User.email == email).first():
        raise HTTPException(status_code=409, detail="email already registered")
    org = db.query(Org).first()
    if org is None:
        org = Org(name="Donna")
        db.add(org)
        db.flush()
    user = User(
        org_id=org.id,
        email=email,
        display_name=body.display_name or email.split("@")[0],
        password_hash=hash_password(body.password),
    )
    db.add(user)
    db.flush()
    role_name = "app_admin" if db.query(User).count() == 1 else "lawyer"
    role = db.query(Role).filter(Role.name == role_name).first()
    if role:
        db.add(UserRole(user_id=user.id, role_id=role.id))
    raw = new_token()
    csrf = new_token(16)
    db.add(
        Sess(
            user_id=user.id,
            token_hash=hash_token(raw),
            csrf_token=csrf,
            expires_at=session_expiry(config),
        )
    )
    audit(db, user.id, org.id, "auth.register", "user", user.id)
    db.commit()
    _set_session_cookies(response, config, raw, csrf)
    return {"user": _user_payload(db, user), "csrf": csrf}


@router.post("/login")
def login(
    body: LoginIn,
    response: Response,
    db: Session = Depends(get_db),
    config: dict = Depends(settings_dep),
) -> dict:
    user = db.query(User).filter(User.email == body.email.lower()).first()
    if user is None or not verify_password(body.password, user.password_hash):
        raise HTTPException(status_code=401, detail="invalid credentials")
    if not user.is_active:
        raise HTTPException(status_code=403, detail="account disabled")
    raw = new_token()
    csrf = new_token(16)
    db.add(
        Sess(
            user_id=user.id,
            token_hash=hash_token(raw),
            csrf_token=csrf,
            expires_at=session_expiry(config),
        )
    )
    audit(db, user.id, user.org_id, "auth.login", "user", user.id)
    db.commit()
    _set_session_cookies(response, config, raw, csrf)
    return {"user": _user_payload(db, user), "csrf": csrf}


@router.post("/logout")
def logout(
    response: Response,
    actor: Actor = Depends(get_actor),
    db: Session = Depends(get_db),
    config: dict = Depends(settings_dep),
) -> dict:
    db.query(Sess).filter(Sess.user_id == actor.id).delete()
    db.commit()
    response.delete_cookie(cookie_name(config), path="/")
    response.delete_cookie(csrf_cookie_name(config), path="/")
    return {"ok": True}


@router.get("/me")
def me(actor: Actor = Depends(get_actor), db: Session = Depends(get_db)) -> dict:
    return {"user": _user_payload(db, actor.user)}


@router.post("/token")
def bearer_token(
    body: TokenIn,
    db: Session = Depends(get_db),
) -> dict:
    """Documented bearer token for API clients. Send as Authorization: Bearer."""
    user = db.query(User).filter(User.email == body.email.lower()).first()
    if user is None or not verify_password(body.password, user.password_hash):
        raise HTTPException(status_code=401, detail="invalid credentials")
    raw = new_token()
    db.add(ApiToken(user_id=user.id, token_hash=hash_token(raw), label=body.label))
    audit(db, user.id, user.org_id, "auth.token", "api_token")
    db.commit()
    return {
        "token": raw,
        "token_type": "bearer",
        "hint": "Send Authorization: Bearer <token>. CSRF is not required for bearer.",
    }


class MePatchIn(BaseModel):
    display_name: str = Field(min_length=1, max_length=200)


class PasswordChangeIn(BaseModel):
    current_password: str
    new_password: str = Field(min_length=8)


@router.patch("/me")
def patch_me(
    body: MePatchIn,
    actor: Actor = Depends(get_actor),
    db: Session = Depends(get_db),
) -> dict:
    """Update the signed-in user's display name (local account profile)."""
    name = body.display_name.strip()
    if not name:
        raise HTTPException(status_code=400, detail="display_name required")
    actor.user.display_name = name
    audit(db, actor.id, actor.org_id, "auth.me_patch", "user", actor.id)
    db.commit()
    db.refresh(actor.user)
    return {"user": _user_payload(db, actor.user)}


@router.post("/password")
def change_password(
    body: PasswordChangeIn,
    request: Request,
    actor: Actor = Depends(get_actor),
    db: Session = Depends(get_db),
    config: dict = Depends(settings_dep),
) -> dict:
    """Change local password. Requires current password. No IdP/OIDC."""
    user = actor.user
    if not user.password_hash:
        raise HTTPException(
            status_code=400,
            detail="local password change unavailable for this account",
        )
    if not verify_password(body.current_password, user.password_hash):
        raise HTTPException(status_code=401, detail="current password incorrect")
    if body.current_password == body.new_password:
        raise HTTPException(status_code=400, detail="new password must differ from current")
    if len(body.new_password) < 8:
        raise HTTPException(status_code=400, detail="new password must be at least 8 characters")
    user.password_hash = hash_password(body.new_password)
    # Keep the current browser session; revoke other sessions for this user.
    keep_hash = None
    raw = request.cookies.get(cookie_name(config))
    if raw:
        keep_hash = hash_token(raw)
    q = db.query(Sess).filter(Sess.user_id == user.id)
    if keep_hash:
        q = q.filter(Sess.token_hash != keep_hash)
    q.delete(synchronize_session=False)
    audit(db, actor.id, actor.org_id, "auth.password_change", "user", actor.id)
    db.commit()
    return {"ok": True}


@router.get("/oidc")
def oidc_hook(config: dict = Depends(settings_dep)) -> dict:
    """OIDC/IdP stay disabled — local password auth only (fail closed)."""
    _ = config  # reserved for a future allowlisted IdP; not wired here
    return {
        "enabled": False,
        "issuer": "",
        "status": "disabled",
        "detail": "local password auth only; OIDC/IdP not enabled",
    }
