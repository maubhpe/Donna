"""Local Postgres usage-event writes for Command Center (no egress analytics)."""

from __future__ import annotations

from sqlalchemy.orm import Session

from donna_api.models import GroupMember, UsageEvent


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
