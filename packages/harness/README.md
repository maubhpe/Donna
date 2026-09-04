# packages/harness

Agent loop policy, LangGraph runtimes, SKILL.md parse/serialize, and Chief of Staff planning.

## Closed sandbox

Sandbox is network-off except closed tools: `vault_search`, `read_file`, `list_files`,
`grep_files`, `glob_files`, `write_output`, `edit_output`, `cite`,
`extract_clauses`, `redline_docx`, `draft_counsel_memo`.

`web_search`, `fetch_url`, `bash`, Graph, MCP, and generic HTTP are denied.

## LangGraph

- `donna_harness.graphs.assistant` — model ↔ closed-tools multi-turn loop with checkpointer
- `donna_harness.graphs.workforce` — parallel specialist waves + explicit merge + challenger
- `donna_harness.graphs.playbook` — Phase 5 playbook pipeline graph (retrieve→…→lawyer approve)
- `donna_harness.graphs.redline` — Phase 5 OOXML tracked-change redline graph
- `donna_harness.challenger` — strip/flag unverified sentences (deterministic, no GPU)
- `donna_harness.checkpoint` — Postgres checkpointer when DSN is set; otherwise in-memory

Live Assistant planning uses `plan_for_assistant` (LLM JSON or deterministic default).
The legacy keyword `plan_turn` must not be wired on the live path.

Workers (tool-loop nodes, not job titles only): retriever, reviewer, challenger, drafter,
tabular_extractor, researcher (vault-only). Independent steps share an `order` and run in
parallel. Merge is explicit; conflicts surface to CoS (never last-write-wins). Challenger
runs on draft before the lawyer sees it. Lawyer never chats a specialist directly.

CoS `Plan` includes matter-scoped steps (specialist type + closed tools). Forbidden tools
in a step are denied, never added. Tools run only after plan approve.
