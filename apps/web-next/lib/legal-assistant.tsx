"use client";

import { DragEvent, FormEvent, KeyboardEvent, useCallback, useEffect, useMemo, useRef, useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Button } from "@/components/ui/button";
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select";
import { api, csrfToken } from "./api";
import { CitationChips } from "./citations";
import { AssistantMarkdown } from "./markdown";
import { queryKeys } from "./query";
import * as Icon from "./icons";
import { lastOpenMatter, type MatterRow, touchRecent } from "./recents";
import { streamChat, type ArtifactChip, type ChatEvent, type CitationPin } from "./stream";
import { WorkerTimeline, itemsFromWorkerEvents } from "./worker-timeline";
import { FillSheet, PreviewSheet, type MatterFileRow } from "./preview-fill";

type AgentRow = {
  id: string;
  name: string;
  kind: string;
  model_name?: string;
  provider_id?: string | null;
  enabled?: boolean;
};

type AssistantModel = {
  id: string;
  label: string;
  name: string;
  provider_id?: string;
  provider_name?: string;
};

type Msg = { id: string; role: string; content: string; citations?: CitationPin[]; artifacts?: ArtifactChip[] };

type PlanStep = {
  id: string;
  worker_type?: string;
  label?: string;
  instruction?: string;
  detail?: string;
  status?: string;
  order?: number;
};

type DebugEvent = {
  type: string;
  name?: string;
  status?: string;
  error?: string;
  skill?: string;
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
  legal_assistant: "Coordinate",
  chief_of_staff: "Coordinate",
};


function normalizeArtifact(raw: ArtifactChip | null | undefined): ArtifactChip | null {
  if (!raw || typeof raw !== "object") return null;
  const id = String(raw.id || raw.output_id || "").trim();
  const filename = String(raw.filename || "").trim() || "download";
  let download = String(raw.download_url || raw.url || "").trim();
  if (!download && id) download = `/v1/outputs/${id}/download`;
  if (!download) return null;
  return {
    id,
    filename,
    mime: raw.mime || "",
    download_url: download,
    byte_size: raw.byte_size,
    format: raw.format,
  };
}

async function downloadArtifact(art: ArtifactChip) {
  const href = art.download_url || art.url;
  if (!href) throw new Error("missing download url");
  const res = await fetch(href, { credentials: "include", headers: { "X-CSRF-Token": csrfToken() } });
  const buf = await res.arrayBuffer();
  if (!res.ok) {
    const text = new TextDecoder().decode(buf);
    let detail = res.statusText || "download failed";
    try {
      const data = JSON.parse(text) as { detail?: unknown };
      if (typeof data.detail === "string") detail = data.detail;
    } catch {
      if (text.trim()) detail = text.slice(0, 200);
    }
    throw new Error(detail);
  }
  const cd = res.headers.get("Content-Disposition") || "";
  const m = /filename="([^"]+)"/i.exec(cd);
  const filename = m?.[1] || art.filename || "download";
  const blob = new Blob([buf], { type: art.mime || "application/octet-stream" });
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = filename;
  document.body.appendChild(a);
  a.click();
  a.remove();
  URL.revokeObjectURL(url);
}

function DownloadChips({ artifacts }: { artifacts?: ArtifactChip[] }) {
  const chips = (artifacts || []).map(normalizeArtifact).filter(Boolean) as ArtifactChip[];
  if (!chips.length) return null;
  return (
    <div className="chat-downloads" aria-label="Downloads">
      {chips.map((art, i) => (
        <button
          key={`${art.id || art.download_url || art.filename}-${i}`}
          type="button"
          className="chat-download-chip"
          title={`Download ${art.filename}`}
          onClick={() => {
            void downloadArtifact(art).catch((err) => {
              console.error(err);
            });
          }}
        >
          {art.filename}
        </button>
      ))}
    </div>
  );
}

function stepLabel(s: PlanStep): string {
  if (s.label?.trim()) return s.label.trim();
  const w = (s.worker_type || "").toLowerCase();
  if (w && WORKER_LABELS[w]) return WORKER_LABELS[w];
  if (s.worker_type) return s.worker_type.replace(/_/g, " ");
  return "Step";
}

function isRunning(status: string): boolean {
  return status === "running" || status === "approved" || status === "queued";
}

function isTerminalPlan(status: string): boolean {
  return status === "completed" || status === "failed" || status === "cancelled" || status === "rejected";
}

const VAULT_HINT_KEY = "donna.matterVaultHelperSeen";
const FIRST_PLAYBOOK_KEY = "donna.firstPlaybookDone";
/** Legacy Team toggle key — cleared and ignored; LA always runs Single. */
const WORKFORCE_KEY = "donna.workforceMode";
/** Selected library collection keys (JSON string[]); empty = Library: None (fail-closed). */
const LIBRARY_COLLECTION_KEYS = "donna.libraryCollectionKeys";
/** Legacy single-key F4 storage — migrated into LIBRARY_COLLECTION_KEYS. */
const LIBRARY_COLLECTION_KEY = "donna.libraryCollectionKey";
/** Legacy L4 on/off flag — migrated once into LIBRARY_COLLECTION_KEYS. */
const LIBRARY_KEY_LEGACY = "donna.libraryRetrievalOn";
export const ASSISTANT_DEBUG_KEY = "donna.assistantDebug";
/** Sticky LA robot-picker model (picker id ``providerId::modelName``). */
export const ASSISTANT_MODEL_KEY = "donna.assistantModel";
const LIBRARY_NONE = "none";
const PLAYBOOK_NONE = "none";
const WORKFLOW_NONE = "none";

function readStoredLibraryKeys(): string[] {
  try {
    const rawMulti = (localStorage.getItem(LIBRARY_COLLECTION_KEYS) || "").trim();
    if (rawMulti) {
      const parsed = JSON.parse(rawMulti) as unknown;
      if (Array.isArray(parsed)) {
        return parsed.map((k) => String(k || "").trim()).filter(Boolean);
      }
    }
    const single = (localStorage.getItem(LIBRARY_COLLECTION_KEY) || "").trim();
    if (single && single !== LIBRARY_NONE) return [single];
    if (localStorage.getItem(LIBRARY_KEY_LEGACY) === "1") return [];
  } catch {
    /* ignore */
  }
  return [];
}

function persistLibraryKeys(keys: string[]) {
  try {
    localStorage.setItem(LIBRARY_COLLECTION_KEYS, JSON.stringify(keys));
    localStorage.setItem(LIBRARY_COLLECTION_KEY, keys[0] || "");
    localStorage.setItem(LIBRARY_KEY_LEGACY, keys.length ? "1" : "0");
  } catch {
    /* ignore */
  }
}

function readStoredAssistantModel(): string {
  try {
    return (localStorage.getItem(ASSISTANT_MODEL_KEY) || "").trim();
  } catch {
    return "";
  }
}

function persistAssistantModel(id: string) {
  try {
    const v = (id || "").trim();
    if (!v || v === "unconfigured") localStorage.removeItem(ASSISTANT_MODEL_KEY);
    else localStorage.setItem(ASSISTANT_MODEL_KEY, v);
  } catch {
    /* ignore */
  }
}

/** Map meta/stream model (picker id or bare name) onto an option id for the robot Select. */
function mapReturnedModel(returned: string, options: AssistantModel[], fallback: string): string {
  const raw = (returned || "").trim();
  if (!raw) return fallback;
  const hit =
    options.find((o) => o.id === raw) ||
    options.find((o) => o.name === raw) ||
    options.find((o) => o.label === raw);
  if (hit) return hit.id;
  // Keep sticky picker when server echoed a bare name that still matches current selection.
  const cur = options.find((o) => o.id === fallback);
  if (cur && (cur.name === raw || cur.label === raw)) return cur.id;
  return raw;
}

function libraryControlLabel(keys: string[], collections: LibraryCollection[]): string {
  const total = collections.length;
  if (!keys.length) return "Library: None";
  if (total > 0 && keys.length >= total) return "Library: All";
  return `Library: (${keys.length})`;
}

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
    label: "Libraries",
    prompt:
      "Using the search_vault skill, search this matter's vault for material relevant to the question below and return locators for citation. Stay closed-tool; do not use web_search or fetch_url.\n\nQuestion: ",
  },
  {
    id: "read_matter_files",
    label: "Matter files",
    prompt:
      "Using the read_matter_files skill, list and read the documents in this matter's data room, then summarize what is available for work. Stay closed-tool; do not use web_search or fetch_url.",
  },
  {
    id: "write_deliverable",
    label: "Draft",
    prompt:
      "Draft a matter deliverable. For markdown notes use write_deliverable/write_output; for DOCX/XLSX/PPTX/CSV or filling a Library Form-Template (e.g. form_f8 with client info) call produce_office. Stay closed-tool; do not use web_search, fetch_url, HTTP, Graph, or MCP.",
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

/** Prefer Display Name; else email local-part; else "there". */
function helloUserLabel(displayName?: string | null, email?: string | null): string {
  const name = (displayName || "").trim();
  if (name) return name;
  const local = (email || "").trim().split("@")[0]?.trim();
  if (local) return local;
  return "there";
}

export function LegalAssistant({
  resumeConvoId = "",
  resumeMatterId = "",
  displayName: displayNameProp = "",
  email: emailProp = "",
}: {
  resumeConvoId?: string;
  resumeMatterId?: string;
  /** Current login Display Name (from shell /auth/me). */
  displayName?: string;
  email?: string;
} = {}) {
  const [sessionDisplayName, setSessionDisplayName] = useState(displayNameProp);
  const [sessionEmail, setSessionEmail] = useState(emailProp);
  const queryClient = useQueryClient();
  const { data: matters = [] } = useQuery({
    queryKey: queryKeys.matters.all,
    queryFn: async () => {
      const r = await api<{ matters: MatterRow[] }>("/matters");
      return r.matters || [];
    },
  });
  const [error, setError] = useState("");
  const [ready, setReady] = useState(false);
  const [matterId, setMatterId] = useState("");
  const [matterTitle, setMatterTitle] = useState("");
  const [convoId, setConvoId] = useState("");
  const [model, setModel] = useState("unconfigured");
  const [models, setModels] = useState<AssistantModel[]>([
    { id: "unconfigured", label: "unconfigured", name: "unconfigured" },
  ]);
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
  const [promptsSelectKey, setPromptsSelectKey] = useState(0);
  const [showFirstPlaybook, setShowFirstPlaybook] = useState(false);
  /** U1: selected Library collection keys; empty = Library: None (opt-out). */
  const [libraryKeys, setLibraryKeys] = useState<string[]>([]);
  const [libraryMenuOpen, setLibraryMenuOpen] = useState(false);
  const libraryMenuRef = useRef<HTMLDivElement>(null);
  const [debugOn, setDebugOn] = useState(false);
  const [debugEvents, setDebugEvents] = useState<DebugEvent[]>([]);
  const [runWorkforce, setRunWorkforce] = useState(false);
  const [promoteOpen, setPromoteOpen] = useState(false);
  const [promoteTitle, setPromoteTitle] = useState("");
  const [promotePreview, setPromotePreview] = useState("");
  const [previewOpen, setPreviewOpen] = useState(false);
  const [fillOpen, setFillOpen] = useState(false);
  const [matterFiles, setMatterFiles] = useState<MatterFileRow[]>([]);

  const [promoteCollection, setPromoteCollection] = useState("precedents");
  const [libraryCollections, setLibraryCollections] = useState<LibraryCollection[]>([]);
  const [promoteProposals, setPromoteProposals] = useState<PromoteProposal[]>([]);
  const [uploading, setUploading] = useState(false);
  const [composerDragDepth, setComposerDragDepth] = useState(0);
  const [showVaultHint, setShowVaultHint] = useState(false);
  const threadRef = useRef<HTMLDivElement>(null);
  const fileInput = useRef<HTMLInputElement>(null);
  const draftRef = useRef<HTMLTextAreaElement>(null);

  useEffect(() => {
    try {
      setShowVaultHint(localStorage.getItem(VAULT_HINT_KEY) !== "1");
      setShowFirstPlaybook(localStorage.getItem(FIRST_PLAYBOOK_KEY) !== "1");
      // WF1: always Single — clear legacy Team toggle; do not read it.
      localStorage.removeItem(WORKFORCE_KEY);
      setLibraryKeys(readStoredLibraryKeys());
      setDebugOn(localStorage.getItem(ASSISTANT_DEBUG_KEY) === "1");
    } catch {
      setShowVaultHint(true);
      setShowFirstPlaybook(true);
      setLibraryKeys([]);
      setDebugOn(false);
    }
  }, []);

  useEffect(() => {
    setSessionDisplayName(displayNameProp);
    setSessionEmail(emailProp);
  }, [displayNameProp, emailProp]);

  // Fallback when not wired from shell (e.g. MatterHome embed).
  const meQuery = useQuery({
    queryKey: queryKeys.auth.me,
    queryFn: async () => {
      const r = await api<{ user: { display_name?: string; email?: string } }>("/auth/me");
      return r.user;
    },
    enabled: !displayNameProp && !emailProp,
    retry: false,
  });
  useEffect(() => {
    if (displayNameProp || emailProp) return;
    if (!meQuery.data) return;
    setSessionDisplayName(meQuery.data.display_name || "");
    setSessionEmail(meQuery.data.email || "");
  }, [displayNameProp, emailProp, meQuery.data]);

  // Scroll only the conversation thread — never ancestors via scrollIntoView.
  useEffect(() => {
    const el = threadRef.current;
    if (!el) return;
    el.scrollTop = el.scrollHeight;
  }, [messages, pending, planSteps, planStatus, error, promoteProposals, promoteOpen, debugEvents, debugOn]);

  function dismissVaultHint() {
    setShowVaultHint(false);
    try {
      localStorage.setItem(VAULT_HINT_KEY, "1");
    } catch {
      /* ignore */
    }
  }

  function newChat() {
    // CH1: archive current thread into Assistant History (persisted /conversations),
    // then clear composer + thread — matter chip stays put. Empty threads do not
    // create History junk (no API create); prefer a quiet no-op when already fresh.
    const hasThread = messages.length > 0 || Boolean(convoId);
    const hasComposerNoise =
      Boolean(draft.trim()) ||
      planSteps.length > 0 ||
      Boolean(error) ||
      Boolean(workflowId) ||
      Boolean(playbookKey) ||
      promoteOpen;
    if (!hasThread && !hasComposerNoise && !pending) return;

    if (hasThread) {
      // Prior convo stays on the server list consumed by Assistant History.
      void queryClient.invalidateQueries({ queryKey: queryKeys.conversations.all });
    }

    setMessages([]);
    setConvoId("");
    setDraft("");
    setError("");
    setPending(false);
    setPlanSteps([]);
    setPlanStatus("");
    setRunId("");
    setJournalRunId("");
    setRunSource("");
    setDebugEvents([]);
    setRunWorkforce(false);
    setPromoteOpen(false);
    setPromotePreview("");
    setWorkflowId("");
    setPlaybookKey("");
    // Matter selection unchanged — only drop convo from the URL.
    if (matterId) syncMatterQuery(matterId, null);
    else syncMatterQuery("", null);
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
        artifacts: Array.isArray((m as Msg).artifacts) ? (m as Msg).artifacts : [],
      })),
    );
    if (hist.model_name) {
      setModel((cur) => {
        const next = mapReturnedModel(hist.model_name || "", models, cur);
        persistAssistantModel(next);
        return next;
      });
    }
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
        if (latest.model_name) {
          setModel((cur) => {
            const next = mapReturnedModel(latest.model_name || "", models, cur);
            persistAssistantModel(next);
            return next;
          });
        }
        await loadConversation(latest.id);
      }
    },
    [loadConversation],
  );

  useEffect(() => {
    setModel((cur) => {
      if (!cur) return models[0]?.id || cur;
      const hit = models.find((o) => o.id === cur) || models.find((o) => o.name === cur);
      return hit?.id || cur;
    });
  }, [models]);

  const boot = useCallback(async () => {
    setError("");
    const agentsRes = await api<{ agents: AgentRow[] }>("/agents").catch(() => ({ agents: [] as AgentRow[] }));
    let agents = agentsRes.agents || [];
    let cos = agents.find((a) => (a.kind === "legal_assistant" || a.kind === "chief_of_staff") && a.enabled !== false);
    if (!cos) {
      try {
        await api("/agents", {
          method: "POST",
          body: JSON.stringify({
            name: "Legal Assistant",
            kind: "legal_assistant",
            worker_type: "legal_assistant",
            enabled: true,
          }),
        });
        agents = (await api<{ agents: AgentRow[] }>("/agents")).agents || [];
        cos = agents.find((a) => (a.kind === "legal_assistant" || a.kind === "chief_of_staff"));
      } catch (err) {
        setError(err instanceof Error ? err.message : "Legal Assistant is not configured");
      }
    }
    const picker = await api<{ models: AssistantModel[] }>("/models/assistant").catch(() => ({
      models: [] as AssistantModel[],
    }));
    const options = (picker.models || []).filter((m) => m.id && m.label);
    setModels(options.length ? options : [{ id: "unconfigured", label: "unconfigured", name: "unconfigured" }]);
    const sticky = readStoredAssistantModel();
    const stickyHit = sticky
      ? options.find((o) => o.id === sticky) || options.find((o) => o.name === sticky)
      : undefined;
    const preferred =
      stickyHit ||
      options.find((o) => o.provider_id && o.provider_id === cos?.provider_id && o.name === cos?.model_name) ||
      options.find((o) => o.name === cos?.model_name) ||
      options[0];
    if (preferred) {
      setModel(preferred.id);
      persistAssistantModel(preferred.id);
    }

    let all = await queryClient.fetchQuery({
      queryKey: queryKeys.matters.all,
      queryFn: async () => {
        const listed = await api<{ matters: MatterRow[] }>("/matters");
        return listed.matters || [];
      },
    });
    // Preference: URL/resume → last opened (localStorage recents) → seed title → first list row.
    let matter =
      (resumeMatterId && all.find((m) => m.id === resumeMatterId)) ||
      lastOpenMatter(all) ||
      all.find((m) => m.title === "Your First Matter") ||
      all[0];
    if (!matter) {
      const created = await api<{ matter: { id: string; title: string } }>("/matters", {
        method: "POST",
        body: JSON.stringify({ title: "Your First Matter" }),
      });
      matter = { id: created.matter.id, title: created.matter.title };
      await queryClient.invalidateQueries({ queryKey: queryKeys.matters.all });
      all = queryClient.getQueryData<MatterRow[]>(queryKeys.matters.all) || [
        ...all,
        matter as MatterRow,
      ];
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

    const libs = await api<{ collections: LibraryCollection[] }>("/libraries/collections").catch(
      () => ({ collections: [] as LibraryCollection[] }),
    );
    const cols = libs.collections || [];
    setLibraryCollections(
      cols.length
        ? cols
        : [
            { key: "legislation", name: "Legislation" },
            { key: "forms", name: "Forms" },
            { key: "precedents", name: "Precedents" },
          ],
    );

    setReady(true);
  }, [openMatter, resumeConvoId, resumeMatterId, queryClient]);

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
      setDebugEvents([]);
      await streamChat(
        matterId,
        {
          text,
          conversation_id: convoId || null,
          run: true,
          // LF1: pass robot-picker selection (providerId::modelName) — API must not ignore it.
          model_name: model || "",
          // WF1: always Single (Counsel tool loop); Team toggle removed.
          workforce: false,
          // U1: Library multi-select → opt-in when any collection chosen (None = off).
          // F3/U1 API: library_keys scopes enrichment; library_retrieval mirrors selection.
          library_retrieval: libraryKeys.length > 0,
          ...(libraryKeys.length
            ? { library_keys: libraryKeys, library_key: libraryKeys[0] }
            : {}),
          ...extra,
        },
        (ev: ChatEvent) => {
          if (ev.type === "meta") {
            if (ev.conversation_id) setConvoId(ev.conversation_id);
            if (ev.model) {
              setModel((cur) => {
                const next = mapReturnedModel(ev.model || "", models, cur);
                persistAssistantModel(next);
                return next;
              });
            }
            if (ev.run_id) setRunId(ev.run_id);
          }
          if (ev.type === "tool" || ev.type === "tool_denied" || ev.type === "interrupt") {
            const raw = ev as ChatEvent & { name?: string; status?: string; error?: string; skill?: string };
            setDebugEvents((prev) => [
              ...prev,
              {
                type: ev.type,
                name: raw.name || "",
                status: raw.status || (ev.type === "tool_denied" ? "denied" : ""),
                error: raw.error,
                skill: raw.skill,
              },
            ]);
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
          if (ev.type === "artifact" && ev.artifact) {
            const chip = normalizeArtifact(ev.artifact);
            if (chip) {
              setMessages((m) => {
                const next = [...m];
                const last = next[next.length - 1];
                if (last && (last.id === "stream" || last.role === "assistant")) {
                  const prev = Array.isArray(last.artifacts) ? last.artifacts : [];
                  const dup = prev.some(
                    (a) =>
                      (a.id && chip.id && a.id === chip.id) ||
                      (a.download_url && a.download_url === chip.download_url),
                  );
                  next[next.length - 1] = {
                    ...last,
                    artifacts: dup ? prev : [...prev, chip],
                  };
                } else {
                  next.push({
                    id: "stream",
                    role: "assistant",
                    content: assistant,
                    artifacts: [chip],
                  });
                }
                return next;
              });
            }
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
            if (ev.model) {
              setModel((cur) => {
                const next = mapReturnedModel(ev.model || "", models, cur);
                persistAssistantModel(next);
                return next;
              });
            }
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
        const coll = res.proposal.collection_key || "library";
        void appendAssistantNote(`In library (${coll})`);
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

  function setLibrarySelectionKeys(next: string[]) {
    const uniq = Array.from(new Set(next.map((k) => k.trim()).filter(Boolean)));
    setLibraryKeys(uniq);
    persistLibraryKeys(uniq);
  }

  function clearLibrarySelection() {
    setLibrarySelectionKeys([]);
  }

  function selectAllLibraries() {
    setLibrarySelectionKeys(libraryCollections.map((c) => c.key));
  }

  function toggleLibraryKey(key: string) {
    const on = libraryKeys.includes(key);
    const next = on ? libraryKeys.filter((k) => k !== key) : [...libraryKeys, key];
    setLibrarySelectionKeys(next);
  }

  async function appendAssistantNote(content: string) {
    const note = (content || "").trim();
    if (!note) return;
    const localId = `note-${Date.now()}-${Math.random().toString(36).slice(2, 7)}`;
    setMessages((m) => [...m, { id: localId, role: "assistant", content: note }]);
    if (!convoId) return;
    try {
      const res = await api<{ message: Msg }>(`/conversations/${convoId}/messages`, {
        method: "POST",
        body: JSON.stringify({ content: note, role: "assistant" }),
      });
      if (res.message?.id) {
        setMessages((m) => m.map((row) => (row.id === localId ? { ...row, id: res.message.id } : row)));
      }
    } catch {
      /* local bubble is enough if persist fails */
    }
  }


  useEffect(() => {
    if (!matterId) {
      setMatterFiles([]);
      return;
    }
    let cancelled = false;
    void (async () => {
      try {
        const r = await api<{ files?: MatterFileRow[] }>(`/matters/${matterId}/files`);
        if (!cancelled) setMatterFiles(r.files || []);
      } catch {
        if (!cancelled) setMatterFiles([]);
      }
    })();
    return () => {
      cancelled = true;
    };
  }, [matterId]);

  function onFillComplete(art: ArtifactChip, summary: string) {
    const chip = normalizeArtifact(art);
    setMessages((prev) => [
      ...prev,
      {
        id: `fill-${Date.now()}`,
        role: "assistant",
        content: summary,
        artifacts: chip ? [chip] : undefined,
      },
    ]);
    // Refresh matter file list is N/A (outputs); keep sheet download chip.
  }

  function toggleDebug() {
    setDebugOn((on) => {
      const next = !on;
      try {
        localStorage.setItem(ASSISTANT_DEBUG_KEY, next ? "1" : "0");
      } catch {
        /* ignore */
      }
      return next;
    });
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
            workforce: false,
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
    if (!key || key === PLAYBOOK_NONE) {
      setPlaybookKey("");
      return;
    }
    setPlaybookKey(key);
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

  async function onPickWorkflow(id: string) {
    setWorkflowId(id);
    const wf = workflows.find((w) => w.id === id);
    if (!wf) return;
    if (!matterId) {
      setError("Choose a matter before running a workflow");
      return;
    }
    setError("");
    setPending(true);
    setMessages((m) => [
      ...m,
      {
        id: `local-wf-${Date.now()}`,
        role: "user",
        content: `Run workflow “${wf.name}” on this matter.`,
      },
    ]);
    try {
      const r = await api<{
        run?: { id?: string; status?: string };
        results?: Array<Record<string, unknown>>;
      }>(`/workflows/${id}/run`, {
        method: "POST",
        body: JSON.stringify({ matter_id: matterId }),
      });
      const status = r.run?.status || "completed";
      const runId = r.run?.id || "";
      const results = Array.isArray(r.results) ? r.results : [];
      const lines = results.map((step, i) => {
        const kind = String(step.kind || "step");
        const name = step.name ? String(step.name) : "";
        const slug = step.slug ? String(step.slug) : "";
        const denied = step.denied ? String(step.denied) : "";
        const ok = step.ok === true;
        const skipped = step.skipped === true;
        let detail = name || slug || kind;
        if (denied) detail += ` — denied: ${denied}`;
        else if (skipped) detail += " — skipped";
        else if (ok) detail += " — ok";
        else if (step.table_id) detail += ` — table ${String(step.table_id)}`;
        return `${i + 1}. ${detail}`;
      });
      const body = [
        `Workflow **${wf.name}** ${status}${runId ? ` (\`${runId}\`)` : ""}.`,
        "",
        ...lines,
      ].join("\n");
      setMessages((m) => [
        ...m,
        { id: `wf-result-${Date.now()}`, role: "assistant", content: body },
      ]);
      if (runId) setRunId(runId);
    } catch (err) {
      const msg = err instanceof Error ? err.message : "workflow run failed";
      setError(msg);
      setMessages((m) => [
        ...m,
        { id: `wf-err-${Date.now()}`, role: "assistant", content: msg },
      ]);
    } finally {
      setPending(false);
    }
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
    setError("");
    try {
      for (const file of Array.from(fileList)) {
        const displayName = file.name;
        await appendAssistantNote(`File ${displayName} uploaded, proceeding with ingest`);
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
        const fname = res.file?.filename || displayName;
        const engine = res.file?.ingest_engine;
        const chunks = res.file?.chunk_count;
        const bits: string[] = [`File ${fname} ingested into matter RAG`];
        if (res.file?.deduped) bits.push("(already in vault)");
        else {
          if (engine) bits.push(engine);
          if (typeof chunks === "number") bits.push(`${chunks} chunk${chunks === 1 ? "" : "s"}`);
        }
        await appendAssistantNote(bits.join(" · "));
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : "Upload failed");
    } finally {
      setUploading(false);
      if (fileInput.current) fileInput.current.value = "";
    }
  }

  function dataTransferHasFiles(dt: DataTransfer | null | undefined): boolean {
    if (!dt) return false;
    return Array.from(dt.types || []).includes("Files");
  }

  function onComposerDragEnter(ev: DragEvent<HTMLDivElement>) {
    if (!dataTransferHasFiles(ev.dataTransfer)) return;
    ev.preventDefault();
    ev.stopPropagation();
    setComposerDragDepth((d) => d + 1);
  }

  function onComposerDragOver(ev: DragEvent<HTMLDivElement>) {
    if (!dataTransferHasFiles(ev.dataTransfer)) return;
    ev.preventDefault();
    ev.stopPropagation();
    // Same gate as (+): copy when upload can proceed; otherwise show "none".
    const allow = ready && !pending && !uploading && Boolean(matterId);
    ev.dataTransfer.dropEffect = allow ? "copy" : "none";
  }

  function onComposerDragLeave(ev: DragEvent<HTMLDivElement>) {
    if (!dataTransferHasFiles(ev.dataTransfer)) return;
    ev.preventDefault();
    ev.stopPropagation();
    setComposerDragDepth((d) => Math.max(0, d - 1));
  }

  function onComposerDrop(ev: DragEvent<HTMLDivElement>) {
    ev.preventDefault();
    ev.stopPropagation();
    setComposerDragDepth(0);
    const files = ev.dataTransfer?.files ?? null;
    if (!files?.length) return;
    // Mirror (+) availability: ignore while busy; onUploadSelected still
    // owns matter-missing error + ingest chat messages.
    if (!ready || pending || uploading) return;
    void onUploadSelected(files);
  }

  const allLibrariesSelected =
    libraryCollections.length > 0 && libraryKeys.length >= libraryCollections.length;
  const libraryLabel = useMemo(
    () => libraryControlLabel(libraryKeys, libraryCollections),
    [libraryKeys, libraryCollections],
  );

  useEffect(() => {
    if (!libraryMenuOpen) return;
    function onDoc(ev: MouseEvent) {
      const el = libraryMenuRef.current;
      if (el && ev.target instanceof Node && !el.contains(ev.target)) {
        setLibraryMenuOpen(false);
      }
    }
    function onEsc(ev: globalThis.KeyboardEvent) {
      if (ev.key === "Escape") setLibraryMenuOpen(false);
    }
    document.addEventListener("mousedown", onDoc);
    document.addEventListener("keydown", onEsc);
    return () => {
      document.removeEventListener("mousedown", onDoc);
      document.removeEventListener("keydown", onEsc);
    };
  }, [libraryMenuOpen]);

  const empty = messages.length === 0;
  const helloName = helloUserLabel(sessionDisplayName, sessionEmail);
  const canCompose = ready && !pending;
  const canUpload = canCompose && !uploading && Boolean(matterId);
  const placeholder = !ready
    ? "Loading"
    : matterId
      ? `Ask about this matter…`
      : "Ask Donna…";

  return (
    <div className="chat">
      <div className="chat-matter-bar">
        <div className="flex items-center gap-2 min-w-0">
          <span className="text-sm text-[var(--muted)] shrink-0">Matter</span>
          <Select
            value={matterId || undefined}
            disabled={!ready}
            onValueChange={(value) => void onMatterChange(value)}
          >
            <SelectTrigger
              id="la-matter-vault"
              className="h-9 w-[min(16rem,42vw)] max-w-full"
              aria-label="Matter"
            >
              <SelectValue placeholder="Choose a matter" />
            </SelectTrigger>
            <SelectContent>
              {matters.map((m) => (
                <SelectItem key={m.id} value={m.id}>
                  {m.title || "Untitled matter"}
                </SelectItem>
              ))}
            </SelectContent>
          </Select>
        </div>
        <div className="la-library-menu" ref={libraryMenuRef}>
          <button
            type="button"
            className="donna-select-chip la-library-trigger"
            aria-label="Library"
            aria-haspopup="listbox"
            aria-expanded={libraryMenuOpen}
            disabled={!ready}
            title={
              libraryKeys.length
                ? `Library on — ${libraryKeys
                    .map((k) => libraryCollections.find((c) => c.key === k)?.name || k)
                    .join(", ")}`
                : "Library off — Matter files + chat only"
            }
            onClick={() => setLibraryMenuOpen((o) => !o)}
          >
            <span>{libraryLabel}</span>
            <Icon.Chevron className="h-4 w-4 shrink-0 opacity-60" aria-hidden />
          </button>
          {libraryMenuOpen ? (
            <div className="la-library-panel" role="listbox" aria-label="Library collections">
              <label className="la-library-option">
                <input
                  type="checkbox"
                  checked={libraryKeys.length === 0}
                  onChange={() => clearLibrarySelection()}
                />
                <span>None</span>
              </label>
              <label className="la-library-option">
                <input
                  type="checkbox"
                  checked={allLibrariesSelected}
                  disabled={!libraryCollections.length}
                  onChange={(e) => {
                    if (e.target.checked) selectAllLibraries();
                    else clearLibrarySelection();
                  }}
                />
                <span>All</span>
              </label>
              <div className="la-library-divider" />
              {libraryCollections.map((c) => {
                const checked = libraryKeys.includes(c.key);
                return (
                  <label key={c.key} className="la-library-option">
                    <input
                      type="checkbox"
                      checked={checked}
                      onChange={() => toggleLibraryKey(c.key)}
                    />
                    <span>{c.name}</span>
                  </label>
                );
              })}
            </div>
          ) : null}
        </div>
        <span className="chat-matter-bar-spacer" aria-hidden />
        <Button
          variant="secondary"
          size="sm"
          type="button"
          disabled={!ready}
          aria-label="New chat"
          title="New chat — archive this thread to Assistant History and start fresh (same matter)"
          onClick={() => newChat()}
        >
          New chat
        </Button>
      </div>
      <div className="chat-thread" ref={threadRef}>
        {empty ? (
          <div className="chat-empty">
            <p className="chat-prompt">Hello, {helloName}</p>
            {showFirstPlaybook && matterId && playbooks.length ? (
              <div className="chat-plan" style={{ marginTop: "1rem", textAlign: "left" }}>
                <div className="chat-plan-head">
                  <strong>Run a playbook</strong>
                  <button className="text-btn" type="button" onClick={markFirstPlaybookDone}>
                    Dismiss
                  </button>
                </div>
                <div className="row chat-plan-actions">
                  <Button
                    type="button"
                    disabled={pending}
                    onClick={() => void startPlaybook(playbooks.find((p) => p.key === "nda")?.key || playbooks[0].key)}
                  >
                    Run {playbooks.find((p) => p.key === "nda")?.name || playbooks[0].name}
                  </Button>
                </div>
              </div>
            ) : null}
          </div>
        ) : null}
        {messages.map((m) => (
          <div key={m.id} className={m.role === "user" ? "chat-bubble user" : "chat-msg"}>
            {m.role === "user" ? <p>{m.content}</p> : <AssistantMarkdown content={m.content} />}
            {m.role === "user" ? null : <DownloadChips artifacts={m.artifacts} />}
            {m.role === "user" ? null : <CitationChips content={m.content} citations={m.citations} />}
          </div>
        ))}
        {planSteps.length && (isRunning(planStatus) || debugOn) ? (
          <div className="chat-plan" aria-live="polite">
            <div className="chat-plan-head">
              <strong>{runWorkforce ? "Team run" : "Run"}</strong>
              <span className="muted chat-plan-status">
                {runWorkforce ? "team · " : ""}
                {planStatus || "planned"}
                {debugOn && isTerminalPlan(planStatus) ? " · debug" : ""}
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

        {debugOn && (debugEvents.length > 0 || planSteps.length > 0) ? (
          <div className="history-debug chat-plan" aria-label="LA debug timeline">
            <div className="chat-plan-head">
              <strong>Debug</strong>
              <span className="muted chat-plan-status">
                {models.find((o) => o.id === model)?.label || model || "model"}
                {runId ? ` · run ${runId.slice(0, 8)}` : ""}
              </span>
            </div>
            {debugEvents.length ? (
              <ul className="workflow-steps" style={{ listStyle: "none", padding: 0 }}>
                {debugEvents.map((ev, i) => (
                  <li key={`${ev.type}-${ev.name}-${i}`} className="chat-step-card">
                    <div className="chat-step-card-head">
                      <strong>{ev.name || ev.type}</strong>
                      <span className="muted">{ev.status || ev.type}</span>
                    </div>
                    {ev.skill ? <p className="chat-step-card-body">skill: {ev.skill}</p> : null}
                    {ev.error ? <p className="chat-step-card-body err">{ev.error}</p> : null}
                  </li>
                ))}
              </ul>
            ) : (
              <p className="muted">No tool events on this turn yet.</p>
            )}
            <WorkerTimeline
              items={itemsFromWorkerEvents(
                debugEvents.map((ev) => ({
                  worker_id: "counsel",
                  tool: ev.name || ev.type,
                  status: ev.status || ev.type,
                })),
              )}
              title="Tool timeline"
            />
          </div>
        ) : null}

            {planSteps.map((s) => (
              <div key={s.id} className="chat-step-card">
                <div className="chat-step-card-head">
                  <strong>{stepLabel(s)}</strong>
                  <span className="muted">{s.status || ""}</span>
                </div>
                {s.detail || s.instruction ? (
                  <p className="chat-step-card-body">{s.detail || s.instruction}</p>
                ) : null}
              </div>
            ))}
          </div>
        ) : null}
        {promoteOpen ? (
          <div className="chat-plan promote-card" aria-live="polite">
            <div className="chat-plan-head">
              <strong>Add to firm library?</strong>
            </div>
            <label className="field">
              Title
              <input
                value={promoteTitle}
                onChange={(e) => setPromoteTitle(e.target.value)}
                placeholder="Short title"
              />
            </label>
            <label className="field">
              Collection
              <Select value={promoteCollection} onValueChange={setPromoteCollection}>
                <SelectTrigger className="w-full" aria-label="Library collection">
                  <SelectValue placeholder="Collection" />
                </SelectTrigger>
                <SelectContent>
                  {(libraryCollections.length
                    ? libraryCollections
                    : [
                        { key: "legislation", name: "Legislation" },
                        { key: "forms", name: "Forms" },
                        { key: "precedents", name: "Precedents" },
                      ]
                  ).map((c) => (
                    <SelectItem key={c.key} value={c.key}>
                      {c.name}
                    </SelectItem>
                  ))}
                </SelectContent>
              </Select>
            </label>
            <label className="field">
              Scrub preview
              <textarea
                value={promotePreview}
                onChange={(e) => setPromotePreview(e.target.value)}
                rows={4}
                placeholder="Candidate text"
              />
            </label>
            <div className="row chat-plan-actions">
              <Button
                type="button"
                disabled={pending || !promoteTitle.trim() || !promotePreview.trim()}
                onClick={() => void submitPromotePropose()}
              >
                Promote
              </Button>
              <Button variant="secondary" type="button" disabled={pending} onClick={() => setPromoteOpen(false)}>
                Cancel
              </Button>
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
                ? `In ${p.collection_key || "library"}`
                : "Needs approval"}
            </p>
            {p.scrub_preview ? (
              <pre className="promote-scrub-preview">{p.scrub_preview.slice(0, 1200)}</pre>
            ) : null}
            {p.status === "proposed" ? (
              <div className="row chat-plan-actions">
                {p.can_approve ? (
                  <>
                    <Button
                      type="button"
                      disabled={pending}
                      onClick={() => void approvePromote(p.id)}
                    >
                      Approve
                    </Button>
                    <Button
                      variant="secondary"
                      type="button"
                      disabled={pending}
                      onClick={() => void rejectPromote(p.id)}
                    >
                      Reject
                    </Button>
                  </>
                ) : (
                  <p className="muted">Needs approval</p>
                )}
              </div>
            ) : null}
          </div>
        ))}
        {error ? (
          <p className="danger" role="alert">
            {error}
          </p>
        ) : null}
      </div>

      <form className="chat-composer" onSubmit={onSubmit}>
        <div className="chat-quick chat-quick-inline" role="group" aria-label="Quick actions">
          <Select
            key={promptsSelectKey}
            disabled={!canCompose || !matterId}
            onValueChange={(value) => {
              setPromptsSelectKey((k) => k + 1);
              if (value === "promote") {
                void openPromoteForm();
                return;
              }
              const action = QUICK_ACTIONS.find((a) => a.id === value);
              if (!action) return;
              applyQuickAction(action, empty && action.id !== "search_vault");
            }}
          >
            <SelectTrigger className="donna-select-chip" aria-label="Prompts">
              <SelectValue placeholder="Prompts" />
            </SelectTrigger>
            <SelectContent>
              {(["cite_sources", "search_vault", "write_deliverable", "read_matter_files"] as const).map((id) => {
                const action = QUICK_ACTIONS.find((a) => a.id === id)!;
                return (
                  <SelectItem key={action.id} value={action.id}>
                    {action.label}
                  </SelectItem>
                );
              })}
              <SelectItem value="promote">Promote</SelectItem>
            </SelectContent>
          </Select>
          <Select
            value={playbookKey || PLAYBOOK_NONE}
            disabled={!canCompose || !matterId || pending}
            onValueChange={(value) => onPickPlaybook(value)}
          >
            <SelectTrigger className="donna-select-chip" aria-label="Playbook">
              <SelectValue placeholder="Playbook: None" />
            </SelectTrigger>
            <SelectContent>
              <SelectItem value={PLAYBOOK_NONE}>Playbook: None</SelectItem>
              {playbooks.map((p) => (
                <SelectItem key={p.key} value={p.key}>
                  Playbook: {p.name}
                </SelectItem>
              ))}
            </SelectContent>
          </Select>
          <Select
            value={workflowId || WORKFLOW_NONE}
            disabled={!canCompose || !matterId || pending}
            onValueChange={(value) => {
              if (!value || value === WORKFLOW_NONE) {
                setWorkflowId("");
                return;
              }
              void onPickWorkflow(value);
            }}
          >
            <SelectTrigger className="donna-select-chip" aria-label="Workflow">
              <SelectValue placeholder="Workflow: None" />
            </SelectTrigger>
            <SelectContent>
              <SelectItem value={WORKFLOW_NONE}>Workflow: None</SelectItem>
              {workflows.map((w) => (
                <SelectItem key={w.id} value={w.id}>
                  Workflow: {w.name}
                </SelectItem>
              ))}
            </SelectContent>
          </Select>
          <button
            type="button"
            className="donna-select-chip"
            aria-label="Fill"
            disabled={!canCompose || !matterId || pending}
            onClick={() => setFillOpen(true)}
          >
            Fill
          </button>
          <button
            type="button"
            className="donna-select-chip"
            aria-label="Preview"
            disabled={!canCompose || !matterId || pending}
            onClick={() => setPreviewOpen(true)}
          >
            Preview
          </button>
        </div>

        <div
          className={
            composerDragDepth > 0 ? "chat-composer-box chat-composer-box-dragover" : "chat-composer-box"
          }
          onDragEnter={onComposerDragEnter}
          onDragOver={onComposerDragOver}
          onDragLeave={onComposerDragLeave}
          onDrop={onComposerDrop}
        >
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
            <Button
              variant="secondary"
              size="icon"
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
            </Button>

            <Button
              variant={debugOn ? "default" : "secondary"}
              size="sm"
              type="button"
              aria-pressed={debugOn}
              title={
                debugOn
                  ? "Debug on — show tools / skills / run timeline"
                  : "Debug off — normal lawyer chat"
              }
              onClick={() => toggleDebug()}
            >
              Debug: {debugOn ? "On" : "Off"}
            </Button>

            <Select
              value={model || undefined}
              disabled={!models.length}
              onValueChange={(value) => {
                setModel(value);
                persistAssistantModel(value);
              }}
            >
              <SelectTrigger
                className="h-9 w-9 shrink-0 justify-center gap-0 overflow-hidden px-0 shadow-sm hover:bg-[var(--surface)] [&>svg]:hidden"
                aria-label={`Model: ${models.find((o) => o.id === model)?.label || model || "unconfigured"}`}
                title={models.find((o) => o.id === model)?.label || model || "unconfigured"}
              >
                <span className="pointer-events-none flex items-center justify-center" aria-hidden>
                  <Icon.Robot />
                </span>
              </SelectTrigger>
              <SelectContent side="top" align="start" className="min-w-[12rem]">
                {models.map((m) => (
                  <SelectItem key={m.id} value={m.id}>
                    {m.label || m.name || "unconfigured"}
                  </SelectItem>
                ))}
              </SelectContent>
            </Select>
            <span className="muted text-xs truncate max-w-[10rem]" title={models.find((o) => o.id === model)?.label || model || ""}>
              {models.find((o) => o.id === model)?.label || model || ""}
            </span>

            <span className="chat-composer-toolbar-spacer" aria-hidden />

            <Button
              size="icon"
              type="submit"
              aria-label="Send"
              disabled={!ready || pending || !draft.trim() || !matterId}
            >
              <Icon.ArrowUp />
            </Button>
          </div>
        </div>
      </form>

      <PreviewSheet
        open={previewOpen}
        onOpenChange={setPreviewOpen}
        matterId={matterId}
        files={matterFiles}
      />
      <FillSheet
        open={fillOpen}
        onOpenChange={setFillOpen}
        matterId={matterId}
        files={matterFiles}
        libraryKeys={libraryKeys}
        onFilled={onFillComplete}
      />
    </div>
  );
}
