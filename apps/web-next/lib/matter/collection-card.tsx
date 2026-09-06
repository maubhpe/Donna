"use client";

import { useEffect, useState, type ReactNode } from "react";
import { api } from "../api";
import type { MatterRow } from "../recents";

type MatterFile = {
  id: string;
  filename: string;
  byte_size?: number;
  mime?: string;
  ingested?: boolean;
};

type MatterOutput = {
  id: string;
  filename: string;
  mime?: string;
  byte_size?: number;
};

type LibraryHit = {
  id: string;
  title: string;
  collection_key?: string;
  collection_name?: string;
  source_matter_id?: string | null;
  source_kind?: string;
};

type DetailPayload = {
  matter?: {
    id: string;
    title: string;
    client_name?: string;
    description?: string;
    status?: string;
  };
  files?: MatterFile[];
  outputs?: MatterOutput[];
};

function formatBytes(n?: number): string {
  if (n == null || Number.isNaN(n)) return "";
  if (n < 1024) return `${n} B`;
  if (n < 1024 * 1024) return `${(n / 1024).toFixed(1)} KB`;
  return `${(n / (1024 * 1024)).toFixed(1)} MB`;
}

function fileLabel(f: { filename: string; mime?: string; byte_size?: number }): string {
  const size = formatBytes(f.byte_size);
  const mime = (f.mime || "").trim();
  const bits = [f.filename];
  if (mime) bits.push(mime);
  if (size) bits.push(size);
  return bits.join(" · ");
}

/**
 * Matter = collection card (B2).
 * Click expands Title / Client / Description, vault files, created outputs, related Library items.
 * Local-only; dense empty lines (no marketing empty states).
 */
export function MatterCollectionCard({
  matter,
  open,
  onToggle,
  menu,
}: {
  matter: MatterRow;
  open: boolean;
  onToggle: () => void;
  menu?: ReactNode;
}) {
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");
  const [title, setTitle] = useState(matter.title);
  const [client, setClient] = useState(matter.client_name || "");
  const [description, setDescription] = useState(matter.description || "");
  const [status, setStatus] = useState(matter.status || "");
  const [files, setFiles] = useState<MatterFile[] | null>(null);
  const [outputs, setOutputs] = useState<MatterOutput[] | null>(null);
  const [library, setLibrary] = useState<LibraryHit[] | null>(null);
  const [loadedFor, setLoadedFor] = useState("");

  useEffect(() => {
    setTitle(matter.title);
    setClient(matter.client_name || "");
    setDescription(matter.description || "");
    setStatus(matter.status || "");
  }, [matter.id, matter.title, matter.client_name, matter.description, matter.status]);

  useEffect(() => {
    if (!open) return;
    if (loadedFor === matter.id) return;
    let cancelled = false;
    setLoading(true);
    setError("");
    Promise.all([
      api<DetailPayload>(`/matters/${matter.id}`),
      api<{ items?: LibraryHit[] }>("/libraries/items").catch(() => ({ items: [] as LibraryHit[] })),
    ])
      .then(([detail, libs]) => {
        if (cancelled) return;
        const m = detail.matter;
        if (m) {
          setTitle(m.title || matter.title);
          setClient(m.client_name || "");
          setDescription(m.description || "");
          setStatus(m.status || "");
        }
        setFiles(detail.files || []);
        setOutputs(detail.outputs || []);
        setLibrary((libs.items || []).filter((item) => item.source_matter_id === matter.id));
        setLoadedFor(matter.id);
      })
      .catch((err) => {
        if (cancelled) return;
        setError(err instanceof Error ? err.message : "load failed");
        setFiles([]);
        setOutputs([]);
        setLibrary([]);
        setLoadedFor(matter.id);
      })
      .finally(() => {
        if (!cancelled) setLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, [open, matter.id, matter.title, loadedFor]);

  const clientLine = client.trim() || "No client";
  const descLine = description.trim();

  return (
    <li className={`matter-collection${open ? " is-open" : ""}`}>
      <div className="matter-row">
        <button
          className="matter-card matter-card-main"
          type="button"
          aria-expanded={open}
          aria-controls={`matter-collection-${matter.id}`}
          onClick={onToggle}
        >
          <span className="matter-card-title">{title}</span>
          <span className="matter-card-meta">
            {clientLine}
            {status ? ` · ${status}` : ""}
          </span>
        </button>
        {menu}
      </div>
      {open ? (
        <div
          id={`matter-collection-${matter.id}`}
          className="matter-collection-body"
          role="region"
          aria-label={`${title} collection`}
        >
          <dl className="matter-collection-meta">
            <div>
              <dt>Title</dt>
              <dd>{title}</dd>
            </div>
            <div>
              <dt>Client</dt>
              <dd>{clientLine}</dd>
            </div>
            <div>
              <dt>Description</dt>
              <dd>{descLine || "—"}</dd>
            </div>
          </dl>

          {error ? (
            <p className="danger" role="alert">
              {error}
            </p>
          ) : null}
          {loading && loadedFor !== matter.id ? <p className="muted matter-collection-note">Loading…</p> : null}

          <section className="matter-collection-section" aria-label="Matter files">
            <h3 className="matter-collection-heading">Files</h3>
            {files === null ? null : files.length === 0 ? (
              <p className="muted matter-collection-note">None</p>
            ) : (
              <ul className="matter-collection-files">
                {files.map((f) => (
                  <li key={f.id}>{fileLabel(f)}</li>
                ))}
              </ul>
            )}
          </section>

          <section className="matter-collection-section" aria-label="Created and uploaded files">
            <h3 className="matter-collection-heading">Created / uploaded</h3>
            <p className="muted matter-collection-note">Outputs · xlsx / docx / etc</p>
            {outputs === null ? null : outputs.length === 0 ? (
              <p className="muted matter-collection-note">None</p>
            ) : (
              <ul className="matter-collection-files">
                {outputs.map((o) => (
                  <li key={o.id}>{fileLabel(o)}</li>
                ))}
              </ul>
            )}
          </section>

          <section className="matter-collection-section" aria-label="Related library files">
            <h3 className="matter-collection-heading">Library</h3>
            <p className="muted matter-collection-note">Related shelf items · not a second vault</p>
            {library === null ? null : library.length === 0 ? (
              <p className="muted matter-collection-note">None</p>
            ) : (
              <ul className="matter-collection-files">
                {library.map((item) => (
                  <li key={item.id}>
                    {item.title}
                    {item.collection_name || item.collection_key
                      ? ` · ${item.collection_name || item.collection_key}`
                      : ""}
                  </li>
                ))}
              </ul>
            )}
          </section>
        </div>
      ) : null}
    </li>
  );
}
