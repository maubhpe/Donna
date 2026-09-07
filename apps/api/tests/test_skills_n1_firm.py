"""N1 Admin Skills — firm scope packs and kind labels."""

from __future__ import annotations

from pathlib import Path

from donna_api.skills_defaults import default_body_markdown, load_disk_pack
from donna_api.seed import DEFAULT_FIRM_SKILLS


def test_firm_disk_packs_original_donna():
    root = Path(__file__).resolve().parents[3] / "skills"
    expected = {row[0] for row in DEFAULT_FIRM_SKILLS}
    assert expected == {
        "firm-tax-basics",
        "firm-legal-compliance-check",
        "firm-fair-work-basics",
        "firm-gst-basics",
        "firm-privacy-basics",
    }
    for slug in expected:
        pack = load_disk_pack(slug, {"paths": {"skills": str(root)}})
        assert pack is not None, slug
        assert pack.get("scope") == "firm"
        assert pack.get("requires_egress") is False
        body = (pack.get("body") or "") + default_body_markdown(pack)
        assert "Donna-authored" in body
        assert "AussieAgents" not in body
        assert "AGPL" not in body


def test_scope_of_helpers():
    from types import SimpleNamespace

    from donna_api.routers.skills import _kind, _scope_of

    firm = SimpleNamespace(builtin=False, scope="firm")
    system = SimpleNamespace(builtin=True, scope="system")
    user = SimpleNamespace(builtin=False, scope="user")
    legacy = SimpleNamespace(builtin=False, scope="")
    assert _scope_of(firm) == "firm"
    assert _kind(firm) == "firm"
    assert _scope_of(system) == "system"
    assert _scope_of(user) == "user"
    assert _scope_of(legacy) == "user"
