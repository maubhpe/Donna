"""N2 User Inherit — firm→user copy + firm mutations app_admin-only."""

from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest
from fastapi import HTTPException

from donna_api.routers.skills import (
    _can_edit,
    _can_mutate_firm,
    _scope_of,
    _user_slug_from_firm,
)


def _actor(roles: list[str], uid: str = "u1") -> SimpleNamespace:
    return SimpleNamespace(
        id=uid,
        org_id="o1",
        roles=roles,
        has=lambda role, _roles=roles: __import__(
            "donna_api.security", fromlist=["has_at_least"]
        ).has_at_least(_roles, role),
    )


def test_firm_edit_requires_app_admin():
    firm = SimpleNamespace(builtin=False, scope="firm", owner_user_id=None)
    lawyer = _actor(["lawyer"])
    admin = _actor(["app_admin"])
    assert _can_edit(firm, lawyer) is False
    assert _can_edit(firm, admin) is True
    assert _can_mutate_firm(lawyer) is False
    assert _can_mutate_firm(admin) is True


def test_user_edit_still_owner_lawyer():
    owned = SimpleNamespace(builtin=False, scope="user", owner_user_id="u1")
    other = SimpleNamespace(builtin=False, scope="user", owner_user_id="u2")
    lawyer = _actor(["lawyer"], uid="u1")
    assert _can_edit(owned, lawyer) is True
    assert _can_edit(other, lawyer) is False


def test_user_slug_strips_firm_prefix():
    db = MagicMock()
    db.query.return_value.filter.return_value.first.return_value = None
    assert _user_slug_from_firm("firm-tax-basics", db) == "tax_basics"
    assert _user_slug_from_firm("firm_gst_basics", db) == "gst_basics"


def test_user_slug_collision_suffix():
    db = MagicMock()
    # First candidate taken, second free.
    existing = SimpleNamespace(slug="tax_basics")

    def _first():
        call = db.query.return_value.filter.return_value.first
        # track calls via side_effect list
        return None

    calls = {"n": 0}

    def first_side():
        calls["n"] += 1
        if calls["n"] == 1:
            return existing
        return None

    db.query.return_value.filter.return_value.first.side_effect = first_side
    assert _user_slug_from_firm("firm-tax-basics", db) == "tax_basics_2"


def test_user_slug_preferred_and_invalid():
    db = MagicMock()
    db.query.return_value.filter.return_value.first.return_value = None
    assert _user_slug_from_firm("firm-tax-basics", db, preferred="My Copy") == "my_copy"
    with pytest.raises(HTTPException) as ei:
        _user_slug_from_firm("firm-x", db, preferred="!!!")
    assert ei.value.status_code == 400


def test_scope_of_unchanged():
    assert _scope_of(SimpleNamespace(builtin=False, scope="firm")) == "firm"
