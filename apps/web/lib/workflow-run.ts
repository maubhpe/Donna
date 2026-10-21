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

const WRITE_STAGES = new Set(["draft", "produce"]);
const listOf = (v: unknown): unknown[] => (Array.isArray(v) ? v : []);

/**
 * True when a stage's line reports a problem: it did not finish, a picked Skill or
 * Tool was refused or off, a call could not be made, or Draft / Produce saved no file.
 * The server stamps `problem` on each row (one source with its reply line); this
 * fallback mirrors it for rows without the flag.
 */
export function stageFailed(step: Record<string, unknown>): boolean {
  if (typeof step.problem === "boolean") return step.problem;
  const kind = String(step.kind || "");
  const refusedSkill =
    listOf(step.skills_refused).length > 0 ||
    listOf(step.skill_results).some((sr) => Boolean(sr && typeof sr === "object" && (sr as { denied?: unknown }).denied));
  if (MODEL_STAGES.has(kind)) {
    if (step.status !== "done") return true;
    if (refusedSkill || listOf(step.bound_tools_off).length > 0) return true;
    if (step.web_refused || step.read_only_refused) return true;
    if (WRITE_STAGES.has(kind) && listOf(step.outputs).length === 0) return true;
    if (kind === "research") {
      const runs = listOf(step.tool_runs) as Array<{ tool?: unknown; ok?: unknown }>;
      if (listOf(step.tools_refused).length > 0 || runs.some((r) => r && r.ok === false)) return true;
      // Listed the files but never searched or read them ("Listed N Matter Files but didn't search them").
      const okTools = new Set(runs.filter((r) => r && r.ok === true).map((r) => String(r.tool || "")));
      const searchedOrRead = ["vault_search", "grep_files", "read_file", "ocr_document", "cite"].some((t) =>
        okTools.has(t),
      );
      if (okTools.has("list_files") && !searchedOrRead) return true;
    }
    return false;
  }
  if (kind === "tabular_review") return Boolean(step.error);
  return Boolean(step.denied) || step.ok === false || refusedSkill;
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
