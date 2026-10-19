import type { ArtifactChip } from "./stream";
import { normalizeArtifact } from "./artifacts";

/** POST /workflows/{id}/run response (only the parts the User sees). */
export type WorkflowRunResponse = {
  run?: { id?: string; status?: string };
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

/**
 * Shared by the Legal Assistant Workflow chip and the Workflows screen Run button:
 * the server's plain reply (one line per stage), and a download chip for every file a
 * stage saved to Matter Outputs. The internal run id is never part of the text.
 */
export function workflowRunMessage(r: WorkflowRunResponse, workflowName: string): WorkflowRunMessage {
  const status = r.run?.status || "completed";
  const results = Array.isArray(r.results) ? r.results : [];
  const content =
    (typeof r.reply === "string" && r.reply.trim()) ||
    [
      `Workflow **${workflowName}** ${status}.`,
      "",
      ...results.map((step, i) => {
        const kind = String(step.kind || "");
        const name = String(step.name || STAGE_WORDS[kind] || "Stage");
        return `${i + 1}. ${name} — done`;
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
