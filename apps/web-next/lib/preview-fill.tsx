"use client";

import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import {
  Sheet,
  SheetContent,
  SheetDescription,
  SheetHeader,
  SheetTitle,
} from "@/components/ui/sheet";
import { Button } from "@/components/ui/button";
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select";
import { api, apiBytes } from "./api";
import type { ArtifactChip } from "./stream";
import { loadLaFunctionParams } from "./la-function-params";

export type MatterFileRow = {
  id: string;
  filename: string;
  mime?: string;
  byte_size?: number;
};

export type LibraryFileRow = {
  id: string;
  filename?: string;
  title?: string;
  mime?: string;
  collection_key?: string;
};

type PdfField = { name: string; type?: string; value?: string };

type FillMode = "pdf" | "office";

function isPdfName(name: string, mime?: string): boolean {
  const m = (mime || "").toLowerCase();
  if (m.includes("pdf")) return true;
  return (name || "").toLowerCase().endsWith(".pdf");
}

function isOfficeName(name: string, mime?: string): boolean {
  const n = (name || "").toLowerCase();
  const m = (mime || "").toLowerCase();
  if (n.endsWith(".docx") || n.endsWith(".xlsx") || n.endsWith(".pptx") || n.endsWith(".csv")) return true;
  return m.includes("wordprocessingml") || m.includes("spreadsheetml") || m.includes("presentationml");
}

async function ensurePdfJs() {
  const pdfjs = await import("pdfjs-dist");
  pdfjs.GlobalWorkerOptions.workerSrc = "/pdf.worker.min.mjs";
  return pdfjs;
}

/** Right sheet: pick a matter file and render PDF bytes via API + pdf.js (Apache-2.0). */
export function PreviewSheet({
  open,
  onOpenChange,
  matterId,
  files,
}: {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  matterId: string;
  files: MatterFileRow[];
}) {
  const [fileId, setFileId] = useState("");
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");
  const [page, setPage] = useState(1);
  const [pageCount, setPageCount] = useState(0);
  const [textFallback, setTextFallback] = useState("");
  const canvasRef = useRef<HTMLCanvasElement | null>(null);
  const pdfRef = useRef<import("pdfjs-dist").PDFDocumentProxy | null>(null);

  const pdfFiles = useMemo(
    () => files.filter((f) => isPdfName(f.filename, f.mime)),
    [files],
  );
  const selected = files.find((f) => f.id === fileId);

  const clearViewer = useCallback(() => {
    pdfRef.current = null;
    setPage(1);
    setPageCount(0);
    setTextFallback("");
    const canvas = canvasRef.current;
    if (canvas) {
      const ctx = canvas.getContext("2d");
      if (ctx) ctx.clearRect(0, 0, canvas.width, canvas.height);
      canvas.width = 0;
      canvas.height = 0;
    }
  }, []);

  useEffect(() => {
    if (!open) {
      setFileId("");
      setError("");
      clearViewer();
    }
  }, [open, clearViewer]);

  const renderPage = useCallback(async (doc: import("pdfjs-dist").PDFDocumentProxy, pageNum: number) => {
    const canvas = canvasRef.current;
    if (!canvas) return;
    const pdfPage = await doc.getPage(pageNum);
    const viewport = pdfPage.getViewport({ scale: 1.25 });
    const ctx = canvas.getContext("2d");
    if (!ctx) return;
    canvas.width = viewport.width;
    canvas.height = viewport.height;
    await pdfPage.render({ canvasContext: ctx, viewport }).promise;
  }, []);

  async function loadFile(id: string) {
    if (!id || !matterId) return;
    setLoading(true);
    setError("");
    clearViewer();
    try {
      const row = files.find((f) => f.id === id);
      const name = row?.filename || "";
      if (isPdfName(name, row?.mime)) {
        const { data } = await apiBytes(`/files/${id}/bytes`);
        const pdfjs = await ensurePdfJs();
        const doc = await pdfjs.getDocument({ data: new Uint8Array(data) }).promise;
        pdfRef.current = doc;
        setPageCount(doc.numPages);
        setPage(1);
        await renderPage(doc, 1);
      } else {
        const r = await api<{ filename?: string; content?: string }>(`/files/${id}/content`);
        setTextFallback(r.content || "(no text preview)");
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : "preview failed");
    } finally {
      setLoading(false);
    }
  }

  async function goPage(next: number) {
    const doc = pdfRef.current;
    if (!doc) return;
    const clamped = Math.max(1, Math.min(doc.numPages, next));
    setPage(clamped);
    setLoading(true);
    try {
      await renderPage(doc, clamped);
    } catch (err) {
      setError(err instanceof Error ? err.message : "page render failed");
    } finally {
      setLoading(false);
    }
  }

  return (
    <Sheet open={open} onOpenChange={onOpenChange}>
      <SheetContent side="right" className="preview-sheet" aria-describedby={undefined}>
        <SheetHeader>
          <SheetTitle>Preview</SheetTitle>
          <SheetDescription>Matter file bytes via API (pdf.js). Library is never written.</SheetDescription>
        </SheetHeader>
        {!matterId ? (
          <p className="muted">Choose a matter first.</p>
        ) : (
          <>
            <label className="field">
              Matter file
              <Select
                value={fileId || undefined}
                onValueChange={(value) => {
                  setFileId(value);
                  void loadFile(value);
                }}
              >
                <SelectTrigger className="w-full" aria-label="Preview file">
                  <SelectValue placeholder={files.length ? "Select a file" : "No matter files"} />
                </SelectTrigger>
                <SelectContent>
                  {files.map((f) => (
                    <SelectItem key={f.id} value={f.id}>
                      {f.filename}
                      {isPdfName(f.filename, f.mime) ? " · PDF" : ""}
                    </SelectItem>
                  ))}
                </SelectContent>
              </Select>
            </label>
            {pdfFiles.length === 0 && files.length > 0 ? (
              <p className="muted">No PDFs in this matter — text preview still works for other files.</p>
            ) : null}
            {loading ? <p className="muted">Loading…</p> : null}
            {error ? (
              <p className="danger" role="alert">
                {error}
              </p>
            ) : null}
            {pageCount > 0 ? (
              <div className="preview-pager row">
                <Button type="button" variant="secondary" size="sm" disabled={page <= 1 || loading} onClick={() => void goPage(page - 1)}>
                  Prev
                </Button>
                <span className="muted">
                  Page {page} / {pageCount}
                  {selected ? ` · ${selected.filename}` : ""}
                </span>
                <Button
                  type="button"
                  variant="secondary"
                  size="sm"
                  disabled={page >= pageCount || loading}
                  onClick={() => void goPage(page + 1)}
                >
                  Next
                </Button>
              </div>
            ) : null}
            <div className="preview-canvas-wrap">
              <canvas ref={canvasRef} className="preview-canvas" aria-label="PDF page" />
            </div>
            {textFallback ? <pre className="cite-sheet-body">{textFallback}</pre> : null}
          </>
        )}
      </SheetContent>
    </Sheet>
  );
}

/** Right sheet: Fill PDF AcroForm (fill_pdf_form) or Library template (produce_office). */
export function FillSheet({
  open,
  onOpenChange,
  matterId,
  files,
  libraryKeys,
  onFilled,
}: {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  matterId: string;
  files: MatterFileRow[];
  libraryKeys: string[];
  onFilled: (artifact: ArtifactChip, summary: string) => void;
}) {
  const [mode, setMode] = useState<FillMode>("pdf");
  const [fileId, setFileId] = useState("");
  const [pdfFromLibrary, setPdfFromLibrary] = useState(false);
  const [templateId, setTemplateId] = useState("");
  const [libraryFiles, setLibraryFiles] = useState<LibraryFileRow[]>([]);
  const [fields, setFields] = useState<PdfField[]>([]);
  const [fieldValues, setFieldValues] = useState<Record<string, string>>({});
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");
  const [artifact, setArtifact] = useState<ArtifactChip | null>(null);

  const pdfMatter = useMemo(
    () => files.filter((f) => isPdfName(f.filename, f.mime)),
    [files],
  );

  useEffect(() => {
    if (!open) {
      setError("");
      setArtifact(null);
      setFields([]);
      setFieldValues({});
      setFileId("");
      setPdfFromLibrary(false);
      setTemplateId("");
      return;
    }
    let cancelled = false;
    async function loadLibrary() {
      const keys = libraryKeys.length ? libraryKeys : ["forms"];
      const rows: LibraryFileRow[] = [];
      for (const key of keys) {
        try {
          const r = await api<{ files?: LibraryFileRow[] }>(`/libraries/collections/${encodeURIComponent(key)}/files`);
          for (const f of r.files || []) {
            rows.push({ ...f, collection_key: key });
          }
        } catch {
          /* shelf may be empty */
        }
      }
      if (!cancelled) setLibraryFiles(rows);
    }
    void loadLibrary();
    return () => {
      cancelled = true;
    };
  }, [open, libraryKeys]);

  const officeTemplates = useMemo(
    () => libraryFiles.filter((f) => isOfficeName(f.filename || f.title || "", f.mime)),
    [libraryFiles],
  );

  const libraryPdfs = useMemo(
    () => libraryFiles.filter((f) => isPdfName(f.filename || f.title || "", f.mime)),
    [libraryFiles],
  );

  async function inspectMatterPdf(id: string, fromLibrary = false) {
    if (!matterId || !id) return;
    setLoading(true);
    setError("");
    setArtifact(null);
    try {
      const keys = libraryKeys.length ? libraryKeys : ["forms"];
      const r = await api<{
        result?: { fields?: PdfField[]; text_fields?: Record<string, string> };
        output?: { fields?: PdfField[]; text_fields?: Record<string, string> };
      }>("/tools/invoke", {
        method: "POST",
        body: JSON.stringify({
          name: "inspect_pdf_form",
          matter_id: matterId,
          file_id: id,
          ...(fromLibrary
            ? { library_retrieval: true, use_libraries: true, library_keys: keys, template_item_id: id }
            : {}),
        }),
      });
      const info = r.result || r.output || {};
      const list = Array.isArray(info.fields) ? info.fields : [];
      setFields(list);
      const vals: Record<string, string> = {};
      for (const f of list) {
        vals[f.name] = f.value || (info.text_fields && info.text_fields[f.name]) || "";
      }
      setFieldValues(vals);
      if (!list.length) setError("No AcroForm fields on this PDF.");
    } catch (err) {
      setError(err instanceof Error ? err.message : "inspect failed");
      setFields([]);
    } finally {
      setLoading(false);
    }
  }

  async function runFillPdf() {
    if (!matterId || !fileId) return;
    setLoading(true);
    setError("");
    try {
      const r = await api<{ artifact?: ArtifactChip; output?: ArtifactChip; result?: ArtifactChip }>(
        "/tools/invoke",
        {
          method: "POST",
          body: JSON.stringify({
            name: "fill_pdf_form",
            matter_id: matterId,
            file_id: fileId,
            ...(loadLaFunctionParams().fill.filename
              ? { filename: loadLaFunctionParams().fill.filename }
              : {}),
            fields: { ...loadLaFunctionParams().fill.fields, ...fieldValues },
            ...(pdfFromLibrary
              ? {
                  library_retrieval: true,
                  use_libraries: true,
                  library_keys: libraryKeys.length ? libraryKeys : ["forms"],
                  template_item_id: fileId,
                }
              : {}),
          }),
        },
      );
      const art = r.artifact || r.output || r.result;
      if (!art || !(art.download_url || art.id || art.output_id)) {
        throw new Error("fill succeeded but no downloadable artifact returned");
      }
      const chip: ArtifactChip = {
        id: art.id || art.output_id,
        output_id: art.output_id || art.id,
        filename: art.filename || "filled.pdf",
        mime: art.mime || "application/pdf",
        download_url: art.download_url || (art.id || art.output_id ? `/v1/outputs/${art.id || art.output_id}/download` : ""),
        byte_size: art.byte_size,
        format: art.format || "pdf",
      };
      setArtifact(chip);
      onFilled(chip, `Filled PDF → Matter Outputs: **${chip.filename}**`);
    } catch (err) {
      setError(err instanceof Error ? err.message : "fill_pdf_form failed");
    } finally {
      setLoading(false);
    }
  }

  async function runProduceOffice() {
    if (!matterId || !templateId) return;
    setLoading(true);
    setError("");
    try {
      const keys = libraryKeys.length ? libraryKeys : ["forms"];
      const r = await api<{ artifact?: ArtifactChip; output?: ArtifactChip; result?: ArtifactChip }>(
        "/tools/invoke",
        {
          method: "POST",
          body: JSON.stringify({
            name: "produce_office",
            matter_id: matterId,
            template_item_id: templateId,
            fields: { ...loadLaFunctionParams().fill.fields, ...fieldValues },
            source: "template",
            format: ["docx", "xlsx", "pptx", "csv"].includes(loadLaFunctionParams().fill.format) ? loadLaFunctionParams().fill.format : "docx",
            library_retrieval: true,
            use_libraries: true,
            library_keys: keys,
          }),
        },
      );
      const art = r.artifact || r.output || r.result;
      if (!art || !(art.download_url || art.id || art.output_id)) {
        throw new Error("produce_office succeeded but no downloadable artifact returned");
      }
      const chip: ArtifactChip = {
        id: art.id || art.output_id,
        output_id: art.output_id || art.id,
        filename: art.filename || "filled.docx",
        mime: art.mime || "",
        download_url: art.download_url || (art.id || art.output_id ? `/v1/outputs/${art.id || art.output_id}/download` : ""),
        byte_size: art.byte_size,
        format: art.format,
      };
      setArtifact(chip);
      onFilled(chip, `Filled Library template → Matter Outputs: **${chip.filename}** (Library unchanged)`);
    } catch (err) {
      setError(err instanceof Error ? err.message : "produce_office failed");
    } finally {
      setLoading(false);
    }
  }

  function setField(name: string, value: string) {
    setFieldValues((prev) => ({ ...prev, [name]: value }));
  }

  function addManualField() {
    const name = `field_${Object.keys(fieldValues).length + 1}`;
    setFields((prev) => [...prev, { name, type: "Tx", value: "" }]);
    setFieldValues((prev) => ({ ...prev, [name]: "" }));
  }

  return (
    <Sheet open={open} onOpenChange={onOpenChange}>
      <SheetContent side="right" className="fill-sheet" aria-describedby={undefined}>
        <SheetHeader>
          <SheetTitle>Fill</SheetTitle>
          <SheetDescription>
            PDF AcroForm via fill_pdf_form, or Library template via produce_office. Writes Matter Outputs only.
          </SheetDescription>
        </SheetHeader>
        {!matterId ? (
          <p className="muted">Choose a matter first.</p>
        ) : (
          <>
            <div className="row fill-mode-row" role="group" aria-label="Fill mode">
              <Button
                type="button"
                size="sm"
                variant={mode === "pdf" ? "default" : "secondary"}
                onClick={() => {
                  setMode("pdf");
                  setError("");
                  setArtifact(null);
                }}
              >
                PDF form
              </Button>
              <Button
                type="button"
                size="sm"
                variant={mode === "office" ? "default" : "secondary"}
                onClick={() => {
                  setMode("office");
                  setError("");
                  setArtifact(null);
                  setFields([]);
                  setFieldValues({});
                }}
              >
                Library template
              </Button>
            </div>

            {mode === "pdf" ? (
              <>
                <label className="field">
                  Matter PDF
                  <Select
                    value={!pdfFromLibrary && fileId ? fileId : undefined}
                    onValueChange={(value) => {
                      setPdfFromLibrary(false);
                      setFileId(value);
                      void inspectMatterPdf(value, false);
                    }}
                  >
                    <SelectTrigger className="w-full" aria-label="PDF to fill">
                      <SelectValue placeholder={pdfMatter.length ? "Select a matter PDF" : "No PDFs in matter"} />
                    </SelectTrigger>
                    <SelectContent>
                      {pdfMatter.map((f) => (
                        <SelectItem key={f.id} value={f.id}>
                          {f.filename}
                        </SelectItem>
                      ))}
                    </SelectContent>
                  </Select>
                </label>
                <label className="field">
                  Or Library PDF
                  <Select
                    value={pdfFromLibrary && fileId ? fileId : undefined}
                    onValueChange={(value) => {
                      setPdfFromLibrary(true);
                      setFileId(value);
                      void inspectMatterPdf(value, true);
                    }}
                  >
                    <SelectTrigger className="w-full" aria-label="Library PDF to fill">
                      <SelectValue
                        placeholder={libraryPdfs.length ? "Select a Library PDF" : "No Library PDFs"}
                      />
                    </SelectTrigger>
                    <SelectContent>
                      {libraryPdfs.map((f) => (
                        <SelectItem key={f.id} value={f.id}>
                          {(f.filename || f.title || f.id) + (f.collection_key ? ` · ${f.collection_key}` : "")}
                        </SelectItem>
                      ))}
                    </SelectContent>
                  </Select>
                </label>
                <div className="row chat-plan-actions">
                  <Button
                    type="button"
                    variant="secondary"
                    disabled={!fileId || loading}
                    onClick={() => void inspectMatterPdf(fileId)}
                  >
                    Inspect fields
                  </Button>
                  <Button type="button" disabled={!fileId || loading || !fields.length} onClick={() => void runFillPdf()}>
                    Fill → Outputs
                  </Button>
                </div>
              </>
            ) : (
              <>
                <label className="field">
                  Library template
                  <Select
                    value={templateId || undefined}
                    onValueChange={(value) => {
                      setTemplateId(value);
                      setFields([]);
                      setFieldValues({});
                      setArtifact(null);
                    }}
                  >
                    <SelectTrigger className="w-full" aria-label="Library template">
                      <SelectValue
                        placeholder={officeTemplates.length ? "Select a template" : "No Library templates"}
                      />
                    </SelectTrigger>
                    <SelectContent>
                      {officeTemplates.map((f) => (
                        <SelectItem key={f.id} value={f.id}>
                          {(f.filename || f.title || f.id) + (f.collection_key ? ` · ${f.collection_key}` : "")}
                        </SelectItem>
                      ))}
                    </SelectContent>
                  </Select>
                </label>
                <p className="muted">
                  Word content-control DOCX fill is held — produce_office Library Form-Template path only. Add field
                  names below if the template expects them.
                </p>
                <div className="row chat-plan-actions">
                  <Button type="button" variant="secondary" disabled={loading} onClick={addManualField}>
                    Add field
                  </Button>
                  <Button type="button" disabled={!templateId || loading} onClick={() => void runProduceOffice()}>
                    Fill → Outputs
                  </Button>
                </div>
              </>
            )}

            {fields.length || Object.keys(fieldValues).length ? (
              <div className="fill-fields" aria-label="Form fields">
                {(fields.length
                  ? fields
                  : Object.keys(fieldValues).map((name) => ({ name, type: "", value: fieldValues[name] }))
                ).map((f) => (
                  <label key={f.name} className="field">
                    {f.name}
                    {f.type ? <span className="muted"> ({f.type})</span> : null}
                    <input
                      value={fieldValues[f.name] ?? ""}
                      onChange={(e) => setField(f.name, e.target.value)}
                      disabled={loading}
                    />
                  </label>
                ))}
              </div>
            ) : null}

            {loading ? <p className="muted">Working…</p> : null}
            {error ? (
              <p className="danger" role="alert">
                {error}
              </p>
            ) : null}
            {artifact ? (
              <div className="fill-result">
                <p className="muted">Saved to Matter Outputs (Library unchanged).</p>
                <div className="chat-downloads" aria-label="Downloads">
                  <button
                    type="button"
                    className="chat-download-chip"
                    title={`Download ${artifact.filename}`}
                    onClick={() => {
                      const href = artifact.download_url || "";
                      if (!href) return;
                      void (async () => {
                        const res = await fetch(href, { credentials: "include" });
                        const buf = await res.arrayBuffer();
                        if (!res.ok) throw new Error("download failed");
                        const blob = new Blob([buf], { type: artifact.mime || "application/octet-stream" });
                        const url = URL.createObjectURL(blob);
                        const a = document.createElement("a");
                        a.href = url;
                        a.download = artifact.filename || "download";
                        document.body.appendChild(a);
                        a.click();
                        a.remove();
                        URL.revokeObjectURL(url);
                      })().catch((err) => setError(err instanceof Error ? err.message : "download failed"));
                    }}
                  >
                    {artifact.filename}
                  </button>
                </div>
              </div>
            ) : null}
          </>
        )}
      </SheetContent>
    </Sheet>
  );
}
