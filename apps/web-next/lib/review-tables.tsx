"use client";

import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Textarea } from "@/components/ui/textarea";
import { Badge } from "@/components/ui/badge";

import { FormEvent, useEffect, useMemo, useState } from "react";
import { api } from "./api";
import * as Icon from "./icons";
import type { MatterRow } from "./recents";

type ReviewColumn = {
  key: string;
  label?: string;
  name?: string;
  type?: string;
  prompt?: string;
  skill_id?: string;
  skill_slug?: string;
};

type ReviewCellRow = {
  id: string;
  field_key: string;
  field_value?: string;
  locator?: string;
  file_id?: string | null;
  row_index?: number;
};

type ReviewTableRow = {
  id: string;
  matter_id: string;
  name: string;
  schema?: ReviewColumn[];
  columns?: ReviewColumn[];
  rows?: ReviewCellRow[];
};

type MatterFile = {
  id: string;
  filename: string;
  byte_size?: number;
  mime?: string;
};

type SkillRow = {
  id: string;
  slug: string;
  name: string;
  description?: string;
  enabled?: boolean;
};

const DEFAULT_REVIEW_COLUMNS: ReviewColumn[] = [
  {
    key: "extract",
    label: "Extract",
    type: "text",
    prompt: "Extract the key facts from this document.",
  },
  {
    key: "risk",
    label: "Risk",
    type: "text",
    prompt: "Note legal or commercial risks.",
  },
];

function Err({ text }: { text: string }) {
  return text ? (
    <p className="danger" role="alert">
      {text}
    </p>
  ) : null;
}

function columnLabel(col: ReviewColumn): string {
  return (col.label || col.name || col.key || "Column").trim() || "Column";
}

function tableColumns(t: ReviewTableRow | null | undefined): ReviewColumn[] {
  const cols = t?.columns || t?.schema || [];
  return Array.isArray(cols) ? cols : [];
}

function slugKey(label: string, used: Set<string>): string {
  let base = label
    .trim()
    .toLowerCase()
    .replace(/[^a-z0-9]+/g, "_")
    .replace(/^_+|_+$/g, "");
  if (!base) base = "col";
  let key = base;
  let n = 2;
  while (used.has(key)) {
    key = `${base}_${n}`;
    n += 1;
  }
  used.add(key);
  return key;
}

/** Pivot flat field_key cells into grid rows by row_index (API shape from review stub). */
function pivotReviewRows(
  cells: ReviewCellRow[] | undefined,
  columns: ReviewColumn[],
): { rowIndex: number; locator: string; fileId: string; values: Record<string, string> }[] {
  const map = new Map<
    number,
    { rowIndex: number; locator: string; fileId: string; values: Record<string, string> }
  >();
  for (const c of cells || []) {
    const idx = Number(c.row_index ?? 0);
    let row = map.get(idx);
    if (!row) {
      row = {
        rowIndex: idx,
        locator: c.locator || "",
        fileId: c.file_id || "",
        values: {},
      };
      map.set(idx, row);
    }
    if (c.locator && !row.locator) row.locator = c.locator;
    if (c.file_id && !row.fileId) row.fileId = c.file_id;
    row.values[c.field_key] = c.field_value || "";
  }
  const keys = columns.map((c) => c.key);
  return Array.from(map.values())
    .sort((a, b) => a.rowIndex - b.rowIndex)
    .map((r) => {
      const values: Record<string, string> = {};
      for (const k of keys) values[k] = r.values[k] || "";
      return { ...r, values };
    });
}

async function downloadReviewExport(tableId: string, fallbackName: string) {
  const res = await fetch(`/v1/review-tables/${tableId}/export`, { credentials: "include" });
  const buf = await res.arrayBuffer();
  if (!res.ok) {
    const text = new TextDecoder().decode(buf);
    let detail = res.statusText || "export failed";
    try {
      const data = JSON.parse(text) as { detail?: unknown };
      if (typeof data.detail === "string") detail = data.detail;
    } catch {
      if (text.trim()) detail = text.slice(0, 200);
    }
    throw new Error(detail);
  }
  const cd = res.headers.get("Content-Disposition") || "";
  const m = /filename="([^"]+)"/i.exec(cd);
  const filename = m?.[1] || `${fallbackName || "review"}.xlsx`;
  const blob = new Blob([buf], {
    type: "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
  });
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = filename;
  document.body.appendChild(a);
  a.click();
  a.remove();
  URL.revokeObjectURL(url);
}

export function ReviewTablesPane({ matters }: { matters: MatterRow[] }) {
  const [matterId, setMatterId] = useState("");
  const [tables, setTables] = useState<ReviewTableRow[]>([]);
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(false);
  const [filter, setFilter] = useState("");
  const [selected, setSelected] = useState("");
  const [detail, setDetail] = useState<ReviewTableRow | null>(null);
  const [detailError, setDetailError] = useState("");
  const [detailLoading, setDetailLoading] = useState(false);
  const [creating, setCreating] = useState(false);
  const [createName, setCreateName] = useState("Review");
  const [createPending, setCreatePending] = useState(false);
  const [createError, setCreateError] = useState("");
  const [runPending, setRunPending] = useState(false);
  const [runError, setRunError] = useState("");
  const [runNote, setRunNote] = useState("");
  const [exportPending, setExportPending] = useState(false);
  const [exportError, setExportError] = useState("");
  const [listTick, setListTick] = useState(0);

  const [matterFiles, setMatterFiles] = useState<MatterFile[]>([]);
  const [filesLoading, setFilesLoading] = useState(false);
  const [allFiles, setAllFiles] = useState(true);
  const [selectedFileIds, setSelectedFileIds] = useState<string[]>([]);

  const [editCols, setEditCols] = useState<ReviewColumn[]>([]);
  const [colsDirty, setColsDirty] = useState(false);
  const [colsPending, setColsPending] = useState(false);
  const [colsError, setColsError] = useState("");
  const [colsNote, setColsNote] = useState("");
  const [colsOpen, setColsOpen] = useState(false);
  const [skills, setSkills] = useState<SkillRow[]>([]);

  useEffect(() => {
    if (!matterId && matters.length) setMatterId(matters[0].id);
  }, [matters, matterId]);

  useEffect(() => {
    let c = false;
    api<{ skills: SkillRow[] }>("/skills")
      .then((r) => {
        if (!c) setSkills(r.skills || []);
      })
      .catch(() => {
        if (!c) setSkills([]);
      });
    return () => {
      c = true;
    };
  }, []);

  useEffect(() => {
    if (!matterId) {
      setTables([]);
      setError("");
      setLoading(false);
      setSelected("");
      setMatterFiles([]);
      return;
    }
    let c = false;
    setLoading(true);
    setError("");
    api<{ tables: ReviewTableRow[] }>(`/matters/${matterId}/review-tables`)
      .then((r) => {
        if (!c) setTables(r.tables || []);
      })
      .catch((err) => {
        if (!c) {
          setError(err instanceof Error ? err.message : "load failed");
          setTables([]);
        }
      })
      .finally(() => {
        if (!c) setLoading(false);
      });
    return () => {
      c = true;
    };
  }, [matterId, listTick]);

  useEffect(() => {
    if (!matterId) {
      setMatterFiles([]);
      return;
    }
    let c = false;
    setFilesLoading(true);
    api<{ files: MatterFile[] }>(`/matters/${matterId}/files`)
      .then((r) => {
        if (c) return;
        const files = r.files || [];
        setMatterFiles(files);
        setAllFiles(true);
        setSelectedFileIds(files.map((f) => f.id));
      })
      .catch(() => {
        if (!c) {
          setMatterFiles([]);
          setSelectedFileIds([]);
        }
      })
      .finally(() => {
        if (!c) setFilesLoading(false);
      });
    return () => {
      c = true;
    };
  }, [matterId]);

  useEffect(() => {
    if (!selected) {
      setDetail(null);
      setDetailError("");
      setRunError("");
      setRunNote("");
      setExportError("");
      setEditCols([]);
      setColsDirty(false);
      setColsError("");
      setColsNote("");
      setColsOpen(false);
      return;
    }
    let c = false;
    setDetailLoading(true);
    setDetailError("");
    setRunError("");
    setRunNote("");
    setExportError("");
    setColsError("");
    setColsNote("");
    api<{ table: ReviewTableRow }>(`/review-tables/${selected}`)
      .then((r) => {
        if (c) return;
        const table = r.table || null;
        setDetail(table);
        setEditCols(tableColumns(table).map((col) => ({ ...col })));
        setColsDirty(false);
      })
      .catch((err) => {
        if (!c) {
          setDetail(null);
          setDetailError(err instanceof Error ? err.message : "detail failed");
          setEditCols([]);
        }
      })
      .finally(() => {
        if (!c) setDetailLoading(false);
      });
    return () => {
      c = true;
    };
  }, [selected, listTick]);

  const selectedMatter = matters.find((m) => m.id === matterId);
  const needle = filter.trim().toLowerCase();
  const visible = needle
    ? tables.filter((t) => (t.name || "").toLowerCase().includes(needle))
    : tables;

  const cols = editCols.length ? editCols : tableColumns(detail);
  const gridRows = pivotReviewRows(detail?.rows, tableColumns(detail));
  const enabledSkills = useMemo(
    () => skills.filter((s) => s.enabled !== false),
    [skills],
  );

  function setColAt(index: number, patch: Partial<ReviewColumn>) {
    setEditCols((prev) => prev.map((c, i) => (i === index ? { ...c, ...patch } : c)));
    setColsDirty(true);
    setColsNote("");
  }

  function addColumn() {
    const used = new Set(editCols.map((c) => c.key));
    const key = slugKey("column", used);
    setEditCols((prev) => [
      ...prev,
      { key, label: "New column", type: "text", prompt: "", skill_id: "" },
    ]);
    setColsDirty(true);
    setColsNote("");
    setColsOpen(true);
  }

  function removeColumn(index: number) {
    setEditCols((prev) => prev.filter((_, i) => i !== index));
    setColsDirty(true);
    setColsNote("");
  }

  function toggleAllFiles(checked: boolean) {
    setAllFiles(checked);
    if (checked) setSelectedFileIds(matterFiles.map((f) => f.id));
  }

  function toggleFile(fileId: string, checked: boolean) {
    setAllFiles(false);
    setSelectedFileIds((prev) => {
      if (checked) return prev.includes(fileId) ? prev : [...prev, fileId];
      return prev.filter((id) => id !== fileId);
    });
  }

  async function onCreate(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    if (!matterId) {
      setCreateError("Select a matter first");
      return;
    }
    setCreatePending(true);
    setCreateError("");
    try {
      const r = await api<{ table: ReviewTableRow }>(`/matters/${matterId}/review-tables`, {
        method: "POST",
        body: JSON.stringify({
          name: createName.trim() || "Review",
          schema: DEFAULT_REVIEW_COLUMNS,
        }),
      });
      setCreating(false);
      setCreateName("Review");
      setListTick((n) => n + 1);
      if (r.table?.id) setSelected(r.table.id);
    } catch (err) {
      setCreateError(err instanceof Error ? err.message : "create failed");
    } finally {
      setCreatePending(false);
    }
  }

  async function onSaveColumns() {
    if (!selected) return;
    if (editCols.length === 0) {
      setColsError("Add at least one column");
      return;
    }
    const used = new Set<string>();
    const schema = editCols.map((col, i) => {
      const label = (col.label || col.name || col.key || `Column ${i + 1}`).trim();
      const key = (col.key || "").trim() || slugKey(label, used);
      if (!used.has(key)) used.add(key);
      const entry: ReviewColumn = {
        key,
        label,
        type: col.type || "text",
        prompt: (col.prompt || "").trim(),
      };
      if (col.skill_id?.trim()) entry.skill_id = col.skill_id.trim();
      return entry;
    });
    setColsPending(true);
    setColsError("");
    setColsNote("");
    try {
      const r = await api<{ table: ReviewTableRow }>(`/review-tables/${selected}`, {
        method: "PATCH",
        body: JSON.stringify({ schema }),
      });
      setDetail(r.table || null);
      setEditCols(tableColumns(r.table).map((c) => ({ ...c })));
      setColsDirty(false);
      setColsNote("Columns saved");
      setListTick((n) => n + 1);
    } catch (err) {
      setColsError(err instanceof Error ? err.message : "save columns failed");
    } finally {
      setColsPending(false);
    }
  }

  async function onRun() {
    if (!selected) return;
    if (colsDirty) {
      setRunError("Save column changes before running");
      return;
    }
    const ids = allFiles ? matterFiles.map((f) => f.id) : selectedFileIds;
    if (!allFiles && ids.length === 0) {
      setRunError("Select at least one file, or choose All Files");
      return;
    }
    setRunPending(true);
    setRunError("");
    setRunNote("");
    try {
      const body = allFiles
        ? { all_files: true }
        : { file_ids: ids, all_files: false };
      const r = await api<{ rows?: unknown[]; mode?: string }>(`/review-tables/${selected}/run`, {
        method: "POST",
        body: JSON.stringify(body),
      });
      const n = Array.isArray(r.rows) ? r.rows.length : 0;
      const fileCount = allFiles ? matterFiles.length : ids.length;
      setRunNote(
        `Review finished · ${fileCount} file${fileCount === 1 ? "" : "s"} · ${n} cell${
          n === 1 ? "" : "s"
        } (local extract; citations beat vibe)`,
      );
      setListTick((x) => x + 1);
    } catch (err) {
      setRunError(err instanceof Error ? err.message : "run failed");
    } finally {
      setRunPending(false);
    }
  }

  async function onExport() {
    if (!selected || !detail) return;
    setExportPending(true);
    setExportError("");
    try {
      await downloadReviewExport(selected, detail.name || "review");
    } catch (err) {
      setExportError(err instanceof Error ? err.message : "export failed");
    } finally {
      setExportPending(false);
    }
  }

  if (matters.length === 0) {
    return (
      <div className="empty-state">
        <p className="empty-title">No matters yet</p>
        <p className="muted">
          Reviews belong to a matter. Create a matter first, then line up the same questions across
          its documents.
        </p>
      </div>
    );
  }

  return (
    <div className="history-layout workflows-layout review-tables-layout">
      <div className="stack history-list">
        <label className="field">
          Matter
          <select
            value={matterId}
            onChange={(e) => {
              setMatterId(e.target.value);
              setSelected("");
              setCreating(false);
            }}
            aria-label="Matter for review tables"
          >
            {matters.map((m) => (
              <option key={m.id} value={m.id}>
                {m.title}
                {m.client_name?.trim() ? ` · ${m.client_name}` : ""}
              </option>
            ))}
          </select>
        </label>
        <div className="row matters-toolbar">
          <Button
            type="button"
            onClick={() => {
              setCreating(true);
              setCreateError("");
              setSelected("");
            }}
          >
            New table
          </Button>
          <p className="muted matters-count">
            {loading
              ? "Loading…"
              : `${tables.length} table${tables.length === 1 ? "" : "s"} in ${
                  selectedMatter?.title || "matter"
                }`}
          </p>
        </div>
        <label className="field">
          Filter
          <Input
            value={filter}
            onChange={(e) => setFilter(e.target.value)}
            aria-label="Filter review tables"
            placeholder="Table name"
          />
        </label>
        <Err text={error} />
        {loading ? (
          <p className="muted">Loading</p>
        ) : tables.length === 0 ? (
          <div className="empty-state">
            <p className="empty-title">No review tables yet</p>
            <p className="muted">
              Start a review to line up the same questions across a set of documents.
            </p>
            <Button type="button" onClick={() => setCreating(true)}>
              Create your first table
            </Button>
          </div>
        ) : visible.length === 0 ? (
          <div className="empty-state">
            <p className="empty-title">No matching tables</p>
            <p className="muted">Try a different name or clear the filter.</p>
          </div>
        ) : (
          <ul className="matter-list">
            {visible.map((t) => {
              const n = tableColumns(t).length;
              return (
                <li key={t.id}>
                  <button
                    className={selected === t.id && !creating ? "matter-card on" : "matter-card"}
                    type="button"
                    onClick={() => {
                      setCreating(false);
                      setSelected(t.id);
                    }}
                  >
                    <span className="matter-card-title">{t.name || "Review"}</span>
                    <span className="matter-card-meta">
                      {n} column{n === 1 ? "" : "s"}
                    </span>
                  </button>
                </li>
              );
            })}
          </ul>
        )}
      </div>
      <div className="stack history-detail">
        {creating ? (
          <form className="stack" onSubmit={onCreate}>
            <button className="text-btn" type="button" onClick={() => setCreating(false)}>
              ← Back
            </button>
            <p className="matter-card-title">New review table</p>
            <p className="muted">
              Starts with columns for key facts and risks so you can compare documents side by side.
              You can edit columns and pick files after create.
            </p>
            <label className="field">
              Name
              <input
                value={createName}
                onChange={(e) => setCreateName(e.target.value)}
                required
                placeholder="Review"
                aria-label="Review table name"
              />
            </label>
            <Err text={createError} />
            <Button type="submit" disabled={createPending || !matterId}>
              {createPending ? "Creating…" : "Create table"}
            </Button>
          </form>
        ) : !selected ? (
          <p className="muted">
            Select a review to pick files, edit columns, and run — or create a new one.
          </p>
        ) : detailLoading ? (
          <p className="muted">Loading detail…</p>
        ) : detailError ? (
          <Err text={detailError} />
        ) : !detail ? (
          <div className="empty-state">
            <p className="empty-title">Table not found</p>
            <p className="muted">It may have been removed. Pick another from the list.</p>
          </div>
        ) : (
          <>
            <div className="review-detail-top">
              <div className="row history-actions review-detail-toolbar">
                <div>
                  <p className="matter-card-title">{detail.name || "Review"}</p>
                  <p className="matter-card-meta">
                    {cols.length} column{cols.length === 1 ? "" : "s"}
                    {` · ${gridRows.length} row${gridRows.length === 1 ? "" : "s"}`}
                    {colsDirty ? <> · <Badge variant="outline">Unsaved</Badge></> : null}
                  </p>
                </div>
                <div className="row file-actions">
                  <Button
                    variant="secondary"
                    type="button"
                    disabled={exportPending}
                    onClick={() => void onExport()}
                  >
                    {exportPending ? "Exporting…" : "Export"}
                  </Button>
                  <Button
                    type="button"
                    disabled={runPending}
                    onClick={() => void onRun()}
                  >
                    {runPending ? "Running…" : "Run review"}
                  </Button>
                </div>
              </div>
              <Err text={exportError} />
              <Err text={runError} />
              {runNote ? <p className="muted">{runNote}</p> : null}

              <div className="review-rows-panel" aria-label="Review rows">
                {gridRows.length === 0 ? (
                  <div className="empty-state">
                    <p className="empty-title">No rows yet</p>
                    <p className="muted">
                      Pick files, save columns, then Run review. Extraction is local and citation-backed —
                      not a free-form vibe answer. You can still export the empty table.
                    </p>
                  </div>
                ) : (
                  <div className="review-table-wrap">
                    <table className="review-grid">
                      <thead>
                        <tr>
                          <th scope="col">Source</th>
                          {tableColumns(detail).map((col) => (
                            <th key={col.key} scope="col">
                              {columnLabel(col)}
                            </th>
                          ))}
                        </tr>
                      </thead>
                      <tbody>
                        {gridRows.map((row) => (
                          <tr key={row.rowIndex}>
                            <td className="review-grid-source">
                              {row.locator?.trim() || `Row ${row.rowIndex + 1}`}
                            </td>
                            {tableColumns(detail).map((col) => (
                              <td key={col.key}>{row.values[col.key] || "—"}</td>
                            ))}
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                )}
              </div>
            </div>

            <h2 className="workflows-section-title">Files</h2>
            {filesLoading ? (
              <p className="muted">Loading files…</p>
            ) : matterFiles.length === 0 ? (
              <p className="muted">No files in this matter yet. Upload documents in the matter vault first.</p>
            ) : (
              <div className="stack review-file-picker">
                <label className="row review-check">
                  <input
                    type="checkbox"
                    checked={allFiles}
                    onChange={(e) => toggleAllFiles(e.target.checked)}
                    aria-label="All Files"
                  />
                  <span>
                    <strong>All Files</strong>
                    <span className="matter-card-meta">
                      {" "}
                      · {matterFiles.length} document{matterFiles.length === 1 ? "" : "s"}
                    </span>
                  </span>
                </label>
                <ul className="plain-list review-file-list">
                  {matterFiles.map((f) => {
                    const checked = allFiles || selectedFileIds.includes(f.id);
                    return (
                      <li key={f.id}>
                        <label className="row review-check">
                          <input
                            type="checkbox"
                            checked={checked}
                            disabled={allFiles}
                            onChange={(e) => toggleFile(f.id, e.target.checked)}
                            aria-label={f.filename}
                          />
                          <span>{f.filename}</span>
                        </label>
                      </li>
                    );
                  })}
                </ul>
              </div>
            )}

            <div className="review-columns-section">
              <button
                type="button"
                className="review-section-toggle"
                aria-expanded={colsOpen}
                onClick={() => setColsOpen((v) => !v)}
              >
                <Icon.Chevron open={colsOpen} />
                <span className="workflows-section-title">Columns</span>
                <span className="matter-card-meta review-columns-summary">
                  {editCols.length === 0
                    ? "none yet"
                    : editCols.map((c) => columnLabel(c)).join(", ")}
                  {colsDirty ? " · unsaved" : ""}
                </span>
              </button>
              {colsOpen ? (
                <div className="stack review-columns-body">
                  {editCols.length === 0 ? (
                    <p className="muted">No columns yet. Add one to define what to extract.</p>
                  ) : (
                    <ul className="plain-list review-column-editor">
                      {editCols.map((col, index) => (
                        <li key={`${col.key}-${index}`} className="stack review-column-card">
                          <div className="row history-actions">
                            <strong>{columnLabel(col) || `Column ${index + 1}`}</strong>
                            <button
                              className="text-btn"
                              type="button"
                              onClick={() => removeColumn(index)}
                              aria-label={`Delete column ${columnLabel(col)}`}
                            >
                              Delete
                            </button>
                          </div>
                          <label className="field">
                            Label
                            <input
                              value={col.label || col.name || ""}
                              onChange={(e) => setColAt(index, { label: e.target.value })}
                              aria-label={`Column ${index + 1} label`}
                            />
                          </label>
                          <label className="field">
                            Instruction (ad-hoc)
                            <Textarea
                              value={col.prompt || ""}
                              onChange={(e) => setColAt(index, { prompt: e.target.value })}
                              rows={2}
                              placeholder="What should local extract answer for each file?"
                              aria-label={`Column ${index + 1} instruction`}
                            />
                          </label>
                          <label className="field">
                            Skill (optional)
                            <select
                              value={col.skill_id || ""}
                              onChange={(e) => setColAt(index, { skill_id: e.target.value })}
                              aria-label={`Column ${index + 1} skill`}
                            >
                              <option value="">None — ad-hoc only</option>
                              {enabledSkills.map((s) => (
                                <option key={s.id} value={s.id}>
                                  {s.name || s.slug}
                                </option>
                              ))}
                            </select>
                          </label>
                        </li>
                      ))}
                    </ul>
                  )}
                  <div className="row file-actions">
                    <Button variant="secondary" type="button" onClick={addColumn}>
                      Add column
                    </Button>
                    <Button
                                            type="button"
                      disabled={colsPending || !colsDirty}
                      onClick={() => void onSaveColumns()}
                    >
                      {colsPending ? "Saving…" : "Save columns"}
                    </Button>
                  </div>
                  <Err text={colsError} />
                  {colsNote ? <p className="muted">{colsNote}</p> : null}
                </div>
              ) : null}
            </div>
          </>
        )}
      </div>
    </div>
  );
}
