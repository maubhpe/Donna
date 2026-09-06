"use client";

import { useState, type ReactNode } from "react";

export type MatterTab = "docs" | "assistant" | "review" | "artifacts" | "runs" | "memory";

const TABS: { id: MatterTab; label: string }[] = [
  { id: "docs", label: "Docs" },
  { id: "assistant", label: "Assistant" },
  { id: "review", label: "Review" },
  { id: "artifacts", label: "Artifacts" },
  { id: "runs", label: "Runs" },
  { id: "memory", label: "Memory" },
];

export type ArtifactRow = {
  id: string;
  filename: string;
  mime?: string;
  byte_size?: number;
};

export function MatterTabs({
  value,
  onChange,
}: {
  value: MatterTab;
  onChange: (tab: MatterTab) => void;
}) {
  return (
    <nav className="matter-tabs" aria-label="Matter sections">
      {TABS.map((tab) => (
        <button
          key={tab.id}
          type="button"
          className={value === tab.id ? "is-active" : ""}
          aria-current={value === tab.id ? "page" : undefined}
          onClick={() => onChange(tab.id)}
        >
          {tab.label}
        </button>
      ))}
    </nav>
  );
}

export function ArtifactList({ items }: { items: ArtifactRow[] }) {
  if (!items.length) {
    return <p className="matter-card-meta">No artifacts yet. Memos and review tables land here as .docx / .xlsx.</p>;
  }
  return (
    <ul className="artifact-list">
      {items.map((row) => (
        <li key={row.id}>
          <strong>{row.filename}</strong>
          <span className="matter-card-meta"> {row.mime || "file"}</span>
        </li>
      ))}
    </ul>
  );
}

export function MatterWorkspace({
  panes,
  initial = "assistant",
}: {
  panes: Partial<Record<MatterTab, ReactNode>>;
  initial?: MatterTab;
}) {
  const [tab, setTab] = useState<MatterTab>(initial);
  return (
    <section className="matter-workspace">
      <MatterTabs value={tab} onChange={setTab} />
      <div className="matter-workspace-body">{panes[tab] || null}</div>
    </section>
  );
}
