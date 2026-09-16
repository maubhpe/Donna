"use client";

/**
 * CH3b — Tabular Review (MODE B reshape).
 *
 * Matter-scoped grid: documents as rows, questions as columns, cited cells.
 * Reuses Review Tables APIs (correlate / extract / export). Cell state machine
 * and cite verification are Donna-owned — no Mike/AGPL source.
 */

import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Textarea } from "@/components/ui/textarea";
import { Badge } from "@/components/ui/badge";
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select";

import React, { FormEvent, useEffect, useMemo, useRef, useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "./api";
import { queryKeys } from "./query";
import * as Icon from "./icons";
import type { MatterRow } from "./recents";

type ReviewColumn = {
  key: string;
  label?: string;
  name?: string;
  type?: string;
  prompt?: string;
  skill_id?: string;
};

type ReviewCellRow = {
  id: string;
  field_key: string;
  field_value?: string;
  locator?: string;
  file_id?: string | null;
  row_index?: number;
  pin?: {
    file_id?: string | null;
    locator?: string;
    quote?: string;
    snippet?: string;
    start?: number | null;
    end?: number | null;
    filename?: string;
    href?: string;
    library_item_id?: string;
  };
  verified?: boolean;
  status?: string;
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

type LibraryCollection = {
  id: string;
  key: string;
  name: string;
};

type LibraryFileRow = {
  id: string;
  title?: string;
  filename?: string;
  collection_key?: string;
  collection_name?: string;
};

type CorrelatePick = {
  id: string;
  label: string;
  group: "matter" | "library";
};

/** Cell UI state (Donna-owned). pending → generating → done | error. */
type CellUiStatus = "pending" | "generating" | "done" | "error";

type CellView = {
  key: string; // `${fileId}::${columnKey}`
  fileId: string;
  columnKey: string;
  status: CellUiStatus;
  answer: string;
  locator: string;
  quote: string;
  sourceLabel: string;
  href: string;
  rowId?: string;
};

const LIBRARY_COLLECTION_KEYS = "donna.libraryCollectionKeys";
const LIBRARY_COLLECTION_KEY = "donna.libraryCollectionKey";
const LIBRARY_KEY_LEGACY = "donna.libraryRetrievalOn";
const ROW_FILES_PREFIX = "donna.tabularRowFiles.";

const DEFAULT_COLUMNS: ReviewColumn[] = [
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

function readLaLibraryKeys(): string[] {
  try {
    const rawMulti = (localStorage.getItem(LIBRARY_COLLECTION_KEYS) || "").trim();
    if (rawMulti) {
      const parsed = JSON.parse(rawMulti) as unknown;
      if (Array.isArray(parsed)) {
        return parsed.map((k) => String(k || "").trim()).filter(Boolean);
      }
    }
    const single = (localStorage.getItem(LIBRARY_COLLECTION_KEY) || "").trim();
    if (single && single !== "none") return [single];
    if (localStorage.getItem(LIBRARY_KEY_LEGACY) === "1") return [];
  } catch {
    /* ignore */
  }
  return [];
}

function libCorrelateId(itemId: string): string {
  return `lib:${itemId}`;
}

function readStoredRowFiles(tableId: string): string[] {
  if (!tableId || typeof window === "undefined") return [];
  try {
    const raw = localStorage.getItem(ROW_FILES_PREFIX + tableId);
    if (!raw) return [];
    const parsed = JSON.parse(raw) as unknown;
    if (!Array.isArray(parsed)) return [];
    return parsed.map((x) => String(x || "").trim()).filter(Boolean);
  } catch {
    return [];
  }
}

function storeRowFiles(tableId: string, ids: string[]) {
  if (!tableId || typeof window === "undefined") return;
  try {
    localStorage.setItem(ROW_FILES_PREFIX + tableId, JSON.stringify(ids));
  } catch {
    /* ignore */
  }
}

function Err({ text }: { text: string }) {
  return text ? (
    <p className="danger" role="alert">
      {text}
    </p>
  ) : null;
}

function LoadErr({
  text,
  onRetry,
  pending,
}: {
  text: string;
  onRetry: () => void;
  pending?: boolean;
}) {
  if (!text) return null;
  return (
    <div className="empty-state" role="alert" data-tr-state="load-error">
      <p className="empty-title">Could not load</p>
      <p className="danger">{text}</p>
      <Button type="button" variant="secondary" disabled={pending} onClick={onRetry}>
        {pending ? "Retrying…" : "Try again"}
      </Button>
    </div>
  );
}

function safeSelectValue(value: string | null | undefined, allowed: Iterable<string>): string | undefined {
  const v = (value || "").trim();
  if (!v) return undefined;
  const set = allowed instanceof Set ? allowed : new Set(Array.from(allowed));
  return set.has(v) ? v : undefined;
}

function columnLabel(col: ReviewColumn): string {
  return (col.label || col.name || col.key || "Column").trim() || "Column";
}

function tableColumns(t: ReviewTableRow | null | undefined): ReviewColumn[] {
  const cols = t?.columns || t?.schema || [];
  if (!Array.isArray(cols)) return [];
  return cols
    .filter((c): c is ReviewColumn => Boolean(c) && typeof c === "object")
    .map((c, i) => ({
      ...c,
      key: (c.key || "").trim() || `col_${i}`,
    }));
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

function columnReactKey(col: ReviewColumn, index: number): string {
  const k = (col.key || "").trim();
  return k ? `${k}__${index}` : `col__${index}`;
}

function newLeaseId(): string {
  if (typeof crypto !== "undefined" && "randomUUID" in crypto) {
    return crypto.randomUUID();
  }
  return `lease-${Date.now()}-${Math.random().toString(36).slice(2, 10)}`;
}

/**
 * Cite verification (Donna-owned): never invent pins.
 * A citation affordance requires a non-empty quote distinct from blank/"not found"
 * plus a location (locator) and a source file.
 */
function verifiedCite(cell: {
  answer: string;
  quote: string;
  locator: string;
  fileId: string;
}): boolean {
  const quote = (cell.quote || "").trim();
  const answer = (cell.answer || "").trim();
  const loc = (cell.locator || "").trim();
  if (!quote || quote.toLowerCase() === "not found") return false;
  if (!answer || answer.toLowerCase() === "not found") return false;
  if (!loc || !cell.fileId) return false;
  // Quote must appear in the answer (or be the answer) — no free-floating pins.
  const norm = (s: string) => s.replace(/\s+/g, " ").trim().toLowerCase();
  const nq = norm(quote);
  const na = norm(answer);
  return na.includes(nq) || nq.includes(na) || nq === na;
}

function shortAnswer(text: string, max = 120): string {
  const t = (text || "").trim();
  if (!t) return "";
  if (t.length <= max) return t;
  return `${t.slice(0, max - 1)}…`;
}

class TabularErrorBoundary extends React.Component<
  { children: React.ReactNode; onRetry: () => void },
  { error: Error | null }
> {
  state: { error: Error | null } = { error: null };

  static getDerivedStateFromError(error: Error) {
    return { error };
  }

  componentDidCatch(error: Error) {
    console.error("[TabularReview]", error);
  }

  render() {
    if (this.state.error) {
      return (
        <div className="empty-state" role="alert" data-tr-state="boundary-error">
          <p className="empty-title">Tabular Review hit a display error</p>
          <p className="muted">Try again reloads this pane.</p>
          <Button type="button" variant="secondary" onClick={() => this.props.onRetry()}>
            Try again
          </Button>
        </div>
      );
    }
    return this.props.children;
  }
}

function TabularReviewPaneInner({ matters: mattersProp }: { matters?: MatterRow[] | null }) {
  const matters = Array.isArray(mattersProp) ? mattersProp.filter((m) => m && m.id) : [];
  const queryClient = useQueryClient();

  const [matterId, setMatterId] = useState("");
  const [selected, setSelected] = useState("");
  const [creating, setCreating] = useState(false);
  const [createName, setCreateName] = useState("Tabular review");
  const [createPending, setCreatePending] = useState(false);
  const [createError, setCreateError] = useState("");
  const [filter, setFilter] = useState("");

  const [rowFileIds, setRowFileIds] = useState<string[]>([]);
  const [correlateFileIds, setCorrelateFileIds] = useState<string[]>([]);
  const [correlateMode, setCorrelateMode] = useState<"correlate" | "intersect">("correlate");

  const [editCols, setEditCols] = useState<ReviewColumn[]>([]);
  const [colsDirty, setColsDirty] = useState(false);
  const [colsPending, setColsPending] = useState(false);
  const [colsError, setColsError] = useState("");
  const [colsNote, setColsNote] = useState("");
  const [colsOpen, setColsOpen] = useState(true);

  const [fillPending, setFillPending] = useState(false);
  const [fillError, setFillError] = useState("");
  const [fillNote, setFillNote] = useState("");
  const [exportPending, setExportPending] = useState(false);
  const [exportError, setExportError] = useState("");
  const [exportNote, setExportNote] = useState("");

  /** Overlay cell UI status during / after fill (Donna state machine). */
  const [cellUi, setCellUi] = useState<Record<string, CellUiStatus>>({});
  const [expandedKey, setExpandedKey] = useState<string | null>(null);
  const leaseRef = useRef<string>("");

  useEffect(() => {
    const ids = new Set(matters.map((m) => m.id));
    if (matterId && !ids.has(matterId)) {
      setMatterId(matters[0]?.id || "");
      setSelected("");
      return;
    }
    if (!matterId && matters.length) setMatterId(matters[0].id);
  }, [matters, matterId]);

  const tablesQuery = useQuery({
    queryKey: queryKeys.matters.reviewTables(matterId),
    queryFn: async () => {
      const r = await api<{ tables: ReviewTableRow[] }>(`/matters/${matterId}/review-tables`);
      return r.tables || [];
    },
    enabled: Boolean(matterId),
  });
  const tables = matterId ? tablesQuery.data || [] : [];
  const loading =
    Boolean(matterId) &&
    (tablesQuery.isPending || (tablesQuery.isFetching && tablesQuery.data === undefined));
  const listRetrying = tablesQuery.isFetching && Boolean(tablesQuery.isError);
  const error =
    tablesQuery.error instanceof Error
      ? tablesQuery.error.message
      : tablesQuery.error
        ? "load failed"
        : "";

  useEffect(() => {
    if (!matterId) {
      setSelected("");
      return;
    }
    if (tablesQuery.isPending || tablesQuery.isFetching) return;
    const ids = new Set((tablesQuery.data || []).map((t) => t.id).filter(Boolean));
    if (selected && !ids.has(selected)) setSelected("");
  }, [matterId, selected, tablesQuery.data, tablesQuery.isPending, tablesQuery.isFetching]);

  const filesQuery = useQuery({
    queryKey: queryKeys.matters.files(matterId),
    queryFn: async () => {
      const r = await api<{ files: MatterFile[] }>(`/matters/${matterId}/files`);
      return r.files || [];
    },
    enabled: Boolean(matterId),
  });
  const matterFiles = matterId ? filesQuery.data || [] : [];
  const filesLoading = Boolean(matterId) && filesQuery.isPending;

  const [laLibraryKeys, setLaLibraryKeys] = useState<string[]>(() =>
    typeof window !== "undefined" ? readLaLibraryKeys() : [],
  );
  useEffect(() => {
    const refresh = () => setLaLibraryKeys(readLaLibraryKeys());
    refresh();
    window.addEventListener("storage", refresh);
    window.addEventListener("focus", refresh);
    return () => {
      window.removeEventListener("storage", refresh);
      window.removeEventListener("focus", refresh);
    };
  }, [selected, matterId]);

  const libraryCollectionsQuery = useQuery({
    queryKey: queryKeys.libraries.collections,
    queryFn: async () => {
      const r = await api<{ collections: LibraryCollection[] }>("/libraries/collections");
      return r.collections || [];
    },
    enabled: laLibraryKeys.length > 0,
  });
  const libraryCollections = libraryCollectionsQuery.data || [];

  const libraryFilesQuery = useQuery({
    queryKey: ["tabular-review", "la-library-files", laLibraryKeys.join("|")],
    queryFn: async () => {
      const cols =
        libraryCollections.length > 0
          ? libraryCollections
          : (
              await api<{ collections: LibraryCollection[] }>("/libraries/collections").catch(
                () => ({ collections: [] as LibraryCollection[] }),
              )
            ).collections || [];
      const rows: LibraryFileRow[] = [];
      for (const key of laLibraryKeys) {
        const coll = cols.find((c) => c.key === key);
        let files: LibraryFileRow[] = [];
        try {
          const listed = await api<{ files?: LibraryFileRow[] }>(
            `/libraries/collections/${encodeURIComponent(key)}/files`,
          );
          files = listed.files || [];
        } catch {
          const items = await api<{ items: LibraryFileRow[] }>(
            `/libraries/items?collection_key=${encodeURIComponent(key)}`,
          ).catch(() => ({ items: [] as LibraryFileRow[] }));
          files = items.items || [];
        }
        for (const f of files) {
          if (!f?.id) continue;
          rows.push({
            ...f,
            collection_key: f.collection_key || key,
            collection_name: f.collection_name || coll?.name || key,
          });
        }
      }
      const byId = new Map<string, LibraryFileRow>();
      for (const r of rows) byId.set(r.id, r);
      return Array.from(byId.values());
    },
    enabled: laLibraryKeys.length > 0,
  });
  const libraryFiles = laLibraryKeys.length ? libraryFilesQuery.data || [] : [];

  const detailQuery = useQuery({
    queryKey: queryKeys.reviewTables.detail(selected),
    queryFn: async () => {
      const r = await api<{ table: ReviewTableRow }>(`/review-tables/${selected}`);
      return r.table || null;
    },
    enabled: Boolean(selected),
    // Poll while filling so reconnect/refetch stays current without Mike observers.
    refetchInterval: fillPending ? 2000 : false,
  });
  const detail = selected ? detailQuery.data || null : null;
  const detailLoading =
    Boolean(selected) &&
    (detailQuery.isPending || (detailQuery.isFetching && detailQuery.data === undefined));
  const detailRetrying = detailQuery.isFetching && Boolean(detailQuery.isError);
  const detailError =
    detailQuery.error instanceof Error
      ? detailQuery.error.message
      : detailQuery.error
        ? "detail failed"
        : "";

  useEffect(() => {
    setFillError("");
    setFillNote("");
    setExportError("");
    setExportNote("");
    setColsError("");
    setColsNote("");
    setCellUi({});
    setExpandedKey(null);
    if (!selected) {
      setEditCols([]);
      setColsDirty(false);
      setRowFileIds([]);
      setCorrelateFileIds([]);
      return;
    }
    setRowFileIds(readStoredRowFiles(selected));
    if (detailQuery.data) {
      setEditCols(tableColumns(detailQuery.data).map((col) => ({ ...col })));
      setColsDirty(false);
      // Seed row set from stored cells when nothing in localStorage yet
      if (!readStoredRowFiles(selected).length) {
        const fromRows = Array.from(
          new Set(
            (detailQuery.data.rows || [])
              .map((r) => (r.file_id || "").trim())
              .filter(Boolean),
          ),
        );
        if (fromRows.length) {
          setRowFileIds(fromRows);
          storeRowFiles(selected, fromRows);
        }
      }
    } else if (detailQuery.isError) {
      setEditCols([]);
    }
  }, [selected, detailQuery.data, detailQuery.isError]);

  useEffect(() => {
    if (!matterId || !filesQuery.data) return;
    const ids = new Set(filesQuery.data.map((f) => f.id));
    const libIds = new Set(libraryFiles.map((f) => libCorrelateId(f.id)));
    setRowFileIds((prev) => prev.filter((id) => ids.has(id)));
    setCorrelateFileIds((prev) =>
      prev.filter((id) => ids.has(id) || libIds.has(id) || id.startsWith("lib:")),
    );
  }, [matterId, filesQuery.data, libraryFiles]);

  useEffect(() => {
    if (!selected) return;
    storeRowFiles(selected, rowFileIds);
  }, [selected, rowFileIds]);

  // Correlate cannot include row-set docs
  useEffect(() => {
    const rowSet = new Set(rowFileIds);
    setCorrelateFileIds((prev) => prev.filter((id) => !rowSet.has(id)));
  }, [rowFileIds]);

  async function invalidateReviewLists() {
    if (matterId) {
      await queryClient.invalidateQueries({ queryKey: queryKeys.matters.reviewTables(matterId) });
    }
    if (selected) {
      await queryClient.invalidateQueries({ queryKey: queryKeys.reviewTables.detail(selected) });
    }
  }

  const selectedMatter = matters.find((m) => m.id === matterId);
  const needle = filter.trim().toLowerCase();
  const visible = needle
    ? tables.filter((t) => (t.name || "").toLowerCase().includes(needle))
    : tables;

  const cols = editCols.length ? editCols : tableColumns(detail);

  const fileNameById = useMemo(() => {
    const map = new Map<string, string>();
    for (const f of matterFiles) map.set(f.id, f.filename || f.id);
    return map;
  }, [matterFiles]);

  const correlatePicks: CorrelatePick[] = useMemo(() => {
    const rowSet = new Set(rowFileIds);
    const matterPicks: CorrelatePick[] = matterFiles
      .filter((f) => f.id && !rowSet.has(f.id))
      .map((f) => ({
        id: f.id,
        label: `Matter · ${f.filename || f.id}`,
        group: "matter" as const,
      }));
    const libPicks: CorrelatePick[] = libraryFiles.map((f) => {
      const name = (f.filename || f.title || f.id).trim() || f.id;
      const coll = (f.collection_name || f.collection_key || "Library").trim();
      return {
        id: libCorrelateId(f.id),
        label: `Library · ${coll} · ${name}`,
        group: "library" as const,
      };
    });
    return [...matterPicks, ...libPicks];
  }, [matterFiles, libraryFiles, rowFileIds]);

  const cellByKey = useMemo(() => {
    const map = new Map<string, ReviewCellRow>();
    for (const r of detail?.rows || []) {
      const fid = (r.file_id || "").trim();
      const fk = (r.field_key || "").trim();
      if (fid && fk) map.set(`${fid}::${fk}`, r);
    }
    return map;
  }, [detail?.rows]);

  const gridDocs = useMemo(() => {
    // Prefer explicit row set; fall back to files present in stored cells
    if (rowFileIds.length) {
      return rowFileIds
        .map((id) => ({ id, name: fileNameById.get(id) || id }))
        .filter((d) => d.id);
    }
    const fromCells = Array.from(
      new Set((detail?.rows || []).map((r) => (r.file_id || "").trim()).filter(Boolean)),
    );
    return fromCells.map((id) => ({ id, name: fileNameById.get(id) || id }));
  }, [rowFileIds, detail?.rows, fileNameById]);

  function cellView(fileId: string, col: ReviewColumn): CellView {
    const columnKey = col.key;
    const key = `${fileId}::${columnKey}`;
    const stored = cellByKey.get(key);
    const answer = (stored?.field_value || "").trim();
    const quote = (stored?.pin?.quote || stored?.field_value || "").trim();
    const locator = (stored?.locator || stored?.pin?.locator || "").trim();
    const overlay = cellUi[key];
    let status: CellUiStatus = "pending";
    if (overlay) status = overlay;
    else if (answer) status = "done";
    const sourceLabel = fileNameById.get(fileId) || fileId;
    return {
      key,
      fileId,
      columnKey,
      status,
      answer,
      locator,
      quote,
      sourceLabel,
      href: stored?.pin?.href || (fileId ? `/v1/files/${fileId}/span` : ""),
      rowId: stored?.id,
    };
  }

  function setColAt(index: number, patch: Partial<ReviewColumn>) {
    setEditCols((prev) => prev.map((c, i) => (i === index ? { ...c, ...patch } : c)));
    setColsDirty(true);
    setColsNote("");
  }

  function addColumn() {
    const used = new Set(editCols.map((c) => c.key));
    const key = slugKey("question", used);
    setEditCols((prev) => [
      ...prev,
      { key, label: "New question", type: "text", prompt: "" },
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

  function moveColumn(index: number, dir: -1 | 1) {
    setEditCols((prev) => {
      const next = [...prev];
      const j = index + dir;
      if (j < 0 || j >= next.length) return prev;
      const tmp = next[index];
      next[index] = next[j];
      next[j] = tmp;
      return next;
    });
    setColsDirty(true);
    setColsNote("");
  }

  function toggleRowFile(fileId: string, checked: boolean) {
    setRowFileIds((prev) => {
      if (checked) return prev.includes(fileId) ? prev : [...prev, fileId];
      return prev.filter((id) => id !== fileId);
    });
  }

  function toggleCorrelate(fileId: string, checked: boolean) {
    if (rowFileIds.includes(fileId)) return;
    setCorrelateFileIds((prev) => {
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
          name: createName.trim() || "Tabular review",
          schema: DEFAULT_COLUMNS,
        }),
      });
      setCreating(false);
      setCreateName("Tabular review");
      await invalidateReviewLists();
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
      setColsError("Add at least one question column");
      return;
    }
    const used = new Set<string>();
    const schema = editCols.map((col, i) => {
      const label = (col.label || col.name || col.key || `Question ${i + 1}`).trim();
      const key = (col.key || "").trim() || slugKey(label, used);
      if (!used.has(key)) used.add(key);
      const entry: ReviewColumn = {
        key,
        label,
        type: col.type || "text",
        prompt: (col.prompt || "").trim(),
      };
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
      if (r.table) {
        queryClient.setQueryData(queryKeys.reviewTables.detail(selected), r.table);
      }
      setEditCols(tableColumns(r.table).map((c) => ({ ...c })));
      setColsDirty(false);
      setColsNote("Columns saved");
      await invalidateReviewLists();
    } catch (err) {
      setColsError(err instanceof Error ? err.message : "save columns failed");
    } finally {
      setColsPending(false);
    }
  }

  function markOutstandingGenerating(columnKeys?: string[]) {
    const colFilter = columnKeys?.length ? new Set(columnKeys) : null;
    setCellUi((prev) => {
      const next = { ...prev };
      for (const doc of gridDocs) {
        for (const col of cols) {
          if (colFilter && !colFilter.has(col.key)) continue;
          const key = `${doc.id}::${col.key}`;
          const stored = cellByKey.get(key);
          const done = Boolean((stored?.field_value || "").trim()) && prev[key] !== "error";
          if (done && prev[key] !== "error") continue; // skip already-done
          next[key] = "generating";
        }
      }
      return next;
    });
  }

  function applyFillResult(
    rows: ReviewCellRow[] | undefined,
    ok: boolean,
    columnKeys?: string[],
  ) {
    const colFilter = columnKeys?.length ? new Set(columnKeys) : null;
    setCellUi((prev) => {
      const next = { ...prev };
      const returned = new Set<string>();
      for (const r of rows || []) {
        const fid = (r.file_id || "").trim();
        const fk = (r.field_key || "").trim();
        if (!fid || !fk) continue;
        if (colFilter && !colFilter.has(fk)) continue;
        const key = `${fid}::${fk}`;
        returned.add(key);
        next[key] = "done";
      }
      // Anything still generating that wasn't returned → error
      for (const [key, status] of Object.entries(next)) {
        if (status !== "generating") continue;
        if (colFilter) {
          const fk = key.split("::")[1];
          if (fk && !colFilter.has(fk)) continue;
        }
        if (!returned.has(key)) next[key] = ok ? "done" : "error";
      }
      return next;
    });
  }

  async function onFill(opts?: { columnKeys?: string[]; fileIds?: string[] }) {
    if (!selected) return;
    if (colsDirty) {
      setFillError("Save column changes before filling");
      return;
    }
    const docs = opts?.fileIds?.length ? opts.fileIds : rowFileIds;
    if (!docs.length) {
      setFillError("Pick documents for the row set");
      return;
    }
    if (!cols.length) {
      setFillError("Add at least one question column");
      return;
    }
    const lease = newLeaseId();
    leaseRef.current = lease;
    setFillPending(true);
    setFillError("");
    setFillNote("");
    markOutstandingGenerating(opts?.columnKeys);
    try {
      const body = {
        row_file_ids: docs,
        correlate_file_ids: correlateFileIds.filter((id) => !docs.includes(id)),
        correlate_mode: correlateMode,
        column_keys: opts?.columnKeys || [],
        outstanding_only: true,
        lease_id: lease,
      };
      const r = await api<{
        rows?: ReviewCellRow[];
        mode?: string;
        table?: ReviewTableRow;
      }>(`/review-tables/${selected}/run`, {
        method: "POST",
        body: JSON.stringify(body),
      });
      if (leaseRef.current !== lease) {
        // Newer fill started — ignore this result
        return;
      }
      if (r.table) {
        queryClient.setQueryData(queryKeys.reviewTables.detail(selected), r.table);
      }
      applyFillResult(r.rows, true, opts?.columnKeys);
      const n = Array.isArray(r.rows) ? r.rows.length : 0;
      const skipped = (r.rows || []).filter((x) => (x as { skipped?: boolean }).skipped).length;
      setFillNote(
        `Filled · ${docs.length} document${docs.length === 1 ? "" : "s"} · ${n} cell${
          n === 1 ? "" : "s"
        }${skipped ? ` · ${skipped} skipped (already done)` : ""}`,
      );
      await invalidateReviewLists();
    } catch (err) {
      if (leaseRef.current === lease) {
        applyFillResult(undefined, false, opts?.columnKeys);
        setFillError(err instanceof Error ? err.message : "fill failed");
      }
    } finally {
      if (leaseRef.current === lease) setFillPending(false);
    }
  }

  async function onRetryCell(cell: CellView) {
    setCellUi((prev) => ({ ...prev, [cell.key]: "pending" }));
    // Clear done so outstanding_only will refill — mark error/pending locally;
    // backend skips done, so for retry we pass outstanding_only via forcing
    // column+file scope and temporarily treat as not done by using outstanding_only
    // false for this one cell path: send outstanding_only false with single file+col.
    if (!selected) return;
    const lease = newLeaseId();
    leaseRef.current = lease;
    setFillPending(true);
    setFillError("");
    setCellUi((prev) => ({ ...prev, [cell.key]: "generating" }));
    try {
      const r = await api<{ rows?: ReviewCellRow[]; table?: ReviewTableRow }>(
        `/review-tables/${selected}/run`,
        {
          method: "POST",
          body: JSON.stringify({
            row_file_ids: [cell.fileId],
            correlate_file_ids: correlateFileIds.filter((id) => id !== cell.fileId),
            correlate_mode: correlateMode,
            column_keys: [cell.columnKey],
            outstanding_only: false, // force this cell
            lease_id: lease,
          }),
        },
      );
      if (leaseRef.current !== lease) return;
      if (r.table) {
        queryClient.setQueryData(queryKeys.reviewTables.detail(selected), r.table);
      }
      setCellUi((prev) => ({ ...prev, [cell.key]: "done" }));
      await invalidateReviewLists();
    } catch (err) {
      if (leaseRef.current === lease) {
        setCellUi((prev) => ({ ...prev, [cell.key]: "error" }));
        setFillError(err instanceof Error ? err.message : "retry failed");
      }
    } finally {
      if (leaseRef.current === lease) setFillPending(false);
    }
  }

  async function onRetryColumn(colKey: string) {
    // Skip already-done: outstanding_only true
    await onFill({ columnKeys: [colKey] });
  }

  async function onExport(format: "xlsx" | "csv" = "xlsx") {
    if (!selected || !detail) return;
    setExportPending(true);
    setExportError("");
    setExportNote("");
    try {
      const r = await api<{
        output?: { id: string; filename?: string };
        format?: string;
      }>(`/review-tables/${selected}/export-output`, {
        method: "POST",
        body: JSON.stringify({ format }),
      });
      const name = r.output?.filename || `${detail.name || "review"}.${format}`;
      setExportNote(`Saved to Matter Outputs · ${name}`);
    } catch (err) {
      setExportError(err instanceof Error ? err.message : "export failed");
    } finally {
      setExportPending(false);
    }
  }

  if (matters.length === 0) {
    return (
      <div className="empty-state" data-tr-state="no-matters">
        <p className="empty-title">Pick a matter and documents to start a tabular review.</p>
      </div>
    );
  }

  const showSetupEmpty = !matterId;
  const showDocEmpty = Boolean(selected && !filesLoading && matterFiles.length === 0 && !rowFileIds.length);

  return (
    <div className="history-layout workflows-layout review-tables-layout tabular-review-layout">
      <div className="stack history-list">
        <label className="field">
          Matter
          <Select
            value={safeSelectValue(matterId, matters.map((m) => m.id))}
            onValueChange={(value) => {
              setMatterId(value);
              setSelected("");
              setCreating(false);
            }}
          >
            <SelectTrigger aria-label="Matter for tabular review">
              <SelectValue placeholder="Choose a matter" />
            </SelectTrigger>
            <SelectContent>
              {matters.map((m) =>
                m.id ? (
                  <SelectItem key={m.id} value={m.id}>
                    {m.title || "Matter"}
                    {m.client_name?.trim() ? ` · ${m.client_name}` : ""}
                  </SelectItem>
                ) : null,
              )}
            </SelectContent>
          </Select>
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
            New tabular
          </Button>
          <p className="muted matters-count">
            {loading
              ? "Loading…"
              : `${tables.length} review${tables.length === 1 ? "" : "s"} in ${
                  selectedMatter?.title || "matter"
                }`}
          </p>
        </div>
        <label className="field">
          Filter
          <Input
            value={filter}
            onChange={(e) => setFilter(e.target.value)}
            aria-label="Filter tabular reviews"
            placeholder="Review name"
          />
        </label>
        {error ? (
          <LoadErr
            text={error}
            pending={listRetrying}
            onRetry={() => {
              void tablesQuery.refetch();
            }}
          />
        ) : loading ? (
          <p className="muted" data-tr-state="list-loading">
            Loading
          </p>
        ) : tables.length === 0 ? (
          <div className="empty-state" data-tr-state="list-empty">
            <p className="empty-title">Pick a matter and documents to start a tabular review.</p>
            <Button type="button" onClick={() => setCreating(true)}>
              New tabular
            </Button>
          </div>
        ) : visible.length === 0 ? (
          <div className="empty-state" data-tr-state="list-filtered-empty">
            <p className="empty-title">No matching reviews</p>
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
                    <span className="matter-card-title">{t.name || "Tabular review"}</span>
                    <span className="matter-card-meta">
                      {n} question{n === 1 ? "" : "s"}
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
            <Button
              variant="secondary"
              className="text-btn"
              type="button"
              onClick={() => setCreating(false)}
            >
              ← Back
            </Button>
            <p className="matter-card-title">New tabular review</p>
            <label className="field">
              Name
              <input
                value={createName}
                onChange={(e) => setCreateName(e.target.value)}
                required
                placeholder="Tabular review"
                aria-label="Tabular review name"
              />
            </label>
            <Err text={createError} />
            <Button type="submit" disabled={createPending || !matterId}>
              {createPending ? "Creating…" : "Create"}
            </Button>
          </form>
        ) : showSetupEmpty ? (
          <div className="empty-state" data-tr-state="pick-matter">
            <p className="empty-title">Pick a matter and documents to start a tabular review.</p>
          </div>
        ) : !selected ? (
          <div className="empty-state" data-tr-state="pick-table">
            <p className="empty-title">Pick a matter and documents to start a tabular review.</p>
          </div>
        ) : detailLoading ? (
          <p className="muted" data-tr-state="detail-loading">
            Loading…
          </p>
        ) : detailError ? (
          <LoadErr
            text={detailError}
            pending={detailRetrying}
            onRetry={() => {
              void detailQuery.refetch();
            }}
          />
        ) : !detail ? (
          <div className="empty-state" data-tr-state="detail-missing">
            <p className="empty-title">Review not found</p>
          </div>
        ) : (
          <>
            {/* Setup strip */}
            <div className="tabular-setup-strip stack">
              <div className="row history-actions review-detail-toolbar">
                <div>
                  <p className="matter-card-title">{detail.name || "Tabular review"}</p>
                  <p className="matter-card-meta">
                    {gridDocs.length} document{gridDocs.length === 1 ? "" : "s"}
                    {` · ${cols.length} question${cols.length === 1 ? "" : "s"}`}
                    {colsDirty ? (
                      <>
                        {" "}
                        · <Badge variant="outline">Unsaved</Badge>
                      </>
                    ) : null}
                  </p>
                </div>
                <div className="row file-actions">
                  <Button
                    variant="secondary"
                    type="button"
                    disabled={exportPending || gridDocs.length === 0}
                    onClick={() => void onExport("xlsx")}
                  >
                    {exportPending ? "Exporting…" : "Export XLSX"}
                  </Button>
                  <Button
                    variant="secondary"
                    type="button"
                    disabled={exportPending || gridDocs.length === 0}
                    onClick={() => void onExport("csv")}
                  >
                    CSV
                  </Button>
                  <Button
                    type="button"
                    disabled={fillPending || rowFileIds.length === 0 || cols.length === 0}
                    onClick={() => void onFill()}
                  >
                    {fillPending ? "Filling…" : "Fill table"}
                  </Button>
                </div>
              </div>
              <Err text={exportError} />
              {exportNote ? <p className="muted">{exportNote}</p> : null}
              <Err text={fillError} />
              {fillNote ? <p className="muted">{fillNote}</p> : null}

              <div className="tabular-setup-files stack">
                <p className="review-correlate-label">Documents (rows)</p>
                {filesLoading ? (
                  <p className="muted">Loading files…</p>
                ) : matterFiles.length === 0 ? (
                  <div className="empty-state" data-tr-state="no-files">
                    <p className="empty-title">Pick a matter and documents to start a tabular review.</p>
                  </div>
                ) : (
                  <ul className="plain-list review-file-list">
                    {matterFiles.map((f) => {
                      const checked = rowFileIds.includes(f.id);
                      return (
                        <li key={f.id}>
                          <label className="row review-check">
                            <input
                              type="checkbox"
                              checked={checked}
                              onChange={(e) => toggleRowFile(f.id, e.target.checked)}
                              aria-label={`Row document ${f.filename || f.id}`}
                            />
                            <span>Matter · {f.filename || f.id}</span>
                          </label>
                        </li>
                      );
                    })}
                  </ul>
                )}

                <label className="field">
                  Extra-file mode
                  <Select
                    value={correlateMode}
                    onValueChange={(value) =>
                      setCorrelateMode(value === "intersect" ? "intersect" : "correlate")
                    }
                  >
                    <SelectTrigger aria-label="Correlate or intersect mode">
                      <SelectValue />
                    </SelectTrigger>
                    <SelectContent>
                      <SelectItem value="correlate">Correlate</SelectItem>
                      <SelectItem value="intersect">Intersect</SelectItem>
                    </SelectContent>
                  </Select>
                </label>
                <div className="stack review-correlate-block">
                  <p className="review-correlate-label">
                    {correlateMode === "intersect" ? "Intersect files" : "Correlate files"}{" "}
                    <span className="matter-card-meta">(optional)</span>
                  </p>
                  {correlatePicks.length === 0 ? (
                    <p className="muted">
                      {laLibraryKeys.length === 0
                        ? "No other matter files yet. Enable a Library on Legal Assistant to correlate shelf files."
                        : libraryFilesQuery.isPending
                          ? "Loading Library files…"
                          : "No other matter or LA-enabled Library files to correlate yet."}
                    </p>
                  ) : (
                    <ul className="plain-list review-file-list">
                      {correlatePicks.map((f) => {
                        const checked = correlateFileIds.includes(f.id);
                        return (
                          <li key={f.id}>
                            <label className="row review-check">
                              <input
                                type="checkbox"
                                checked={checked}
                                onChange={(e) => toggleCorrelate(f.id, e.target.checked)}
                                aria-label={`Correlate ${f.label}`}
                              />
                              <span>{f.label}</span>
                            </label>
                          </li>
                        );
                      })}
                    </ul>
                  )}
                </div>
              </div>

              <div className="review-columns-section">
                <button
                  type="button"
                  className="review-section-toggle"
                  aria-expanded={colsOpen}
                  onClick={() => setColsOpen((v) => !v)}
                >
                  <Icon.Chevron open={colsOpen} />
                  <span className="workflows-section-title">Questions (columns)</span>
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
                      <p className="muted">Add a question column to fill across documents.</p>
                    ) : (
                      <ul className="plain-list review-column-editor">
                        {editCols.map((col, index) => (
                          <li key={`${col.key}-${index}`} className="stack review-column-card">
                            <div className="row history-actions">
                              <strong>{columnLabel(col) || `Question ${index + 1}`}</strong>
                              <div className="row file-actions">
                                <Button
                                  variant="secondary"
                                  className="text-btn"
                                  type="button"
                                  disabled={index === 0}
                                  onClick={() => moveColumn(index, -1)}
                                  aria-label={`Move ${columnLabel(col)} left`}
                                >
                                  ↑
                                </Button>
                                <Button
                                  variant="secondary"
                                  className="text-btn"
                                  type="button"
                                  disabled={index === editCols.length - 1}
                                  onClick={() => moveColumn(index, 1)}
                                  aria-label={`Move ${columnLabel(col)} right`}
                                >
                                  ↓
                                </Button>
                                <Button
                                  variant="secondary"
                                  className="text-btn"
                                  type="button"
                                  onClick={() => void onRetryColumn(col.key)}
                                  disabled={fillPending || rowFileIds.length === 0}
                                >
                                  Retry column
                                </Button>
                                <Button
                                  variant="secondary"
                                  className="text-btn"
                                  type="button"
                                  onClick={() => removeColumn(index)}
                                  aria-label={`Remove ${columnLabel(col)}`}
                                >
                                  Remove
                                </Button>
                              </div>
                            </div>
                            <label className="field">
                              Label
                              <input
                                value={col.label || col.name || ""}
                                onChange={(e) => setColAt(index, { label: e.target.value })}
                                aria-label={`Question ${index + 1} label`}
                              />
                            </label>
                            <label className="field">
                              Question
                              <Textarea
                                value={col.prompt || ""}
                                onChange={(e) => setColAt(index, { prompt: e.target.value })}
                                rows={2}
                                placeholder="What should local extract answer for each document?"
                                aria-label={`Question ${index + 1} prompt`}
                              />
                            </label>
                            <label className="field">
                              Format
                              <Select
                                value={col.type || "text"}
                                onValueChange={(value) => setColAt(index, { type: value })}
                              >
                                <SelectTrigger aria-label={`Question ${index + 1} format`}>
                                  <SelectValue />
                                </SelectTrigger>
                                <SelectContent>
                                  <SelectItem value="text">text</SelectItem>
                                  <SelectItem value="yes-no">yes-no</SelectItem>
                                  <SelectItem value="date">date</SelectItem>
                                  <SelectItem value="short-list">short list</SelectItem>
                                </SelectContent>
                              </Select>
                            </label>
                          </li>
                        ))}
                      </ul>
                    )}
                    <div className="row file-actions">
                      <Button type="button" variant="secondary" onClick={addColumn}>
                        Add question
                      </Button>
                      <Button
                        type="button"
                        disabled={!colsDirty || colsPending}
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
            </div>

            {/* Grid */}
            <div className="review-rows-panel" aria-label="Tabular review grid">
              {showDocEmpty || (gridDocs.length === 0 && !filesLoading) ? (
                <div className="empty-state" data-tr-state="grid-empty">
                  <p className="empty-title">
                    Pick a matter and documents to start a tabular review.
                  </p>
                </div>
              ) : cols.length === 0 ? (
                <div className="empty-state" data-tr-state="no-columns">
                  <p className="empty-title">Add question columns, then Fill table.</p>
                </div>
              ) : (
                <div className="review-table-wrap tabular-grid-wrap">
                  <table className="review-grid tabular-grid">
                    <thead>
                      <tr>
                        <th scope="col">Document</th>
                        {cols.map((col, i) => (
                          <th key={columnReactKey(col, i)} scope="col">
                            {columnLabel(col)}
                          </th>
                        ))}
                      </tr>
                    </thead>
                    <tbody>
                      {gridDocs.map((doc) => (
                        <tr key={doc.id}>
                          <td className="review-grid-source">
                            <span className="tabular-doc-chip">Matter · {doc.name}</span>
                          </td>
                          {cols.map((col, i) => {
                            const cell = cellView(doc.id, col);
                            const cite = verifiedCite(cell);
                            const isOpen = expandedKey === cell.key;
                            return (
                              <td
                                key={columnReactKey(col, i)}
                                className={`tabular-cell tabular-cell-${cell.status}`}
                                data-cell-status={cell.status}
                              >
                                {cell.status === "pending" ? (
                                  <span className="muted tabular-cell-pending">Pending</span>
                                ) : null}
                                {cell.status === "generating" ? (
                                  <span className="muted tabular-cell-generating">Filling…</span>
                                ) : null}
                                {cell.status === "error" ? (
                                  <div className="stack tabular-cell-error">
                                    <span className="danger">Couldn&apos;t fill — retry</span>
                                    <Button
                                      type="button"
                                      variant="secondary"
                                      className="text-btn"
                                      disabled={fillPending}
                                      onClick={() => void onRetryCell(cell)}
                                    >
                                      Retry
                                    </Button>
                                  </div>
                                ) : null}
                                {cell.status === "done" ? (
                                  <div className="stack tabular-cell-done">
                                    <button
                                      type="button"
                                      className="tabular-cell-answer"
                                      onClick={() =>
                                        setExpandedKey(isOpen ? null : cell.key)
                                      }
                                      aria-expanded={isOpen}
                                    >
                                      {shortAnswer(cell.answer) || "—"}
                                    </button>
                                    {cite ? (
                                      <button
                                        type="button"
                                        className="tabular-cite-chip"
                                        onClick={() =>
                                          setExpandedKey(isOpen ? null : cell.key)
                                        }
                                      >
                                        Quote · location
                                      </button>
                                    ) : null}
                                    {isOpen ? (
                                      <div className="tabular-cell-expand stack">
                                        <p className="tabular-expand-answer">{cell.answer}</p>
                                        {cite ? (
                                          <>
                                            <p className="muted">
                                              <strong>Quote:</strong> {cell.quote}
                                            </p>
                                            <p className="muted">
                                              <strong>Location:</strong> {cell.locator}
                                            </p>
                                          </>
                                        ) : (
                                          <p className="muted">No verified citation for this cell.</p>
                                        )}
                                        <span className="tabular-doc-chip">
                                          Matter · {cell.sourceLabel}
                                        </span>
                                        <Button
                                          type="button"
                                          variant="secondary"
                                          className="text-btn"
                                          disabled={fillPending}
                                          onClick={() => void onRetryCell(cell)}
                                        >
                                          Retry cell
                                        </Button>
                                      </div>
                                    ) : null}
                                  </div>
                                ) : null}
                              </td>
                            );
                          })}
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}
            </div>
          </>
        )}
      </div>
    </div>
  );
}

export function TabularReviewPane(props: { matters?: MatterRow[] | null }) {
  const [resetKey, setResetKey] = useState(0);
  return (
    <TabularErrorBoundary onRetry={() => setResetKey((k) => k + 1)}>
      <TabularReviewPaneInner key={resetKey} matters={props.matters} />
    </TabularErrorBoundary>
  );
}
