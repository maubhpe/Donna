"use client";

import { FormEvent, useEffect, useState } from "react";
import { api } from "./api";
import type { Pane } from "./panes";

type LibraryCollection = {
  id: string;
  key: string;
  name: string;
  description?: string;
};

type LibraryItem = {
  id: string;
  title: string;
  summary?: string;
  collection_key?: string;
  source_matter_id?: string;
  rag_indexed?: boolean;
};

function Err({ text }: { text: string }) {
  return text ? (
    <p className="danger" role="alert">
      {text}
    </p>
  ) : null;
}

export function LibrariesPane({
  onGo,
}: {
  onGo?: (pane: Pane, extra?: { matter?: string; q?: string; convo?: string }) => void;
}) {
  const [collections, setCollections] = useState<LibraryCollection[]>([]);
  const [items, setItems] = useState<LibraryItem[]>([]);
  const [openKey, setOpenKey] = useState("");
  const [error, setError] = useState("");
  const [creating, setCreating] = useState(false);
  const [name, setName] = useState("");
  const [description, setDescription] = useState("");
  const [pending, setPending] = useState(false);
  const [editName, setEditName] = useState("");
  const [editDescription, setEditDescription] = useState("");
  const [uploadTitle, setUploadTitle] = useState("");
  const [uploadBody, setUploadBody] = useState("");
  const [viewingItemId, setViewingItemId] = useState("");
  const [viewBody, setViewBody] = useState("");

  async function reload() {
    const [cols, listed] = await Promise.all([
      api<{ collections: LibraryCollection[] }>("/libraries/collections"),
      api<{ items: LibraryItem[] }>("/libraries/items"),
    ]);
    setCollections(cols.collections || []);
    setItems(listed.items || []);
  }

  useEffect(() => {
    reload().catch((err) => setError(err instanceof Error ? err.message : "load failed"));
  }, []);

  const open = collections.find((c) => c.key === openKey) || null;
  const openItems = items.filter((i) => !openKey || i.collection_key === openKey);

  async function onCreate(e: FormEvent) {
    e.preventDefault();
    setPending(true);
    setError("");
    try {
      const r = await api<{ collection: LibraryCollection }>("/libraries/collections", {
        method: "POST",
        body: JSON.stringify({ name: name.trim(), description: description.trim() }),
      });
      setCreating(false);
      setName("");
      setDescription("");
      await reload();
      if (r.collection?.key) setOpenKey(r.collection.key);
    } catch (err) {
      setError(err instanceof Error ? err.message : "create failed");
    } finally {
      setPending(false);
    }
  }

  async function onSaveCollection() {
    if (!open) return;
    setPending(true);
    setError("");
    try {
      await api(`/libraries/collections/${open.key}`, {
        method: "PATCH",
        body: JSON.stringify({
          name: editName.trim() || open.name,
          description: editDescription.trim(),
        }),
      });
      await reload();
    } catch (err) {
      setError(err instanceof Error ? err.message : "save failed");
    } finally {
      setPending(false);
    }
  }

  async function onDeleteCollection() {
    if (!open) return;
    if (!window.confirm(`Delete library "${open.name}" and its items?`)) return;
    setPending(true);
    setError("");
    try {
      await api(`/libraries/collections/${open.key}`, { method: "DELETE" });
      setOpenKey("");
      await reload();
    } catch (err) {
      setError(err instanceof Error ? err.message : "delete failed");
    } finally {
      setPending(false);
    }
  }

  async function onAddItem(e: FormEvent) {
    e.preventDefault();
    if (!open) return;
    setPending(true);
    setError("");
    try {
      await api(`/libraries/collections/${open.key}/items`, {
        method: "POST",
        body: JSON.stringify({ title: uploadTitle.trim(), body: uploadBody.trim() }),
      });
      setUploadTitle("");
      setUploadBody("");
      await reload();
    } catch (err) {
      setError(err instanceof Error ? err.message : "add failed");
    } finally {
      setPending(false);
    }
  }

  async function onViewItem(id: string) {
    setPending(true);
    setError("");
    try {
      const r = await api<{ item: LibraryItem & { body_text?: string } }>(`/libraries/items/${id}`);
      setViewingItemId(id);
      setViewBody(r.item.body_text || r.item.summary || "");
    } catch (err) {
      setError(err instanceof Error ? err.message : "view failed");
    } finally {
      setPending(false);
    }
  }

  async function onDeleteItem(id: string) {
    setPending(true);
    setError("");
    try {
      await api(`/libraries/items/${id}`, { method: "DELETE" });
      if (viewingItemId === id) {
        setViewingItemId("");
        setViewBody("");
      }
      await reload();
    } catch (err) {
      setError(err instanceof Error ? err.message : "delete failed");
    } finally {
      setPending(false);
    }
  }

  if (creating) {
    return (
      <div className="stack">
        <button className="text-btn" type="button" onClick={() => setCreating(false)}>
          ← Back to libraries
        </button>
        <h2 className="matter-workspace-section">Create New Library</h2>
        <form className="stack" onSubmit={(e) => void onCreate(e)}>
          <label className="field">
            Name
            <input value={name} onChange={(e) => setName(e.target.value)} required placeholder="Precedents" />
          </label>
          <label className="field">
            Description
            <input value={description} onChange={(e) => setDescription(e.target.value)} placeholder="Optional" />
          </label>
          <Err text={error} />
          <button className="btn primary" type="submit" disabled={pending || !name.trim()}>
            {pending ? "Creating…" : "Create library"}
          </button>
        </form>
      </div>
    );
  }

  if (open) {
    return (
      <div className="stack">
        <button
          className="text-btn"
          type="button"
          onClick={() => {
            setOpenKey("");
            setError("");
            setViewingItemId("");
            setViewBody("");
          }}
        >
          ← All libraries
        </button>
        <h2 className="matter-workspace-section">{open.name}</h2>
        <label className="field">
          Name
          <input value={editName} onChange={(e) => setEditName(e.target.value)} />
        </label>
        <label className="field">
          Description
          <input value={editDescription} onChange={(e) => setEditDescription(e.target.value)} />
        </label>
        <div className="row matters-toolbar">
          <button className="btn" type="button" disabled={pending} onClick={() => void onSaveCollection()}>
            Modify
          </button>
          <button className="btn" type="button" disabled={pending} onClick={() => void onDeleteCollection()}>
            Delete library
          </button>
        </div>
        <Err text={error} />
        <h2 className="workflows-section-title">Files</h2>
        {openItems.length === 0 ? (
          <p className="muted">No files in this library yet.</p>
        ) : (
          <ul className="matter-list">
            {openItems.map((item) => (
              <li key={item.id} className="matter-row">
                <div className="matter-card matter-card-main">
                  <span className="matter-card-title">{item.title}</span>
                  <span className="matter-card-meta">{item.summary || "Library item"}</span>
                </div>
                <div className="row matters-toolbar">
                  <button className="btn" type="button" disabled={pending} onClick={() => void onViewItem(item.id)}>
                    View
                  </button>
                  <button className="btn" type="button" disabled={pending} onClick={() => void onDeleteItem(item.id)}>
                    Delete
                  </button>
                </div>
              </li>
            ))}
          </ul>
        )}
        {viewingItemId ? (
          <div className="stack">
            <h2 className="workflows-section-title">View file</h2>
            <pre className="muted" style={{ whiteSpace: "pre-wrap", margin: 0 }}>
              {viewBody || "(empty)"}
            </pre>
            <button
              className="text-btn"
              type="button"
              onClick={() => {
                setViewingItemId("");
                setViewBody("");
              }}
            >
              Close view
            </button>
          </div>
        ) : null}
        <form className="stack" onSubmit={(e) => void onAddItem(e)}>
          <h2 className="workflows-section-title">Upload / Publish</h2>
          <label className="field">
            Title
            <input value={uploadTitle} onChange={(e) => setUploadTitle(e.target.value)} required />
          </label>
          <label className="field">
            Text
            <textarea value={uploadBody} onChange={(e) => setUploadBody(e.target.value)} rows={4} />
          </label>
          <button className="btn primary" type="submit" disabled={pending || !uploadTitle.trim()}>
            {pending ? "Saving…" : "Publish"}
          </button>
        </form>
        {onGo ? (
          <p className="muted">
            Matter vault files stay on the matter. Promote from a matter when you want a governed copy here.{" "}
            <button className="text-btn" type="button" onClick={() => onGo("matters")}>
              Open matters
            </button>
          </p>
        ) : null}
      </div>
    );
  }

  return (
    <div className="stack">
      <div className="row matters-toolbar">
        <button
          className="btn primary"
          type="button"
          onClick={() => {
            setCreating(true);
            setError("");
          }}
        >
          New library
        </button>
        <p className="muted matters-count">
          {collections.length} librar{collections.length === 1 ? "y" : "ies"}
        </p>
      </div>
      <Err text={error} />
      {collections.length === 0 ? (
        <div className="empty-state">
          <p className="empty-title">No libraries</p>
          <p className="muted">Create a library to hold published precedents and forms.</p>
        </div>
      ) : (
        <ul className="matter-list">
          {collections.map((c) => {
            const n = items.filter((i) => i.collection_key === c.key).length;
            return (
              <li key={c.id}>
                <button
                  className="matter-card"
                  type="button"
                  onClick={() => {
                    setOpenKey(c.key);
                    setEditName(c.name);
                    setEditDescription(c.description || "");
                    setError("");
                  }}
                >
                  <span className="matter-card-title">{c.name}</span>
                  <span className="matter-card-meta">
                    {n} file{n === 1 ? "" : "s"}
                    {c.description?.trim() ? ` · ${c.description.trim()}` : ""}
                  </span>
                </button>
              </li>
            );
          })}
        </ul>
      )}
    </div>
  );
}
