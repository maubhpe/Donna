import type { ArtifactChip } from "./stream";
import { normalizeArtifact } from "./artifacts";

/** POST /workflows/{id}/run response (only the parts the User sees). */
export type WorkflowRunResponse = {
  run?: { id?: string; status?: string; problems?: boolean };
  results?: Array<Record<string, unknown>>;
  reply?: string;
};

/** What a workflow run shows the User: plain per-stage reply + download chips. */
export type WorkflowRunMessage = { content: string; artifacts: ArtifactChip[] };

// User words for stage kinds (never the internal kind id).
const STAGE_WORDS: Record<string, string> = {
  ingest: "Ingest",
  research: "Research",
  draft: "Draft",
  review: "Review",
  tabular_review: "Review",
  produce: "Produce",
  skill: "Skill",
  skills: "Skill",
};

const MODEL_STAGES = new Set(["research", "draft", "produce"]);

/** True when a stage did not do its job (mirrors the server's stage_failed). */
export function stageFailed(step: Record<string, unknown>): boolean {
  const kind = String(step.kind || "");
  if (MODEL_STAGES.has(kind)) return step.status !== "done";
  if (kind === "tabular_review") return Boolean(step.error);
  return Boolean(step.denied) || step.ok === false;
}

/** Heading word: "completed" only when every stage succeeded. */
export function runHeading(r: WorkflowRunResponse): string {
  const results = Array.isArray(r.results) ? r.results : [];
  // Server flag when present; the stage rows decide too (older servers send no flag).
  const problems = r.run?.problems === true || results.some(stageFailed);
  return problems ? "finished with problems" : "completed";
}

/**
 * Shared by the Legal Assistant Workflow chip and the Workflows screen Run button:
 * the server's plain reply (one line per stage), and a download chip for every file a
 * stage saved to Matter Outputs. The internal run id is never part of the text.
 */
export function workflowRunMessage(r: WorkflowRunResponse, workflowName: string): WorkflowRunMessage {
  const heading = runHeading(r);
  const results = Array.isArray(r.results) ? r.results : [];
  const content =
    (typeof r.reply === "string" && r.reply.trim()) ||
    [
      `Workflow **${workflowName}** ${heading}.`,
      "",
      ...results.map((step, i) => {
        const kind = String(step.kind || "");
        const name = String(step.name || STAGE_WORDS[kind] || "Stage");
        return `${i + 1}. ${name} — ${stageFailed(step) ? "didn't finish" : "done"}`;
      }),
    ].join("\n");
  const seen = new Set<string>();
  const artifacts = results
    .flatMap((step) => (Array.isArray(step.outputs) ? (step.outputs as ArtifactChip[]) : []))
    .map((a) => normalizeArtifact(a))
    .filter((a): a is ArtifactChip => {
      if (!a) return false;
      const key = a.id || a.download_url || a.filename || "";
      if (seen.has(key)) return false;
      seen.add(key);
      return true;
    });
  return { content, artifacts };
}
