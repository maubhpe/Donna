"use client";

import { Badge } from "@/components/ui/badge";
import type { RunRow } from "./types";

export function RunsTab({
  runs,
  onOpenAssistant,
}: {
  runs: RunRow[];
  onOpenAssistant: () => void;
}) {
  return (
    <section className="stack" aria-label="Graph runs audit log">
      <div className="row matters-toolbar">
        <h2 className="matter-workspace-section">Runs</h2>
        <button className="btn primary" type="button" onClick={onOpenAssistant}>
          Run in Assistant
        </button>
      </div>
      {runs.length === 0 ? (
        <div className="empty-state">
          <p className="empty-title">No runs yet</p>
          <p className="muted">Approve a plan or playbook from Assistant to start a graph run.</p>
        </div>
      ) : (
        <ul className="matter-list">
          {runs.map((r) => (
            <li key={r.id}>
              <div className="matter-card">
                <span className="matter-card-title">{r.title?.trim() || r.playbook_key || "Run"}</span>
                <span className="matter-card-meta">
                  <Badge variant="secondary">{r.status || "—"}</Badge>
                  {r.playbook_key ? ` · ${r.playbook_key}` : ""}
                  {r.created_at ? ` · ${r.created_at}` : ""}
                </span>
              </div>
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}
