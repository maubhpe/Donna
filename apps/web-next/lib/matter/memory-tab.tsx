"use client";

import { useCallback, useEffect, useState } from "react";
import { Button } from "@/components/ui/button";
import { api } from "../api";

type MemoryItem = {
  id: string;
  scope: string;
  title?: string;
  content: string;
  enabled?: boolean;
  matter_id?: string | null;
};

export function MemoryTab({ matterId }: { matterId: string }) {
  const [items, setItems] = useState<MemoryItem[]>([]);
  const [error, setError] = useState("");
  const [title, setTitle] = useState("");
  const [content, setContent] = useState("");
  const [scope, setScope] = useState<"user" | "matter">("user");
  const [busy, setBusy] = useState(false);

  const load = useCallback(() => {
    if (!matterId) return;
    setError("");
    api<{ items: MemoryItem[] }>(`/memory?matter_id=${encodeURIComponent(matterId)}`)
      .then((r) => setItems(r.items || []))
      .catch((err) => setError(err instanceof Error ? err.message : "Failed to load Memory"));
  }, [matterId]);

  useEffect(() => {
    load();
  }, [load]);

  async function addItem() {
    if (!content.trim()) return;
    setBusy(true);
    setError("");
    try {
      await api("/memory", {
        method: "POST",
        body: JSON.stringify({
          scope,
          title: title.trim(),
          content: content.trim(),
          matter_id: scope === "matter" ? matterId : null,
        }),
      });
      setTitle("");
      setContent("");
      load();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to save Memory");
    } finally {
      setBusy(false);
    }
  }

  async function remove(id: string) {
    setBusy(true);
    try {
      await api(`/memory/${id}`, { method: "DELETE" });
      load();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to delete");
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="stack">
      <h2 className="matter-workspace-section">Memory</h2>
      <p className="muted">
        Standing instructions for this user and matter. Injected into the next Assistant run — not training.
      </p>
      {error ? (
        <p className="danger" role="alert">
          {error}
        </p>
      ) : null}
      <div className="stack" style={{ gap: "0.5rem" }}>
        <label>
          Scope{" "}
          <select value={scope} onChange={(e) => setScope(e.target.value as "user" | "matter")}>
            <option value="user">User</option>
            <option value="matter">Matter</option>
          </select>
        </label>
        <label>
          Title{" "}
          <input value={title} onChange={(e) => setTitle(e.target.value)} placeholder="Citation style" />
        </label>
        <label>
          Instruction{" "}
          <textarea
            value={content}
            onChange={(e) => setContent(e.target.value)}
            rows={3}
            placeholder='e.g. never use "shall" in client emails'
          />
        </label>
        <Button type="button" disabled={busy || !content.trim()} onClick={addItem}>
          Save Memory
        </Button>
      </div>
      <ul className="matter-list">
        {items.map((it) => (
          <li key={it.id}>
            <strong>[{it.scope}]</strong> {it.title || "Untitled"}
            <p className="muted">{it.content}</p>
            <Button variant="secondary" type="button" disabled={busy} onClick={() => remove(it.id)}>
              Delete
            </Button>
          </li>
        ))}
      </ul>
      {!items.length ? <p className="muted">No standing instructions yet.</p> : null}
    </div>
  );
}
