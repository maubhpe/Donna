from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from donna_api.audit import audit
from donna_api.db import get_db
from donna_api.deps import Actor, require_role
from donna_api.models import Group, GroupMember, GroupRole, Role, User, UserRole
from donna_api.security import ROLES, hash_password

router = APIRouter(tags=["identity"])


class UserIn(BaseModel):
    email: str
    password: str = Field(min_length=8)
    display_name: str = ""
    roles: list[str] = Field(default_factory=lambda: ["lawyer"])


class RoleIn(BaseModel):
    roles: list[str]


class GroupIn(BaseModel):
    name: str
    description: str = ""
    roles: list[str] = Field(default_factory=list)


class MemberIn(BaseModel):
    user_id: str


def _user_out(db: Session, user: User) -> dict:
    from donna_api.deps import roles_for

    return {
        "id": user.id,
        "email": user.email,
        "display_name": user.display_name,
        "is_active": user.is_active,
        "roles": roles_for(db, user),
    }


@router.get("/users")
def list_users(
    db: Session = Depends(get_db),
    actor: Actor = Depends(require_role("app_admin", "matter_admin")),
) -> dict:
    users = db.query(User).filter(User.org_id == actor.org_id).all()
    return {"users": [_user_out(db, u) for u in users]}


@router.post("/users")
def create_user(
    body: UserIn,
    db: Session = Depends(get_db),
    actor: Actor = Depends(require_role("app_admin")),
) -> dict:
    email = body.email.lower()
    if db.query(User).filter(User.email == email).first():
        raise HTTPException(status_code=409, detail="email already registered")
    bad = [r for r in body.roles if r not in ROLES]
    if bad:
        raise HTTPException(status_code=400, detail=f"unknown roles: {bad}")
    user = User(
        org_id=actor.org_id,
        email=email,
        display_name=body.display_name or email.split("@")[0],
        password_hash=hash_password(body.password),
    )
    db.add(user)
    db.flush()
    role_map = {r.name: r for r in db.query(Role).all()}
    for name in body.roles:
        db.add(UserRole(user_id=user.id, role_id=role_map[name].id))
    audit(db, actor.id, actor.org_id, "user.create", "user", user.id)
    db.commit()
    db.refresh(user)
    return {"user": _user_out(db, user)}


@router.put("/users/{user_id}/roles")
def set_roles(
    user_id: str,
    body: RoleIn,
    db: Session = Depends(get_db),
    actor: Actor = Depends(require_role("app_admin")),
) -> dict:
    user = db.get(User, user_id)
    if user is None or user.org_id != actor.org_id:
        raise HTTPException(status_code=404, detail="user not found")
    bad = [r for r in body.roles if r not in ROLES]
    if bad:
        raise HTTPException(status_code=400, detail=f"unknown roles: {bad}")
    db.query(UserRole).filter(UserRole.user_id == user.id).delete()
    role_map = {r.name: r for r in db.query(Role).all()}
    for name in body.roles:
        db.add(UserRole(user_id=user.id, role_id=role_map[name].id))
    audit(db, actor.id, actor.org_id, "user.roles", "user", user.id)
    db.commit()
    return {"user": _user_out(db, user)}


@router.get("/roles")
def list_roles(actor: Actor = Depends(require_role("viewer"))) -> dict:
    return {"roles": list(ROLES)}


@router.get("/groups")
def list_groups(
    db: Session = Depends(get_db),
    actor: Actor = Depends(require_role("viewer")),
) -> dict:
    groups = db.query(Group).filter(Group.org_id == actor.org_id).all()
    out = []
    for g in groups:
        members = [m.user_id for m in db.query(GroupMember).filter(GroupMember.group_id == g.id)]
        role_ids = [r.role_id for r in db.query(GroupRole).filter(GroupRole.group_id == g.id)]
        names = [r.name for r in db.query(Role).filter(Role.id.in_(role_ids))] if role_ids else []
        out.append({"id": g.id, "name": g.name, "description": g.description, "members": members, "roles": names})
    return {"groups": out}


@router.post("/groups")
def create_group(
    body: GroupIn,
    db: Session = Depends(get_db),
    actor: Actor = Depends(require_role("app_admin", "matter_admin")),
) -> dict:
    g = Group(org_id=actor.org_id, name=body.name, description=body.description)
    db.add(g)
    db.flush()
    role_map = {r.name: r for r in db.query(Role).all()}
    for name in body.roles:
        if name in role_map:
            db.add(GroupRole(group_id=g.id, role_id=role_map[name].id))
    audit(db, actor.id, actor.org_id, "group.create", "group", g.id)
    db.commit()
    return {"group": {"id": g.id, "name": g.name, "description": g.description}}


@router.post("/groups/{group_id}/members")
def add_member(
    group_id: str,
    body: MemberIn,
    db: Session = Depends(get_db),
    actor: Actor = Depends(require_role("app_admin", "matter_admin")),
) -> dict:
    g = db.get(Group, group_id)
    if g is None or g.org_id != actor.org_id:
        raise HTTPException(status_code=404, detail="group not found")
    if db.get(User, body.user_id) is None:
        raise HTTPException(status_code=404, detail="user not found")
    if db.get(GroupMember, (group_id, body.user_id)) is None:
        db.add(GroupMember(group_id=group_id, user_id=body.user_id))
        db.commit()
    return {"ok": True}


@router.delete("/groups/{group_id}/members/{user_id}")
def remove_member(
    group_id: str,
    user_id: str,
    db: Session = Depends(get_db),
    actor: Actor = Depends(require_role("app_admin", "matter_admin")),
) -> dict:
    db.query(GroupMember).filter(GroupMember.group_id == group_id, GroupMember.user_id == user_id).delete()
    db.commit()
    return {"ok": True}
