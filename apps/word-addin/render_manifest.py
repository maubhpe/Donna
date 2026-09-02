#!/usr/bin/env python3
"""Fill Word add-in placeholders from donna.yaml. Local files only; no network."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]


def _public_url(cfg: dict) -> str:
    app = cfg.get("app") or {}
    explicit = str(app.get("public_url") or "").strip()
    if explicit:
        return explicit.rstrip("/")
    bind = str(app.get("bind") or "").strip() or "127.0.0.1"
    port = app.get("web_port")
    if port is None:
        raise SystemExit("app.bind and app.web_port are required when app.public_url is empty")
    return f"http://{bind}:{port}"


def main() -> int:
    parser = argparse.ArgumentParser(description="Render Word add-in manifest from donna.yaml")
    parser.add_argument("--config", default="", help="Path to donna.yaml (or DONNA_CONFIG)")
    parser.add_argument("--out", default="", help="Output path (default: manifest.rendered.xml)")
    args = parser.parse_args()

    sys.path.insert(0, str(ROOT / "packages" / "shared-py"))
    import os

    import yaml

    config_path = args.config or os.environ.get("DONNA_CONFIG", "")
    if not config_path:
        candidate = ROOT / "config" / "donna.yaml"
        if not candidate.is_file():
            candidate = ROOT / "config" / "donna.yaml.example"
        config_path = str(candidate)

    path = Path(config_path)
    if not path.is_file():
        print(f"Config not found: {path}", file=sys.stderr)
        return 1

    cfg = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    public_url = _public_url(cfg)
    src = HERE / "manifest.xml"
    text = src.read_text(encoding="utf-8")
    rendered = text.replace("{{app.public_url}}", public_url)
    out = Path(args.out) if args.out else HERE / "manifest.rendered.xml"
    out.write_text(rendered, encoding="utf-8")
    html = HERE / "taskpane.html"
    html_out = HERE / "taskpane.rendered.html"
    html_out.write_text(html.read_text(encoding="utf-8").replace("{{app.public_url}}", public_url), encoding="utf-8")
    print(f"Wrote {out} with app.public_url={public_url}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
