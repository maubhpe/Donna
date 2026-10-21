"""LA-CHIP-GHOSTS (0.5.7): the composer chip row shows exactly the five chips.

Root cause: the Prompts, Playbook and Workflow menus are sibling <Select>s remounted after
each pick by bumping a counter used as their React key. The three counters all start at 0,
so the siblings shared keys ("0", "1", …) whenever two counters were equal. With duplicate
keys React loses track of which menu is which and leaves stale copies in the DOM in front
of the real chips — extra "Prompts"/"Read/Show Matter Files" and "Playbook" buttons that stay
until reload. Whether it happens depends on the pick history, hence "intermittent".

Behavioural test: real React + react-dom from web-next reconcile the chip row (minimal DOM
shim, no browser) with the real lib/chip-keys.ts, replaying pick → Send / New chat / Matter
switch for each menu. The pre-fix key scheme is replayed too, to prove the harness sees ghosts.
"""

from __future__ import annotations

import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[3]
WEB = REPO / "apps" / "web-next"
HARNESS = Path(__file__).resolve().parent / "js" / "chip_row_harness.js"
LA = (WEB / "lib" / "legal-assistant.tsx").read_text()
FIVE = ["Prompts", "Playbook", "Workflow", "Use Library", "Fill PDF Form"]


def _harness(mode: str) -> dict:
    node = shutil.which("node")
    if not node or not (WEB / "node_modules" / "react-dom").exists() or not (WEB / "node_modules" / "typescript").exists():
        pytest.skip("node / web-next node_modules not installed")
    out = subprocess.run([node, str(HARNESS), str(WEB), mode], check=True, capture_output=True, text=True, timeout=60)
    return json.loads(out.stdout)


def test_pick_then_send_new_chat_or_matter_switch_leaves_exactly_five_chips() -> None:
    data = _harness("fixed")
    steps = data["steps"]
    for menu in ("prompts", "playbook", "workflow"):
        assert any(s["step"] == f"pick {menu}" for s in steps)
    for after in ("send", "new chat", "switch matter"):
        assert any(s["step"] == after for s in steps)
    bad = [s for s in steps if s["chips"] != FIVE]
    assert bad == [], bad[:3]
    assert data["warnings"] == 0  # React saw no duplicate keys


def test_harness_reproduces_the_ghosts_with_the_old_keys() -> None:
    """Sanity: with the pre-fix keys (bare counters) the same replay grows extra chips."""
    data = _harness("bare")
    first_pick = next(s for s in data["steps"] if s["step"] == "pick prompts")
    assert len(first_pick["chips"]) > 5 and first_pick["chips"][:2] == ["Prompts", "Playbook"]
    assert max(len(s["chips"]) for s in data["steps"]) > 5
    assert data["warnings"] > 0


def test_menu_keys_are_namespaced_in_the_real_chip_row() -> None:
    row = LA.split('aria-label="Quick actions"', 1)[1].split("chat-composer-box", 1)[0]
    keys = re.findall(r"key=\{([^}]*\))\}\n", row) + re.findall(r"key=\{(\w+)\}\n", row)
    assert keys == [
        'chipMenuKey("prompts", promptsSelectKey)',
        'chipMenuKey("playbook", playbookSelectKey)',
        'chipMenuKey("workflow", workflowSelectKey)',
    ], keys
    assert 'import { chipMenuKey } from "./chip-keys";' in LA
    for bare in ("key={promptsSelectKey}", "key={playbookSelectKey}", "key={workflowSelectKey}"):
        assert bare not in LA
    # Still exactly the five chips, in order, and nothing else rendered into the row.
    head, rest = row.split('aria-label="Library collections"', 1)
    tail = rest.split(") : null}", 1)[1]  # skip the Use Library dropdown panel itself
    labels = re.findall(r'aria-label="([^"]+)"', head + tail)
    assert labels == FIVE
    helper = (WEB / "lib" / "chip-keys.ts").read_text()
    assert "return `${menu}-menu-${n}`;" in helper
