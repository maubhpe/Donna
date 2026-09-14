"""TC2: Admin-enableable egress tools (default Off; bash forever forbidden)."""

from __future__ import annotations

import json
import sys
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT.parent.parent / "packages" / "harness"))
sys.path.insert(0, str(ROOT.parent.parent / "packages" / "connectors"))
sys.path.insert(0, str(ROOT.parent.parent / "packages" / "shared-py"))

from donna_api.models import Base, Connector, Org, Skill  # noqa: E402
from donna_api.sandbox import Sandbox  # noqa: E402
from donna_harness.loop import closed_tool_schemas, closed_tools_catalog  # noqa: E402
from donna_harness.policy import (  # noqa: E402
    ADMIN_GATED_TOOLS,
    CLOSED_TOOLS,
    FOREVER_FORBIDDEN_TOOLS,
    ToolDenied,
    assert_closed_tool,
)


def test_forbidden_is_bash_only() -> None:
    assert FOREVER_FORBIDDEN_TOOLS == {"bash", "bash_sandbox"}
    assert "web_search" not in FOREVER_FORBIDDEN_TOOLS
    assert "web_search" in ADMIN_GATED_TOOLS
    assert "fetch_url" in ADMIN_GATED_TOOLS
    assert "graph" in ADMIN_GATED_TOOLS
    assert "mcp" in ADMIN_GATED_TOOLS
    assert "http" in ADMIN_GATED_TOOLS


def test_off_denies_egress_tools() -> None:
    for name in ("web_search", "fetch_url", "http_fetch", "graph", "mcp", "http"):
        with pytest.raises(ToolDenied) as ei:
            assert_closed_tool(name, set())
        assert "off" in str(ei.value).lower() or "Admin" in str(ei.value)


def test_bash_denied_even_if_skill_enabled() -> None:
    for name in ("bash", "bash_sandbox"):
        with pytest.raises(ToolDenied) as ei:
            assert_closed_tool(name, {"bash", "bash_sandbox", "web_search"})
        assert "forever" in str(ei.value).lower() or "bash" in str(ei.value).lower()


def test_on_skill_allows_policy_path() -> None:
    assert assert_closed_tool("web_search", {"web_search"}) == "web_search"
    assert assert_closed_tool("http_fetch", {"fetch_url"}) == "fetch_url"
    assert assert_closed_tool("graph", {"graph"}) == "graph"
    assert assert_closed_tool("mcp", {"mcp"}) == "mcp"
    assert assert_closed_tool("http", {"http"}) == "http"


def test_schemas_omit_egress_when_off() -> None:
    names = {s["function"]["name"] for s in closed_tool_schemas(set(CLOSED_TOOLS))}
    assert "vault_search" in names
    assert "web_search" not in names
    assert "fetch_url" not in names
    assert "bash" not in names
    assert "bash_sandbox" not in names


def test_schemas_include_egress_when_skill_on() -> None:
    names = {s["function"]["name"] for s in closed_tool_schemas({"web_search", "fetch_url"})}
    assert "web_search" in names
    assert "fetch_url" in names
    assert "http_fetch" in names  # alias
    assert "bash_sandbox" not in names


def test_catalog_lists_egress_tools() -> None:
    rows = closed_tools_catalog()
    by_name = {r["name"]: r for r in rows}
    for name in ("web_search", "fetch_url", "graph", "mcp", "http"):
        assert name in by_name
        assert by_name[name]["requires_egress"] is True
        assert by_name[name]["needs_endpoint"] is True
    for name in CLOSED_TOOLS:
        assert name in by_name
        assert by_name[name]["requires_egress"] is False
    assert "bash_sandbox" not in by_name


@pytest.fixture()
def db() -> Session:
    engine = create_engine("sqlite:///:memory:", future=True)
    Base.metadata.create_all(engine)
    SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False, future=True)
    session = SessionLocal()
    org = Org(id="org-1", name="Test")
    session.add(org)
    session.add(
        Skill(
            id="sk-web",
            slug="web_search",
            name="Web search",
            enabled=False,
            closed=False,
            requires_egress=True,
            builtin=True,
            scope="system",
        )
    )
    session.add(
        Connector(
            id="c-web",
            org_id=org.id,
            kind="web_search",
            name="Web search",
            enabled=False,
            config_json="{}",
        )
    )
    session.commit()
    try:
        yield session
    finally:
        session.close()


def test_sandbox_off_tool_denied(db: Session) -> None:
    box = Sandbox(db, {"egress": {"allowlist": ["127.0.0.1"], "allow_public_endpoints": False}}, "m1", org_id="org-1")
    result = box.invoke("web_search", query="liability")
    assert result.ok is False
    assert "off" in (result.error or "").lower() or "Admin" in (result.error or "")


def test_sandbox_bash_denied_even_if_enabled(db: Session) -> None:
    db.add(
        Skill(
            id="sk-bash",
            slug="bash_sandbox",
            name="Bash",
            enabled=True,
            closed=False,
            builtin=True,
            scope="system",
        )
    )
    db.commit()
    box = Sandbox(db, {}, "m1", org_id="org-1")
    result = box.invoke("bash_sandbox", cmd="echo hi")
    assert result.ok is False
    assert "forever" in (result.error or "").lower() or "bash" in (result.error or "").lower()


def test_sandbox_on_plus_config_allowed_mocked(db: Session) -> None:
    skill = db.get(Skill, "sk-web")
    assert skill is not None
    skill.enabled = True
    conn = db.get(Connector, "c-web")
    assert conn is not None
    conn.enabled = True
    conn.config_json = json.dumps({"endpoint": "http://127.0.0.1:9/search"})
    db.commit()

    cfg = {"egress": {"allowlist": ["127.0.0.1", "localhost"], "allow_public_endpoints": False}}
    box = Sandbox(db, cfg, "m1", org_id="org-1")

    mock_resp = MagicMock()
    mock_resp.status_code = 200
    mock_resp.is_success = True
    mock_resp.text = '{"results":[]}'
    mock_resp.headers = {"content-type": "application/json"}

    with patch("httpx.Client") as client_cls:
        client = MagicMock()
        client.__enter__.return_value = client
        client.__exit__.return_value = False
        client.request.return_value = mock_resp
        client_cls.return_value = client
        result = box.invoke("web_search", query="cap")

    assert result.ok is True
    assert result.data.get("status_code") == 200
    assert "cap" in (result.data.get("query") or "cap")
    client.request.assert_called()
