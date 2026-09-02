"use client";

import { FormEvent, useCallback, useEffect, useRef, useState } from "react";
import { api } from "./api";
import { type MatterRow, touchRecent } from "./recents";
import { streamChat, type ChatEvent } from "./stream";

type AgentRow = {
  id: string;
  name: string;
  kind: string;
  model_name?: string;
  enabled?: boolean;
};

type Msg = { id: string; role: string; content: string };

type PlanStep = { id: string; worker_type?: string; instruction?: string; status?: string };

type WorkflowRow = { id: string; name: string; enabled?: boolean };

/** Closed-tool quick actions — local skills only (no web_search / fetch_url). */
const QUICK_ACTIONS: { id: string; label: string; prompt: string }[] = [
  {
    id: "cite_sources",
    label: "Cite sources",
    prompt:
      "Using the cite_sources skill, attach vault quote locators (file and span) to the claims in the current matter context. Stay closed-tool; do not use web_search or fetch_url.",
  },
  {
    id: "search_vault",
    label: "Search vault",
    prompt:
      "Using the search_vault skill, search this matter's vault for material relevant to the question below and return locators for citation. Stay closed-tool; do not use web_search or fetch_url.\n\nQuestion: ",
  },
  {
    id: "read_matter_files",
    label: "Read matter files",
    prompt:
      "Using the read_matter_files skill, list and read the documents in this matter's data room, then summarize what is available for work. Stay closed-tool; do not use web_search or fetch_url.",
  },
  {
    id: "write_deliverable",
    label: "Write deliverable",
    prompt:
      "Using the write_deliverable skill, draft a matter deliverable into the local output folder from the vault and chat context. Stay closed-tool; do not use web_search, fetch_url, HTTP, Graph, or MCP.",
  },
];

export function LegalAssistant({
  resumeConvoId = "",
  resumeMatterId = "",
}: {
  resumeConvoId?: string;
  resumeMatterId?: string;
} = {}) {
  const [error, setError] = useState("");
  const [ready, setReady] = useState(false);
  const [matterId, setMatterId] = useState("");
  const [convoId, setConvoId] = useState("");
  const [model, setModel] = useState("unconfigured");
  const [models, setModels] = useState<string[]>(["unconfigured"]);
  const [messages, setMessages] = useState<Msg[]>([]);
  const [draft, setDraft] = useState("");
  const [pending, setPending] = useState(false);
  const [runId, setRunId] = useState("");
  const [planSteps, setPlanSteps] = useState<PlanStep[]>([]);
  const [planStatus, setPlanStatus] = useState("");
  const [workflows, setWorkflows] = useState<WorkflowRow[]>([]);
  const [workflowId, setWorkflowId] = useState("");
  const [uploading, setUploading] = useState(false);
  const [uploadNote, setUploadNote] = useState("");
  const bottom = useRef<HTMLDivElement>(null);
  const fileInput = useRef<HTMLInputElement>(null);
  const draftRef = useRef<HTMLTextAreaElement>(null);

  useEffect(() => {
    bottom.current?.scrollIntoView({ block: "end" });
  }, [messages, pending, planSteps]);

  const boot = useCallback(async () => {
    setError("");
    const agentsRes = await api<{ agents: AgentRow[] }>("/agents").catch(() => ({ agents: [] as AgentRow[] }));
    let agents = agentsRes.agents || [];
    let cos = agents.find((a) => a.kind === "chief_of_staff" && a.enabled !== false);
    if (!cos) {
      try {
        await api("/agents", {
          method: "POST",
          body: JSON.stringify({
            name: "Legal Assistant",
            kind: "chief_of_staff",
            worker_type: "chief_of_staff",
            enabled: true,
          }),
        });
        agents = (await api<{ agents: AgentRow[] }>("/agents")).agents || [];
        cos = agents.find((a) => a.kind === "chief_of_staff");
      } catch (err) {
        setError(err instanceof Error ? err.message : "Chief of Staff is not configured");
      }
    }
    const names = Array.from(
      new Set(agents.map((a) => a.model_name).filter((n): n is string => Boolean(n))),
    );
    setModels(names.length ? names : ["unconfigured"]);
    if (cos?.model_name) setModel(cos.model_name);

    const listed = await api<{ matters: MatterRow[] }>("/matters");
    let matter =
      (resumeMatterId && (listed.matters || []).find((m) => m.id === resumeMatterId)) ||
      (listed.matters || []).find((m) => m.title === "Legal Assistant") ||
      listed.matters?.[0];
    if (!matter) {
      const created = await api<{ matter: { id: string; title: string } }>("/matters", {
        method: "POST",
        body: JSON.stringify({ title: "Legal Assistant" }),
      });
      matter = { id: created.matter.id, title: created.matter.title };
    }
    setMatterId(matter.id);
    touchRecent(matter.id);

    if (resumeConvoId) {
      setConvoId(resumeConvoId);
      const hist = await api<{ messages: Msg[]; model_name?: string }>(
        `/conversations/${resumeConvoId}/messages`,
      );
      setMessages(hist.messages || []);
      if (hist.model_name) setModel(hist.model_name);
    } else {
      const convos = await api<{ conversations: { id: string; model_name?: string }[] }>(
        `/matters/${matter.id}/conversations`,
      );
      const latest = (convos.conversations || []).at(-1);
      if (latest) {
        setConvoId(latest.id);
        if (latest.model_name) setModel(latest.model_name);
        const hist = await api<{ messages: Msg[]; model_name?: string }>(
          `/conversations/${latest.id}/messages`,
        );
        setMessages(hist.messages || []);
        if (hist.model_name) setModel(hist.model_name);
      }
    }

    const wf = await api<{ workflows: WorkflowRow[] }>("/workflows").catch(() => ({ workflows: [] as WorkflowRow[] }));
    const enabled = (wf.workflows || []).filter((w) => w.enabled !== false);
    setWorkflows(enabled);

    setReady(true);
  }, [resumeConvoId, resumeMatterId]);

  useEffect(() => {
    boot().catch((err) => setError(err instanceof Error ? err.message : "load failed"));
  }, [boot]);

  async function send(extra: Record<string, unknown> = {}) {
    if (!matterId) return;
    const text = typeof extra.text === "string" ? extra.text : draft.trim();
    if (!text && !extra.action) return;
    setError("");
    setPending(true);
    if (!extra.action) {
      setDraft("");
      setMessages((m) => [...m, { id: `local-${Date.now()}`, role: "user", content: text }]);
    }
    let assistant = "";
    try {
      await streamChat(
        matterId,
        {
          text,
          conversation_id: convoId || null,
          run: false,
          ...extra,
        },
        (ev: ChatEvent) => {
          if (ev.type === "meta") {
            if (ev.conversation_id) setConvoId(ev.conversation_id);
            if (ev.model) setModel(ev.model);
            if (ev.run_id) setRunId(ev.run_id);
          }
          if (ev.type === "plan") {
            setPlanSteps(ev.steps || []);
            setPlanStatus(ev.run?.status || ev.status || "");
            if (ev.run?.id) setRunId(ev.run.id);
          }
          if (ev.type === "token" && ev.text) {
            assistant += ev.text;
            setMessages((m) => {
              const next = [...m];
              const last = next[next.length - 1];
              if (last && last.id === "stream") {
                next[next.length - 1] = { ...last, content: assistant };
              } else {
                next.push({ id: "stream", role: "assistant", content: assistant });
              }
              return next;
            });
          }
          if (ev.type === "error" && ev.error) {
            assistant = assistant || ev.error;
            setError(ev.error);
          }
          if (ev.type === "done") {
            if (ev.conversation_id) setConvoId(ev.conversation_id);
            if (ev.model) setModel(ev.model);
            if (ev.run_id) setRunId(ev.run_id);
            if (ev.status) setPlanStatus(ev.status);
          }
        },
      );
    } catch (err) {
      setError(err instanceof Error ? err.message : "chat failed");
    } finally {
      setPending(false);
    }
  }

  function onSubmit(e: FormEvent) {
    e.preventDefault();
    void send();
  }

  function applyQuickAction(action: (typeof QUICK_ACTIONS)[number], sendNow: boolean) {
    if (sendNow && !action.prompt.endsWith("Question: ")) {
      void send({ text: action.prompt });
      return;
    }
    setDraft(action.prompt);
    requestAnimationFrame(() => {
      const el = draftRef.current;
      if (!el) return;
      el.focus();
      const len = action.prompt.length;
      el.setSelectionRange(len, len);
    });
  }

  function onPickWorkflow(id: string) {
    setWorkflowId(id);
    const wf = workflows.find((w) => w.id === id);
    if (!wf) return;
    const prompt = `Run the local workflow "${wf.name}" on this matter using only enabled closed-tool skills already available in Donna. Do not use web_search, fetch_url, HTTP, Graph, or MCP. Summarize each step and wait for approval if a plan is required.`;
    setDraft(prompt);
    requestAnimationFrame(() => draftRef.current?.focus());
  }

  async function onUploadSelected(fileList: FileList | null) {
    if (!fileList?.length) return;
    if (!matterId) {
      setError("Matter is not ready for upload");
      return;
    }
    setUploading(true);
    setUploadNote("");
    setError("");
    const names: string[] = [];
    try {
      for (const file of Array.from(fileList)) {
        const fd = new FormData();
        fd.append("upload", file);
        const res = await api<{ file: { id: string; filename: string; deduped?: boolean } }>(
          `/matters/${matterId}/files`,
          { method: "POST", body: fd },
        );
        names.push(res.file?.filename || file.name);
      }
      setUploadNote(
        names.length === 1
          ? `Uploaded ${names[0]} into this matter vault.`
          : `Uploaded ${names.length} files into this matter vault.`,
      );
    } catch (err) {
      setError(err instanceof Error ? err.message : "Upload failed");
    } finally {
      setUploading(false);
      if (fileInput.current) fileInput.current.value = "";
    }
  }

  const empty = messages.length === 0;
  const canCompose = ready && !pending;

  return (
    <div className="chat">
      <div className="chat-thread">
        {empty ? (
          <div className="chat-empty">
            <p className="chat-prompt">What&apos;s the Matter?</p>
            <p className="chat-empty-hint muted">
              Compose a question, attach files to this matter, or start from a local skill or workflow.
            </p>
            <div className="chat-quick" role="group" aria-label="Quick actions">
              {QUICK_ACTIONS.map((action) => (
                <button
                  key={action.id}
                  className="chat-chip"
                  type="button"
                  disabled={!canCompose}
                  onClick={() => applyQuickAction(action, action.id !== "search_vault")}
                >
                  {action.label}
                </button>
              ))}
            </div>
          </div>
        ) : null}
        {messages.map((m) => (
          <div key={m.id} className={m.role === "user" ? "chat-bubble user" : "chat-bubble"}>
            <p>{m.content}</p>
          </div>
        ))}
        {planSteps.length ? (
          <div className="chat-plan">
            <p className="muted">Plan {planStatus}</p>
            <ol>
              {planSteps.map((s) => (
                <li key={s.id}>
                  {s.worker_type} {s.instruction} {s.status}
                </li>
              ))}
            </ol>
            {runId && planStatus && planStatus !== "rejected" && planStatus !== "completed" ? (
              <div className="row">
                <button className="btn primary" type="button" disabled={pending} onClick={() => void send({ action: "approve", run_id: runId, text: "approve" })}>
                  Approve
                </button>
                <button className="btn" type="button" disabled={pending} onClick={() => void send({ action: "reject", run_id: runId, text: "reject" })}>
                  Reject
                </button>
              </div>
            ) : null}
          </div>
        ) : null}
        {uploadNote ? <p className="muted chat-upload-note">{uploadNote}</p> : null}
        {error ? (
          <p className="danger" role="alert">
            {error}
          </p>
        ) : null}
        <div ref={bottom} />
      </div>
      <form className="chat-composer" onSubmit={onSubmit}>
        {!empty ? (
          <div className="chat-quick chat-quick-inline" role="group" aria-label="Quick actions">
            {QUICK_ACTIONS.map((action) => (
              <button
                key={action.id}
                className="chat-chip"
                type="button"
                disabled={!canCompose}
                onClick={() => applyQuickAction(action, false)}
              >
                {action.label}
              </button>
            ))}
          </div>
        ) : null}
        <div className="chat-tools">
          <label className="field model-field">
            Model
            <select value={model} onChange={(e) => setModel(e.target.value)} disabled={!models.length}>
              {models.map((m) => (
                <option key={m} value={m}>
                  {m}
                </option>
              ))}
            </select>
          </label>
          <label className="field workflow-field">
            Workflow
            <select
              value={workflowId}
              onChange={(e) => onPickWorkflow(e.target.value)}
              disabled={!canCompose || workflows.length === 0}
            >
              <option value="">{workflows.length ? "Seed a workflow…" : "No workflows"}</option>
              {workflows.map((w) => (
                <option key={w.id} value={w.id}>
                  {w.name}
                </option>
              ))}
            </select>
          </label>
        </div>
        <textarea
          ref={draftRef}
          value={draft}
          onChange={(e) => setDraft(e.target.value)}
          rows={3}
          disabled={!ready || pending}
          placeholder={ready ? "Ask about this matter…" : "Loading"}
        />
        <div className="chat-actions">
          <input
            ref={fileInput}
            type="file"
            className="sr-only"
            multiple
            disabled={!canCompose || uploading}
            onChange={(e) => void onUploadSelected(e.target.files)}
          />
          <button
            className="btn"
            type="button"
            disabled={!canCompose || uploading}
            onClick={() => fileInput.current?.click()}
          >
            {uploading ? "Uploading…" : "Upload"}
          </button>
          <button className="btn primary" type="submit" disabled={!ready || pending || !draft.trim()}>
            Send
          </button>
        </div>
      </form>
    </div>
  );
}
