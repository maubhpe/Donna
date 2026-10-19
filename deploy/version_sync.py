#!/usr/bin/env python3
"""Stamp or check every version-bearing spot against docs/internal/VERSION.

Single source: docs/internal/VERSION (one line, MAJOR.MINOR.PATCH).

  python3 deploy/version_sync.py           # check (default); exit 1 on any mismatch
  python3 deploy/version_sync.py --write   # stamp the source version everywhere

Local files only; no network.
"""

from __future__ import annotations

import argparse
import re
import sys
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "docs" / "internal" / "VERSION"
SEMVER = re.compile(r"^\d+\.\d+\.\d+$")
V = r"\d+\.\d+\.\d+"


@dataclass(frozen=True)
class Spot:
    path: str
    pattern: str  # regex with groups (prefix)(version)(suffix)
    expected_count: int
    four_part: bool = False  # Office add-in manifests use MAJOR.MINOR.PATCH.0

    def render(self, version: str) -> str:
        return f"{version}.0" if self.four_part else version


SPOTS: tuple[Spot, ...] = (
    Spot("deploy/compose.yml", rf"(\$\{{PCAI__IMAGE_TAG:-)({V})(\}})", 3),
    Spot("deploy/update-3-donna.yaml", rf"(\$\{{PCAI__IMAGE_TAG:-)({V})(\}})", 3),
    Spot("deploy/compose.pull.yml", rf"(:-donna-(?:web|api|worker):)({V})(\}})", 3),
    Spot("deploy/helm/donna/Chart.yaml", rf"(^version: )({V})($)", 1),
    Spot("deploy/helm/donna/Chart.yaml", rf'(^appVersion: ")({V})(")', 1),
    Spot("deploy/helm/donna/values.yaml", rf'(^  image_tag: ")({V})(")', 1),
    Spot("deploy/helm/donna/values-pcai.yaml", rf'(^  image_tag: ")({V})(")', 1),
    Spot("config/donna.yaml.example", rf'(^  image_tag: ")({V})(")', 1),
    Spot("apps/web-next/package.json", rf'(^  "version": ")({V})(")', 1),
    Spot("apps/web-next/package-lock.json", rf'(^  "version": ")({V})(")', 1),
    Spot("apps/web-next/package-lock.json", rf'(^      "name": "donna-web-next",\n      "version": ")({V})(")', 1),
    Spot("packages/shared-py/donna_shared/version.py", rf'(^__version__ = ")({V})(")', 1),
    Spot("apps/office/manifest.xml", rf"(<Version>)({V})(</Version>)", 1),
    Spot("apps/word-addin/manifest.xml", rf"(<Version>)({V}\.0)(</Version>)", 1, four_part=True),
)


def read_source() -> str:
    version = SOURCE.read_text(encoding="utf-8").strip()
    if not SEMVER.match(version):
        raise SystemExit(f"{SOURCE.relative_to(ROOT)}: not MAJOR.MINOR.PATCH: {version!r}")
    return version


def run(write: bool) -> int:
    version = read_source()
    problems: list[str] = []
    texts: dict[str, str] = {}
    for spot in SPOTS:
        path = ROOT / spot.path
        text = texts.get(spot.path) or path.read_text(encoding="utf-8")
        rx = re.compile(spot.pattern, re.MULTILINE)
        found = rx.findall(text)
        if len(found) != spot.expected_count:
            problems.append(f"{spot.path}: expected {spot.expected_count} version spot(s), found {len(found)}")
            continue
        want = spot.render(version)
        bad = [f[1] for f in found if f[1] != want]
        if bad and write:
            text = rx.sub(lambda m: m.group(1) + want + m.group(3), text)
        elif bad:
            problems.append(f"{spot.path}: {', '.join(sorted(set(bad)))} != {want}")
        texts[spot.path] = text
    if write:
        for rel, text in texts.items():
            path = ROOT / rel
            if path.read_text(encoding="utf-8") != text:
                path.write_text(text, encoding="utf-8")
                print(f"stamped {rel} -> {version}")
    if problems:
        print(f"Version mismatch against {SOURCE.relative_to(ROOT)} ({version}):", file=sys.stderr)
        for p in problems:
            print(f"  {p}", file=sys.stderr)
        return 1
    if not write:
        print(f"Version {version}: all {len(SPOTS)} spots match {SOURCE.relative_to(ROOT)}")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--write", action="store_true", help="stamp the source version into every spot")
    parser.add_argument("--check", action="store_true", help="check only (default)")
    args = parser.parse_args()
    return run(write=args.write)


if __name__ == "__main__":
    raise SystemExit(main())
