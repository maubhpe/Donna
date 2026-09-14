# packages/harness

Closed-tool agent runtime for Donna Counsel.

Production planner is `run_tool_loop` / `run_assistant_graph` (ReAct over closed tools).
`plan_turn()` remains only for Chief of Staff plan-card preview. Do not call it as the runtime.

Sandbox is network-off except closed tools: vault_search, read_file, list_files, grep_files, write_output, edit_output, cite.

Forever denied: bash, bash_sandbox. Admin-gated (default Off): web_search, fetch_url, graph, mcp, http.

`write_output` / `edit_output` interrupt until the lawyer approves. LoopState serializes onto AgentRun so a process restart can resume.
