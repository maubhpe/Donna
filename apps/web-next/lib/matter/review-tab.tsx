"use client";

import { FormEvent, useEffect, useMemo, useState } from "react";
import {
  flexRender,
  getCoreRowModel,
  useReactTable,
  type ColumnDef,
} from "@tanstack/react-table";
import { api } from "../api";
import { Button } from "@/components/ui/button";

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

type GridRow = {
  rowIndex: number;
  locator: string;
  fileId: string;
  values: Record<string, string>;
};

const DEFAULT_COLUMNS: ReviewColumn[] = [
  { key: "extract", label: "Extract", type: "text", prompt: "Extract the key facts from this document." },
  { key: "risk", label: "Risk", type: "text", prompt: "Note legal or commercial risks." },
];

function columnLabel(col: ReviewColumn): string {
  return (col.label || col.name || col.key || "Column").trim() || "Column";
}

function pivotRows(cells: ReviewCellRow[] | undefined, columns: ReviewColumn[]): GridRow[] {
  const map = new Map<number, GridRow>();
  for (const c of cells || []) {
    const idx = Number(c.row_index ?? 0);
    let row = map.get(idx);
    if (!row) {
      row = { rowIndex: idx, locator: c.locator || "", fileId: c.file_id || "", values: {} };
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

function Err({ text }: { text: string }) {
  return text ? (
    <p className="danger" role="alert">
      {text}
    </p>
  ) : null;
}

export function ReviewTab({ matterId }: { matterId: string }) {
  const [tables, setTables] = useState<ReviewTableRow[]>([]);
  const [selectedId, setSelectedId] = useState("");
  const [detail, setDetail] = useState<ReviewTableRow | null>(null);
  const [loading, setLoading] = useState(false);
  const [detailLoading, setDetailLoading] = useState(false);
  const [error, setError] = useState("");
  const [runPending, setRunPending] = useState(false);
  const [runNote, setRunNote] = useState("");
  const [creating, setCreating] = useState(false);
  const [createName, setCreateName] = useState("Review");
  const [createPending, setCreatePending] = useState(false);

  useEffect(() => {
    let c = false;
    setLoading(true);
    setError("");
    api<{ review_tables?: ReviewTableRow[]; tables?: ReviewTableRow[] }>(
      `/matters/${matterId}/review-tables`,
    )
      .then((r) => {
        if (c) return;
        const rows = r.review_tables || r.tables || [];
        setTables(rows);
        if (rows.length && !selectedId) setSelectedId(rows[0].id);
      })
      .catch((err) => {
        if (!c) setError(err instanceof Error ? err.message : "load review tables failed");
      })
      .finally(() => {
        if (!c) setLoading(false);
      });
    return () => {
      c = true;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [matterId]);

  useEffect(() => {
    if (!selectedId) {
      setDetail(null);
      return;
    }
    let c = false;
    setDetailLoading(true);
    api<{ review_table?: ReviewTableRow; table?: ReviewTableRow }>(`/review-tables/${selectedId}`)
      .then((r) => {
        if (!c) setDetail(r.review_table || r.table || null);
      })
      .catch((err) => {
        if (!c) setError(err instanceof Error ? err.message : "load table failed");
      })
      .finally(() => {
        if (!c) setDetailLoading(false);
      });
    return () => {
      c = true;
    };
  }, [selectedId]);

  const cols = detail?.columns || detail?.schema || [];
  const gridRows = useMemo(() => pivotRows(detail?.rows, cols), [detail, cols]);

  const columns = useMemo<ColumnDef<GridRow>[]>(() => {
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

  const table = useReactTable({
    data: gridRows,
    columns,
    getCoreRowModel: getCoreRowModel(),
  });

  async function onCreate(e: FormEvent) {
    e.preventDefault();
    setCreatePending(true);
    setError("");
    try {
      const r = await api<{ review_table?: ReviewTableRow; table?: ReviewTableRow }>(
        `/matters/${matterId}/review-tables`,
        {
          method: "POST",
          body: JSON.stringify({ name: createName.trim() || "Review", columns: DEFAULT_COLUMNS }),
        },
      );
      const created = r.review_table || r.table;
      if (created) {
        setTables((t) => [created, ...t]);
        setSelectedId(created.id);
        setCreating(false);
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : "create failed");
    } finally {
      setCreatePending(false);
    }
  }

  async function onRun() {
    if (!selectedId) return;
    setRunPending(true);
    setRunNote("");
    setError("");
    try {
      await api(`/review-tables/${selectedId}/run`, { method: "POST", body: "{}" });
      setRunNote("Review run started.");
      const r = await api<{ review_table?: ReviewTableRow; table?: ReviewTableRow }>(
        `/review-tables/${selectedId}`,
      );
      setDetail(r.review_table || r.table || null);
    } catch (err) {
      setError(err instanceof Error ? err.message : "run failed");
    } finally {
      setRunPending(false);
    }
  }

  async function onExport(format: "csv" | "xlsx") {
    if (!selectedId) return;
    window.open(`/v1/review-tables/${selectedId}/export?format=${format}`, "_blank", "noopener,noreferrer");
  }

  return (
    <section className="stack matter-review-tab" aria-label="Matter review grid">
      <div className="row matters-toolbar">
        <h2 className="matter-workspace-section">Review</h2>
        <div className="row" style={{ gap: "0.5rem" }}>
          <Button variant="secondary" size="sm" onClick={() => setCreating(true)}>
            New table
          </Button>
        </div>
      </div>
      <Err text={error} />
      {creating ? (
        <form className="stack" onSubmit={onCreate}>
          <label className="field">
            Name
            <input value={createName} onChange={(e) => setCreateName(e.target.value)} required />
          </label>
          <div className="row" style={{ gap: "0.5rem" }}>
            <Button type="submit" disabled={createPending}>
              {createPending ? "Creating…" : "Create"}
            </Button>
            <Button type="button" variant="secondary" onClick={() => setCreating(false)}>
              Cancel
            </Button>
          </div>
        </form>
      ) : null}
      {loading ? <p className="muted">Loading tables…</p> : null}
      {!loading && tables.length === 0 && !creating ? (
        <div className="empty-state">
          <p className="empty-title">No review tables</p>
          <p className="muted">Create a table to extract the same questions across documents.</p>
        </div>
      ) : null}
      {tables.length ? (
        <div className="row" style={{ gap: "0.5rem", flexWrap: "wrap" }}>
          {tables.map((t) => (
            <button
              key={t.id}
              type="button"
              className={selectedId === t.id ? "matter-seg on" : "matter-seg"}
              onClick={() => setSelectedId(t.id)}
            >
              {t.name}
            </button>
          ))}
        </div>
      ) : null}
      {detailLoading ? <p className="muted">Loading grid…</p> : null}
      {detail ? (
        <>
          <div className="row history-actions">
            <p className="matter-card-title">{detail.name}</p>
            <div className="row file-actions">
              <Button variant="secondary" size="sm" onClick={() => void onExport("csv")}>
                Export CSV
              </Button>
              <Button variant="secondary" size="sm" onClick={() => void onExport("xlsx")}>
                Export Excel
              </Button>
              <Button size="sm" disabled={runPending} onClick={() => void onRun()}>
                {runPending ? "Running…" : "Run review"}
              </Button>
            </div>
          </div>
          {runNote ? <p className="muted">{runNote}</p> : null}
          {gridRows.length === 0 ? (
            <div className="empty-state">
              <p className="empty-title">No rows yet</p>
              <p className="muted">Run a review to fill this TanStack grid from matter documents.</p>
            </div>
          ) : (
            <div className="review-table-wrap">
              <table className="review-grid">
                <thead>
                  {table.getHeaderGroups().map((hg) => (
                    <tr key={hg.id}>
                      {hg.headers.map((h) => (
                        <th key={h.id} scope="col">
                          {h.isPlaceholder ? null : flexRender(h.column.columnDef.header, h.getContext())}
                        </th>
                      ))}
                    </tr>
                  ))}
                </thead>
                <tbody>
                  {table.getRowModel().rows.map((row) => (
                    <tr key={row.id}>
                      {row.getVisibleCells().map((cell) => (
                        <td key={cell.id}>{flexRender(cell.column.columnDef.cell, cell.getContext())}</td>
                      ))}
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </>
      ) : null}
    </section>
  );
}
