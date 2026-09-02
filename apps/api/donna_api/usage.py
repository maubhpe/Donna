"""Local Postgres usage-event writes and admin aggregates for Command Center (no egress analytics)."""

from __future__ import annotations

import csv
import io
from datetime import datetime, timedelta, timezone
from typing import Any

from fastapi import HTTPException
from sqlalchemy import func, or_
from sqlalchemy.orm import Query, Session

from donna_api.models import File, GroupMember, Matter, UsageEvent, User

WINDOW_DAYS = {"week": 7, "month": 30, "quarter": 90}


def estimate_tokens(*parts: str) -> int:
    """Fail-soft token estimate when the provider omits usage (approx chars/4)."""
    total = sum(len(p or "") for p in parts)
    return max(0, total // 4)


def resolve_group_id(db: Session, user_id: str) -> str | None:
    row = db.query(GroupMember).filter(GroupMember.user_id == user_id).first()
    return row.group_id if row else None


def record_usage(
    db: Session,
    *,
    org_id: str,
    user_id: str,
    model_name: str,
    event_type: str,
    prompt_tokens: int = 0,
    completion_tokens: int = 0,
    group_id: str | None = None,
    business_unit_id: str | None = None,
    matter_id: str | None = None,
    conversation_id: str | None = None,
    agent_run_id: str | None = None,
    tokens_estimated: bool = True,
) -> UsageEvent:
    """Insert a UsageEvent; caller commits/flushes with their session pattern."""
    row = UsageEvent(
        org_id=org_id,
        user_id=user_id,
        group_id=group_id,
        business_unit_id=business_unit_id,
        matter_id=matter_id,
        conversation_id=conversation_id,
        agent_run_id=agent_run_id,
        model_name=(model_name or "")[:200],
        prompt_tokens=int(prompt_tokens or 0),
        completion_tokens=int(completion_tokens or 0),
        event_type=(event_type or "chat.turn")[:64],
        tokens_estimated=bool(tokens_estimated),
    )
    db.add(row)
    return row


def window_since(window: str, *, now: datetime | None = None) -> tuple[str, datetime]:
    """Resolve relative window name to (normalized_window, since_utc)."""
    key = (window or "week").strip().lower()
    if key not in WINDOW_DAYS:
        raise HTTPException(status_code=400, detail="window must be week, month, or quarter")
    now_utc = now or datetime.now(timezone.utc)
    if now_utc.tzinfo is None:
        now_utc = now_utc.replace(tzinfo=timezone.utc)
    since = now_utc - timedelta(days=WINDOW_DAYS[key])
    return key, since


def usage_base_query(
    db: Session,
    *,
    org_id: str,
    since: datetime,
    user_id: str | None = None,
    group_id: str | None = None,
    business_unit_id: str | None = None,
    model_name: str | None = None,
) -> Query:
    """Org-scoped UsageEvent query with optional filters and created_at >= since."""
    q = db.query(UsageEvent).filter(
        UsageEvent.org_id == org_id,
        UsageEvent.created_at >= since,
    )
    if user_id:
        q = q.filter(UsageEvent.user_id == user_id)
    if group_id:
        q = q.filter(UsageEvent.group_id == group_id)
    if business_unit_id:
        q = q.filter(UsageEvent.business_unit_id == business_unit_id)
    if model_name:
        q = q.filter(UsageEvent.model_name == model_name)
    return q


def _token_sums() -> tuple[Any, Any, Any]:
    return (
        func.count(UsageEvent.id),
        func.coalesce(func.sum(UsageEvent.prompt_tokens), 0),
        func.coalesce(func.sum(UsageEvent.completion_tokens), 0),
    )


def usage_summary(
    db: Session,
    *,
    org_id: str,
    window: str = "week",
    user_id: str | None = None,
    group_id: str | None = None,
    business_unit_id: str | None = None,
    model_name: str | None = None,
) -> dict:
    win, since = window_since(window)
    base = usage_base_query(
        db,
        org_id=org_id,
        since=since,
        user_id=user_id,
        group_id=group_id,
        business_unit_id=business_unit_id,
        model_name=model_name,
    )
    events, prompt_tokens, completion_tokens = _token_sums()
    row = base.with_entities(
        events.label("events"),
        prompt_tokens.label("prompt_tokens"),
        completion_tokens.label("completion_tokens"),
        func.count(func.distinct(UsageEvent.user_id)).label("unique_users"),
        func.count(func.distinct(UsageEvent.model_name)).label("unique_models"),
    ).one()
    return {
        "window": win,
        "since": since.isoformat(),
        "events": int(row.events or 0),
        "prompt_tokens": int(row.prompt_tokens or 0),
        "completion_tokens": int(row.completion_tokens or 0),
        "unique_users": int(row.unique_users or 0),
        "unique_models": int(row.unique_models or 0),
    }


def _group_rows(
    db: Session,
    *,
    org_id: str,
    window: str,
    dimension,
    key_name: str,
    user_id: str | None = None,
    group_id: str | None = None,
    business_unit_id: str | None = None,
    model_name: str | None = None,
    limit: int = 100,
) -> dict:
    win, since = window_since(window)
    events, prompt_tokens, completion_tokens = _token_sums()
    total_tokens = func.coalesce(func.sum(UsageEvent.prompt_tokens + UsageEvent.completion_tokens), 0)
    q = usage_base_query(
        db,
        org_id=org_id,
        since=since,
        user_id=user_id,
        group_id=group_id,
        business_unit_id=business_unit_id,
        model_name=model_name,
    ).with_entities(
        dimension.label(key_name),
        events.label("events"),
        prompt_tokens.label("prompt_tokens"),
        completion_tokens.label("completion_tokens"),
    ).group_by(dimension).order_by(total_tokens.desc()).limit(limit)
    items = [
        {
            key_name: getattr(r, key_name),
            "events": int(r.events or 0),
            "prompt_tokens": int(r.prompt_tokens or 0),
            "completion_tokens": int(r.completion_tokens or 0),
        }
        for r in q.all()
    ]
    return {"window": win, "since": since.isoformat(), "items": items}


def usage_by_user(
    db: Session,
    *,
    org_id: str,
    window: str = "week",
    user_id: str | None = None,
    group_id: str | None = None,
    business_unit_id: str | None = None,
    model_name: str | None = None,
    limit: int = 25,
) -> dict:
    """Top users by total tokens; display_name for admin UI (no email)."""
    win, since = window_since(window)
    events, prompt_tokens, completion_tokens = _token_sums()
    total_tokens = func.coalesce(
        func.sum(UsageEvent.prompt_tokens + UsageEvent.completion_tokens), 0
    )
    q = (
        usage_base_query(
            db,
            org_id=org_id,
            since=since,
            user_id=user_id,
            group_id=group_id,
            business_unit_id=business_unit_id,
            model_name=model_name,
        )
        .outerjoin(User, User.id == UsageEvent.user_id)
        .with_entities(
            UsageEvent.user_id.label("user_id"),
            User.display_name.label("display_name"),
            events.label("events"),
            prompt_tokens.label("prompt_tokens"),
            completion_tokens.label("completion_tokens"),
            total_tokens.label("total_tokens"),
        )
        .group_by(UsageEvent.user_id, User.display_name)
        .order_by(total_tokens.desc())
        .limit(limit)
    )
    items = [
        {
            "user_id": r.user_id,
            "display_name": r.display_name or "",
            "events": int(r.events or 0),
            "prompt_tokens": int(r.prompt_tokens or 0),
            "completion_tokens": int(r.completion_tokens or 0),
            "total_tokens": int(r.total_tokens or 0),
        }
        for r in q.all()
    ]
    return {"window": win, "since": since.isoformat(), "items": items}


def usage_active_users(
    db: Session,
    *,
    org_id: str,
    window: str = "week",
    user_id: str | None = None,
    group_id: str | None = None,
    business_unit_id: str | None = None,
    model_name: str | None = None,
) -> dict:
    """Daily distinct active users for Command Center history (local Postgres)."""
    win, since = window_since(window)
    day = func.date_trunc("day", UsageEvent.created_at)
    q = (
        usage_base_query(
            db,
            org_id=org_id,
            since=since,
            user_id=user_id,
            group_id=group_id,
            business_unit_id=business_unit_id,
            model_name=model_name,
        )
        .with_entities(
            day.label("day"),
            func.count(func.distinct(UsageEvent.user_id)).label("active_users"),
            func.count(UsageEvent.id).label("events"),
        )
        .group_by(day)
        .order_by(day.asc())
    )
    series = []
    for r in q.all():
        t = r.day
        if isinstance(t, datetime):
            if t.tzinfo is None:
                t = t.replace(tzinfo=timezone.utc)
            iso = t.astimezone(timezone.utc).date().isoformat()
        else:
            iso = str(t)[:10]
        series.append(
            {
                "day": iso,
                "active_users": int(r.active_users or 0),
                "events": int(r.events or 0),
            }
        )
    return {"window": win, "since": since.isoformat(), "series": series}


def usage_by_group(db: Session, **kwargs) -> dict:
    return _group_rows(db, dimension=UsageEvent.group_id, key_name="group_id", **kwargs)


def usage_by_model(db: Session, **kwargs) -> dict:
    return _group_rows(db, dimension=UsageEvent.model_name, key_name="model_name", **kwargs)


def usage_by_business_unit(db: Session, **kwargs) -> dict:
    return _group_rows(
        db, dimension=UsageEvent.business_unit_id, key_name="business_unit_id", **kwargs
    )


_RESOLVED_STATUSES = frozenset({"closed", "resolved", "done", "archived"})


def usage_matter_overview(
    db: Session,
    *,
    org_id: str,
    window: str = "week",
    user_id: str | None = None,
    group_id: str | None = None,
    business_unit_id: str | None = None,
    model_name: str | None = None,
) -> dict:
    """Matters managed/resolved in window + file totals (local Postgres, admin ids/titles only)."""
    win, since = window_since(window)
    # Managed = matters created or updated in the window (org-scoped).
    managed_q = db.query(Matter).filter(
        Matter.org_id == org_id,
        or_(Matter.created_at >= since, Matter.updated_at >= since),
    )
    managed = managed_q.count()
    open_count = (
        db.query(Matter)
        .filter(Matter.org_id == org_id, Matter.status == "open")
        .count()
    )
    resolved = (
        db.query(Matter)
        .filter(
            Matter.org_id == org_id,
            Matter.status.in_(sorted(_RESOLVED_STATUSES)),
            Matter.updated_at >= since,
        )
        .count()
    )
    # Usage-touched matters in window (respect optional usage filters).
    touched_base = usage_base_query(
        db,
        org_id=org_id,
        since=since,
        user_id=user_id,
        group_id=group_id,
        business_unit_id=business_unit_id,
        model_name=model_name,
    ).filter(UsageEvent.matter_id.isnot(None))
    touched = int(
        touched_base.with_entities(func.count(func.distinct(UsageEvent.matter_id))).scalar() or 0
    )
    files_total = (
        db.query(File)
        .filter(File.org_id == org_id, File.deleted_at.is_(None))
        .count()
    )
    return {
        "window": win,
        "since": since.isoformat(),
        "matters_managed": int(managed or 0),
        "matters_open": int(open_count or 0),
        "matters_resolved": int(resolved or 0),
        "matters_with_usage": touched,
        "files_total": int(files_total or 0),
    }


def usage_files_per_matter(
    db: Session,
    *,
    org_id: str,
    window: str = "week",
    user_id: str | None = None,
    group_id: str | None = None,
    business_unit_id: str | None = None,
    model_name: str | None = None,
    limit: int = 25,
) -> dict:
    """Top matters by non-deleted file count (title + id; no file contents)."""
    win, since = window_since(window)
    # window unused for file inventory (current stock); still returned for UI consistency
    _ = user_id, group_id, business_unit_id, model_name
    file_count = func.count(File.id)
    q = (
        db.query(
            Matter.id.label("matter_id"),
            Matter.title.label("title"),
            Matter.status.label("status"),
            file_count.label("file_count"),
        )
        .outerjoin(
            File,
            (File.matter_id == Matter.id)
            & (File.org_id == org_id)
            & (File.deleted_at.is_(None)),
        )
        .filter(Matter.org_id == org_id)
        .group_by(Matter.id, Matter.title, Matter.status)
        .order_by(file_count.desc(), Matter.title.asc())
        .limit(limit)
    )
    items = [
        {
            "matter_id": r.matter_id,
            "title": r.title or "",
            "status": r.status or "",
            "file_count": int(r.file_count or 0),
        }
        for r in q.all()
    ]
    return {"window": win, "since": since.isoformat(), "items": items}


def usage_by_matter(
    db: Session,
    *,
    org_id: str,
    window: str = "week",
    user_id: str | None = None,
    group_id: str | None = None,
    business_unit_id: str | None = None,
    model_name: str | None = None,
    limit: int = 25,
) -> dict:
    """Token usage by matter_id with title join (admin-needed ids only)."""
    win, since = window_since(window)
    events, prompt_tokens, completion_tokens = _token_sums()
    total_tokens = func.coalesce(
        func.sum(UsageEvent.prompt_tokens + UsageEvent.completion_tokens), 0
    )
    q = (
        usage_base_query(
            db,
            org_id=org_id,
            since=since,
            user_id=user_id,
            group_id=group_id,
            business_unit_id=business_unit_id,
            model_name=model_name,
        )
        .filter(UsageEvent.matter_id.isnot(None))
        .outerjoin(Matter, Matter.id == UsageEvent.matter_id)
        .with_entities(
            UsageEvent.matter_id.label("matter_id"),
            Matter.title.label("title"),
            events.label("events"),
            prompt_tokens.label("prompt_tokens"),
            completion_tokens.label("completion_tokens"),
            total_tokens.label("total_tokens"),
        )
        .group_by(UsageEvent.matter_id, Matter.title)
        .order_by(total_tokens.desc())
        .limit(limit)
    )
    items = [
        {
            "matter_id": r.matter_id,
            "title": r.title or "",
            "events": int(r.events or 0),
            "prompt_tokens": int(r.prompt_tokens or 0),
            "completion_tokens": int(r.completion_tokens or 0),
            "total_tokens": int(r.total_tokens or 0),
        }
        for r in q.all()
    ]
    return {"window": win, "since": since.isoformat(), "items": items}


_EXPORT_DATASETS = frozenset({"summary", "by-user", "by-matter", "active-users", "files-per-matter"})


def usage_export_csv(
    db: Session,
    *,
    org_id: str,
    dataset: str = "by-user",
    window: str = "week",
    user_id: str | None = None,
    group_id: str | None = None,
    business_unit_id: str | None = None,
    model_name: str | None = None,
) -> tuple[str, str]:
    """Build a local CSV (filename, body) for Command Center export. No egress."""
    key = (dataset or "by-user").strip().lower()
    if key not in _EXPORT_DATASETS:
        raise HTTPException(
            status_code=400,
            detail="dataset must be summary, by-user, by-matter, active-users, or files-per-matter",
        )
    filters = dict(
        org_id=org_id,
        window=window,
        user_id=user_id,
        group_id=group_id,
        business_unit_id=business_unit_id,
        model_name=model_name,
    )
    buf = io.StringIO()
    writer = csv.writer(buf)
    win, since = window_since(window)
    if key == "summary":
        row = usage_summary(db, **filters)
        writer.writerow(
            [
                "window",
                "since",
                "events",
                "prompt_tokens",
                "completion_tokens",
                "unique_users",
                "unique_models",
            ]
        )
        writer.writerow(
            [
                row.get("window", win),
                row.get("since", since.isoformat()),
                row.get("events", 0),
                row.get("prompt_tokens", 0),
                row.get("completion_tokens", 0),
                row.get("unique_users", 0),
                row.get("unique_models", 0),
            ]
        )
    elif key == "by-user":
        data = usage_by_user(db, **filters)
        writer.writerow(
            [
                "user_id",
                "display_name",
                "events",
                "prompt_tokens",
                "completion_tokens",
                "total_tokens",
            ]
        )
        for item in data.get("items") or []:
            writer.writerow(
                [
                    item.get("user_id") or "",
                    item.get("display_name") or "",
                    item.get("events", 0),
                    item.get("prompt_tokens", 0),
                    item.get("completion_tokens", 0),
                    item.get("total_tokens", 0),
                ]
            )
    elif key == "by-matter":
        data = usage_by_matter(db, **filters)
        writer.writerow(
            ["matter_id", "title", "events", "prompt_tokens", "completion_tokens", "total_tokens"]
        )
        for item in data.get("items") or []:
            writer.writerow(
                [
                    item.get("matter_id") or "",
                    item.get("title") or "",
                    item.get("events", 0),
                    item.get("prompt_tokens", 0),
                    item.get("completion_tokens", 0),
                    item.get("total_tokens", 0),
                ]
            )
    elif key == "active-users":
        data = usage_active_users(db, **filters)
        writer.writerow(["day", "active_users", "events"])
        for item in data.get("series") or []:
            writer.writerow(
                [item.get("day") or "", item.get("active_users", 0), item.get("events", 0)]
            )
    else:  # files-per-matter
        data = usage_files_per_matter(db, **filters)
        writer.writerow(["matter_id", "title", "status", "file_count"])
        for item in data.get("items") or []:
            writer.writerow(
                [
                    item.get("matter_id") or "",
                    item.get("title") or "",
                    item.get("status") or "",
                    item.get("file_count", 0),
                ]
            )
    filename = f"donna-usage-{key}-{win}.csv"
    return filename, buf.getvalue()
