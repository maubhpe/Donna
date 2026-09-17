"use client";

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

import React, { FormEvent, useCallback, useEffect, useMemo, useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import {
  Sheet,
  SheetContent,
  SheetDescription,
  SheetHeader,
  SheetTitle,
} from "@/components/ui/sheet";
import { api } from "./api";
import { queryKeys } from "./query";
import * as Icon from "./icons";
import type { MatterRow } from "./recents";
import { formatPlaceLabel } from "./file-meta";
import { loadCitationSpan, pinLabel, type CitationPin } from "./citations";

type ReviewColumn = {
  key: string;
  label?: string;
  name?: string;
  type?: string;
  prompt?: string;
  skill_id?: string;
  skill_slug?: string;
};

/** Cite pin on a review cell (API `pin`); dual Matter/Library fields on Compare. */
type ReviewCellPin = CitationPin & {
  href?: string;
  library_item_id?: string;
  verdict?: string | null;
  matter_quote?: string;
  library_quote?: string;
  matter_place?: string;
  library_place?: string;
};

type ReviewCellRow = {
  id: string;
  field_key: string;
  field_value?: string;
  locator?: string;
  file_id?: string | null;
  row_index?: number;
  row_kind?: "source" | "compare" | string;
  pin?: ReviewCellPin | null;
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

/** Same keys as Legal Assistant — empty = Library off (fail-closed). */
const LIBRARY_COLLECTION_KEYS = "donna.libraryCollectionKeys";
const LIBRARY_COLLECTION_KEY = "donna.libraryCollectionKey";
const LIBRARY_KEY_LEGACY = "donna.libraryRetrievalOn";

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

type SkillRow = {
  id: string;
  slug: string;
  name: string;
  description?: string;
  enabled?: boolean;
  closed?: boolean;
  builtin?: boolean;
  kind?: "system" | "user" | "firm" | string;
  scope?: "system" | "user" | "firm" | string;
};

type ActionOption = {
  id: string;
  label: string;
  group: "skill";
};

/** System Tools never appear on User column binds (runner may still invoke closed tools). */
function isSystemToolSkill(s: SkillRow): boolean {
  return Boolean(s.builtin) || s.kind === "system" || s.scope === "system";
}

function asSkillRows(value: unknown): SkillRow[] {
  return Array.isArray(value) ? (value as SkillRow[]) : [];
}

function asList<T>(value: unknown): T[] {
  return Array.isArray(value) ? (value as T[]) : [];
}

/** Stable empty list — never put a fresh `[]` in a useEffect dependency. */
const EMPTY_LIBRARY_FILES: LibraryFileRow[] = [];

function sameIdList(a: string[], b: string[]): boolean {
  return a.length === b.length && a.every((id, i) => id === b[i]);
}

const NO_CITE_VALUES = new Set(["", "—", "-", "not found", "no cite", "(no cite)"]);

function isNoCiteValue(value: string | undefined | null): boolean {
  const v = (value || "").trim().toLowerCase();
  return NO_CITE_VALUES.has(v) || v.startsWith("not found");
}

function isDualCitePin(pin: ReviewCellPin | null | undefined): boolean {
  if (!pin) return false;
  return (
    pin.matter_quote != null ||
    pin.library_quote != null ||
    Boolean((pin.matter_place || "").trim()) ||
    Boolean((pin.library_place || "").trim())
  );
}

/** Prefer API human locator when already labeled; else LA pinLabel. */
function reviewPlaceLabel(pin: ReviewCellPin): string {
  const loc = (pin.locator || "").trim();
  if (loc.includes("·") || /^compare\b/i.test(loc)) return loc;
  return pinLabel(pin, { debug: false });
}

/** Enabled firm/user Skills + plain instruction only — no System Tool names on User binds. */
function buildActionOptions(skills: SkillRow[] | unknown): ActionOption[] {
  const list = asSkillRows(skills);
  const instruction = list
    .filter((s) => s.enabled === true && !isSystemToolSkill(s))
    .map((s) => ({
      id: s.id,
      label: s.name || s.slug,
      group: "skill" as const,
    }));
  return instruction.sort((a, b) => a.label.localeCompare(b.label));
}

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

/** Load / detail failure with a reliable refetch path (not just clear). */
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
    <div className="empty-state" role="alert" data-rt-state="load-error">
      <p className="empty-title">Could not load</p>
      <p className="danger">{text}</p>
      <Button type="button" variant="secondary" disabled={pending} onClick={onRetry}>
        {pending ? "Retrying…" : "Try again"}
      </Button>
    </div>
  );
}


/** Radix Select throws if value is "" or not among SelectItem values. */
function safeSelectValue(value: string | null | undefined, allowed: Iterable<string>): string | undefined {
  const v = (value || "").trim();
  if (!v) return undefined;
  const set = allowed instanceof Set ? allowed : new Set(Array.from(allowed));
  return set.has(v) ? v : undefined;
}

function columnReactKey(col: ReviewColumn, index: number): string {
  const k = (col.key || "").trim();
  return k ? `${k}__${index}` : `col__${index}`;
}

class ReviewTablesErrorBoundary extends React.Component<
  { children: React.ReactNode; onRetry: () => void },
  { error: Error | null }
> {
  state: { error: Error | null } = { error: null };

  static getDerivedStateFromError(error: Error) {
    return { error };
  }

  componentDidCatch(error: Error) {
    console.error("[ReviewTables]", error);
  }

  render() {
    if (this.state.error) {
      return (
        <div className="empty-state" role="alert" data-rt-state="boundary-error">
          <p className="empty-title">Review Tables hit a display error</p>
          <p className="muted">
            Try again reloads this pane. If it keeps happening, switch matter or check the browser
            console for the stack.
          </p>
          <Button
            type="button"
            variant="secondary"
            onClick={() => {
              // Parent remounts children via reset key; clearing here alone was flaky when the
              // same throw path re-fired on the next paint.
              this.props.onRetry();
            }}
          >
            Try again
          </Button>
        </div>
      );
    }
    return this.props.children;
  }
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

/** Pivot flat field_key cells into grid rows by row_index (keeps per-cell pin). */
function pivotReviewRows(
  cells: ReviewCellRow[] | undefined,
  columns: ReviewColumn[],
): {
  rowIndex: number;
  locator: string;
  fileId: string;
  rowKind: string;
  values: Record<string, string>;
  pins: Record<string, ReviewCellPin | null>;
}[] {
  const map = new Map<
    number,
    {
      rowIndex: number;
      locator: string;
      fileId: string;
      rowKind: string;
      values: Record<string, string>;
      pins: Record<string, ReviewCellPin | null>;
    }
  >();
  for (const c of cells || []) {
    const idx = Number(c.row_index ?? 0);
    let row = map.get(idx);
    if (!row) {
      const kind =
        (c.row_kind || "").trim() ||
        ((c.locator || "").trim().toLowerCase().startsWith("compare") ? "compare" : "source");
      row = {
        rowIndex: idx,
        locator: c.locator || "",
        fileId: c.file_id || "",
        rowKind: kind,
        values: {},
        pins: {},
      };
      map.set(idx, row);
    }
    if (c.locator && !row.locator) row.locator = c.locator;
    if (c.file_id && !row.fileId) row.fileId = c.file_id;
    if (c.row_kind && !row.rowKind) row.rowKind = c.row_kind;
    const fk = (c.field_key || "").trim();
    if (fk) {
      row.values[fk] = c.field_value || "";
      const pin = c.pin && typeof c.pin === "object" ? (c.pin as ReviewCellPin) : null;
      // Fall back to row file/locator so filled cells still open after GET rebuild.
      row.pins[fk] = pin
        ? {
            ...pin,
            file_id: pin.file_id ?? c.file_id ?? (row.fileId || null),
            locator: (pin.locator || c.locator || row.locator || "").trim(),
            quote: pin.quote || pin.snippet || c.field_value || "",
            snippet: pin.snippet || pin.quote || c.field_value || "",
          }
        : {
            file_id: c.file_id || row.fileId || null,
            locator: c.locator || row.locator || "",
            quote: c.field_value || "",
            snippet: c.field_value || "",
          };
    }
  }
  const keys = columns.map((c) => (c.key || "").trim()).filter(Boolean);
  return Array.from(map.values())
    .sort((a, b) => a.rowIndex - b.rowIndex)
    .map((r) => {
      const values: Record<string, string> = {};
      const pins: Record<string, ReviewCellPin | null> = {};
      for (const k of keys) {
        values[k] = r.values[k] || "";
        pins[k] = r.pins[k] || null;
      }
      return { ...r, values, pins };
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

function ReviewTablesPaneInner({ matters: mattersProp }: { matters?: MatterRow[] | null }) {
  const matters = Array.isArray(mattersProp) ? mattersProp.filter((m) => m && m.id) : [];
  const queryClient = useQueryClient();
  const [matterId, setMatterId] = useState("");
  const [filter, setFilter] = useState("");
  const [selected, setSelected] = useState("");
  const [creating, setCreating] = useState(false);
  const [createName, setCreateName] = useState("Review");
  const [createPending, setCreatePending] = useState(false);
  const [createError, setCreateError] = useState("");
  const [runPending, setRunPending] = useState(false);
  const [runError, setRunError] = useState("");
  const [runNote, setRunNote] = useState("");
  const [citeOpen, setCiteOpen] = useState(false);
  const [citeLoading, setCiteLoading] = useState(false);
  const [citeDual, setCiteDual] = useState(false);
  const [citePreview, setCitePreview] = useState<{
    title: string;
    place: string;
    quote: string;
    matter?: { place: string; quote: string };
    library?: { place: string; quote: string };
  } | null>(null);
  const [exportPending, setExportPending] = useState(false);
  const [exportError, setExportError] = useState("");

  const [matterFileIds, setMatterFileIds] = useState<string[]>([]);
  const [libraryCompareByFile, setLibraryCompareByFile] = useState<Record<string, string>>({});

  const [editCols, setEditCols] = useState<ReviewColumn[]>([]);
  const [colsDirty, setColsDirty] = useState(false);
  const [colsPending, setColsPending] = useState(false);
  const [colsError, setColsError] = useState("");
  const [colsNote, setColsNote] = useState("");
  const [colsOpen, setColsOpen] = useState(false);

  useEffect(() => {
    const ids = new Set(matters.map((m) => m.id));
    if (matterId && !ids.has(matterId)) {
      setMatterId(matters[0]?.id || "");
      setSelected("");
      return;
    }
    if (!matterId && matters.length) setMatterId(matters[0].id);
  }, [matters, matterId]);

  const skillsQuery = useQuery({
    queryKey: queryKeys.skills.all,
    queryFn: async () => {
      const r = await api<{
        skills?: SkillRow[];
        system_skills?: SkillRow[];
        firm_skills?: SkillRow[];
        user_skills?: SkillRow[];
      }>("/skills");
      const merged = [
        ...asSkillRows(r.skills),
        ...asSkillRows(r.system_skills),
        ...asSkillRows(r.firm_skills),
        ...asSkillRows(r.user_skills),
      ];
      const byId = new Map<string, SkillRow>();
      for (const s of merged) {
        if (s?.id) byId.set(s.id, s);
      }
      return Array.from(byId.values());
    },
  });
  const skills = asSkillRows(skillsQuery.data);

  const tablesQuery = useQuery({
    queryKey: queryKeys.matters.reviewTables(matterId),
    queryFn: async () => {
      const r = await api<{ tables: ReviewTableRow[] }>(`/matters/${matterId}/review-tables`);
      return asList<ReviewTableRow>(r.tables);
    },
    enabled: Boolean(matterId),
  });
  const tables = matterId ? asList<ReviewTableRow>(tablesQuery.data) : [];
  // Stable empty state: do not flash "No review tables yet" while the first fetch is in flight
  // or while a matter switch has no cached list yet.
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
    const ids = new Set(asList<ReviewTableRow>(tablesQuery.data).map((t) => t.id).filter(Boolean));
    if (selected && !ids.has(selected)) setSelected("");
  }, [matterId, selected, tablesQuery.data, tablesQuery.isPending, tablesQuery.isFetching]);

  const filesQuery = useQuery({
    queryKey: queryKeys.matters.files(matterId),
    queryFn: async () => {
      const r = await api<{ files: MatterFile[] }>(`/matters/${matterId}/files`);
      return asList<MatterFile>(r.files);
    },
    enabled: Boolean(matterId),
  });
  const matterFiles = matterId ? asList<MatterFile>(filesQuery.data) : [];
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
      return asList<LibraryCollection>(r.collections);
    },
    enabled: laLibraryKeys.length > 0,
  });
  const libraryCollections = asList<LibraryCollection>(libraryCollectionsQuery.data);

  const libraryFilesQuery = useQuery({
    queryKey: ["review-tables", "la-library-files", laLibraryKeys.join("|")],
    queryFn: async () => {
      const cols = asList<LibraryCollection>(
        libraryCollections.length > 0
          ? libraryCollections
          : (
              await api<{ collections: LibraryCollection[] }>("/libraries/collections").catch(
                () => ({ collections: [] as LibraryCollection[] }),
              )
            ).collections,
      );
      const rows: LibraryFileRow[] = [];
      for (const key of laLibraryKeys) {
        const coll = cols.find((c) => c.key === key);
        let files: LibraryFileRow[] = [];
        try {
          const listed = await api<{ files?: LibraryFileRow[] }>(
            `/libraries/collections/${encodeURIComponent(key)}/files`,
          );
          files = asList<LibraryFileRow>(listed.files);
        } catch {
          const items = await api<{ items: LibraryFileRow[] }>(
            `/libraries/items?collection_key=${encodeURIComponent(key)}`,
          ).catch(() => ({ items: [] as LibraryFileRow[] }));
          files = asList<LibraryFileRow>(items.items);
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
  // FIX-RT-185: memoize so Library-off / empty keys never feed a fresh `[]` into effects.
  const libraryFiles = useMemo(() => {
    if (!laLibraryKeys.length) return EMPTY_LIBRARY_FILES;
    return asList<LibraryFileRow>(libraryFilesQuery.data);
  }, [laLibraryKeys, libraryFilesQuery.data]);

  useEffect(() => {
    if (!matterId) {
      setMatterFileIds((prev) => (prev.length === 0 ? prev : []));
      setLibraryCompareByFile((prev) => (Object.keys(prev).length === 0 ? prev : {}));
      return;
    }
    if (!filesQuery.data) return;
    const ids = filesQuery.data.map((f) => f.id);
    const idSet = new Set(ids);
    setMatterFileIds((prev) => {
      const next = prev.filter((id) => idSet.has(id));
      // Default: all Matter Files selected when nothing yet chosen for this matter.
      const resolved = next.length ? next : ids.slice();
      return sameIdList(prev, resolved) ? prev : resolved;
    });
    setLibraryCompareByFile((prev) => {
      const libIds = new Set(libraryFiles.map((f) => f.id));
      let changed = false;
      const next: Record<string, string> = {};
      for (const [mf, lib] of Object.entries(prev)) {
        if (!idSet.has(mf)) {
          changed = true;
          continue;
        }
        if (lib && !libIds.has(lib)) {
          changed = true;
          continue;
        }
        next[mf] = lib;
      }
      if (!changed && Object.keys(next).length === Object.keys(prev).length) return prev;
      return next;
    });
  }, [matterId, filesQuery.data, libraryFiles]);

  const detailQuery = useQuery({
    queryKey: queryKeys.reviewTables.detail(selected),
    queryFn: async () => {
      const r = await api<{ table: ReviewTableRow }>(`/review-tables/${selected}`);
      return r.table || null;
    },
    enabled: Boolean(selected),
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
    setRunError("");
    setRunNote("");
    setExportError("");
    setColsError("");
    setColsNote("");
    if (!selected) {
      setEditCols([]);
      setColsDirty(false);
      setColsOpen(false);
      return;
    }
    if (detailQuery.data) {
      setEditCols(tableColumns(detailQuery.data).map((col) => ({ ...col })));
      setColsDirty(false);
    } else if (detailQuery.isError) {
      setEditCols([]);
    }
  }, [selected, detailQuery.data, detailQuery.isError]);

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
  const gridRows = pivotReviewRows(detail?.rows, tableColumns(detail));

  const openCiteCell = useCallback(async (pin: ReviewCellPin | null | undefined, cellValue: string) => {
    if (!pin || isNoCiteValue(cellValue)) return;
    setCiteOpen(true);
    setCiteLoading(true);
    setCitePreview(null);

    if (isDualCitePin(pin)) {
      setCiteDual(true);
      const matterQuote = (pin.matter_quote || "").trim();
      const libraryQuote = (pin.library_quote || "").trim();
      const matterPlace = (pin.matter_place || "").trim() || reviewPlaceLabel(pin);
      const libraryPlace = (pin.library_place || "").trim() || "Library";
      // Prefer live Matter span when file_id is present; keep Library quote from pin.
      let matterBody = matterQuote;
      if (pin.file_id && matterQuote) {
        try {
          const span = await loadCitationSpan(pin, { debug: false });
          if ((span.text || "").trim()) matterBody = span.text.trim();
        } catch {
          /* keep pin quote */
        }
      }
      setCitePreview({
        title: "Compare",
        place: reviewPlaceLabel(pin),
        quote: matterBody || libraryQuote || cellValue,
        matter: {
          place: matterPlace,
          quote: matterBody || (matterQuote ? matterQuote : "(no cite)"),
        },
        library: {
          place: libraryPlace,
          quote: libraryQuote || "(no cite)",
        },
      });
      setCiteLoading(false);
      return;
    }

    setCiteDual(false);
    const place = reviewPlaceLabel(pin);
    setCitePreview({
      title: "Citation",
      place,
      quote: (pin.snippet || pin.quote || cellValue || "").trim(),
    });
    const span = await loadCitationSpan(pin, { debug: false });
    setCitePreview({
      title: "Citation",
      place: span.label || place,
      quote: (span.text || pin.snippet || pin.quote || cellValue || "").trim() || "No quote text available.",
    });
    setCiteLoading(false);
  }, []);

  const skillOptions = useMemo(() => buildActionOptions(skills), [skills]);

  const libraryPickOptions = useMemo(() => {
    return libraryFiles.map((f) => {
      const name = (f.filename || f.title || f.id).trim() || f.id;
      const coll = (f.collection_name || f.collection_key || "Library").trim();
      return { id: f.id, label: `${coll} · ${name}` };
    });
  }, [libraryFiles]);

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

  function toggleMatterFile(fileId: string, checked: boolean) {
    setMatterFileIds((prev) => {
      if (checked) return prev.includes(fileId) ? prev : [...prev, fileId];
      return prev.filter((id) => id !== fileId);
    });
    if (!checked) {
      setLibraryCompareByFile((prev) => {
        if (!(fileId in prev)) return prev;
        const next = { ...prev };
        delete next[fileId];
        return next;
      });
    }
  }

  function setLibraryCompare(matterFileId: string, libraryItemId: string) {
    setLibraryCompareByFile((prev) => {
      const next = { ...prev };
      if (!libraryItemId || libraryItemId === "__none__") {
        delete next[matterFileId];
      } else {
        next[matterFileId] = libraryItemId;
      }
      return next;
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

  async function onRun() {
    if (!selected) return;
    if (colsDirty) {
      setRunError("Save column changes before running");
      return;
    }
    if (matterFileIds.length === 0) {
      setRunError("Choose at least one Matter File");
      return;
    }
    setRunPending(true);
    setRunError("");
    setRunNote("");
    try {
      const compare: Record<string, string> = {};
      for (const fid of matterFileIds) {
        const lib = (libraryCompareByFile[fid] || "").trim();
        if (lib) compare[fid] = lib;
      }
      const body = {
        matter_file_ids: matterFileIds,
        library_compare_by_file: compare,
      };
      const r = await api<{
        rows?: unknown[];
        mode?: string;
        source_row_count?: number;
        compare_row_count?: number;
      }>(`/review-tables/${selected}/run`, {
        method: "POST",
        body: JSON.stringify(body),
      });
      const n = Array.isArray(r.rows) ? r.rows.length : 0;
      const sources = r.source_row_count ?? matterFileIds.length;
      const compares = r.compare_row_count ?? Object.keys(compare).length;
      setRunNote(
        `Review finished · ${sources} Matter File${sources === 1 ? "" : "s"}` +
          (compares ? ` · ${compares} Library compare${compares === 1 ? "" : "s"}` : "") +
          ` · ${n} cell${n === 1 ? "" : "s"} (local extract; citations beat vibe)`,
      );
      await invalidateReviewLists();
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
      setRunNote((prev) =>
        prev && prev.includes("Matter Outputs")
          ? prev
          : `${prev ? `${prev} · ` : ""}Workbook also saved to Matter Outputs`,
      );
    } catch (err) {
      setExportError(err instanceof Error ? err.message : "export failed");
    } finally {
      setExportPending(false);
    }
  }

  if (matters.length === 0) {
    return (
      <div className="empty-state" data-rt-state="no-matters">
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
          <Select
            value={safeSelectValue(matterId, matters.map((m) => m.id))}
            onValueChange={(value) => {
              setMatterId(value);
              setSelected("");
              setCreating(false);
            }}
          >
            <SelectTrigger aria-label="Matter for review tables">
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
        {error ? (
          <LoadErr
            text={error}
            pending={listRetrying}
            onRetry={() => {
              void tablesQuery.refetch();
            }}
          />
        ) : loading ? (
          <p className="muted" data-rt-state="list-loading">
            Loading
          </p>
        ) : tables.length === 0 ? (
          <div className="empty-state" data-rt-state="list-empty">
            <p className="empty-title">No review tables yet</p>
            <Button type="button" onClick={() => setCreating(true)}>
              Create your first table
            </Button>
          </div>
        ) : visible.length === 0 ? (
          <div className="empty-state" data-rt-state="list-filtered-empty">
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
            <Button variant="secondary" className="text-btn" type="button" onClick={() => setCreating(false)}>
              ← Back
            </Button>
            <p className="matter-card-title">New review table</p>
            <p className="muted">
              Starts with columns for key facts and risks. After create, pick Matter Files, optional
              Library compares, and Skills (or plain instructions) per column.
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
            Select a review to choose Matter Files, optional Library compares, edit columns, and
            run — or create a new one.
          </p>
        ) : detailLoading ? (
          <p className="muted" data-rt-state="detail-loading">
            Loading detail…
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
          <div className="empty-state" data-rt-state="detail-missing">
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
                    disabled={runPending || matterFileIds.length === 0 || matterFiles.length === 0}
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
                  <div className="empty-state" data-rt-state="rows-empty">
                    <p className="empty-title">No rows yet</p>
                    <p className="muted">
                      Choose Matter Files, optionally pick one Library document per file to Compare,
                      save columns, then Run. Extraction is local and citation-backed — not a
                      free-form vibe answer. Export anytime writes to Matter Outputs.
                    </p>
                  </div>
                ) : (
                  <div className="review-table-wrap">
                    <table className="review-grid">
                      <thead>
                        <tr>
                          <th scope="col">Source</th>
                          {tableColumns(detail).map((col, i) => (
                            <th key={columnReactKey(col, i)} scope="col">
                              {columnLabel(col)}
                            </th>
                          ))}
                        </tr>
                      </thead>
                      <tbody>
                        {gridRows.map((row) => {
                          const isCompare = row.rowKind === "compare";
                          const sourceLabel =
                            row.locator?.trim() ||
                            formatPlaceLabel(undefined, undefined) ||
                            `Row ${row.rowIndex + 1}`;
                          return (
                            <tr
                              key={row.rowIndex}
                              className={isCompare ? "review-grid-compare" : "review-grid-source-row"}
                              data-row-kind={isCompare ? "compare" : "source"}
                            >
                              <td className="review-grid-source" title={sourceLabel}>
                                {isCompare ? (
                                  <>
                                    <Badge variant="outline">Compare</Badge>{" "}
                                    {sourceLabel.replace(/^Compare ·\s*/i, "")}
                                  </>
                                ) : (
                                  sourceLabel
                                )}
                              </td>
                              {tableColumns(detail).map((col, i) => {
                                const raw = (col.key && row.values[col.key]) || "";
                                const empty = isNoCiteValue(raw);
                                const pin = (col.key && row.pins[col.key]) || null;
                                const canCite = !empty && Boolean(pin);
                                return (
                                  <td
                                    key={columnReactKey(col, i)}
                                    className={
                                      empty
                                        ? "review-no-cite"
                                        : canCite
                                          ? "review-cite-cell"
                                          : undefined
                                    }
                                    data-cite={empty ? "none" : "ok"}
                                    role={canCite ? "button" : undefined}
                                    tabIndex={canCite ? 0 : undefined}
                                    title={canCite ? "Open quote and place" : undefined}
                                    onClick={
                                      canCite
                                        ? () => {
                                            void openCiteCell(pin, raw);
                                          }
                                        : undefined
                                    }
                                    onKeyDown={
                                      canCite
                                        ? (e) => {
                                            if (e.key === "Enter" || e.key === " ") {
                                              e.preventDefault();
                                              void openCiteCell(pin, raw);
                                            }
                                          }
                                        : undefined
                                    }
                                  >
                                    {empty ? (
                                      <span className="review-no-cite-label">no cite</span>
                                    ) : (
                                      raw
                                    )}
                                  </td>
                                );
                              })}
                            </tr>
                          );
                        })}
                      </tbody>
                    </table>
                  </div>
                )}
              </div>
            </div>

            <h2 className="workflows-section-title">Matter Files</h2>
            {filesLoading ? (
              <p className="muted">Loading files…</p>
            ) : matterFiles.length === 0 ? (
              <div className="empty-state">
                <p className="empty-title">No Matter Files yet</p>
                <p className="muted">
                  Upload documents to this Matter, then select them here to run the review.
                </p>
              </div>
            ) : (
              <div className="stack review-file-picker">
                <p className="muted review-file-hint">
                  Each selected Matter File becomes one source row. Optionally pick ≤1 Library
                  document per file for a Compare row (agree / challenge / negate with quotes on
                  both sides). Library is a check only — not equal-weight enrich.
                </p>
                <ul className="plain-list review-file-list">
                  {matterFiles.map((f) => {
                    if (!f.id) return null;
                    const checked = matterFileIds.includes(f.id);
                    const libVal = libraryCompareByFile[f.id] || "__none__";
                    const libAllowed = new Set([
                      "__none__",
                      ...libraryPickOptions.map((o) => o.id).filter(Boolean),
                    ]);
                    return (
                      <li key={f.id} className="stack review-matter-file-card">
                        <label className="row review-check">
                          <input
                            type="checkbox"
                            checked={checked}
                            onChange={(e) => toggleMatterFile(f.id, e.target.checked)}
                            aria-label={`Include Matter File ${f.filename || f.id}`}
                          />
                          <span>{f.filename || f.id}</span>
                        </label>
                        {checked ? (
                          <label className="field review-library-compare">
                            Library compare{" "}
                            <span className="matter-card-meta">(optional, ≤1)</span>
                            <Select
                              value={safeSelectValue(libVal, libAllowed) || "__none__"}
                              onValueChange={(value) => setLibraryCompare(f.id, value)}
                              disabled={libraryPickOptions.length === 0}
                            >
                              <SelectTrigger aria-label={`Library compare for ${f.filename || f.id}`}>
                                <SelectValue
                                  placeholder={
                                    laLibraryKeys.length === 0
                                      ? "Enable a Library on Legal Assistant"
                                      : "None"
                                  }
                                />
                              </SelectTrigger>
                              <SelectContent>
                                <SelectItem value="__none__">None</SelectItem>
                                {libraryPickOptions.map((opt) =>
                                  opt.id ? (
                                    <SelectItem key={opt.id} value={opt.id}>
                                      {opt.label}
                                    </SelectItem>
                                  ) : null,
                                )}
                              </SelectContent>
                            </Select>
                          </label>
                        ) : null}
                      </li>
                    );
                  })}
                </ul>
                {laLibraryKeys.length === 0 ? (
                  <p className="muted review-file-hint">
                    Enable a Library on the Legal Assistant to offer Library compares here.
                  </p>
                ) : null}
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
                            <Button
                              variant="secondary"
                              className="text-btn"
                              type="button"
                              onClick={() => removeColumn(index)}
                              aria-label={`Delete column ${columnLabel(col)}`}
                            >
                              Delete
                            </Button>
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
                              placeholder="What should local extract answer for each Matter File?"
                              aria-label={`Column ${index + 1} instruction`}
                            />
                          </label>
                          <label className="field">
                            Skill
                            <Select
                              value={(() => {
                                const sid = (col.skill_id || "").trim();
                                if (!sid) return "__none__";
                                const known = new Set(skillOptions.map((o) => o.id).filter(Boolean));
                                return known.has(sid) ? sid : "__none__";
                              })()}
                              onValueChange={(value) =>
                                setColAt(index, { skill_id: value === "__none__" ? "" : value })
                              }
                            >
                              <SelectTrigger aria-label={`Column ${index + 1} skill`}>
                                <SelectValue placeholder="None — instruction only" />
                              </SelectTrigger>
                              <SelectContent>
                                <SelectItem value="__none__">None — instruction only</SelectItem>
                                {skillOptions.length === 0 ? (
                                  <SelectItem value="__empty__" disabled>
                                    No enabled Skills
                                  </SelectItem>
                                ) : null}
                                {skillOptions.map((opt) =>
                                  opt.id ? (
                                    <SelectItem key={opt.id} value={opt.id}>
                                      {opt.label}
                                    </SelectItem>
                                  ) : null,
                                )}
                              </SelectContent>
                            </Select>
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

      <Sheet
        open={citeOpen}
        onOpenChange={(next) => {
          setCiteOpen(next);
          if (!next) {
            setCitePreview(null);
            setCiteLoading(false);
            setCiteDual(false);
          }
        }}
      >
        <SheetContent side="right" className="cite-sheet" aria-describedby={undefined}>
          <SheetHeader>
            <SheetTitle>
              {citeDual ? "Compare" : citePreview?.place || citePreview?.title || "Citation"}
            </SheetTitle>
            <SheetDescription>
              {citeDual ? "Quotes and places from Matter and Library" : "Quote and place"}
            </SheetDescription>
          </SheetHeader>
          {citeLoading ? <p className="muted">Loading quote…</p> : null}
          {!citeLoading && citeDual && citePreview ? (
            <div className="stack cite-sheet-dual">
              <section className="cite-sheet-side" aria-label="Matter">
                <h3 className="cite-sheet-side-title">Matter</h3>
                <p className="cite-sheet-place muted">
                  <span className="cite-sheet-k">Place</span> {citePreview.matter?.place || "—"}
                </p>
                <p className="cite-sheet-k">Quote</p>
                <pre className="cite-sheet-body">{citePreview.matter?.quote || "No quote text available."}</pre>
              </section>
              <section className="cite-sheet-side" aria-label="Library">
                <h3 className="cite-sheet-side-title">Library</h3>
                <p className="cite-sheet-place muted">
                  <span className="cite-sheet-k">Place</span> {citePreview.library?.place || "—"}
                </p>
                <p className="cite-sheet-k">Quote</p>
                <pre className="cite-sheet-body">{citePreview.library?.quote || "No quote text available."}</pre>
              </section>
            </div>
          ) : null}
          {!citeLoading && !citeDual && citePreview ? (
            <>
              <p className="cite-sheet-place muted">
                <span className="cite-sheet-k">Place</span> {citePreview.place || "—"}
              </p>
              <p className="cite-sheet-k">Quote</p>
              {citePreview.quote ? (
                <pre className="cite-sheet-body">{citePreview.quote}</pre>
              ) : (
                <p className="muted">No quote text available.</p>
              )}
            </>
          ) : null}
        </SheetContent>
      </Sheet>
    </div>
  );
}


export function ReviewTablesPane(props: { matters?: MatterRow[] | null }) {
  const queryClient = useQueryClient();
  const [resetKey, setResetKey] = useState(0);

  const onBoundaryRetry = () => {
    // Invalidate list + detail so remount does not immediately re-throw on stale bad payloads.
    void queryClient.invalidateQueries({ queryKey: ["matters"] });
    void queryClient.invalidateQueries({ queryKey: ["review-tables"] });
    setResetKey((k) => k + 1);
  };

  return (
    <ReviewTablesErrorBoundary key={resetKey} onRetry={onBoundaryRetry}>
      <ReviewTablesPaneInner {...props} />
    </ReviewTablesErrorBoundary>
  );
}
