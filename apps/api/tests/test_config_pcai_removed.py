"""PCAI-REMOVE (0.5.2): config loads without a pcai group, and old configs with one still load."""

from __future__ import annotations

from pathlib import Path

import pytest
import yaml

import donna_shared
from donna_shared import config as config_mod
from donna_shared.config import load_config

ROOT = Path(__file__).resolve().parents[3]
EXAMPLE = ROOT / "config" / "donna.yaml.example"


def _load(path: Path, monkeypatch: pytest.MonkeyPatch) -> dict:
    monkeypatch.setenv("DONNA_CONFIG", str(path))
    return load_config()


def test_example_has_no_pcai_and_loads(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    data = yaml.safe_load(EXAMPLE.read_text(encoding="utf-8"))
    assert "pcai" not in data
    assert data["app"]["image_tag"] == ""
    target = tmp_path / "donna.yaml"
    target.write_text(EXAMPLE.read_text(encoding="utf-8"), encoding="utf-8")
    cfg = _load(target, monkeypatch)
    assert "pcai" not in cfg


def test_old_config_with_pcai_block_still_loads(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    data = yaml.safe_load(EXAMPLE.read_text(encoding="utf-8"))
    data["pcai"] = {"enabled": True, "image_tag": "0.5.1", "mlis": {"base_url": "http://mlis:8000"}}
    target = tmp_path / "donna.yaml"
    target.write_text(yaml.safe_dump(data), encoding="utf-8")
    cfg = _load(target, monkeypatch)
    # The block is ignored: no PCAI overlay fills inference from it.
    assert cfg["inference"]["base_url"] == ""


def test_app_image_tag_env_overlay(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    target = tmp_path / "donna.yaml"
    target.write_text(EXAMPLE.read_text(encoding="utf-8"), encoding="utf-8")
    monkeypatch.setenv("APP__IMAGE_TAG", "9.9.9")
    cfg = _load(target, monkeypatch)
    assert cfg["app"]["image_tag"] == "9.9.9"


def test_overlay_helper_is_gone() -> None:
    assert not hasattr(config_mod, "apply_pcai_overlays")
    assert "apply_pcai_overlays" not in donna_shared.__all__
