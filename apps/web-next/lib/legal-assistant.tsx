"use client";

import { FormEvent, KeyboardEvent, useCallback, useEffect, useRef, useState } from "react";
import { api } from "./api";
import * as Icon from "./icons";
import { type MatterRow, touchRecent } from "./recents";
import { streamChat, type ChatEvent } from "./stream";

type AgentRow = {
  id: string;
  name: string;
  kind: string;
  model_name?: string;
  enabled?: boolean;
};

type CitationPin = {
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

type Msg = { id: string; role: string; content: string; citations?: CitationPin[] };

type PlanStep = {
  id: string;
  worker_type?: string;
  label?: string;
  instruction?: string;
  detail?: string;
  status?: string;
  order?: number;
};

type JournalRun = {
  id: string;
  status: string;
  title?: string;
  playbook_key?: string | null;
  workforce_mode?: boolean;
  steps: PlanStep[];
};

type WorkflowRow = { id: string; name: string; enabled?: boolean };

type PlaybookRow = {
  key: string;
  name: string;
  description?: string;
  steps?: { label: string; detail?: string; gate?: boolean; task_class?: string }[];
};

type PromoteProposal = {
  id: string;
  status: string;
  title: string;
  collection_key?: string;
  scrub_preview?: string;
  can_approve?: boolean;
  in_libraries?: boolean;
  library_item_id?: string | null;
  review_note?: string;
  matter_id?: string;
};

type LibraryCollection = { key: string; name: string; description?: string };

const WORKER_LABELS: Record<string, string> = {
  retriever: "Retrieve sources",
  reviewer: "Review",
  drafter: "Draft",
  researcher: "Research",
  ingest: "Ingest",
  playbook: "Playbook",
  chief_of_staff: "Coordinate",
};

function stepLabel(s: PlanStep): string {
  if (s.label?.trim()) return s.label.trim();
  const w = (s.worker_type || "").toLowerCase();
  if (w && WORKER_LABELS[w]) return WORKER_LABELS[w];
  if (s.worker_type) return s.worker_type.replace(/_/g, " ");
  return "Step";
}

function isPlanGate(status: string): boolean {
  return status === "planned" || status === "awaiting_approval" || status === "awaiting_human";
}

function isRunning(status: string): boolean {
  return status === "running" || status === "approved" || status === "queued";
}


function pinLabel(c: CitationPin): string {
  const name = (c.filename || "vault").trim();
  const loc = (c.locator || "").trim();
  const span =
    c.start != null && c.end != null ? ` [${c.start}:${c.end}]` : c.ordinal != null ? ` · chunk ${c.ordinal}` : "";
  return `${name}${loc ? ` ${loc}` : ""}${span}`.trim();
}

async function openCitationPin(pin: CitationPin, setPreview: (v: { label: string; text: string } | null) => void) {
  if (!pin.file_id) {
    setPreview({ label: pinLabel(pin), text: pin.snippet || pin.quote || "No vault file on this pin." });
    return;
  }
  const qs = new URLSearchParams();
  if (pin.chunk_id) qs.set("chunk_id", pin.chunk_id);
  if (pin.ordinal != null) qs.set("ordinal", String(pin.ordinal));
  if (pin.locator) qs.set("locator", pin.locator);
  if (pin.start != null) qs.set("start", String(pin.start));
  if (pin.end != null) qs.set("end", String(pin.end));
  try {
    const r = await api<{
      filename?: string;
      locator?: string;
      span?: string;
      text?: string;
      start?: number | null;
      end?: number | null;
    }>(`/files/${pin.file_id}/span?${qs.toString()}`);
    const body = (r.span || r.text || pin.snippet || pin.quote || "").trim();
    setPreview({
      label: `${r.filename || pin.filename || "vault"}${r.locator ? ` · ${r.locator}` : ""}`,
      text: body || "No Postgres chunk text for this pin.",
    });
  } catch (err) {
    setPreview({
      label: pinLabel(pin),
      text: err instanceof Error ? err.message : "Could not load citation span",
    });
  }
}

const VAULT_HINT_KEY = "donna.matterVaultHelperSeen";
const FIRST_PLAYBOOK_KEY = "donna.firstPlaybookDone";
const WORKFORCE_KEY = "donna.workforceMode";

/** Closed-tool quick actions — local skills only (no web_search / fetch_url). */
const QUICK_ACTIONS: { id: string; label: string; prompt: string }[] = [
  {
    id: "cite_sources",
    label: "Cite",
    prompt:
      "Using the cite_sources skill, attach vault quote locators (file and span) to the claims in the current matter context. Stay closed-tool; do not use web_search or fetch_url.",
  },
  {
    id: "search_vault",
    label: "Search libraries",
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
    label: "Draft deliverable",
    prompt:
      "Using the write_deliverable skill, draft a matter deliverable into the local output folder from the vault and chat context. Stay closed-tool; do not use web_search, fetch_url, HTTP, Graph, or MCP.",
  },
];

function syncMatterQuery(matterId: string, convoId?: string | null) {
  if (typeof window === "undefined") return;
  const url = new URL(window.location.href);
  if (matterId) url.searchParams.set("matter", matterId);
  else url.searchParams.delete("matter");
  if (convoId) url.searchParams.set("convo", convoId);
  else url.searchParams.delete("convo");
  // Home pane stays query-less for pane=.
  url.searchParams.delete("pane");
  window.history.replaceState(null, "", `${url.pathname}${url.search}${url.hash}`);
}

export function LegalAssistant({
  resumeConvoId = "",
  resumeMatterId = "",
}: {
  resumeConvoId?: string;
  resumeMatterId?: string;
} = {}) {
  const [error, setError] = useState("");
  const [ready, setReady] = useState(false);
  const [matters, setMatters] = useState<MatterRow[]>([]);
  const [matterId, setMatterId] = useState("");
  const [matterTitle, setMatterTitle] = useState("");
  const [convoId, setConvoId] = useState("");
  const [model, setModel] = useState("unconfigured");
  const [models, setModels] = useState<string[]>(["unconfigured"]);
  const [messages, setMessages] = useState<Msg[]>([]);
  const [draft, setDraft] = useState("");
  const [pending, setPending] = useState(false);
  const [runId, setRunId] = useState("");
  const [planSteps, setPlanSteps] = useState<PlanStep[]>([]);
  const [planStatus, setPlanStatus] = useState("");
  const [journalRunId, setJournalRunId] = useState("");
  const [runSource, setRunSource] = useState<"journal" | "orchestrate" | "">("");
  const [workflows, setWorkflows] = useState<WorkflowRow[]>([]);
  const [workflowId, setWorkflowId] = useState("");
  const [playbooks, setPlaybooks] = useState<PlaybookRow[]>([]);
  const [playbookKey, setPlaybookKey] = useState("");
  const [showFirstPlaybook, setShowFirstPlaybook] = useState(false);
  const [workforceMode, setWorkforceMode] = useState(false);
  const [runWorkforce, setRunWorkforce] = useState(false);
  const [promoteOpen, setPromoteOpen] = useState(false);
  const [promoteTitle, setPromoteTitle] = useState("");
  const [promotePreview, setPromotePreview] = useState("");
  const [promoteCollection, setPromoteCollection] = useState("precedents");
  const [libraryCollections, setLibraryCollections] = useState<LibraryCollection[]>([]);
  const [promoteProposals, setPromoteProposals] = useState<PromoteProposal[]>([]);
  const [uploading, setUploading] = useState(false);
  const [uploadNote, setUploadNote] = useState("");
  const [pinPreview, setPinPreview] = useState<{ label: string; text: string } | null>(null);
  const [showVaultHint, setShowVaultHint] = useState(false);
  const threadRef = useRef<HTMLDivElement>(null);
  const fileInput = useRef<HTMLInputElement>(null);
  const draftRef = useRef<HTMLTextAreaElement>(null);

  useEffect(() => {
    try {
      setShowVaultHint(localStorage.getItem(VAULT_HINT_KEY) !== "1");
      setShowFirstPlaybook(localStorage.getItem(FIRST_PLAYBOOK_KEY) !== "1");
      // Fail-closed: only explicit "1" enables Workforce (opt-in).
      setWorkforceMode(localStorage.getItem(WORKFORCE_KEY) === "1");
    } catch {
      setShowVaultHint(true);
      setShowFirstPlaybook(true);
      setWorkforceMode(false);
    }
  }, []);

  // Scroll only the conversation thread — never ancestors via scrollIntoView.
  useEffect(() => {
    const el = threadRef.current;
    if (!el) return;
    el.scrollTop = el.scrollHeight;
  }, [messages, pending, planSteps, planStatus, uploadNote, error, pinPreview, promoteProposals, promoteOpen]);

  function dismissVaultHint() {
    setShowVaultHint(false);
    try {
      localStorage.setItem(VAULT_HINT_KEY, "1");
    } catch {
      /* ignore */
    }
  }

  function resizeDraft() {
    const el = draftRef.current;
    if (!el) return;
    el.style.height = "auto";
    const max = 9 * 16; // ~9rem
    el.style.height = `${Math.min(el.scrollHeight, max)}px`;
  }

  useEffect(() => {
    resizeDraft();
  }, [draft]);

  const loadConversation = useCallback(async (id: string) => {
    const hist = await api<{ messages: Msg[]; model_name?: string }>(`/conversations/${id}/messages`);
    setMessages(
      (hist.messages || []).map((m) => ({
        ...m,
        citations: Array.isArray(m.citations) ? m.citations : [],
      })),
    );
    if (hist.model_name) setModel(hist.model_name);
  }, []);

  const openMatter = useCallback(
    async (matter: MatterRow, opts?: { keepConvo?: string }) => {
      setMatterId(matter.id);
      setMatterTitle(matter.title || "");
      touchRecent(matter.id);
      setPlanSteps([]);
      setPlanStatus("");
      setRunId("");
      setJournalRunId("");
      setRunSource("");
      setRunWorkforce(false);
      setUploadNote("");
      setPinPreview(null);
      setWorkflowId("");
      setPlaybookKey("");
      setPromoteOpen(false);
      setPromoteProposals([]);
      void api<{ proposals: PromoteProposal[] }>(
        `/libraries/proposals?matter_id=${encodeURIComponent(matter.id)}&status=proposed`,
      )
        .then((res) => setPromoteProposals(res.proposals || []))
        .catch(() => setPromoteProposals([]));
      if (opts?.keepConvo) {
        setConvoId(opts.keepConvo);
        syncMatterQuery(matter.id, opts.keepConvo);
        await loadConversation(opts.keepConvo);
        return;
      }
      syncMatterQuery(matter.id);
      setConvoId("");
      setMessages([]);
      const convos = await api<{ conversations: { id: string; model_name?: string }[] }>(
        `/matters/${matter.id}/conversations`,
      );
      const latest = (convos.conversations || []).at(-1);
      if (latest) {
        setConvoId(latest.id);
        if (latest.model_name) setModel(latest.model_name);
        await loadConversation(latest.id);
      }
    },
    [loadConversation],
  );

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
    const all = listed.matters || [];
    setMatters(all);
    let matter =
      (resumeMatterId && all.find((m) => m.id === resumeMatterId)) ||
      all.find((m) => m.title === "Legal Assistant") ||
      all[0];
    if (!matter) {
      const created = await api<{ matter: { id: string; title: string } }>("/matters", {
        method: "POST",
        body: JSON.stringify({ title: "Legal Assistant" }),
      });
      matter = { id: created.matter.id, title: created.matter.title };
      setMatters((prev) => [...prev, matter as MatterRow]);
    }

    if (resumeConvoId && resumeMatterId && matter.id === resumeMatterId) {
      await openMatter(matter, { keepConvo: resumeConvoId });
    } else {
      await openMatter(matter);
    }

    const wf = await api<{ workflows: WorkflowRow[] }>("/workflows").catch(() => ({
      workflows: [] as WorkflowRow[],
    }));
    const enabled = (wf.workflows || []).filter((w) => w.enabled !== false);
    setWorkflows(enabled);

    const pb = await api<{ playbooks: PlaybookRow[] }>("/playbooks").catch(() => ({
      playbooks: [] as PlaybookRow[],
    }));
    setPlaybooks(pb.playbooks || []);

    setReady(true);
  }, [openMatter, resumeConvoId, resumeMatterId]);

  useEffect(() => {
    boot().catch((err) => setError(err instanceof Error ? err.message : "load failed"));
  }, [boot]);

  async function send(extra: Record<string, unknown> = {}) {
    if (!matterId) {
      setError("Choose a matter before sending");
      return;
    }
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
            const nested = (ev as ChatEvent & { plan?: { steps?: PlanStep[] } }).plan?.steps;
            const steps = (ev.steps && ev.steps.length ? ev.steps : nested) || [];
            setPlanSteps(steps);
            setPlanStatus(ev.run?.status || ev.status || "");
            if (ev.run?.id) setRunId(ev.run.id);
            setRunSource("orchestrate");
            setJournalRunId("");
            setRunWorkforce(false);
          }
          if (ev.type === "citations" && Array.isArray(ev.citations)) {
            const pins = (ev.citations as CitationPin[]).filter((c) => c && (c.file_id || c.snippet || c.quote));
            setMessages((m) => {
              const next = [...m];
              const last = next[next.length - 1];
              if (last && (last.id === "stream" || last.role === "assistant")) {
                next[next.length - 1] = { ...last, citations: pins };
              } else {
                next.push({ id: "stream", role: "assistant", content: assistant, citations: pins });
              }
              return next;
            });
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

  function applyJournal(run: JournalRun) {
    setJournalRunId(run.id);
    setRunId(run.id);
    setRunSource("journal");
    setPlanStatus(run.status || "");
    setRunWorkforce(Boolean(run.workforce_mode));
    setPlanSteps(
      (run.steps || []).map((s, i) => ({
        id: s.id,
        label: s.label,
        detail: s.detail,
        instruction: s.detail || s.instruction,
        status: s.status,
        order: s.order ?? i,
      })),
    );
  }

  async function refreshPromoteProposals(mid: string) {
    if (!mid) {
      setPromoteProposals([]);
      return;
    }
    try {
      const res = await api<{ proposals: PromoteProposal[] }>(
        `/libraries/proposals?matter_id=${encodeURIComponent(mid)}&status=proposed`,
      );
      setPromoteProposals(res.proposals || []);
    } catch {
      setPromoteProposals([]);
    }
  }

  async function openPromoteForm() {
    if (!matterId) {
      setError("Choose a matter before proposing a promote to Libraries.");
      return;
    }
    setError("");
    setPromoteOpen(true);
    if (!promoteTitle) {
      setPromoteTitle(matterTitle ? `${matterTitle} — firm knowledge` : "Firm knowledge candidate");
    }
    if (!libraryCollections.length) {
      try {
        const res = await api<{ collections: LibraryCollection[] }>("/libraries/collections");
        setLibraryCollections(res.collections || []);
      } catch {
        setLibraryCollections([
          { key: "legislation", name: "Legislation" },
          { key: "forms", name: "Forms" },
          { key: "precedents", name: "Precedents" },
        ]);
      }
    }
  }

  async function submitPromotePropose() {
    if (!matterId || pending) return;
    setPending(true);
    setError("");
    try {
      const res = await api<{ proposal: PromoteProposal }>(`/matters/${matterId}/promote`, {
        method: "POST",
        body: JSON.stringify({
          title: promoteTitle || "Promote candidate",
          collection_key: promoteCollection || "precedents",
          source_kind: "knowledge",
          scrub_preview: promotePreview,
          journal_run_id: journalRunId || null,
        }),
      });
      setPromoteOpen(false);
      setPromotePreview("");
      if (res.proposal) {
        setPromoteProposals((prev) => [res.proposal, ...prev.filter((p) => p.id !== res.proposal.id)]);
      }
      await refreshPromoteProposals(matterId);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Propose promote failed");
    } finally {
      setPending(false);
    }
  }

  async function approvePromote(id: string) {
    if (pending) return;
    setPending(true);
    setError("");
    try {
      const res = await api<{ proposal: PromoteProposal }>(`/promote/${id}/approve`, {
        method: "POST",
        body: JSON.stringify({ review_note: "Approved & published to Libraries" }),
      });
      setPromoteProposals((prev) => prev.filter((p) => p.id !== id));
      if (res.proposal?.in_libraries) {
        setUploadNote("Published to Libraries (not indexed into firm RAG).");
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : "Promote approve failed");
    } finally {
      setPending(false);
    }
  }

  async function rejectPromote(id: string) {
    if (pending) return;
    setPending(true);
    setError("");
    try {
      await api(`/promote/${id}/reject`, {
        method: "POST",
        body: JSON.stringify({ review_note: "Sent back / rejected" }),
      });
      setPromoteProposals((prev) => prev.filter((p) => p.id !== id));
    } catch (err) {
      setError(err instanceof Error ? err.message : "Promote reject failed");
    } finally {
      setPending(false);
    }
  }

  function toggleWorkforce() {
    setWorkforceMode((prev) => {
      const next = !prev;
      try {
        localStorage.setItem(WORKFORCE_KEY, next ? "1" : "0");
      } catch {
        /* ignore */
      }
      return next;
    });
  }

  async function proposePlan() {
    if (!matterId || pending) return;
    setPending(true);
    setError("");
    try {
      const res = await api<{ run: JournalRun }>(`/matters/${matterId}/runs`, {
        method: "POST",
        body: JSON.stringify({
          propose: true,
          title: workforceMode ? "Workforce plan" : "Proposed plan",
          conversation_id: convoId || null,
          model_name: model || "",
          workforce: workforceMode === true,
        }),
      });
      if (res.run) applyJournal(res.run);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Propose plan failed");
    } finally {
      setPending(false);
    }
  }

  async function approveJournal() {
    if (!journalRunId || pending) return;
    setPending(true);
    setError("");
    try {
      const res = await api<{ run: JournalRun }>(`/journal/runs/${journalRunId}/approve`, {
        method: "POST",
        body: JSON.stringify({ execute: true }),
      });
      if (res.run) {
        applyJournal(res.run);
        if (res.run.status === "completed" && res.run.playbook_key) markFirstPlaybookDone();
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : "Approve failed");
    } finally {
      setPending(false);
    }
  }

  async function cancelJournal() {
    if (!journalRunId || pending) return;
    setPending(true);
    setError("");
    try {
      const res = await api<{ run: JournalRun }>(`/journal/runs/${journalRunId}/cancel`, {
        method: "POST",
        body: JSON.stringify({ reason: "Cancelled from Legal Assistant" }),
      });
      if (res.run) applyJournal(res.run);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Cancel failed");
    } finally {
      setPending(false);
    }
  }

  function markFirstPlaybookDone() {
    setShowFirstPlaybook(false);
    try {
      localStorage.setItem(FIRST_PLAYBOOK_KEY, "1");
    } catch {
      /* ignore */
    }
  }

  async function startPlaybook(key: string) {
    if (!matterId || pending || !key) return;
    setPending(true);
    setError("");
    setPlaybookKey(key);
    try {
      const res = await api<{ run: JournalRun; playbook?: PlaybookRow }>(
        `/matters/${matterId}/playbooks/${encodeURIComponent(key)}/run`,
        {
          method: "POST",
          body: JSON.stringify({
            conversation_id: convoId || null,
            model_name: model || "",
            workforce: workforceMode === true,
          }),
        },
      );
      if (res.run) applyJournal(res.run);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Start playbook failed");
    } finally {
      setPending(false);
    }
  }

  function onPickPlaybook(key: string) {
    setPlaybookKey(key);
    if (!key) return;
    void startPlaybook(key);
  }

  async function handleComposerIntent(raw: string): Promise<boolean> {
    const text = raw.trim();
    if (!text.startsWith("/")) return false;
    if (!matterId) {
      setError("Choose a matter before starting a playbook");
      return true;
    }
    try {
      const res = await api<{ playbook: PlaybookRow | null }>("/playbooks/resolve", {
        method: "POST",
        body: JSON.stringify({ text }),
      });
      if (!res.playbook?.key) {
        setError("No playbook matched that command. Try /nda or /playbook nda.");
        return true;
      }
      setDraft("");
      await startPlaybook(res.playbook.key);
      return true;
    } catch (err) {
      setError(err instanceof Error ? err.message : "Playbook command failed");
      return true;
    }
  }

  function onSubmit(e: FormEvent) {
    e.preventDefault();
    const text = draft.trim();
    if (text.startsWith("/")) {
      void handleComposerIntent(text);
      return;
    }
    void send();
  }

  function onDraftKeyDown(e: KeyboardEvent<HTMLTextAreaElement>) {
    if (e.key === "Enter" && !e.shiftKey) {
      e.preventDefault();
      const text = draft.trim();
      if (!ready || pending || !text) return;
      if (text.startsWith("/")) {
        void handleComposerIntent(text);
        return;
      }
      if (matterId) void send();
    }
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
      resizeDraft();
    });
  }

  function onPickWorkflow(id: string) {
    setWorkflowId(id);
    const wf = workflows.find((w) => w.id === id);
    if (!wf) return;
    const prompt = `Run the local workflow "${wf.name}" on this matter using only enabled closed-tool skills already available in Donna. Do not use web_search, fetch_url, HTTP, Graph, or MCP. Summarize each step and wait for approval if a plan is required.`;
    setDraft(prompt);
    requestAnimationFrame(() => {
      draftRef.current?.focus();
      resizeDraft();
    });
  }

  async function onMatterChange(nextId: string) {
    if (!nextId) {
      setMatterId("");
      setMatterTitle("");
      setConvoId("");
      setMessages([]);
      syncMatterQuery("");
      return;
    }
    const matter = matters.find((m) => m.id === nextId);
    if (!matter) return;
    setReady(false);
    try {
      await openMatter(matter);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to switch matter");
    } finally {
      setReady(true);
    }
  }

  async function onUploadSelected(fileList: FileList | null) {
    if (!fileList?.length) return;
    if (!matterId) {
      setError("Choose a matter before uploading — uploads go into that matter’s vault.");
      return;
    }
    dismissVaultHint();
    setUploading(true);
    setUploadNote("");
    setError("");
    const names: string[] = [];
    try {
      for (const file of Array.from(fileList)) {
        const fd = new FormData();
        fd.append("upload", file);
        const res = await api<{
          file: {
            id: string;
            filename: string;
            deduped?: boolean;
            chunk_count?: number;
            ingest_engine?: string;
          };
        }>(`/matters/${matterId}/files`, { method: "POST", body: fd });
        const fname = res.file?.filename || file.name;
        const engine = res.file?.ingest_engine;
        const chunks = res.file?.chunk_count;
        const extra =
          res.file?.deduped
            ? " (already in vault)"
            : engine
              ? ` · ${engine}${typeof chunks === "number" ? ` · ${chunks} chunk${chunks === 1 ? "" : "s"}` : ""}`
              : "";
        names.push(`${fname}${extra}`);
      }
      setUploadNote(
        names.length === 1
          ? `Ingested ${names[0]} into ${matterTitle || "this matter"} vault (matter RAG).`
          : `Ingested ${names.length} files into ${matterTitle || "this matter"} vault (matter RAG).\n${names.join("\n")}`,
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
  const canUpload = canCompose && !uploading && Boolean(matterId);
  const chipLabel = matterTitle || "Choose a matter";
  const placeholder = !ready
    ? "Loading"
    : matterId
      ? `Ask about ${matterTitle || "this matter"}…`
      : "Choose a matter to start…";

  return (
    <div className="chat">
      <div className="chat-matter-bar">
        <div className="chat-matter-chip">
          <label htmlFor="la-matter-vault">Matter Vault</label>
          <select
            id="la-matter-vault"
            value={matterId}
            disabled={!ready}
            aria-label="Matter vault target"
            onChange={(e) => void onMatterChange(e.target.value)}
          >
            {!matterId ? <option value="">Choose a matter</option> : null}
            {matters.map((m) => (
              <option key={m.id} value={m.id}>
                {m.title || "Untitled matter"}
              </option>
            ))}
          </select>
        </div>
        {showVaultHint ? (
          <p className="muted chat-matter-hint">
            Files you upload land in this matter’s vault.{" "}
            <button className="text-btn" type="button" onClick={dismissVaultHint}>
              Got it
            </button>
          </p>
        ) : (
          <p className="muted chat-matter-hint" aria-live="polite">
            Uploads → {chipLabel}
          </p>
        )}
      </div>

      <div className="chat-thread" ref={threadRef}>
        {empty ? (
          <div className="chat-empty">
            <p className="chat-prompt">What&apos;s the Matter?</p>
            <p className="chat-empty-hint muted">
              Compose a question, attach files to this matter, or start a playbook (/nda · /playbook).
            </p>
            {showFirstPlaybook ? (
              <div className="chat-plan" style={{ marginTop: "1rem", textAlign: "left" }}>
                {!matterId ? (
                  <p className="muted">Choose a matter first to run a playbook.</p>
                ) : playbooks.length ? (
                  <>
                    <div className="chat-plan-head">
                      <strong>Run your first playbook</strong>
                      <button className="text-btn" type="button" onClick={markFirstPlaybookDone}>
                        Dismiss
                      </button>
                    </div>
                    <p className="muted chat-step-detail">
                      Example: Run the NDA playbook on this matter
                    </p>
                    <div className="row chat-plan-actions">
                      <button
                        className="btn primary"
                        type="button"
                        disabled={pending}
                        onClick={() => void startPlaybook(playbooks.find((p) => p.key === "nda")?.key || playbooks[0].key)}
                      >
                        Run {playbooks.find((p) => p.key === "nda")?.name || playbooks[0].name}
                      </button>
                    </div>
                  </>
                ) : (
                  <p className="muted">
                    No playbooks are installed yet. Ask an admin to add YAML under config/playbooks.
                  </p>
                )}
              </div>
            ) : null}
          </div>
        ) : null}
        {messages.map((m) => (
          <div key={m.id} className={m.role === "user" ? "chat-bubble user" : "chat-bubble"}>
            <p>{m.content}</p>
            {m.role !== "user" && m.citations && m.citations.some((c) => c.file_id || c.snippet || c.quote) ? (
              <div className="chat-cites" aria-label="Citations">
                {m.citations
                  .filter((c) => c.file_id || c.snippet || c.quote)
                  .map((c, i) => (
                    <button
                      key={`${m.id}-cite-${c.chunk_id || c.file_id || i}`}
                      type="button"
                      className="chat-cite-pin"
                      title={c.snippet || c.quote || pinLabel(c)}
                      onClick={() => void openCitationPin(c, setPinPreview)}
                    >
                      <span className="chat-cite-label">{pinLabel(c)}</span>
                      {c.snippet || c.quote ? (
                        <span className="chat-cite-snippet muted">{(c.snippet || c.quote || "").slice(0, 160)}</span>
                      ) : null}
                    </button>
                  ))}
              </div>
            ) : null}
          </div>
        ))}
        {pinPreview ? (
          <div className="chat-pin-preview" role="region" aria-label="Citation preview">
            <div className="chat-pin-preview-head">
              <strong>{pinPreview.label}</strong>
              <button type="button" className="text-btn" onClick={() => setPinPreview(null)}>
                Close
              </button>
            </div>
            <pre className="chat-pin-preview-body">{pinPreview.text}</pre>
          </div>
        ) : null}
        {planSteps.length ? (
          <div className="chat-plan" aria-live="polite">
            <div className="chat-plan-head">
              <strong>
                {isPlanGate(planStatus)
                  ? planStatus === "awaiting_human"
                    ? "Approval needed"
                    : runWorkforce
                      ? "Workforce plan"
                      : "Plan"
                  : runWorkforce
                    ? "Workforce run"
                    : "Run"}
              </strong>
              <span className="muted chat-plan-status">
                {runWorkforce ? "workforce · " : ""}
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
                    planSteps.find((s) => s.status !== "completed" && s.status !== "failed" && s.status !== "cancelled") ||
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
            {!isPlanGate(planStatus)
              ? planSteps.map((s) => (
                  <div key={s.id} className="chat-step-card">
                    <div className="chat-step-card-head">
                      <strong>{stepLabel(s)}</strong>
                      <span className="muted">{s.status || ""}</span>
                    </div>
                    {s.detail || s.instruction ? (
                      <p className="chat-step-card-body">{s.detail || s.instruction}</p>
                    ) : null}
                  </div>
                ))
              : null}
            {runId && isPlanGate(planStatus) ? (
              <div className="row chat-plan-actions">
                <button
                  className="btn primary"
                  type="button"
                  disabled={pending}
                  onClick={() =>
                    runSource === "journal"
                      ? void approveJournal()
                      : void send({ action: "approve", run_id: runId, text: "approve", run: true })
                  }
                >
                  Approve &amp; run
                </button>
                <button
                  className="btn"
                  type="button"
                  disabled={pending}
                  onClick={() =>
                    runSource === "journal"
                      ? void cancelJournal()
                      : void send({ action: "reject", run_id: runId, text: "reject" })
                  }
                >
                  Cancel
                </button>
              </div>
            ) : null}
          </div>
        ) : null}
        {promoteOpen ? (
          <div className="chat-plan promote-card" aria-live="polite">
            <div className="chat-plan-head">
              <strong>Propose promote to Libraries</strong>
              <span className="muted chat-plan-status">human gate</span>
            </div>
            <p className="muted">
              Request partner approval before anything lands in firm Libraries. Nothing is published
              while pending.
            </p>
            <label className="field">
              Title
              <input
                value={promoteTitle}
                onChange={(e) => setPromoteTitle(e.target.value)}
                placeholder="Short firm-knowledge title"
              />
            </label>
            <label className="field">
              Collection
              <select
                value={promoteCollection}
                onChange={(e) => setPromoteCollection(e.target.value)}
                aria-label="Library collection"
              >
                {(libraryCollections.length
                  ? libraryCollections
                  : [
                      { key: "legislation", name: "Legislation" },
                      { key: "forms", name: "Forms" },
                      { key: "precedents", name: "Precedents" },
                    ]
                ).map((c) => (
                  <option key={c.key} value={c.key}>
                    {c.name}
                  </option>
                ))}
              </select>
            </label>
            <label className="field">
              Scrub preview
              <textarea
                value={promotePreview}
                onChange={(e) => setPromotePreview(e.target.value)}
                rows={4}
                placeholder="Paste the candidate text to review (secrets are redacted server-side)."
              />
            </label>
            <div className="row chat-plan-actions">
              <button
                className="btn primary"
                type="button"
                disabled={pending || !promoteTitle.trim() || !promotePreview.trim()}
                onClick={() => void submitPromotePropose()}
              >
                Request partner approval
              </button>
              <button className="btn" type="button" disabled={pending} onClick={() => setPromoteOpen(false)}>
                Cancel
              </button>
            </div>
          </div>
        ) : null}
        {promoteProposals.map((p) => (
          <div key={p.id} className="chat-plan promote-card" aria-live="polite">
            <div className="chat-plan-head">
              <strong>{p.title || "Promote candidate"}</strong>
              <span className="muted chat-plan-status">{p.status}</span>
            </div>
            <p className="muted">
              {p.in_libraries
                ? "Published to Libraries."
                : "Pending — not in Libraries until approved."}
              {p.collection_key ? ` Target: ${p.collection_key}.` : ""}
            </p>
            {p.scrub_preview ? (
              <pre className="promote-scrub-preview">{p.scrub_preview.slice(0, 1200)}</pre>
            ) : null}
            {p.status === "proposed" ? (
              <div className="row chat-plan-actions">
                {p.can_approve ? (
                  <>
                    <button
                      className="btn primary"
                      type="button"
                      disabled={pending}
                      onClick={() => void approvePromote(p.id)}
                    >
                      Approve &amp; publish
                    </button>
                    <button
                      className="btn"
                      type="button"
                      disabled={pending}
                      onClick={() => void rejectPromote(p.id)}
                    >
                      Reject
                    </button>
                  </>
                ) : (
                  <p className="muted">Waiting for partner / admin approval.</p>
                )}
              </div>
            ) : null}
          </div>
        ))}
        {uploadNote ? <p className="muted chat-upload-note">{uploadNote}</p> : null}
        {error ? (
          <p className="danger" role="alert">
            {error}
          </p>
        ) : null}
      </div>

      <form className="chat-composer" onSubmit={onSubmit}>
        <div className="chat-quick chat-quick-inline" role="group" aria-label="Quick actions">
          {QUICK_ACTIONS.map((action) => (
            <button
              key={action.id}
              className="chat-chip"
              type="button"
              disabled={!canCompose || !matterId}
              onClick={() => applyQuickAction(action, empty && action.id !== "search_vault")}
            >
              {action.label}
            </button>
          ))}
          <button
            className={workforceMode ? "chat-chip chat-chip-on" : "chat-chip"}
            type="button"
            aria-pressed={workforceMode}
            title={
              workforceMode
                ? "Workforce on — Propose plan uses specialist roles (opt-in). Click to turn off."
                : "Workforce off (default single-agent). Click to opt in to multi-specialist mode."
            }
            onClick={() => toggleWorkforce()}
          >
            Workforce{workforceMode ? ": On" : ""}
          </button>
          <button
            className="chat-chip"
            type="button"
            disabled={!canCompose || !matterId}
            onClick={() => void proposePlan()}
          >
            Propose plan
          </button>
          <button
            className="chat-chip"
            type="button"
            disabled={!canCompose || !matterId || pending}
            onClick={() => void openPromoteForm()}
            title="Propose promoting matter knowledge into firm Libraries (human-gated)"
          >
            Propose promote
          </button>
          {playbooks.some((p) => p.key === "nda") ? (
            <button
              className="chat-chip"
              type="button"
              disabled={!canCompose || !matterId || pending}
              onClick={() => void startPlaybook("nda")}
              title="Start the NDA playbook on this matter"
            >
              NDA
            </button>
          ) : null}
          {playbooks.length ? (
            <select
              value={playbookKey}
              aria-label="Playbooks"
              disabled={!canCompose || !matterId || pending}
              onChange={(e) => onPickPlaybook(e.target.value)}
            >
              <option value="">Playbooks…</option>
              {playbooks.map((p) => (
                <option key={p.key} value={p.key}>
                  {p.name}
                </option>
              ))}
            </select>
          ) : null}
          {workflows.length ? (
            <select
              value={workflowId}
              aria-label="Workflow"
              disabled={!canCompose || !matterId}
              onChange={(e) => onPickWorkflow(e.target.value)}
            >
              <option value="">Workflow…</option>
              {workflows.map((w) => (
                <option key={w.id} value={w.id}>
                  {w.name}
                </option>
              ))}
            </select>
          ) : null}
        </div>

        <div className="chat-composer-box">
          <textarea
            ref={draftRef}
            value={draft}
            onChange={(e) => setDraft(e.target.value)}
            onKeyDown={onDraftKeyDown}
            rows={1}
            disabled={!ready || pending}
            placeholder={placeholder}
            aria-label="Message"
          />
          <div className="chat-composer-toolbar">
            <input
              ref={fileInput}
              type="file"
              className="sr-only"
              multiple
              disabled={!canUpload}
              onChange={(e) => void onUploadSelected(e.target.files)}
            />
            <button
              className="chat-icon-btn"
              type="button"
              aria-label={uploading ? "Uploading" : "Upload to matter vault"}
              title={matterId ? "Upload to matter vault" : "Choose a matter to upload"}
              disabled={!canUpload}
              onClick={() => {
                if (!matterId) {
                  setError("Choose a matter before uploading — uploads go into that matter’s vault.");
                  return;
                }
                fileInput.current?.click();
              }}
            >
              <Icon.Plus />
            </button>

            <div className="chat-composer-model">
              <span className="sr-only">Model</span>
              <select
                value={model}
                onChange={(e) => setModel(e.target.value)}
                disabled={!models.length}
                aria-label="Model"
              >
                {models.map((m) => (
                  <option key={m} value={m}>
                    {m}
                  </option>
                ))}
              </select>
            </div>

            <span className="chat-composer-toolbar-spacer" aria-hidden />

            <button
              className="chat-icon-btn send"
              type="submit"
              aria-label="Send"
              disabled={!ready || pending || !draft.trim() || !matterId}
            >
              <Icon.ArrowUp />
            </button>
          </div>
        </div>
      </form>
    </div>
  );
}
