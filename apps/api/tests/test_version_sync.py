"""VERSION-SYNC: every version-bearing spot matches docs/internal/VERSION."""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]


def test_version_spots_match_single_source() -> None:
    proc = subprocess.run(
        [sys.executable, str(ROOT / "deploy" / "version_sync.py"), "--check"],
        capture_output=True,
        text=True,
    )
    assert proc.returncode == 0, proc.stderr


def test_runtime_version_is_source() -> None:
    from donna_shared.version import __version__

    assert __version__ == (ROOT / "docs" / "internal" / "VERSION").read_text().strip()


def test_apps_report_source_version() -> None:
    from donna_shared.version import __version__
    from donna_api.main import app as api_app
    from donna_web.main import app as web_app

    assert api_app.version == __version__
    assert web_app.version == __version__
