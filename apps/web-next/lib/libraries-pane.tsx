"use client";

import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Badge } from "@/components/ui/badge";

import { FormEvent, useRef, useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "./api";
import { queryKeys } from "./query";
import type { Pane } from "./panes";
import { formatBytes, formatTypeSize } from "./file-meta";
import { ConfirmDeleteTile } from "@/lib/confirm-delete-tile";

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
  if (item.filename && item.filename !== item.title) parts.push(item.filename);
  const typeSize = formatTypeSize({
    filename: item.filename || item.title,
    mime: item.mime,
    byte_size: item.byte_size,
  });
  if (typeSize) parts.push(typeSize);
  else if (item.summary) parts.push(item.summary.slice(0, 80));
  return parts.join(" · ") || "Library item";
}

export function LibrariesPane({
  onGo: _onGo,
}: {
  onGo?: (pane: Pane, extra?: { matter?: string; q?: string; convo?: string }) => void;
}) {
  const queryClient = useQueryClient();
  const [openKey, setOpenKey] = useState("");
  const [error, setError] = useState("");
  const [confirmDeleteOpen, setConfirmDeleteOpen] = useState(false);
  const [creating, setCreating] = useState(false);
  const [name, setName] = useState("");
  const [description, setDescription] = useState("");
  const [pending, setPending] = useState(false);
  const [editName, setEditName] = useState("");
  const [editDescription, setEditDescription] = useState("");
  const [uploadTitle, setUploadTitle] = useState("");
  const [pendingFiles, setPendingFiles] = useState<File[]>([]);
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

  function clearPendingFiles() {
    setPendingFiles([]);
    if (fileInput.current) fileInput.current.value = "";
  }

  function onPickFiles(fileList: FileList | null) {
    if (!fileList?.length) return;
    setPendingFiles(Array.from(fileList));
    setError("");
  }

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
    if (!open || !confirmDeleteOpen) return;
    setPending(true);
    setError("");
    try {
      await api(`/libraries/collections/${open.key}`, { method: "DELETE" });
      setConfirmDeleteOpen(false);
      setOpenKey("");
      clearPendingFiles();
      setUploadTitle("");
      await reloadCollections();
      await reloadOpenFiles("");
    } catch (err) {
      setError(err instanceof Error ? err.message : "delete failed");
    } finally {
      setPending(false);
    }
  }

  async function onUploadPending() {
    if (!open || pendingFiles.length === 0) return;
    setPending(true);
    setError("");
    try {
      const singleTitle = pendingFiles.length === 1 ? uploadTitle.trim() : "";
      for (const file of pendingFiles) {
        const fd = new FormData();
        fd.append("upload", file);
        if (singleTitle) fd.append("title", singleTitle);
        await api<{ item: LibraryItem }>(`/libraries/collections/${open.key}/files`, {
          method: "POST",
          body: fd,
        });
      }
      setUploadTitle("");
      clearPendingFiles();
      await reloadOpenFiles(open.key);
      await reloadCollections();
    } catch (err) {
      setError(err instanceof Error ? err.message : "upload failed");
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
      <div className="stack libraries-pane">
        <Button variant="secondary" className="text-btn" type="button" onClick={() => setCreating(false)}>
          ← Back to libraries
        </Button>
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
      <div className="stack libraries-pane">
        <Button
          variant="secondary"
          className="text-btn"
          type="button"
          onClick={() => {
            setOpenKey("");
            setError("");
            setViewingItemId("");
            setViewBody("");
            setViewMeta("");
            clearPendingFiles();
            setUploadTitle("");
            void reloadOpenFiles("").catch(() => undefined);
          }}
        >
          ← All libraries
        </Button>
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
          <Button variant="destructive" type="button" disabled={pending} onClick={() => setConfirmDeleteOpen(true)}>
            Delete library
          </Button>
        </div>
        {confirmDeleteOpen ? (
          <ConfirmDeleteTile
            name={open.name}
            pending={pending}
            onConfirm={() => void onDeleteCollection()}
            onCancel={() => setConfirmDeleteOpen(false)}
          />
        ) : null}
        <Err text={displayError} />
        <div className="libraries-files-section">
          <div className="row matters-toolbar">
            <h2 className="workflows-section-title">Files</h2>
            <Badge variant="muted">
              {items.length} file{items.length === 1 ? "" : "s"}
            </Badge>
          </div>
          {items.length === 0 ? (
            <p className="muted">No files in this library yet. Upload a file below.</p>
          ) : (
            <ul className="libraries-file-list" aria-label="Library files">
              {items.map((item) => (
                <li key={item.id} className="matter-row">
                  <div className="matter-card matter-card-main">
                    <span className="matter-card-title">{item.title}</span>
                    <span className="matter-card-meta">{fileMeta(item)}</span>
                  </div>
                  <div className="row matters-toolbar">
                    <Button
                      variant="secondary"
                      size="sm"
                      type="button"
                      disabled={pending}
                      onClick={() => void onViewItem(item.id)}
                    >
                      View
                    </Button>
                    <Button
                      variant="destructive"
                      size="sm"
                      type="button"
                      disabled={pending}
                      onClick={() => void onDeleteItem(item.id)}
                    >
                      Delete
                    </Button>
                  </div>
                </li>
              ))}
            </ul>
          )}
        </div>
        {viewingItemId ? (
          <div className="stack">
            <h2 className="workflows-section-title">View file</h2>
            {viewMeta ? <p className="muted">{viewMeta}</p> : null}
            <pre className="file-preview-body">{viewBody || "(empty)"}</pre>
            <Button
              variant="secondary"
              className="text-btn"
              type="button"
              onClick={() => {
                setViewingItemId("");
                setViewBody("");
                setViewMeta("");
              }}
            >
              Close view
            </Button>
          </div>
        ) : null}
        <div className="stack libraries-upload">
          <h2 className="workflows-section-title">Upload files</h2>
          <label className="field">
            Title (optional)
            <Input
              value={uploadTitle}
              onChange={(e) => setUploadTitle(e.target.value)}
              placeholder={
                pendingFiles.length > 1 ? "Ignored for multiple files (uses filenames)" : "Defaults to filename"
              }
              disabled={pendingFiles.length > 1}
            />
          </label>
          <input
            ref={fileInput}
            type="file"
            className="sr-only"
            multiple
            disabled={pending}
            onChange={(e) => onPickFiles(e.target.files)}
          />
          <div className="row libraries-upload-actions">
            <Button
              variant="secondary"
              type="button"
              disabled={pending}
              onClick={() => fileInput.current?.click()}
            >
              {pendingFiles.length ? "Change files" : "Choose files"}
            </Button>
            <Button
              type="button"
              disabled={pending || pendingFiles.length === 0}
              onClick={() => void onUploadPending()}
            >
              {pending
                ? "Uploading…"
                : pendingFiles.length
                  ? `Upload ${pendingFiles.length} file${pendingFiles.length === 1 ? "" : "s"}`
                  : "Upload"}
            </Button>
          </div>
          {pendingFiles.length > 0 ? (
            <ul className="libraries-pending-list" aria-label="Selected files ready to upload">
              {pendingFiles.map((f, i) => (
                <li key={`${f.name}-${f.size}-${i}`}>
                  <span className="libraries-pending-name">{f.name}</span>
                  <span className="muted">{formatBytes(f.size)}</span>
                </li>
              ))}
            </ul>
          ) : (
            <p className="muted">Select one or more files, then Upload.</p>
          )}
          {pendingFiles.length > 0 ? (
            <Button variant="secondary" className="text-btn" type="button" disabled={pending} onClick={() => clearPendingFiles()}>
              Clear selection
            </Button>
          ) : null}
        </div>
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
                    clearPendingFiles();
                    setUploadTitle("");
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
