"""System Tool disk packs (Administration → System Tools).

Packs live under ``donna_tools/packs/*/SKILL.md``. Firm Skills stay under
``packages/skills/firm-skills/`` and are loaded via ``donna_skills``.
"""

from __future__ import annotations

from pathlib import Path

__all__ = ["packs_root"]


def packs_root() -> Path:
    """Absolute path to the shipped System Tool SKILL.md packs directory."""
    return Path(__file__).resolve().parent / "packs"
