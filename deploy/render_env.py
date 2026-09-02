#!/usr/bin/env python3
"""Flatten donna.yaml to KEY=value env for Compose. Maps 1:1 with double underscores."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

import yaml


def flatten(obj, prefix: str, out: dict[str, str]) -> None:
    if isinstance(obj, dict):
        for key, value in obj.items():
            env_key = f"{prefix}__{key.upper()}" if prefix else key.upper()
            flatten(value, env_key, out)
        return
    if isinstance(obj, list):
        out[prefix] = ",".join(str(item) for item in obj)
        return
    if obj is None:
        out[prefix] = ""
        return
    if isinstance(obj, bool):
        out[prefix] = "true" if obj else "false"
        return
    out[prefix] = str(obj)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--config", required=True)
    parser.add_argument("--out", required=True)
    args = parser.parse_args()
    path = Path(args.config)
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        print("config root must be a mapping", file=sys.stderr)
        return 1
    env: dict[str, str] = {}
    flatten(data, "", env)
    env["DONNA_CONFIG_FILE"] = str(path.resolve())
    lines = [f"{key}={value}" for key, value in sorted(env.items())]
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
