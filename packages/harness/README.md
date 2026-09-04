# packages/harness

Agent loop policy, LangGraph runtimes, SKILL.md parse/serialize, and Chief of Staff planning.

## Closed sandbox

Sandbox is network-off except closed tools: `vault_search`, `read_file`, `list_files`,
`grep_files`, `glob_files`, `write_output`, `edit_output`, `cite`.

`web_search`, `fetch_url`, `bash`, Graph, MCP, and generic HTTP are denied.

## LangGraph (phase 1)

- `donna_harness.graphs.assistant` — model ↔ closed-tools multi-turn loop with checkpointer
- `donna_harness.graphs.workforce` — skeleton (parallel workers in phase 3)
- `donna_harness.checkpoint` — Postgres checkpointer when DSN is set; otherwise in-memory

Live Assistant planning uses `plan_for_assistant` (LLM JSON or deterministic default).
The legacy keyword `plan_turn` must not be wired on the live path.

CoS `Plan` includes matter-scoped steps (specialist type + closed tools). Forbidden tools
in a step are denied, never added. Tools run only after plan approve.
