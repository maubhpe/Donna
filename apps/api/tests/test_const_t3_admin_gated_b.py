"""CONST-T3: Admin-gated B — default Off, endpoint required, bash forever closed.

Verifies constitution B matches product law on top of TC2:
- System Tools egress cards default Off until Admin names endpoint and enables
- Fresh install cannot call public web
- Public inference uses Admin provider URL (no silent vendor default);
  general public egress still needs allow_public_endpoints
- bash / bash_sandbox stay forever forbidden
"""

from __future__ import annotations

import json
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker

ROOT = Path(__file__).resolve().parents[1]
REPO = ROOT.parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(REPO / "packages" / "harness"))
sys.path.insert(0, str(REPO / "packages" / "connectors"))
sys.path.insert(0, str(REPO / "packages" / "shared-py"))

from donna_api.connectors_gate import (  # noqa: E402
    connector_kind_for_skill,
    fresh_install_can_call_public_web,
    parked_catalog,
    sync_connector_on_skill_disable,
    sync_connector_on_skill_enable,
)
from donna_api.models import Base, Connector, Org, Skill  # noqa: E402
from donna_api.routers import skills as skills_router  # noqa: E402
from donna_api.sandbox import Sandbox  # noqa: E402
from donna_connectors.policy import ConnectorDenied  # noqa: E402
from donna_harness.loop import closed_tool_schemas, closed_tools_catalog  # noqa: E402
from donna_harness.policy import (  # noqa: E402
    ADMIN_GATED_TOOLS,
    FOREVER_FORBIDDEN_TOOLS,
    ToolDenied,
    assert_closed_tool,
)
from donna_shared.egress import EgressDenied, assert_allowed, assert_inference_endpoint  # noqa: E402
from donna_shared.inference import InferenceNotConfigured, gated_inference_url  # noqa: E402


EGRESS = ("web_search", "fetch_url", "graph", "mcp", "http")


def test_fresh_install_cannot_call_public_web() -> None:
    assert fresh_install_can_call_public_web() is False


def test_bash_forever_closed() -> None:
    assert FOREVER_FORBIDDEN_TOOLS == {"bash", "bash_sandbox"}
    for name in FOREVER_FORBIDDEN_TOOLS:
        with pytest.raises(ToolDenied) as ei:
            assert_closed_tool(name, set(FOREVER_FORBIDDEN_TOOLS) | set(ADMIN_GATED_TOOLS))
        assert "forever" in str(ei.value).lower() or "bash" in str(ei.value).lower()


def test_admin_gated_default_off_in_catalog() -> None:
    rows = closed_tools_catalog()
    by_name = {r["name"]: r for r in rows}
    for name in EGRESS:
        assert name in by_name
        assert by_name[name]["admin_gated"] is True
        assert by_name[name]["requires_egress"] is True
        assert by_name[name]["needs_endpoint"] is True
        assert by_name[name]["connector_kind"] == name
    parked = parked_catalog()
    assert {p["kind"] for p in parked} == set(EGRESS)
    assert all(p["default_off"] is True and p["enabled"] is False for p in parked)


def test_schemas_default_off() -> None:
    names = {s["function"]["name"] for s in closed_tool_schemas(set())}
    for name in EGRESS:
        assert name not in names
    assert "bash" not in names
    assert "bash_sandbox" not in names


def test_skill_slug_maps_to_connector_kind() -> None:
    assert connector_kind_for_skill("web_search") == "web_search"
    assert connector_kind_for_skill("http_fetch") == "fetch_url"
    assert connector_kind_for_skill("generic_http") == "http"
    assert connector_kind_for_skill("mcp") == "mcp"
    with pytest.raises(ConnectorDenied):
        connector_kind_for_skill("vault_search")


@pytest.fixture()
def db() -> Session:
    engine = create_engine("sqlite:///:memory:", future=True)
    Base.metadata.create_all(engine)
    SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False, future=True)
    session = SessionLocal()
    org = Org(id="org-1", name="Test")
    session.add(org)
    for kind in EGRESS:
        session.add(
            Skill(
                id=f"sk-{kind}",
                slug=kind,
                name=kind,
                enabled=False,
                closed=False,
                requires_egress=True,
                builtin=True,
                scope="system",
            )
        )
        session.add(
            Connector(
                id=f"c-{kind}",
                org_id=org.id,
                kind=kind,
                name=kind,
                enabled=False,
                config_json="{}",
            )
        )
    session.add(
        Skill(
            id="sk-bash",
            slug="bash_sandbox",
            name="Bash",
            enabled=False,
            closed=False,
            builtin=True,
            scope="system",
        )
    )
    session.commit()
    try:
        yield session
    finally:
        session.close()


def test_seed_like_defaults_deny_sandbox(db: Session) -> None:
    cfg = {"egress": {"allowlist": ["127.0.0.1"], "allow_public_endpoints": False}}
    box = Sandbox(db, cfg, "m1", org_id="org-1")
    for name in EGRESS:
        result = box.invoke(name, query="x", url="http://127.0.0.1/", method="GET")
        assert result.ok is False
        err = (result.error or "").lower()
        assert "off" in err or "admin" in err or "endpoint" in err


def test_enable_skill_requires_endpoint(db: Session) -> None:
    with pytest.raises(ConnectorDenied) as ei:
        sync_connector_on_skill_enable(db, "org-1", "web_search")
    assert "endpoint" in str(ei.value).lower()

    admin = SimpleNamespace(
        id="u-admin",
        org_id="org-1",
        has=lambda role: role == "app_admin",
    )
    with pytest.raises(Exception) as http_ei:
        skills_router.enable_skill("sk-web_search", db=db, actor=admin, config={})
    # FastAPI HTTPException or wrapped
    detail = getattr(http_ei.value, "detail", str(http_ei.value))
    assert "endpoint" in str(detail).lower()


def test_enable_skill_with_endpoint_syncs_connector(db: Session) -> None:
    conn = db.get(Connector, "c-mcp")
    assert conn is not None
    conn.config_json = json.dumps({"endpoint": "http://127.0.0.1:9/mcp"})
    db.commit()

    row = sync_connector_on_skill_enable(db, "org-1", "mcp")
    assert row.enabled is True

    admin = SimpleNamespace(
        id="u-admin",
        org_id="org-1",
        has=lambda role: role == "app_admin",
    )
    # fetch_url path via API enable
    fetch = db.get(Connector, "c-fetch_url")
    assert fetch is not None
    fetch.config_json = json.dumps({"endpoint": "http://127.0.0.1:9/fetch"})
    db.commit()
    out = skills_router.enable_skill("sk-fetch_url", db=db, actor=admin, config={})
    assert out["skill"]["enabled"] is True
    db.refresh(fetch)
    assert fetch.enabled is True

    skills_router.disable_skill("sk-fetch_url", db=db, actor=admin, config={})
    db.refresh(fetch)
    assert fetch.enabled is False
    sync_connector_on_skill_disable(db, "org-1", "mcp")
    db.commit()
    db.refresh(row)
    assert row.enabled is False


def test_public_web_denied_without_allow_public() -> None:
    cfg = {"egress": {"allowlist": ["api.example.com"], "allow_public_endpoints": False}}
    with pytest.raises(EgressDenied, match="allow_public_endpoints"):
        assert_allowed("https://api.example.com/search", cfg)


def test_public_inference_uses_provider_url_no_silent_default() -> None:
    cfg = {
        "inference": {"base_url": "", "api_key": ""},
        "egress": {"allowlist": ["api.openai.com", "127.0.0.1"], "allow_public_endpoints": False},
    }
    with pytest.raises(InferenceNotConfigured):
        gated_inference_url("", cfg)
    # Admin-named public provider URL is allowed via inference gate without
    # flipping general allow_public_endpoints (product lock).
    host = assert_inference_endpoint("https://api.openai.com/v1", cfg)
    assert host == "api.openai.com"
    # Same host still denied on general egress until allow_public_endpoints.
    with pytest.raises(EgressDenied, match="allow_public_endpoints"):
        assert_allowed("https://api.openai.com/v1", cfg)


def test_refuse_bash_enable(db: Session) -> None:
    from donna_api.skills_exec import SkillDenied, refuse_restricted_enable

    with pytest.raises(SkillDenied):
        refuse_restricted_enable("bash_sandbox")
    with pytest.raises(SkillDenied):
        refuse_restricted_enable("bash")
