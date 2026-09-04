"use client";

import { useEffect, useMemo, useRef, useState } from "react";
import { FileText, Download, RefreshCw } from "lucide-react";
import { api } from "../api";
import { Button } from "@/components/ui/button";
import { ScrollArea } from "@/components/ui/scroll-area";
import { formatBytes, type DocPinTarget, type VaultFile } from "./types";

function Err({ text }: { text: string }) {
  return text ? (
    <p className="danger" role="alert">
      {text}
    </p>
  ) : null;
}

export function DocsTab({
  matterId,
  files,
  filesLoading,
  onRefresh,
  pinTarget,
  onPinConsumed,
}: {
  matterId: string;
  files: VaultFile[];
  filesLoading: boolean;
  onRefresh: () => void;
  pinTarget?: DocPinTarget | null;
  onPinConsumed?: () => void;
}) {
  const [busyId, setBusyId] = useState("");
  const [fileError, setFileError] = useState("");
  const [selectedId, setSelectedId] = useState("");
  const [preview, setPreview] = useState<{ filename: string; content: string } | null>(null);
  const [highlight, setHighlight] = useState<string>("");
  const bodyRef = useRef<HTMLPreElement>(null);
  const markRef = useRef<HTMLMarkElement>(null);

  async function loadPreview(fileId: string, opts?: { quote?: string; locator?: string }) {
    setBusyId(fileId);
    setFileError("");
    setSelectedId(fileId);
    try {
      const r = await api<{ filename: string; content: string }>(`/files/${fileId}/content`);
      setPreview({ filename: r.filename || "Preview", content: r.content || "" });
      setHighlight(opts?.quote || "");
    } catch (err) {
      setFileError(err instanceof Error ? err.message : "preview failed");
    } finally {
      setBusyId("");
    }
  }

  // Citation pin → open source + jump to quote (best-effort).
  useEffect(() => {
    if (!pinTarget?.fileId) return;
    void loadPreview(pinTarget.fileId, { quote: pinTarget.quote, locator: pinTarget.locator }).then(
      () => onPinConsumed?.(),
    );
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [pinTarget?.fileId, pinTarget?.quote, pinTarget?.locator]);

  useEffect(() => {
    if (!highlight || !bodyRef.current) return;
    // Prefer scrolling to the mark after paint.
    const t = window.setTimeout(() => {
      markRef.current?.scrollIntoView({ block: "center", behavior: "smooth" });
    }, 50);
    return () => window.clearTimeout(t);
  }, [highlight, preview?.content]);

  const rendered = useMemo(() => {
    if (!preview) return null;
    const text = preview.content || "(empty preview)";
    if (!highlight.trim()) return text;
    const idx = text.toLowerCase().indexOf(highlight.trim().toLowerCase());
    if (idx < 0) return text;
    const before = text.slice(0, idx);
    const match = text.slice(idx, idx + highlight.trim().length);
    const after = text.slice(idx + highlight.trim().length);
    return (
      <>
        {before}
        <mark ref={markRef} className="cite-highlight">
          {match}
        </mark>
        {after}
      </>
    );
  }, [preview, highlight]);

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

  return (
    <section className="docs-split matter-docs-layout" aria-label="Matter documents">
      <div className="docs-list-pane matter-docs-list">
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
            <Button variant="secondary" size="sm" disabled={filesLoading} onClick={onRefresh}>
              <RefreshCw className="h-3.5 w-3.5" />
              Refresh
            </Button>
          </div>
        </div>
        <Err text={fileError} />
        {filesLoading && files.length === 0 ? (
          <p className="muted">Loading files…</p>
        ) : !filesLoading && files.length === 0 ? (
          <div className="empty-state">
            <p className="empty-title">No files yet</p>
            <p className="muted">Upload from the Assistant tab on this matter.</p>
          </div>
        ) : (
          <ul className="matter-list file-list">
            {files.map((f) => (
              <li key={f.id}>
                <button
                  type="button"
                  className={
                    selectedId === f.id ? "matter-card file-card on" : "matter-card file-card"
                  }
                  onClick={() => void loadPreview(f.id)}
                  disabled={busyId === f.id}
                >
                  <span className="matter-card-title">
                    <FileText className="inline h-3.5 w-3.5 opacity-70" /> {f.filename}
                  </span>
                  <span className="matter-card-meta">
                    {formatBytes(f.byte_size)}
                    {f.mime ? ` · ${f.mime}` : ""}
                  </span>
                </button>
                <div className="row file-actions">
                  <Button
                    variant="secondary"
                    size="sm"
                    disabled={busyId === f.id}
                    onClick={() => void onDownload(f.id)}
                  >
                    <Download className="h-3.5 w-3.5" />
                    Download
                  </Button>
                </div>
              </li>
            ))}
          </ul>
        )}
      </div>
      <div className="docs-viewer-pane matter-docs-viewer">
        {preview ? (
          <div className="file-preview matter-file-viewer">
            <div className="row matters-toolbar">
              <p className="empty-title" style={{ fontSize: "1.05rem" }}>
                {preview.filename}
                {highlight ? (
                  <span className="muted" style={{ fontWeight: 400, fontSize: "0.85rem" }}>
                    {" "}
                    · citation pin
                  </span>
                ) : null}
              </p>
              <button className="text-btn" type="button" onClick={() => setPreview(null)}>
                Close
              </button>
            </div>
            <ScrollArea className="h-[28rem]">
              <pre ref={bodyRef} className="file-preview-body">
                {rendered}
              </pre>
            </ScrollArea>
          </div>
        ) : (
          <div className="empty-state matter-docs-viewer-empty">
            <p className="empty-title">Document viewer</p>
            <p className="muted">
              Select a file to preview. Citation pins from Assistant open the source here and jump to
              the quote when possible.
            </p>
          </div>
        )}
      </div>
      <span className="sr-only">{matterId}</span>
    </section>
  );
}
