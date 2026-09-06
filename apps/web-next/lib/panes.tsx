"use client";

import { FormEvent, useEffect, useMemo, useState } from "react";
import { api } from "./api";
import { ASSISTANT_DEBUG_KEY, LegalAssistant } from "./legal-assistant";
import { WorkerTimeline, itemsFromWorkerEvents } from "./worker-timeline";
import { AgentsPane } from "./agents";
import { ReviewTablesPane } from "./review-tables";
import { ProvidersPane } from "./providers";
import { StoragePane, KnowledgePane } from "./storage";
import { UsersPane } from "./users";
import { CommandCenterPane } from "./command-center";
import * as Icon from "./icons";
import { filterMatters, recentsFor, touchRecent, type MatterRow } from "./recents";
import { loadPrefs, savePrefs, type Prefs } from "./prefs";

export type Pane =
  | "home"
  | "matters"
  | "libraries"
  | "workflows"
  | "review-tables"
  | "recent-matters"
  | "assistant-history"
  | "new-matter"
  | "agents"
  | "vaults"
  | "command-center"
  | "skills"
  | "more"
  | "history"
  | "matter"
  | "admin-providers"
  | "admin-storage"
  | "admin-knowledge"
  | "admin-users"
  | "profile"
  | "privacy"
  | "settings";

export const PANE_TITLE: Record<Pane, string> = {
  home: "Legal Assistant",
  matters: "Matters",
  libraries: "Libraries",
  workflows: "Workflows",
  "review-tables": "Review Tables",
  "recent-matters": "Recent Matters",
  "assistant-history": "Assistant History",
  "new-matter": "New Matter",
  agents: "Agents",
  vaults: "Libraries",
  "command-center": "Command Center",
  skills: "Skills",
  more: "More",
  history: "History",
  matter: "Matter",
  "admin-providers": "Model Providers",
  "admin-storage": "Storage",
  "admin-knowledge": "Knowledge",
  "admin-users": "Users/Groups",
  profile: "Profile",
  privacy: "Privacy",
  settings: "Settings",
};

type OpenMatter = (id: string, title?: string) => void;

function Note({ children }: { children: string }) {
  return <p className="muted">{children}</p>;
}

function Err({ text }: { text: string }) {
  return text ? (
    <p className="danger" role="alert">
      {text}
    </p>
  ) : null;
}

export function RightPane(props: {
  pane: Pane;
  matterId: string;
  convoId?: string;
  query: string;
  admin: boolean;
  displayName: string;
  email: string;
  matters: MatterRow[];
  onMatters: (rows: MatterRow[]) => void;
  onOpenMatter: OpenMatter;
  onOpenMatterHome?: OpenMatter;
  onMatterMeta?: OpenMatter;
  onQuery: (q: string) => void;
  onContinueConvo?: (matterId: string, convoId: string) => void;
  onGo?: (pane: Pane, extra?: { matter?: string; q?: string; convo?: string }) => void;
  onDisplayName?: (name: string) => void;
}) {
  switch (props.pane) {
    case "home":
      return (
        <LegalAssistant resumeConvoId={props.convoId || ""} resumeMatterId={props.matterId || ""} />
      );
    case "matters":
      return (
        <MattersPane
          matters={props.matters}
          query={props.query}
          onQuery={props.onQuery}
          onOpen={props.onOpenMatter}
          onOpenHome={props.onOpenMatterHome || props.onOpenMatter}
          onMatters={props.onMatters}
        />
      );
    case "libraries":
    case "vaults":
      return <LibrariesPane onGo={props.onGo} />;
    case "workflows":
      return <WorkflowsPane matters={props.matters} />;
    case "review-tables":
      return <ReviewTablesPane matters={props.matters} />;
    case "recent-matters":
      return <RecentMattersPane matters={props.matters} onOpen={props.onOpenMatter} />;
    case "assistant-history":
      return (
        <AssistantHistoryPane
          matters={props.matters}
          onContinue={props.onContinueConvo}
        />
      );
    case "new-matter":
      return <NewMatterPane onCreated={props.onOpenMatter} />;
    case "agents":
      return <AgentsPane />;
    case "command-center":
      return <CommandCenterPane admin={props.admin} />;
    case "skills":
      return <ListPane path="/skills" keyName="skills" />;
    case "more":
      return <Note>Placeholder</Note>;
    case "history":
      // Legacy bookmark: same Matters-scoped search results as rail magnifying glass.
      return (
        <MattersPane
          matters={props.matters}
          query={props.query}
          onQuery={props.onQuery}
          onOpen={props.onOpenMatter}
          onOpenHome={props.onOpenMatterHome || props.onOpenMatter}
          onMatters={props.onMatters}
          searchOnly
        />
      );
    case "matter":
      return (
        <MatterPane
          id={props.matterId}
          onTitle={props.onMatterMeta || props.onOpenMatter}
          onOpenAssistant={props.onOpenMatter}
          onGo={props.onGo}
        />
      );
    case "admin-providers":
      return <ProvidersPane />;
    case "admin-storage":
      return <StoragePane />;
    case "admin-knowledge":
      return <KnowledgePane />;
    case "admin-users":
      return <UsersPane />;
    case "profile":
      return (
        <ProfilePane
          displayName={props.displayName}
          email={props.email}
          onDisplayName={props.onDisplayName}
          onGo={props.onGo}
        />
      );
    case "privacy":
      return <Note>Placeholder</Note>;
    case "settings":
      return <SettingsPane admin={props.admin} onGo={props.onGo} />;
    default:
      return null;
  }
}

function MattersPane({
  matters,
  query,
  onQuery,
  onOpen,
  onOpenHome,
  onMatters,
  searchOnly = false,
}: {
  matters: MatterRow[];
  query: string;
  onQuery: (q: string) => void;
  onOpen: OpenMatter;
  onOpenHome: OpenMatter;
  onMatters: (rows: MatterRow[]) => void;
  searchOnly?: boolean;
}) {
  const [creating, setCreating] = useState(false);
  const [localQuery, setLocalQuery] = useState(query);
  const [menuId, setMenuId] = useState<string>("");
  const [editing, setEditing] = useState<MatterRow | null>(null);
  const [editTitle, setEditTitle] = useState("");
  const [editClient, setEditClient] = useState("");
  const [editDescription, setEditDescription] = useState("");
  const [editPending, setEditPending] = useState(false);
  const [editError, setEditError] = useState("");
  const [actionError, setActionError] = useState("");
  const [confirmDelete, setConfirmDelete] = useState<MatterRow | null>(null);
  const [deletePending, setDeletePending] = useState(false);

  useEffect(() => {
    setLocalQuery(query);
  }, [query]);

  useEffect(() => {
    if (!menuId) return;
    function onDoc(e: MouseEvent) {
      const t = e.target as HTMLElement | null;
      if (t && t.closest("[data-matter-menu]")) return;
      setMenuId("");
    }
    document.addEventListener("mousedown", onDoc);
    return () => document.removeEventListener("mousedown", onDoc);
  }, [menuId]);

  const rows = useMemo(() => filterMatters(matters, localQuery), [matters, localQuery]);

  function applyQuery(next: string) {
    setLocalQuery(next);
    onQuery(next);
  }

  async function refreshMatters() {
    try {
      const r = await api<{ matters: MatterRow[] }>("/matters");
      onMatters(r.matters || []);
    } catch {
      /* keep existing list */
    }
  }

  function startEdit(m: MatterRow) {
    setMenuId("");
    setConfirmDelete(null);
    setEditing(m);
    setEditTitle(m.title || "");
    setEditClient(m.client_name || "");
    setEditDescription(m.description || "");
    setEditError("");
  }

  async function saveEdit(e: FormEvent) {
    e.preventDefault();
    if (!editing || editPending) return;
    setEditPending(true);
    setEditError("");
    try {
      await api(`/matters/${editing.id}`, {
        method: "PATCH",
        body: JSON.stringify({
          title: editTitle.trim(),
          client_name: editClient.trim(),
          description: editDescription.trim(),
        }),
      });
      setEditing(null);
      await refreshMatters();
    } catch (err) {
      setEditError(err instanceof Error ? err.message : "Save failed");
    } finally {
      setEditPending(false);
    }
  }

  async function doDelete() {
    if (!confirmDelete || deletePending) return;
    setDeletePending(true);
    setActionError("");
    try {
      await api(`/matters/${confirmDelete.id}`, { method: "DELETE" });
      setConfirmDelete(null);
      await refreshMatters();
    } catch (err) {
      setActionError(err instanceof Error ? err.message : "Delete failed");
    } finally {
      setDeletePending(false);
    }
  }

  if (creating && !searchOnly) {
    return (
      <div className="stack matters-pane">
        <button className="text-btn" type="button" onClick={() => setCreating(false)}>
          ← Back to matters
        </button>
        <NewMatterPane
          onCreated={async (id, title) => {
            setCreating(false);
            await refreshMatters();
            onOpen(id, title);
          }}
        />
      </div>
    );
  }

  if (editing) {
    return (
      <div className="stack matters-pane">
        <button className="text-btn" type="button" onClick={() => setEditing(null)}>
          ← Back to matters
        </button>
        <h2 className="matter-workspace-section">Edit matter</h2>
        <form className="stack" onSubmit={(e) => void saveEdit(e)}>
          <label className="field">
            Title
            <input
              value={editTitle}
              onChange={(e) => setEditTitle(e.target.value)}
              required
              placeholder="Matter title"
            />
          </label>
          <label className="field">
            Client
            <input
              value={editClient}
              onChange={(e) => setEditClient(e.target.value)}
              placeholder="Client name"
            />
          </label>
          <label className="field">
            Description
            <input
              value={editDescription}
              onChange={(e) => setEditDescription(e.target.value)}
              placeholder="Optional"
            />
          </label>
          <Err text={editError} />
          <div className="row matters-toolbar">
            <button className="btn primary" type="submit" disabled={editPending || !editTitle.trim()}>
              {editPending ? "Saving…" : "Save"}
            </button>
            <button className="btn" type="button" onClick={() => setEditing(null)} disabled={editPending}>
              Cancel
            </button>
          </div>
        </form>
      </div>
    );
  }

  return (
    <div className="stack matters-pane">
      {!searchOnly ? (
        <div className="row matters-toolbar">
          <button className="btn primary" type="button" onClick={() => setCreating(true)}>
            New matter
          </button>
          <p className="muted matters-count">
            {matters.length === 0
              ? "No matters"
              : `${rows.length}${localQuery.trim() ? ` of ${matters.length}` : ""} matter${
                  matters.length === 1 ? "" : "s"
                }`}
          </p>
        </div>
      ) : null}
      <label className="field">
        Search matters
        <input
          value={localQuery}
          onChange={(e) => applyQuery(e.target.value)}
          placeholder="Filter by title or client"
          aria-label="Filter matters"
        />
      </label>
      <Err text={actionError} />
      {confirmDelete ? (
        <div className="matter-confirm" role="alertdialog" aria-label="Confirm delete">
          <p className="empty-title" style={{ fontSize: "1.05rem" }}>
            Delete {confirmDelete.title}?
          </p>
          <p className="muted">This cannot be undone.</p>
          <div className="row matters-toolbar">
            <button className="btn danger" type="button" disabled={deletePending} onClick={() => void doDelete()}>
              {deletePending ? "Deleting…" : "Delete"}
            </button>
            <button
              className="btn"
              type="button"
              disabled={deletePending}
              onClick={() => setConfirmDelete(null)}
            >
              Cancel
            </button>
          </div>
        </div>
      ) : null}
      {matters.length === 0 ? (
        <div className="empty-state">
          <p className="empty-title">No matters</p>
          <p className="muted">Create one to keep work for a case together.</p>
          {!searchOnly ? (
            <button className="btn primary" type="button" onClick={() => setCreating(true)}>
              New matter
            </button>
          ) : null}
        </div>
      ) : rows.length === 0 ? (
        <div className="empty-state">
          <p className="empty-title">No matching matters</p>
          <p className="muted">Try a different title or client name.</p>
        </div>
      ) : (
        <ul className="matter-list">
          {rows.map((m) => (
            <li key={m.id} className="matter-row">
              <button
                className="matter-card matter-card-main"
                type="button"
                onClick={() => onOpen(m.id, m.title)}
              >
                <span className="matter-card-title">{m.title}</span>
                <span className="matter-card-meta">
                  {m.client_name?.trim() || "No client"}
                  {m.status ? ` · ${m.status}` : ""}
                </span>
              </button>
              <div className="matter-row-menu" data-matter-menu>
                <button
                  className="icon-btn matter-menu-btn"
                  type="button"
                  aria-label={`Actions for ${m.title}`}
                  aria-expanded={menuId === m.id}
                  onClick={(e) => {
                    e.stopPropagation();
                    setMenuId((cur) => (cur === m.id ? "" : m.id));
                  }}
                >
                  <Icon.Dots />
                </button>
                {menuId === m.id ? (
                  <div className="matter-menu" role="menu">
                    <button
                      type="button"
                      role="menuitem"
                      onClick={() => {
                        setMenuId("");
                        onOpen(m.id, m.title);
                      }}
                    >
                      Open in Assistant
                    </button>
                    <button
                      type="button"
                      role="menuitem"
                      onClick={() => {
                        setMenuId("");
                        onOpenHome(m.id, m.title);
                      }}
                    >
                      Matter home
                    </button>
                    <button type="button" role="menuitem" onClick={() => startEdit(m)}>
                      Edit
                    </button>
                    <button
                      type="button"
                      role="menuitem"
                      className="danger-item"
                      onClick={() => {
                        setMenuId("");
                        setConfirmDelete(m);
                      }}
                    >
                      Delete
                    </button>
                  </div>
                ) : null}
              </div>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}

function RecentMattersPane({
  matters,
  onOpen,
}: {
  matters: MatterRow[];
  onOpen: OpenMatter;
}) {
  const rows = useMemo(() => recentsFor(matters, false, 20), [matters]);
  if (rows.length === 0) {
    return (
      <div className="empty-state">
        <p className="empty-title">No recent matters</p>
      </div>
    );
  }
  return (
    <div className="stack">
      <p className="muted matters-count">Up to 20 recently opened matters</p>
      <ul className="matter-list">
        {rows.map((m) => (
          <li key={m.id}>
            <button className="matter-card" type="button" onClick={() => onOpen(m.id, m.title)}>
              <span className="matter-card-title">{m.title}</span>
              <span className="matter-card-meta">{m.client_name?.trim() || "No client"}</span>
            </button>
          </li>
        ))}
      </ul>
    </div>
  );
}

type VaultFile = {
  id: string;
  filename: string;
  byte_size?: number;
  mime?: string;
  matter_id?: string;
  matter_title?: string;
};

function formatBytes(n?: number): string {
  if (n == null || Number.isNaN(n)) return "—";
  if (n < 1024) return `${n} B`;
  if (n < 1024 * 1024) return `${(n / 1024).toFixed(1)} KB`;
  return `${(n / (1024 * 1024)).toFixed(1)} MB`;
}

type ConvoRow = {
  id: string;
  matter_id: string;
  title?: string;
  model_name?: string;
  created_at?: string;
};

type HistoryRun = {
  id: string;
  conversation_id?: string | null;
  status?: string;
  title?: string;
  workforce_mode?: boolean;
  steps?: { id?: string; label?: string; detail?: string; status?: string; order?: number }[];
};

function AssistantHistoryPane({
  matters,
  onContinue,
}: {
  matters: MatterRow[];
  onContinue?: (matterId: string, convoId: string) => void;
}) {
  const [rows, setRows] = useState<ConvoRow[]>([]);
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(true);
  const [filter, setFilter] = useState("");
  const [selected, setSelected] = useState<string>("");
  const [messages, setMessages] = useState<{ id: string; role: string; content: string }[]>([]);
  const [msgError, setMsgError] = useState("");
  const [debugOn, setDebugOn] = useState(false);
  const [runs, setRuns] = useState<HistoryRun[]>([]);
  const [runsError, setRunsError] = useState("");

  const matterTitle = useMemo(() => {
    const map = new Map(matters.map((m) => [m.id, m.title]));
    return (id: string) => map.get(id) || "Matter";
  }, [matters]);

  useEffect(() => {
    try {
      setDebugOn(localStorage.getItem(ASSISTANT_DEBUG_KEY) === "1");
    } catch {
      setDebugOn(false);
    }
  }, []);

  useEffect(() => {
    let c = false;
    setLoading(true);
    api<{ conversations: ConvoRow[] }>("/conversations")
      .then((r) => {
        if (!c) setRows(r.conversations || []);
      })
      .catch((err) => {
        if (!c) setError(err instanceof Error ? err.message : "load failed");
      })
      .finally(() => {
        if (!c) setLoading(false);
      });
    return () => {
      c = true;
    };
  }, []);

  useEffect(() => {
    if (!selected) {
      setMessages([]);
      setRuns([]);
      setRunsError("");
      return;
    }
    let c = false;
    setMsgError("");
    api<{ messages: { id: string; role: string; content: string }[] }>(`/conversations/${selected}/messages`)
      .then((r) => {
        if (!c) setMessages(r.messages || []);
      })
      .catch((err) => {
        if (!c) setMsgError(err instanceof Error ? err.message : "messages failed");
      });
    return () => {
      c = true;
    };
  }, [selected]);

  useEffect(() => {
    if (!selected || !debugOn) {
      setRuns([]);
      setRunsError("");
      return;
    }
    const active = rows.find((r) => r.id === selected);
    if (!active?.matter_id) return;
    let c = false;
    setRunsError("");
    api<{ runs?: HistoryRun[] }>(`/matters/${active.matter_id}/runs`)
      .then((r) => {
        if (c) return;
        const all = r.runs || [];
        setRuns(all.filter((run) => run.conversation_id === selected));
      })
      .catch((err) => {
        if (!c) {
          setRuns([]);
          setRunsError(err instanceof Error ? err.message : "runs failed");
        }
      });
    return () => {
      c = true;
    };
  }, [selected, debugOn, rows]);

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

  const needle = filter.trim().toLowerCase();
  const visible = needle
    ? rows.filter((r) => {
        const blob = `${r.title || ""} ${matterTitle(r.matter_id)} ${r.model_name || ""}`.toLowerCase();
        return blob.includes(needle);
      })
    : rows;

  if (loading) return <p className="muted">Loading</p>;
  if (error) return <Err text={error} />;
  if (rows.length === 0) {
    return (
      <div className="empty-state">
        <p className="empty-title">No assistant history yet</p>
      </div>
    );
  }

  const active = rows.find((r) => r.id === selected);
  const convoRuns = runs;
  const timeline = itemsFromWorkerEvents(
    (debugOn ? convoRuns : []).flatMap((run) =>
      (run.steps || []).map((s) => ({
        worker_id: s.label || "step",
        tool: run.title || "run",
        status: s.status || run.status || "",
      })),
    ),
  );

  return (
    <div className="history-layout">
      <div className="stack history-list">
        <label className="field">
          Filter
          <input value={filter} onChange={(e) => setFilter(e.target.value)} aria-label="Filter conversations" />
        </label>
        <div className="row history-actions">
          <p className="muted matters-count">{visible.length} conversation{visible.length === 1 ? "" : "s"}</p>
          <button
            className={debugOn ? "chat-chip chat-chip-on" : "chat-chip"}
            type="button"
            aria-pressed={debugOn}
            title={debugOn ? "Debug on — show Run / tool timeline" : "Debug off — queries and responses only"}
            onClick={() => toggleDebug()}
          >
            Debug: {debugOn ? "On" : "Off"}
          </button>
        </div>
        <ul className="matter-list">
          {visible.map((r) => (
            <li key={r.id}>
              <button
                className={selected === r.id ? "matter-card on" : "matter-card"}
                type="button"
                onClick={() => setSelected(r.id)}
              >
                <span className="matter-card-title">{r.title?.trim() || "Thread"}</span>
                <span className="matter-card-meta">
                  {matterTitle(r.matter_id)}
                  {r.created_at ? ` · ${r.created_at.slice(0, 10)}` : ""}
                  {r.model_name ? ` · ${r.model_name}` : ""}
                </span>
              </button>
            </li>
          ))}
        </ul>
      </div>
      <div className="stack history-detail">
        {!selected ? (
          <p className="muted">Select a conversation to preview messages.</p>
        ) : (
          <>
            <div className="row history-actions">
              <p className="matter-card-title">{active?.title?.trim() || "Thread"}</p>
              {onContinue && active ? (
                <button
                  className="btn primary"
                  type="button"
                  onClick={() => onContinue(active.matter_id, active.id)}
                >
                  Continue in Legal Assistant
                </button>
              ) : null}
            </div>
            <Err text={msgError} />
            <div className="history-messages">
              {messages.length === 0 && !msgError ? <p className="muted">No messages</p> : null}
              {messages.map((m) => (
                <div key={m.id} className={m.role === "user" ? "chat-bubble user" : "chat-bubble"}>
                  <p>{m.content}</p>
                </div>
              ))}
            </div>
            {debugOn ? (
              <div className="history-debug" aria-label="Run debug timeline">
                <Err text={runsError} />
                {!convoRuns.length && !runsError ? (
                  <p className="muted">No journal runs linked to this conversation.</p>
                ) : null}
                {convoRuns.map((run) => (
                  <div key={run.id} className="chat-plan">
                    <div className="chat-plan-head">
                      <strong>{run.title?.trim() || (run.workforce_mode ? "Team run" : "Run")}</strong>
                      <span className="muted chat-plan-status">{run.status || ""}</span>
                    </div>
                    {(run.steps || []).map((s, i) => (
                      <div key={s.id || `${run.id}-step-${i}`} className="chat-step-card">
                        <div className="chat-step-card-head">
                          <strong>{s.label || `Step ${i + 1}`}</strong>
                          <span className="muted">{s.status || ""}</span>
                        </div>
                        {s.detail ? <p className="chat-step-card-body">{s.detail}</p> : null}
                      </div>
                    ))}
                  </div>
                ))}
                <WorkerTimeline items={timeline} title="Tool timeline" />
              </div>
            ) : null}
          </>
        )}
      </div>
    </div>
  );
}


function LibrariesPane({
  onGo,
}: {
  onGo?: (pane: Pane, extra?: { matter?: string; q?: string; convo?: string }) => void;
}) {
  const [collections, setCollections] = useState<{ key: string; name: string; description?: string }[]>([]);
  const [items, setItems] = useState<
    {
      id: string;
      title: string;
      summary?: string;
      collection_key?: string;
      collection_name?: string;
      rag_indexed?: boolean;
      approved_by?: string;
    }[]
  >([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");

  useEffect(() => {
    let cancelled = false;
    (async () => {
      setLoading(true);
      setError("");
      try {
        const [c, i] = await Promise.all([
          api<{ collections: { key: string; name: string; description?: string }[] }>("/libraries/collections"),
          api<{ items: typeof items }>("/libraries/items"),
        ]);
        if (cancelled) return;
        setCollections(c.collections || []);
        setItems(i.items || []);
      } catch (err) {
        if (!cancelled) setError(err instanceof Error ? err.message : "Failed to load Libraries");
      } finally {
        if (!cancelled) setLoading(false);
      }
    })();
    return () => {
      cancelled = true;
    };
  }, []);

  const empty = !loading && items.length === 0;

  return (
    <div className="stack libraries-pane">
      <p className="muted libraries-subtitle">Firm library</p>
      {error ? <Err text={error} /> : null}
      {loading ? <Note>Loading Libraries…</Note> : null}
      {!loading && collections.length ? (
        <div className="libraries-collections" role="list" aria-label="Library collections">
          {collections.map((c) => (
            <div key={c.key} className="libraries-collection-card" role="listitem">
              <strong>{c.name}</strong>
              {c.description ? <p className="muted">{c.description}</p> : null}
              <p className="muted">
                {items.filter((it) => it.collection_key === c.key).length} published
              </p>
            </div>
          ))}
        </div>
      ) : null}
      {empty ? (
        <div className="empty-state">
          <p className="empty-title">Firm library is empty</p>
          <p className="muted">Promote useful matter work here.</p>
          {onGo ? (
            <button className="btn" type="button" onClick={() => onGo("home")}>
              Open Legal Assistant
            </button>
          ) : null}
        </div>
      ) : null}
      {!empty ? (
        <section className="libraries-items" aria-label="Published library items">
          <h2 className="matter-workspace-section">Published</h2>
          <ul className="libraries-item-list">
            {items.map((it) => (
              <li key={it.id} className="libraries-item">
                <div className="libraries-item-head">
                  <strong>{it.title}</strong>
                  <span className="muted">{it.collection_name || it.collection_key || ""}</span>
                </div>
                {it.summary ? <p className="muted">{it.summary.slice(0, 280)}</p> : null}
                <p className="muted libraries-item-meta">
                  {it.rag_indexed ? "RAG indexed" : "Shelf only — not in firm RAG"}
                </p>
              </li>
            ))}
          </ul>
        </section>
      ) : null}
    </div>
  );
}

function NewMatterPane({ onCreated }: { onCreated: OpenMatter }) {
  const [error, setError] = useState("");
  const [pending, setPending] = useState(false);
  async function onSubmit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    setError("");
    setPending(true);
    const fd = new FormData(e.currentTarget);
    try {
      const r = await api<{ matter: { id: string; title: string } }>("/matters", {
        method: "POST",
        body: JSON.stringify({
          title: String(fd.get("title") || ""),
          client_name: String(fd.get("client_name") || ""),
          description: String(fd.get("description") || ""),
        }),
      });
      await Promise.resolve(onCreated(r.matter.id, r.matter.title));
    } catch (err) {
      setError(err instanceof Error ? err.message : "create failed");
    } finally {
      setPending(false);
    }
  }
  return (
    <form className="stack" onSubmit={onSubmit}>
      <label className="field">
        Title
        <input name="title" required placeholder="Matter title" />
      </label>
      <label className="field">
        Client
        <input name="client_name" placeholder="Client name" />
      </label>
      <label className="field">
        Description
        <input name="description" placeholder="Optional description" />
      </label>
      <Err text={error} />
      <button className="btn primary" type="submit" disabled={pending}>
        {pending ? "Creating…" : "Create"}
      </button>
    </form>
  );
}

function MatterPane({
  id,
  onTitle,
  onOpenAssistant,
  onGo,
}: {
  id: string;
  onTitle: OpenMatter;
  onOpenAssistant: OpenMatter;
  onGo?: (pane: Pane, extra?: { matter?: string; q?: string; convo?: string }) => void;
}) {
  type MatterSurface = "overview" | "docs" | "assistant" | "runs";
  type RunRow = { id: string; title?: string; playbook_key?: string | null; status?: string };
  type ConvoMini = { id: string; title?: string; model_name?: string };

  const [error, setError] = useState("");
  const [fileError, setFileError] = useState("");
  const [row, setRow] = useState<{
    title?: string;
    client_name?: string;
    description?: string;
    status?: string;
  } | null>(null);
  const [files, setFiles] = useState<VaultFile[]>([]);
  const [runs, setRuns] = useState<RunRow[]>([]);
  const [convos, setConvos] = useState<ConvoMini[]>([]);
  const [filesLoading, setFilesLoading] = useState(false);
  const [busyId, setBusyId] = useState("");
  const [preview, setPreview] = useState<{ filename: string; content: string } | null>(null);
  const [refreshKey, setRefreshKey] = useState(0);
  const [surface, setSurface] = useState<MatterSurface>("overview");

  useEffect(() => {
    if (!id) return;
    let c = false;
    setError("");
    setRow(null);
    setRuns([]);
    setConvos([]);
    api<{
      matter: {
        id: string;
        title: string;
        client_name?: string;
        description?: string;
        status?: string;
      };
      files?: VaultFile[];
      conversations?: ConvoMini[];
    }>(`/matters/${id}`)
      .then((r) => {
        if (c) return;
        setRow(r.matter);
        setConvos(r.conversations || []);
        if (r.files) setFiles(r.files);
        touchRecent(id);
        onTitle(id, r.matter.title);
      })
      .catch((err) => {
        if (!c) setError(err instanceof Error ? err.message : "load failed");
      });
    return () => {
      c = true;
    };
  }, [id, onTitle, refreshKey]);

  useEffect(() => {
    if (!id) return;
    let c = false;
    setRuns([]);
    api<{ runs: RunRow[] }>(`/matters/${id}/runs`)
      .then((r) => {
        if (!c) setRuns(r.runs || []);
      })
      .catch(() => {
        if (!c) setRuns([]);
      });
    return () => {
      c = true;
    };
  }, [id, refreshKey]);

  useEffect(() => {
    if (!id) return;
    let c = false;
    setFilesLoading(true);
    setFileError("");
    setPreview(null);
    api<{ files: VaultFile[] }>(`/matters/${id}/files`)
      .then((r) => {
        if (c) return;
        setFiles(r.files || []);
      })
      .catch((err) => {
        if (c) return;
        setFileError(err instanceof Error ? err.message : "load files failed");
        setFiles([]);
      })
      .finally(() => {
        if (!c) setFilesLoading(false);
      });
    return () => {
      c = true;
    };
  }, [id, refreshKey]);

  async function onDownload(fileId: string) {
    setBusyId(fileId);
    setFileError("");
    try {
      const r = await api<{ url: string; filename: string }>(`/files/${fileId}/download`);
      if (!r.url) throw new Error("download URL missing");
      window.open(r.url, "_blank", "noopener,noreferrer");
    } catch (err) {
      setFileError(err instanceof Error ? err.message : "download failed");
    } finally {
      setBusyId("");
    }
  }

  async function onPreview(fileId: string) {
    setBusyId(fileId);
    setFileError("");
    try {
      const r = await api<{ filename: string; content: string }>(`/files/${fileId}/content`);
      setPreview({ filename: r.filename || "Preview", content: r.content || "" });
    } catch (err) {
      setFileError(err instanceof Error ? err.message : "preview failed");
    } finally {
      setBusyId("");
    }
  }

  function openInLA() {
    onOpenAssistant(id, row?.title);
  }

  if (error) return <Err text={error} />;
  if (!row) return <Note>Loading</Note>;

  const statusLabel = (row.status || "open").trim() || "open";
  const recentRuns = runs.slice(0, 5);

  return (
    <div className="stack matter-workspace">
      <header className="matter-workspace-header">
        <div>
          <div className="row matter-ethical-wall">
            <p className="matter-workspace-title">{row.title || id}</p>
            <span className="matter-status-chip" title="Matter status">
              {statusLabel}
            </span>
          </div>
          <p className="muted matter-workspace-meta">
            {row.client_name?.trim() || "No client"}
          </p>
          {row.description?.trim() ? (
            <p className="muted matter-workspace-desc">{row.description.trim()}</p>
          ) : null}
        </div>
        <div className="row matter-workspace-actions">
          <button className="btn primary" type="button" onClick={openInLA}>
            Open in Legal Assistant
          </button>
        </div>
      </header>

      <div className="matter-segments" role="tablist" aria-label="Matter surfaces">
        {(
          [
            ["overview", "Overview"],
            ["docs", "Docs"],
            ["assistant", "Assistant"],
            ["runs", "Runs"],
          ] as const
        ).map(([key, label]) => (
          <button
            key={key}
            type="button"
            role="tab"
            aria-selected={surface === key}
            className={surface === key ? "matter-seg on" : "matter-seg"}
            onClick={() => setSurface(key)}
          >
            {label}
          </button>
        ))}
      </div>

      {surface === "overview" ? (
        <section className="matter-overview" aria-label="Matter overview">
          <div className="matter-cards">
            <button className="matter-stat-card" type="button" onClick={() => setSurface("docs")}>
              <span className="matter-stat-value">{filesLoading ? "…" : files.length}</span>
              <span className="muted">Docs</span>
            </button>
            <button className="matter-stat-card" type="button" onClick={() => setSurface("runs")}>
              <span className="matter-stat-value">{runs.length}</span>
              <span className="muted">Runs</span>
            </button>
            <button className="matter-stat-card" type="button" onClick={() => setSurface("assistant")}>
              <span className="matter-stat-value">{convos.length}</span>
              <span className="muted">Threads</span>
            </button>
            <div className="matter-stat-card matter-stat-static">
              <span className="matter-stat-value matter-stat-status">{statusLabel}</span>
              <span className="muted">Status</span>
            </div>
          </div>
          <div className="row matters-toolbar" style={{ marginTop: "0.75rem" }}>
            <h2 className="matter-workspace-section">Recent runs</h2>
            <button className="text-btn" type="button" onClick={() => setSurface("runs")}>
              All runs
            </button>
          </div>
          {recentRuns.length === 0 ? (
            <div className="empty-state">
              <p className="empty-title">No runs yet</p>
              <p className="muted">Run a playbook from Legal Assistant.</p>
              <button className="btn primary" type="button" onClick={openInLA}>
                Open in Legal Assistant
              </button>
            </div>
          ) : (
            <ul className="matter-list">
              {recentRuns.map((r) => (
                <li key={r.id}>
                  <div className="matter-card">
                    <span className="matter-card-title">{r.title?.trim() || r.playbook_key || "Run"}</span>
                    <span className="matter-card-meta">{r.status || "—"}</span>
                  </div>
                </li>
              ))}
            </ul>
          )}
        </section>
      ) : null}

      {surface === "docs" ? (
        <section className="matter-workspace-files" aria-label="Matter documents">
          <div className="row matters-toolbar">
            <h2 className="matter-workspace-section">Docs</h2>
            <div className="row" style={{ gap: "0.5rem" }}>
              <p className="muted matters-count">
                {filesLoading
                  ? "Loading…"
                  : files.length === 0
                    ? "No files"
                    : `${files.length} file${files.length === 1 ? "" : "s"}`}
              </p>
              <button
                className="btn"
                type="button"
                disabled={filesLoading}
                onClick={() => setRefreshKey((n) => n + 1)}
              >
                {filesLoading ? "Refreshing…" : "Refresh"}
              </button>
            </div>
          </div>
          <Err text={fileError} />
          {filesLoading && files.length === 0 ? (
            <Note>Loading files…</Note>
          ) : !filesLoading && files.length === 0 ? (
            <div className="empty-state">
              <p className="empty-title">No files yet</p>
              <p className="muted">Upload from Legal Assistant on this matter.</p>
              <button className="btn primary" type="button" onClick={openInLA}>
                Open in Legal Assistant
              </button>
            </div>
          ) : (
            <ul className="matter-list file-list">
              {files.map((f) => (
                <li key={f.id}>
                  <div className="matter-card file-card">
                    <span className="matter-card-title">{f.filename}</span>
                    <span className="matter-card-meta">
                      {formatBytes(f.byte_size)}
                      {f.mime ? ` · ${f.mime}` : ""}
                    </span>
                    <div className="row file-actions">
                      <button
                        className="btn"
                        type="button"
                        disabled={busyId === f.id}
                        onClick={() => void onPreview(f.id)}
                      >
                        Preview
                      </button>
                      <button
                        className="btn"
                        type="button"
                        disabled={busyId === f.id}
                        onClick={() => void onDownload(f.id)}
                      >
                        Download
                      </button>
                    </div>
                  </div>
                </li>
              ))}
            </ul>
          )}
          {preview ? (
            <div className="file-preview">
              <div className="row matters-toolbar">
                <p className="empty-title" style={{ fontSize: "1.05rem" }}>
                  {preview.filename}
                </p>
                <button className="text-btn" type="button" onClick={() => setPreview(null)}>
                  Close preview
                </button>
              </div>
              <pre className="file-preview-body">{preview.content || "(empty preview)"}</pre>
            </div>
          ) : null}
        </section>
      ) : null}

      {surface === "assistant" ? (
        <section className="stack" aria-label="Matter assistant">
          <div className="empty-state">
            <p className="empty-title">Legal Assistant</p>
            <p className="muted">Ask about this matter with the chip set.</p>
            <button className="btn primary" type="button" onClick={openInLA}>
              Open in Legal Assistant
            </button>
          </div>
          {convos.length ? (
            <ul className="matter-list">
              {convos.slice(0, 8).map((c) => (
                <li key={c.id}>
                  <button
                    className="matter-card"
                    type="button"
                    onClick={() => onGo?.("home", { matter: id, convo: c.id })}
                  >
                    <span className="matter-card-title">{c.title?.trim() || "Thread"}</span>
                    <span className="matter-card-meta">{c.model_name || "Continue"}</span>
                  </button>
                </li>
              ))}
            </ul>
          ) : null}
        </section>
      ) : null}

      {surface === "runs" ? (
        <section className="stack" aria-label="Playbook runs">
          <div className="row matters-toolbar">
            <h2 className="matter-workspace-section">Runs</h2>
            <button className="btn primary" type="button" onClick={openInLA}>
              Run in Assistant
            </button>
          </div>
          {runs.length === 0 ? (
            <div className="empty-state">
              <p className="empty-title">No runs yet</p>
              <p className="muted">Run a playbook from Legal Assistant.</p>
            </div>
          ) : (
            <ul className="matter-list">
              {runs.map((r) => (
                <li key={r.id}>
                  <div className="matter-card">
                    <span className="matter-card-title">{r.title?.trim() || r.playbook_key || "Run"}</span>
                    <span className="matter-card-meta">
                      {r.status || "—"}
                      {r.playbook_key ? ` · ${r.playbook_key}` : ""}
                    </span>
                  </div>
                </li>
              ))}
            </ul>
          )}
        </section>
      ) : null}
    </div>
  );
}

type WorkflowStep = {
  order?: number;
  kind?: string;
  skill?: string;
  slug?: string;
  name?: string;
  schema?: unknown;
};

type WorkflowRow = {
  id: string;
  name: string;
  enabled?: boolean;
  steps?: WorkflowStep[];
};

function stepLabel(step: WorkflowStep): string {
  const kind = String(step.kind || "skill");
  if (kind === "tabular_review") {
    return step.name?.trim() || "Tabular review";
  }
  const skill = String(step.skill || step.slug || "").trim();
  return skill ? `${kind}: ${skill}` : kind;
}

function WorkflowsPane({ matters }: { matters: MatterRow[] }) {
  const [rows, setRows] = useState<WorkflowRow[]>([]);
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(true);
  const [filter, setFilter] = useState("");
  const [selected, setSelected] = useState("");
  const [detail, setDetail] = useState<WorkflowRow | null>(null);
  const [detailError, setDetailError] = useState("");
  const [detailLoading, setDetailLoading] = useState(false);
  const [matterId, setMatterId] = useState("");
  const [runPending, setRunPending] = useState(false);
  const [runError, setRunError] = useState("");
  const [runResult, setRunResult] = useState("");

  useEffect(() => {
    if (!matterId && matters.length) setMatterId(matters[0].id);
  }, [matters, matterId]);

  useEffect(() => {
    let c = false;
    setLoading(true);
    setError("");
    api<{ workflows: WorkflowRow[] }>("/workflows")
      .then((r) => {
        if (!c) setRows(r.workflows || []);
      })
      .catch((err) => {
        if (!c) {
          setError(err instanceof Error ? err.message : "load failed");
          setRows([]);
        }
      })
      .finally(() => {
        if (!c) setLoading(false);
      });
    return () => {
      c = true;
    };
  }, []);

  useEffect(() => {
    if (!selected) {
      setDetail(null);
      setDetailError("");
      setRunError("");
      setRunResult("");
      return;
    }
    let c = false;
    setDetailLoading(true);
    setDetailError("");
    setRunError("");
    setRunResult("");
    api<{ workflow: WorkflowRow }>(`/workflows/${selected}`)
      .then((r) => {
        if (!c) setDetail(r.workflow || null);
      })
      .catch((err) => {
        if (!c) {
          setDetail(null);
          setDetailError(err instanceof Error ? err.message : "detail failed");
        }
      })
      .finally(() => {
        if (!c) setDetailLoading(false);
      });
    return () => {
      c = true;
    };
  }, [selected]);

  const needle = filter.trim().toLowerCase();
  const visible = needle
    ? rows.filter((w) => {
        const blob = `${w.name || ""} ${w.enabled === false ? "disabled" : "enabled"}`.toLowerCase();
        return blob.includes(needle);
      })
    : rows;

  async function onRun() {
    if (!selected || !detail) return;
    setRunError("");
    setRunResult("");
    if (!detail.enabled) {
      setRunError("Workflow is disabled");
      return;
    }
    if (!matterId) {
      setRunError("Select a matter to run this workflow");
      return;
    }
    setRunPending(true);
    try {
      const r = await api<{
        run?: { id?: string; status?: string };
        results?: unknown[];
      }>(`/workflows/${selected}/run`, {
        method: "POST",
        body: JSON.stringify({ matter_id: matterId }),
      });
      const status = r.run?.status || "completed";
      const id = r.run?.id ? ` (${r.run.id})` : "";
      const n = Array.isArray(r.results) ? r.results.length : 0;
      setRunResult(`Run ${status}${id} · ${n} step result${n === 1 ? "" : "s"}`);
    } catch (err) {
      setRunError(err instanceof Error ? err.message : "run failed");
    } finally {
      setRunPending(false);
    }
  }

  if (loading) return <p className="muted">Loading</p>;
  if (error) return <Err text={error} />;
  if (rows.length === 0) {
    return (
      <div className="empty-state">
        <p className="empty-title">No playbooks yet</p>
        <p className="muted">Admins publish firm processes here.</p>
      </div>
    );
  }

  const steps = detail?.steps || [];
  const enabled = detail?.enabled !== false;

  return (
    <div className="history-layout workflows-layout">
      <div className="stack history-list">
        <label className="field">
          Filter
          <input
            value={filter}
            onChange={(e) => setFilter(e.target.value)}
            aria-label="Filter workflows"
            placeholder="Name or enabled/disabled"
          />
        </label>
        <p className="muted matters-count">
          {visible.length} workflow{visible.length === 1 ? "" : "s"}
          {needle ? ` matching “${filter.trim()}”` : ""}
        </p>
        {visible.length === 0 ? (
          <div className="empty-state">
            <p className="empty-title">No matching workflows</p>
            <p className="muted">Try a different name or clear the filter.</p>
          </div>
        ) : (
          <ul className="matter-list">
            {visible.map((w) => {
              const n = Array.isArray(w.steps) ? w.steps.length : 0;
              const on = w.enabled !== false;
              return (
                <li key={w.id}>
                  <button
                    className={selected === w.id ? "matter-card on" : "matter-card"}
                    type="button"
                    onClick={() => setSelected(w.id)}
                  >
                    <span className="matter-card-title">{w.name}</span>
                    <span className="matter-card-meta">
                      {on ? "Enabled" : "Disabled"}
                      {` · ${n} step${n === 1 ? "" : "s"}`}
                    </span>
                  </button>
                </li>
              );
            })}
          </ul>
        )}
      </div>
      <div className="stack history-detail">
        {!selected ? (
          <p className="muted">Select a workflow to view steps and run it on a matter.</p>
        ) : detailLoading ? (
          <p className="muted">Loading detail…</p>
        ) : detailError ? (
          <Err text={detailError} />
        ) : !detail ? (
          <div className="empty-state">
            <p className="empty-title">Workflow not found</p>
            <p className="muted">It may have been removed. Refresh the list from the left.</p>
          </div>
        ) : (
          <>
            <div className="row history-actions">
              <div>
                <p className="matter-card-title">{detail.name}</p>
                <p className="matter-card-meta">
                  {enabled ? "Enabled" : "Disabled"}
                  {` · ${steps.length} step${steps.length === 1 ? "" : "s"}`}
                </p>
              </div>
            </div>
            <h2 className="workflows-section-title">Steps</h2>
            {steps.length === 0 ? (
              <p className="muted">No steps in this workflow definition.</p>
            ) : (
              <ol className="workflow-steps">
                {steps
                  .slice()
                  .sort((a, b) => Number(a.order || 0) - Number(b.order || 0))
                  .map((s, i) => (
                    <li key={`${s.order ?? i}-${stepLabel(s)}`}>
                      <span className="workflow-step-order">{s.order ?? i + 1}</span>
                      <span>{stepLabel(s)}</span>
                    </li>
                  ))}
              </ol>
            )}
            <h2 className="workflows-section-title">Run</h2>
            {!enabled ? (
              <p className="muted">This workflow is disabled — run is unavailable until it is enabled.</p>
            ) : matters.length === 0 ? (
              <div className="empty-state">
                <p className="empty-title">No matters to run against</p>
                <p className="muted">Create a matter first, then run this workflow on it.</p>
              </div>
            ) : (
              <div className="stack workflow-run">
                <label className="field">
                  Matter
                  <select
                    value={matterId}
                    onChange={(e) => setMatterId(e.target.value)}
                    aria-label="Matter for workflow run"
                  >
                    {matters.map((m) => (
                      <option key={m.id} value={m.id}>
                        {m.title}
                        {m.client_name?.trim() ? ` · ${m.client_name}` : ""}
                      </option>
                    ))}
                  </select>
                </label>
                <button
                  className="btn primary"
                  type="button"
                  disabled={runPending || !matterId}
                  onClick={() => void onRun()}
                >
                  {runPending ? "Running…" : "Run workflow"}
                </button>
              </div>
            )}
            <Err text={runError} />
            {runResult ? <p className="muted">{runResult}</p> : null}
          </>
        )}
      </div>
    </div>
  );
}

function ListPane({
  path,
  keyName,
  empty = "None",
}: {
  path: string;
  keyName: string;
  empty?: string;
}) {
  const [error, setError] = useState("");
  const [rows, setRows] = useState<{ id: string; name: string }[]>([]);
  useEffect(() => {
    let c = false;
    api<Record<string, { id: string; name: string }[]>>(path)
      .then((r) => {
        if (!c) setRows(r[keyName] || []);
      })
      .catch((err) => {
        if (!c) setError(err instanceof Error ? err.message : "load failed");
      });
    return () => {
      c = true;
    };
  }, [path, keyName]);
  if (error) return <Err text={error} />;
  if (rows.length === 0) return <Note>{empty}</Note>;
  return (
    <ul className="plain-list">
      {rows.map((r) => (
        <li key={r.id}>{r.name}</li>
      ))}
    </ul>
  );
}

function ProfilePane({
  displayName,
  email,
  onDisplayName,
  onGo,
}: {
  displayName: string;
  email: string;
  onDisplayName?: (name: string) => void;
  onGo?: (pane: Pane) => void;
}) {
  const [name, setName] = useState(displayName || "");
  const [nameNote, setNameNote] = useState("");
  const [nameError, setNameError] = useState("");
  const [namePending, setNamePending] = useState(false);
  const [currentPassword, setCurrentPassword] = useState("");
  const [newPassword, setNewPassword] = useState("");
  const [confirmPassword, setConfirmPassword] = useState("");
  const [pwNote, setPwNote] = useState("");
  const [pwError, setPwError] = useState("");
  const [pwPending, setPwPending] = useState(false);

  useEffect(() => {
    setName(displayName || "");
  }, [displayName]);

  async function saveName(e: FormEvent) {
    e.preventDefault();
    setNameError("");
    setNameNote("");
    const trimmed = name.trim();
    if (!trimmed) {
      setNameError("Display name required");
      return;
    }
    setNamePending(true);
    try {
      const r = await api<{ user: { display_name: string } }>("/auth/me", {
        method: "PATCH",
        body: JSON.stringify({ display_name: trimmed }),
      });
      const next = r.user?.display_name || trimmed;
      setName(next);
      onDisplayName?.(next);
      setNameNote("Display name updated");
    } catch (err) {
      setNameError(err instanceof Error ? err.message : "update failed");
    } finally {
      setNamePending(false);
    }
  }

  async function changePassword(e: FormEvent) {
    e.preventDefault();
    setPwError("");
    setPwNote("");
    if (newPassword.length < 8) {
      setPwError("New password must be at least 8 characters");
      return;
    }
    if (newPassword !== confirmPassword) {
      setPwError("New password and confirmation do not match");
      return;
    }
    setPwPending(true);
    try {
      await api("/auth/password", {
        method: "POST",
        body: JSON.stringify({
          current_password: currentPassword,
          new_password: newPassword,
        }),
      });
      setPwNote("Password changed. Sign in again on other devices.");
      setCurrentPassword("");
      setNewPassword("");
      setConfirmPassword("");
    } catch (err) {
      setPwError(err instanceof Error ? err.message : "password change failed");
    } finally {
      setPwPending(false);
    }
  }

  return (
    <div className="stack profile-pane">
      <dl className="kv">
        <dt>Email</dt>
        <dd>{email}</dd>
      </dl>
      <form className="stack profile-block" onSubmit={(e) => void saveName(e)}>
        <h2 className="workflows-section-title">Display name</h2>
        <label className="field">
          Name
          <input value={name} onChange={(e) => setName(e.target.value)} autoComplete="nickname" />
        </label>
        <Err text={nameError} />
        {nameNote ? <p className="muted">{nameNote}</p> : null}
        <button className="btn primary" type="submit" disabled={namePending}>
          Save name
        </button>
      </form>
      <form className="stack profile-block" onSubmit={(e) => void changePassword(e)}>
        <h2 className="workflows-section-title">Change password</h2>
        <p className="muted">Local account only — no identity provider.</p>
        <label className="field">
          Current password
          <input
            type="password"
            value={currentPassword}
            onChange={(e) => setCurrentPassword(e.target.value)}
            autoComplete="current-password"
            required
          />
        </label>
        <label className="field">
          New password
          <input
            type="password"
            value={newPassword}
            onChange={(e) => setNewPassword(e.target.value)}
            autoComplete="new-password"
            minLength={8}
            required
          />
        </label>
        <label className="field">
          Confirm new password
          <input
            type="password"
            value={confirmPassword}
            onChange={(e) => setConfirmPassword(e.target.value)}
            autoComplete="new-password"
            minLength={8}
            required
          />
        </label>
        <Err text={pwError} />
        {pwNote ? <p className="muted">{pwNote}</p> : null}
        <button className="btn primary" type="submit" disabled={pwPending}>
          Change password
        </button>
      </form>
      {onGo ? (
        <div className="row">
          <button className="btn" type="button" onClick={() => onGo("agents")}>
            Agents
          </button>
          <button className="btn" type="button" onClick={() => onGo("skills")}>
            Skills
          </button>
          <button className="btn" type="button" onClick={() => onGo("settings")}>
            Settings
          </button>
        </div>
      ) : null}
    </div>
  );
}

function SettingsPane({ admin, onGo }: { admin: boolean; onGo?: (pane: Pane) => void }) {
  const [prefs, setPrefs] = useState<Prefs>({ theme: "dark", fontPx: 16 });
  useEffect(() => setPrefs(loadPrefs()), []);
  function patch(next: Prefs) {
    setPrefs(next);
    savePrefs(next);
  }
  return (
    <div className="stack">
      <label className="field">
        Theme
        <select
          value={prefs.theme}
          onChange={(e) => patch({ ...prefs, theme: e.target.value === "light" ? "light" : "dark" })}
        >
          <option value="dark">Dark</option>
          <option value="light">Light</option>
        </select>
      </label>
      <label className="field">
        Font size
        <input
          type="number"
          min={12}
          max={22}
          value={prefs.fontPx}
          onChange={(e) => patch({ ...prefs, fontPx: Number(e.target.value) || 16 })}
        />
      </label>
      {onGo ? (
        <div className="row">
          <button className="btn" type="button" onClick={() => onGo("agents")}>
            Agents
          </button>
          <button className="btn" type="button" onClick={() => onGo("skills")}>
            Skills
          </button>
        </div>
      ) : null}
      {admin ? (
        <Note>Administration tools remain in the left rail for admins.</Note>
      ) : (
        <Note>Agents and skills are available from Settings or your profile menu.</Note>
      )}
    </div>
  );
}
