"""B7 skills system/user helpers — disk defaults and kind labels."""

from __future__ import annotations

from pathlib import Path

from donna_api.skills_defaults import default_body_markdown, load_disk_pack, skills_root, tools_root


def test_skills_root_default(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    (tmp_path / "skills").mkdir()
    assert skills_root({"paths": {"skills": "./skills"}}) == tmp_path / "skills"


def test_tools_root_default(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    tools = tmp_path / "packages" / "tools" / "donna_tools" / "packs"
    tools.mkdir(parents=True)
    assert tools_root({"paths": {"tools": str(tools)}}) == tools


def test_load_disk_pack_read_matter_files():
    repo = Path(__file__).resolve().parents[3]
    tools = repo / "packages" / "tools" / "donna_tools" / "packs"
    if not (tools / "read_matter_files" / "SKILL.md").is_file():
        return
    pack = load_disk_pack(
        "read_matter_files",
        {"paths": {"skills": str(repo / "skills"), "tools": str(tools)}},
    )
    assert pack is not None
    assert pack["slug"] == "read_matter_files"
    md = default_body_markdown(pack)
    assert "read_matter_files" in md
    assert "Read matter files" in md or "read" in md.lower()


def test_load_missing_pack():
    pack = load_disk_pack("no_such_skill_zzz", {"paths": {"skills": "/tmp/donna-missing-skills"}})
    assert pack is None
