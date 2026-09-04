"use client";

import { FormEvent, useEffect, useMemo, useState } from "react";
import {
  flexRender,
  getCoreRowModel,
  useReactTable,
  type ColumnDef,
} from "@tanstack/react-table";
import { api } from "./api";
import type { MatterRow } from "./recents";

type ReviewColumn = {
  key: string;
  label?: string;
  name?: string;
  type?: string;
  prompt?: string;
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

/** Pivot flat field_key cells into grid rows by row_index. */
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

async function downloadReviewExport(
  tableId: string,
  fallbackName: string,
  format: "csv" | "xlsx",
) {
  const res = await fetch(`/v1/review-tables/${tableId}/export?format=${format}`, {
    credentials: "include",
  });
  if (!res.ok) {
    const body = await res.text();
    let detail = res.statusText || "export failed";
    try {
      const data = JSON.parse(body) as { detail?: unknown };
      if (typeof data.detail === "string") detail = data.detail;
    } catch {
      if (body.trim()) detail = body.slice(0, 200);
    }
    throw new Error(detail);
  }
  const cd = res.headers.get("Content-Disposition") || "";
  const m = /filename="([^"]+)"/i.exec(cd);
  const ext = format === "xlsx" ? "xlsx" : "csv";
  const filename = m?.[1] || `${fallbackName || "review"}.${ext}`;
  const blob = await res.blob();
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

  useEffect(() => {
    if (!matterId && matters.length) setMatterId(matters[0].id);
  }, [matters, matterId]);

  useEffect(() => {
    if (!matterId) {
      setTables([]);
      setError("");
      setLoading(false);
      setSelected("");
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
    if (!selected) {
      setDetail(null);
      setDetailError("");
      setRunError("");
      setRunNote("");
      setExportError("");
      return;
    }
    let c = false;
    setDetailLoading(true);
    setDetailError("");
    setRunError("");
    setRunNote("");
    setExportError("");
    api<{ table: ReviewTableRow }>(`/review-tables/${selected}`)
      .then((r) => {
        if (!c) setDetail(r.table || null);
      })
      .catch((err) => {
        if (!c) {
          setDetail(null);
          setDetailError(err instanceof Error ? err.message : "detail failed");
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

  const cols = tableColumns(detail);
  const gridRows = pivotReviewRows(detail?.rows, cols);

  type GridRow = (typeof gridRows)[number];
  const tanstackColumns = useMemo<ColumnDef<GridRow>[]>(() => {
    const defs: ColumnDef<GridRow>[] = [
      {
        id: "source",
        header: "Source",
        accessorFn: (row) => row.locator?.trim() || `Row ${row.rowIndex + 1}`,
        cell: (info) => <span className="review-grid-source">{String(info.getValue())}</span>,
      },
    ];
    for (const col of cols) {
      defs.push({
        id: col.key,
        header: columnLabel(col),
        accessorFn: (row) => row.values[col.key] || "—",
      });
    }
    return defs;
  }, [cols]);

  const reactTable = useReactTable({
    data: gridRows,
    columns: tanstackColumns,
    getCoreRowModel: getCoreRowModel(),
  });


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

  async function onRun() {
    if (!selected) return;
    setRunPending(true);
    setRunError("");
    setRunNote("");
    try {
      const r = await api<{ rows?: unknown[]; mode?: string }>(`/review-tables/${selected}/run`, {
        method: "POST",
        body: JSON.stringify({}),
      });
      const n = Array.isArray(r.rows) ? r.rows.length : 0;
      setRunNote(`Review finished · ${n} cell${n === 1 ? "" : "s"} filled`);
      setListTick((x) => x + 1);
    } catch (err) {
      setRunError(err instanceof Error ? err.message : "run failed");
    } finally {
      setRunPending(false);
    }
  }

  async function onExport(format: "csv" | "xlsx" = "csv") {
    if (!selected || !detail) return;
    setExportPending(true);
    setExportError("");
    try {
      await downloadReviewExport(selected, detail.name || "review", format);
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
        <p className="muted">
          Pull answers from many files into one grid you can export.
        </p>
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
          <button
            className="btn primary"
            type="button"
            onClick={() => {
              setCreating(true);
              setCreateError("");
              setSelected("");
            }}
          >
            New table
          </button>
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
          <input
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
            <button className="btn primary" type="button" onClick={() => setCreating(true)}>
              Create your first table
            </button>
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
            <button className="btn primary" type="submit" disabled={createPending || !matterId}>
              {createPending ? "Creating…" : "Create table"}
            </button>
          </form>
        ) : !selected ? (
          <p className="muted">
            Select a review to see answers in a grid, or create a new one.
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
            <div className="row history-actions">
              <div>
                <p className="matter-card-title">{detail.name || "Review"}</p>
                <p className="matter-card-meta">
                  {cols.length} column{cols.length === 1 ? "" : "s"}
                  {` · ${gridRows.length} row${gridRows.length === 1 ? "" : "s"}`}
                </p>
              </div>
              <div className="row file-actions">
                <button
                  className="btn"
                  type="button"
                  disabled={exportPending}
                  onClick={() => void onExport("csv")}
                >
                  {exportPending ? "Exporting…" : "Export CSV"}
                </button>
                <button
                  className="btn"
                  type="button"
                  disabled={exportPending}
                  onClick={() => void onExport("xlsx")}
                >
                  {exportPending ? "Exporting…" : "Export Excel"}
                </button>
                <button
                  className="btn primary"
                  type="button"
                  disabled={runPending}
                  onClick={() => void onRun()}
                >
                  {runPending ? "Running…" : "Run review"}
                </button>
              </div>
            </div>
            <Err text={exportError} />
            <Err text={runError} />
            {runNote ? <p className="muted">{runNote}</p> : null}
            <h2 className="workflows-section-title">Columns</h2>
            {cols.length === 0 ? (
              <p className="muted">This table has no columns yet.</p>
            ) : (
              <ul className="workflow-steps review-columns">
                {cols.map((col) => (
                  <li key={col.key}>
                    <span className="workflow-step-order">{col.key}</span>
                    <span>
                      <strong>{columnLabel(col)}</strong>
                      {col.type ? ` · ${col.type}` : ""}
                      {col.prompt?.trim() ? (
                        <span className="matter-card-meta"> — {col.prompt.trim()}</span>
                      ) : null}
                    </span>
                  </li>
                ))}
              </ul>
            )}
            <h2 className="workflows-section-title">Rows</h2>
            {gridRows.length === 0 ? (
              <div className="empty-state">
                <p className="empty-title">No rows yet</p>
                <p className="muted">
                  Run a review to pull answers from the matter&apos;s documents into this grid. You can
                  still export the empty table as CSV or Excel.
                </p>
              </div>
            ) : (
              <div className="review-table-wrap">
                <table className="review-grid">
                  <thead>
                    {reactTable.getHeaderGroups().map((hg) => (
                      <tr key={hg.id}>
                        {hg.headers.map((h) => (
                          <th key={h.id} scope="col">
                            {h.isPlaceholder
                              ? null
                              : flexRender(h.column.columnDef.header, h.getContext())}
                          </th>
                        ))}
                      </tr>
                    ))}
                  </thead>
                  <tbody>
                    {reactTable.getRowModel().rows.map((row) => (
                      <tr key={row.id}>
                        {row.getVisibleCells().map((cell) => (
                          <td key={cell.id}>
                            {flexRender(cell.column.columnDef.cell, cell.getContext())}
                          </td>
                        ))}
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </>
        )}
      </div>
    </div>
  );
}
