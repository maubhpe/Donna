> **Archived 2026-10-19 (DOCS-CONSOLIDATE, 0.5.1).** Kept for history only; not live rules. Team process: [TEAM.md](../internal/TEAM.md). Product rules: [product-rules.md](../internal/product-rules.md). Cut history: [CHANGELOG.md](../internal/CHANGELOG.md).

# Tools-then-answer + Legal Assistant prose-only chat

One-off note for the cut on tip `b023376` (`la-tools-then-answer-prose`).

## What changed for Users

After a matter question, Legal Assistant may search and verify behind the scenes, then returns **normal readable prose** in chat. The visible reply is that answer text — not citation stubs, file chips, or empty “source” bubbles standing in for a finished answer. Download chips for **Matter Outputs** are unchanged.

## Files modified by this fix

| Path | Note |
|------|------|
| `packages/harness/donna_harness/loop.py` | Append OpenAI-shaped assistant `tool_calls` before `role:tool` so empty-content tool turns leave valid turn-2 context; final prose turn records assistant content. |
| `apps/api/donna_api/routers/chat.py` | Skip citations SSE when counsel finished with empty prose (avoids stub-only chat bubbles; LoopState citations stay for non-chat consumers). |
| `apps/api/tests/test_harness_loop.py` | Coverage for tools-then-answer history / empty-content tool turns. |
| `apps/web-next/lib/legal-assistant.tsx` | LA visible reply is prose-only: do not paint citation/stub chips as the answer; ignore citations-only / empty-text events for chat display; no chips in the bubble. |

## Docs scrubbed with this note

| Path | Note |
|------|------|
| `docs/internal/product-ui.md` | Legal Assistant + canvas: prose-only answer; History / Review Tables may still open cite Sheet. |
| `README.md` | Look-and-feel + Legal Assistant row: prose-only; no citation chips as the LA reply. |

## Out of scope (unchanged)

Review Tables / History cite Sheets redesign; Worker / queue / Redis; model or provider tuning.
