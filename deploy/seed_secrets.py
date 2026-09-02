#!/usr/bin/env python3
"""Fill empty secret fields in donna.yaml. Never overwrite non-empty values."""

from __future__ import annotations

import argparse
import secrets
from pathlib import Path

import yaml

SECRET_PATHS = (
    ("postgres", "password"),
    ("redis", "password"),
    ("s3", "access_key"),
    ("s3", "secret_key"),
    ("auth", "session_secret"),
    ("auth", "csrf_secret"),
)


def _get(cfg: dict, a: str, b: str) -> str:
    node = cfg.get(a) or {}
    return str(node.get(b) or "").strip()


def _set(cfg: dict, a: str, b: str, value: str) -> None:
    cfg.setdefault(a, {})
    cfg[a][b] = value


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--config", required=True)
    args = parser.parse_args()
    path = Path(args.config)
    cfg = yaml.safe_load(path.read_text(encoding="utf-8"))
    changed = False
    for group, key in SECRET_PATHS:
        if not _get(cfg, group, key):
            if key == "access_key":
                _set(cfg, group, key, "donna" + secrets.token_hex(4))
            elif key == "secret_key":
                _set(cfg, group, key, secrets.token_urlsafe(18))
            else:
                _set(cfg, group, key, secrets.token_hex(32))
            changed = True
    if changed:
        path.write_text(yaml.safe_dump(cfg, sort_keys=False), encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
