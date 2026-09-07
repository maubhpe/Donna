"use client";

import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Textarea } from "@/components/ui/textarea";
import { Card, CardContent } from "@/components/ui/card";
import { Badge } from "@/components/ui/badge";

import { FormEvent, useRef, useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "./api";
import { queryKeys } from "./query";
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
  rag_indexed?: boolean;
  filename?: string;
  mime?: string;
  byte_size?: number;
  object_key?: string;
  object_bucket?: string;
  source_matter_id?: string | null;
  source_file_id?: string | null;
  source_kind?: string;
};

function Err({ text }: { text: string }) {
  return text ? (
    <p className="danger" role="alert">
      {text}
    </p>
  ) : null;
}

function fileMeta(item: LibraryItem): string {
  const parts: string[] = [];
  if (item.filename) parts.push(item.filename);
  if (typeof item.byte_size === "number" && item.byte_size > 0) {
    parts.push(`${item.byte_size} bytes`);
  }
  if (item.mime) parts.push(item.mime);
  if (item.object_key) parts.push("library store");
  else if (item.summary) parts.push(item.summary.slice(0, 80));
  return parts.join(" · ") || "Library item";
}

export function LibrariesPane({
  onGo,
}: {
  onGo?: (pane: Pane, extra?: { matter?: string; q?: string; convo?: string }) => void;
}) {
  const queryClient = useQueryClient();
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
  const [viewMeta, setViewMeta] = useState("");
  const fileInput = useRef<HTMLInputElement>(null);

  const collectionsQuery = useQuery({
    queryKey: queryKeys.libraries.collections,
    queryFn: async () => {
      const cols = await api<{ collections: LibraryCollection[] }>("/libraries/collections");
      return cols.collections || [];
    },
  });

  const itemsQuery = useQuery({
    queryKey: openKey ? queryKeys.libraries.files(openKey) : queryKeys.libraries.items,
    queryFn: async () => {
      if (!openKey) {
        const listed = await api<{ items: LibraryItem[] }>("/libraries/items");
        return listed.items || [];
      }
      const listed = await api<{ files: LibraryItem[] }>(
        `/libraries/collections/${encodeURIComponent(openKey)}/files`,
      );
      return listed.files || [];
    },
  });

  const collections = collectionsQuery.data || [];
  const items = itemsQuery.data || [];
  const loadError =
    (collectionsQuery.error instanceof Error && collectionsQuery.error.message) ||
    (itemsQuery.error instanceof Error && itemsQuery.error.message) ||
    "";
  const displayError = error || loadError;

  async function reloadCollections() {
    await queryClient.invalidateQueries({ queryKey: queryKeys.libraries.collections });
  }

  async function reloadOpenFiles(key: string) {
    if (!key) {
      await queryClient.invalidateQueries({ queryKey: queryKeys.libraries.items });
      return;
    }
    await queryClient.invalidateQueries({ queryKey: queryKeys.libraries.files(key) });
  }

  const open = collections.find((c) => c.key === openKey) || null;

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
      await reloadCollections();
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
      await reloadCollections();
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
      await reloadCollections();
      await reloadOpenFiles("");
    } catch (err) {
      setError(err instanceof Error ? err.message : "delete failed");
    } finally {
      setPending(false);
    }
  }

  async function onUploadFile(fileList: FileList | null) {
    if (!open || !fileList?.length) return;
    setPending(true);
    setError("");
    try {
      for (const file of Array.from(fileList)) {
        const fd = new FormData();
        fd.append("upload", file);
        if (uploadTitle.trim()) fd.append("title", uploadTitle.trim());
        await api<{ item: LibraryItem }>(`/libraries/collections/${open.key}/files`, {
          method: "POST",
          body: fd,
        });
      }
      setUploadTitle("");
      await reloadOpenFiles(open.key);
      await reloadCollections();
    } catch (err) {
      setError(err instanceof Error ? err.message : "upload failed");
    } finally {
      setPending(false);
      if (fileInput.current) fileInput.current.value = "";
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
      await reloadOpenFiles(open.key);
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
      setViewMeta(fileMeta(r.item));
      let body = r.item.body_text || "";
      if (!body && (r.item.mime || "").startsWith("text/")) {
        try {
          const res = await fetch(`/v1/libraries/items/${id}/content`, { credentials: "include" });
          if (res.ok) body = await res.text();
        } catch {
          /* keep empty */
        }
      }
      if (!body) {
        body = r.item.summary || (r.item.filename ? `(binary file: ${r.item.filename})` : "(empty)");
      }
      setViewBody(body);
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
        setViewMeta("");
      }
      if (openKey) await reloadOpenFiles(openKey);
      else await reloadOpenFiles("");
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
            <Input value={name} onChange={(e) => setName(e.target.value)} required placeholder="Precedents" />
          </label>
          <label className="field">
            Description
            <Input value={description} onChange={(e) => setDescription(e.target.value)} placeholder="Optional" />
          </label>
          <Err text={displayError} />
          <Button type="submit" disabled={pending || !name.trim()}>
            {pending ? "Creating…" : "Create library"}
          </Button>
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
            setViewMeta("");
            void reloadOpenFiles("").catch(() => undefined);
          }}
        >
          ← All libraries
        </button>
        <h2 className="matter-workspace-section">{open.name}</h2>
        <label className="field">
          Name
          <Input value={editName} onChange={(e) => setEditName(e.target.value)} />
        </label>
        <label className="field">
          Description
          <Input value={editDescription} onChange={(e) => setEditDescription(e.target.value)} />
        </label>
        <div className="row matters-toolbar">
          <Button variant="secondary" type="button" disabled={pending} onClick={() => void onSaveCollection()}>
            Modify
          </Button>
          <Button variant="destructive" type="button" disabled={pending} onClick={() => void onDeleteCollection()}>
            Delete library
          </Button>
        </div>
        <Err text={displayError} />
        <h2 className="workflows-section-title">Files</h2>
        {items.length === 0 ? (
          <p className="muted">No files in this library yet. Upload a file below.</p>
        ) : (
          <ul className="matter-list">
            {items.map((item) => (
              <li key={item.id} className="matter-row">
                <div className="matter-card matter-card-main">
                  <span className="matter-card-title">{item.title}</span>
                  <span className="matter-card-meta">{fileMeta(item)}</span>
                </div>
                <div className="row matters-toolbar">
                  <Button variant="secondary" size="sm" type="button" disabled={pending} onClick={() => void onViewItem(item.id)}>
                    View
                  </Button>
                  <Button variant="destructive" size="sm" type="button" disabled={pending} onClick={() => void onDeleteItem(item.id)}>
                    Delete
                  </Button>
                </div>
              </li>
            ))}
          </ul>
        )}
        {viewingItemId ? (
          <div className="stack">
            <h2 className="workflows-section-title">View file</h2>
            {viewMeta ? <p className="muted">{viewMeta}</p> : null}
            <pre className="muted" style={{ whiteSpace: "pre-wrap", margin: 0 }}>
              {viewBody || "(empty)"}
            </pre>
            <button
              className="text-btn"
              type="button"
              onClick={() => {
                setViewingItemId("");
                setViewBody("");
                setViewMeta("");
              }}
            >
              Close view
            </button>
          </div>
        ) : null}
        <div className="stack">
          <h2 className="workflows-section-title">Upload file</h2>
          <p className="muted">
            Files land in this Library object store (not the Matter vault). Uploaded items are firm-wide with no Matter
            link.
          </p>
          <label className="field">
            Title (optional)
            <input
              value={uploadTitle}
              onChange={(e) => setUploadTitle(e.target.value)}
              placeholder="Defaults to filename"
            />
          </label>
          <input
            ref={fileInput}
            type="file"
            disabled={pending}
            onChange={(e) => void onUploadFile(e.target.files)}
          />
        </div>
        <form className="stack" onSubmit={(e) => void onAddItem(e)}>
          <h2 className="workflows-section-title">Or publish text</h2>
          <label className="field">
            Title
            <Input value={uploadTitle} onChange={(e) => setUploadTitle(e.target.value)} required />
          </label>
          <label className="field">
            Text
            <Textarea value={uploadBody} onChange={(e) => setUploadBody(e.target.value)} rows={4} />
          </label>
          <Button type="submit" disabled={pending || !uploadTitle.trim()}>
            {pending ? "Saving…" : "Publish text"}
          </Button>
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
    <div className="stack libraries-pane">
      <div className="row matters-toolbar canvas-toolbar">
        <Button
          type="button"
          onClick={() => {
            setCreating(true);
            setError("");
          }}
        >
          New library
        </Button>
        <Badge variant="muted">{collections.length} librar{collections.length === 1 ? "y" : "ies"}</Badge>
      </div>
      <Err text={displayError} />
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
