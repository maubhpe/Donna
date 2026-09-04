export type CitationPin = {
  file_id?: string | null;
  chunk_id?: string | null;
  filename?: string;
  locator?: string;
  ordinal?: number;
  start?: number | null;
  end?: number | null;
  snippet?: string;
  quote?: string;
  score?: number;
  source?: string;
};

export type PlanStep = {
  id: string;
  worker_type?: string;
  label?: string;
  instruction?: string;
  detail?: string;
  status?: string;
  order?: number;
  tools?: string[];
};

export type WorkerLive = {
  step_id: string;
  worker_type: string;
  label: string;
  status: "running" | "done" | "error";
  summary?: string;
  tools: { tool: string; status: "start" | "end"; ok?: boolean; hits?: number }[];
  citations: CitationPin[];
};

export const WORKER_LABELS: Record<string, string> = {
  retriever: "Retrieve sources",
  reviewer: "Review",
  challenger: "Challenge",
  drafter: "Draft",
  tabular_extractor: "Extract table",
  researcher: "Research",
  ingest: "Ingest",
  playbook: "Playbook",
  chief_of_staff: "Coordinate",
};

export function stepLabel(s: PlanStep): string {
  if (s.label?.trim()) return s.label.trim();
  const w = (s.worker_type || "").toLowerCase();
  if (w && WORKER_LABELS[w]) return WORKER_LABELS[w];
  if (s.worker_type) return s.worker_type.replace(/_/g, " ");
  return "Step";
}

export function isPlanGate(status: string): boolean {
  return status === "planned" || status === "awaiting_approval" || status === "awaiting_human";
}

export function isRunning(status: string): boolean {
  return status === "running" || status === "approved" || status === "queued";
}

export function pinLabel(c: CitationPin): string {
  const name = (c.filename || "vault").trim();
  const loc = (c.locator || "").trim();
  const span =
    c.start != null && c.end != null
      ? ` [${c.start}:${c.end}]`
      : c.ordinal != null
        ? ` · chunk ${c.ordinal}`
        : "";
  return `${name}${loc ? ` ${loc}` : ""}${span}`.trim();
}
