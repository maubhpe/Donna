"use client";

import { isPlanGate, isRunning, stepLabel, type PlanStep, type WorkerLive, type CitationPin } from "./types";

export function PlanCard({
  planSteps,
  planStatus,
  runWorkforce,
  liveWorkers,
  liveArtifacts,
  runId,
  runSource,
  pending,
  onApprove,
  onCancel,
}: {
  planSteps: PlanStep[];
  planStatus: string;
  runWorkforce: boolean;
  liveWorkers: WorkerLive[];
  liveArtifacts: { filename: string; id?: string }[];
  runId: string;
  runSource: "journal" | "orchestrate" | "";
  pending: boolean;
  onApprove: () => void;
  onCancel: () => void;
}) {
  if (!planSteps.length) return null;

  const workers: WorkerLive[] = liveWorkers.length
    ? liveWorkers
    : planSteps.map((s) => ({
        step_id: s.id,
        worker_type: s.worker_type || "",
        label: stepLabel(s),
        status: (s.status === "completed"
          ? "done"
          : s.status === "failed"
            ? "error"
            : "running") as WorkerLive["status"],
        summary: s.detail || s.instruction,
        tools: [] as WorkerLive["tools"],
        citations: [] as CitationPin[],
      }));

  return (
    <div className="chat-plan" aria-live="polite">
      <div className="chat-plan-head">
        <strong>
          {isPlanGate(planStatus)
            ? planStatus === "awaiting_human"
              ? "Approval needed"
              : runWorkforce
                ? "Team plan"
                : "Plan"
            : runWorkforce
              ? "Team run"
              : "Run"}
        </strong>
        <span className="muted chat-plan-status">
          {runWorkforce ? "team · " : ""}
          {planStatus || "planned"}
        </span>
      </div>
      {isRunning(planStatus) ? (
        <p className="chat-progress">
          Step{" "}
          {Math.min(
            planSteps.filter((s) => s.status === "completed" || s.status === "failed").length + 1,
            planSteps.length,
          )}{" "}
          of {planSteps.length}
          {": "}
          {stepLabel(
            planSteps.find((s) => s.status === "running") ||
              planSteps.find(
                (s) => s.status !== "completed" && s.status !== "failed" && s.status !== "cancelled",
              ) ||
              planSteps[planSteps.length - 1],
          )}
        </p>
      ) : null}
      {isPlanGate(planStatus) ? (
        <ol className="chat-plan-steps">
          {planSteps.map((s) => (
            <li key={s.id}>
              <span className="chat-step-label">{stepLabel(s)}</span>
              {s.instruction || s.detail ? (
                <span className="muted chat-step-detail">{s.instruction || s.detail}</span>
              ) : null}
            </li>
          ))}
        </ol>
      ) : null}
      {!isPlanGate(planStatus) ? <WorkerTimeline workers={workers} /> : null}
      {liveArtifacts.length ? (
        <div className="chat-step-card">
          <div className="chat-step-card-head">
            <strong>Artifacts</strong>
          </div>
          <ul className="chat-worker-tools">
            {liveArtifacts.map((a, i) => (
              <li key={`${a.filename}-${i}`}>{a.filename}</li>
            ))}
          </ul>
        </div>
      ) : null}
      {runId && isPlanGate(planStatus) ? (
        <div className="row chat-plan-actions">
          <button className="btn primary" type="button" disabled={pending} onClick={onApprove}>
            Approve &amp; run
          </button>
          <button className="btn" type="button" disabled={pending} onClick={onCancel}>
            Cancel
          </button>
        </div>
      ) : null}
      {/* keep runSource referenced for callers that branch approve paths */}
      <span className="sr-only">{runSource}</span>
    </div>
  );
}

export function WorkerTimeline({ workers }: { workers: WorkerLive[] }) {
  if (!workers.length) return null;
  return (
    <div className="worker-timeline" aria-label="Worker timeline">
      {workers.map((w) => (
        <div key={w.step_id} className="chat-step-card" data-worker={w.worker_type}>
          <div className="chat-step-card-head">
            <strong>{w.label}</strong>
            <span className="muted">{w.status}</span>
          </div>
          {w.summary ? <p className="chat-step-card-body">{w.summary}</p> : null}
          {w.tools.length ? (
            <ul className="chat-worker-tools">
              {w.tools.map((t, i) => (
                <li key={`${t.tool}-${i}`}>
                  <span className="muted">{t.status === "start" ? "tool_start" : "tool_end"}</span>{" "}
                  {t.tool}
                  {typeof t.hits === "number" ? ` · ${t.hits} hits` : ""}
                  {t.status === "end" && t.ok === false ? " · failed" : ""}
                </li>
              ))}
            </ul>
          ) : null}
          {w.citations.length ? (
            <p className="muted chat-step-detail">
              {w.citations.length} citation{w.citations.length === 1 ? "" : "s"}
            </p>
          ) : null}
        </div>
      ))}
    </div>
  );
}
