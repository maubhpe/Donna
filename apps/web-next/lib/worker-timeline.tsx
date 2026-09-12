"use client";

export type TimelineItem = {
  key: string;
  worker: string;
  tool: string;
  status: string;
};

const LABELS: Record<string, string> = {
  retriever: "Retrieve sources",
  reviewer: "Review",
  drafter: "Draft",
  researcher: "Research",
  challenger: "Challenge assumptions",
  counsel: "Merge",
  legal_assistant: "Coordinate",
  chief_of_staff: "Coordinate",
  ingest: "Ingest",
};

export function labelForWorker(id: string): string {
  const key = (id || "").toLowerCase();
  return LABELS[key] || id.replace(/_/g, " ") || "Worker";
}

export function itemsFromWorkerEvents(
  events: Array<{ worker_id?: string; worker_type?: string; tool?: string; status?: string }>,
): TimelineItem[] {
  const out: TimelineItem[] = [];
  const seen = new Set<string>();
  for (const ev of events) {
    const worker = String(ev.worker_id || ev.worker_type || "");
    const tool = String(ev.tool || "");
    const status = String(ev.status || "");
    if (!worker || !status) continue;
    const key = `${worker}:${tool}:${status}`;
    if (seen.has(key)) continue;
    seen.add(key);
    out.push({ key, worker: labelForWorker(worker), tool, status });
  }
  return out;
}

export function WorkerTimeline({
  items,
  title = "Workforce",
}: {
  items: TimelineItem[];
  title?: string;
}) {
  if (!items.length) return null;
  return (
    <div className="worker-timeline" aria-live="polite">
      <p className="matter-card-meta">{title}</p>
      <ol className="workflow-steps">
        {items.map((item) => (
          <li key={item.key}>
            <span className="workflow-step-order">{item.status}</span>
            <span>
              <strong>{item.worker}</strong>
              {item.tool ? <span className="matter-card-meta"> · {item.tool}</span> : null}
            </span>
          </li>
        ))}
      </ol>
    </div>
  );
}
