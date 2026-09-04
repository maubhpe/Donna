"use client";

import { useEffect, useState } from "react";
import { Download, FileSpreadsheet, FileText } from "lucide-react";
import { api } from "../api";
import { Button } from "@/components/ui/button";
import { formatBytes, type OutputRow } from "./types";

function Err({ text }: { text: string }) {
  return text ? (
    <p className="danger" role="alert">
      {text}
    </p>
  ) : null;
}

function isSpreadsheet(name: string, mime?: string) {
  const n = name.toLowerCase();
  return n.endsWith(".xlsx") || n.endsWith(".csv") || (mime || "").includes("spreadsheet");
}

function isDocx(name: string, mime?: string) {
  const n = name.toLowerCase();
  return n.endsWith(".docx") || (mime || "").includes("wordprocessingml");
}

export function ArtifactsTab({ matterId }: { matterId: string }) {
  const [rows, setRows] = useState<OutputRow[]>([]);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");
  const [busyId, setBusyId] = useState("");

  useEffect(() => {
    let c = false;
    setLoading(true);
    setError("");
    api<{ outputs: OutputRow[] }>(`/matters/${matterId}/outputs`)
      .then((r) => {
        if (!c) setRows(r.outputs || []);
      })
      .catch((err) => {
        if (!c) setError(err instanceof Error ? err.message : "load artifacts failed");
      })
      .finally(() => {
        if (!c) setLoading(false);
      });
    return () => {
      c = true;
    };
  }, [matterId]);

  async function download(row: OutputRow) {
    setBusyId(row.id);
    setError("");
    try {
      if (isDocx(row.filename, row.mime) || !(row.object_key || "").trim()) {
        // Prefer docx export endpoint when no stored object yet.
        const path = isDocx(row.filename, row.mime)
          ? `/outputs/${row.id}/docx`
          : `/outputs/${row.id}/download`;
        // api() returns JSON for most routes; for binary we open via same-origin rewrite.
        window.open(`/v1${path}`, "_blank", "noopener,noreferrer");
      } else {
        window.open(`/v1/outputs/${row.id}/download`, "_blank", "noopener,noreferrer");
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : "download failed");
    } finally {
      setBusyId("");
    }
  }

  return (
    <section className="stack" aria-label="Matter artifacts">
      <div className="row matters-toolbar">
        <h2 className="matter-workspace-section">Artifacts</h2>
        <p className="muted matters-count">
          {loading ? "Loading…" : `${rows.length} file${rows.length === 1 ? "" : "s"}`}
        </p>
      </div>
      <Err text={error} />
      {loading && !rows.length ? (
        <p className="muted">Loading artifacts…</p>
      ) : !rows.length ? (
        <div className="empty-state">
          <p className="empty-title">No artifacts yet</p>
          <p className="muted">Approved runs write downloadable .docx / .xlsx here.</p>
        </div>
      ) : (
        <ul className="matter-list">
          {rows.map((o) => (
            <li key={o.id}>
              <div className="matter-card file-card">
                <span className="matter-card-title">
                  {isSpreadsheet(o.filename, o.mime) ? (
                    <FileSpreadsheet className="inline h-3.5 w-3.5 opacity-70" />
                  ) : (
                    <FileText className="inline h-3.5 w-3.5 opacity-70" />
                  )}{" "}
                  {o.filename}
                </span>
                <span className="matter-card-meta">
                  {formatBytes(o.byte_size)}
                  {o.mime ? ` · ${o.mime}` : ""}
                </span>
                <div className="row file-actions">
                  <Button
                    variant="secondary"
                    size="sm"
                    disabled={busyId === o.id}
                    onClick={() => void download(o)}
                  >
                    <Download className="h-3.5 w-3.5" />
                    Download
                  </Button>
                </div>
              </div>
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}
