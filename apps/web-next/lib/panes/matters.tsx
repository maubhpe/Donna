"use client";

import { FormEvent, useEffect, useMemo, useState } from "react";
import { api } from "../api";
import * as Icon from "../icons";
import { filterMatters, recentsFor, type MatterRow } from "../recents";
import { type OpenMatter } from "./types";

function Err({ text }: { text: string }) {
  return text ? (
    <p className="danger" role="alert">
      {text}
    </p>
  ) : null;
}

export function MattersPane({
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

export function RecentMattersPane({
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

export function AssistantHistoryPane({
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

  const matterTitle = useMemo(() => {
    const map = new Map(matters.map((m) => [m.id, m.title]));
    return (id: string) => map.get(id) || "Matter";
  }, [matters]);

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

  return (
    <div className="history-layout">
      <div className="stack history-list">
        <label className="field">
          Filter
          <input value={filter} onChange={(e) => setFilter(e.target.value)} aria-label="Filter conversations" />
        </label>
        <p className="muted matters-count">{visible.length} conversation{visible.length === 1 ? "" : "s"}</p>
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
          </>
        )}
      </div>
    </div>
  );
}



export function NewMatterPane({ onCreated }: { onCreated: OpenMatter }) {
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


