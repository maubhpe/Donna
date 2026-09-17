"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import { usePathname, useRouter, useSearchParams } from "next/navigation";
import {
  Sheet,
  SheetContent,
  SheetDescription,
  SheetHeader,
  SheetTitle,
} from "@/components/ui/sheet";
import { api } from "./api";
import type { CitationPin } from "./stream";
import { formatPlaceLabel } from "./file-meta";

export type { CitationPin };

export function pinLabel(c: CitationPin, opts?: { debug?: boolean }): string {
  // User-facing quote location: filename + human place (Debug Off hides System ids).
  return formatPlaceLabel(c.filename, c.locator, opts);
}

function chipLabel(c: CitationPin, index: number): string {
  const name = (c.filename || "Matter file").trim();
  const short = name.length > 28 ? `${name.slice(0, 25)}…` : name;
  return `[${index + 1}] ${short}`;
}

function normCite(s: string): string {
  return s.toLowerCase().replace(/\s+/g, " ").trim();
}

/** Stable deep-link key for a pin (chunk preferred, then file+span). */
export function citeKey(c: CitationPin, index = 0): string {
  if (c.chunk_id) return String(c.chunk_id);
  if (c.file_id && c.start != null && c.end != null) return `${c.file_id}:${c.start}:${c.end}`;
  if (c.file_id) return String(c.file_id);
  return `i${index}`;
}

function tokenOverlap(body: string, quote: string): boolean {
  const words = quote.split(" ").filter((w) => w.length >= 5);
  if (words.length < 2) return false;
  let hits = 0;
  for (const w of words.slice(0, 12)) {
    if (body.includes(w)) hits += 1;
  }
  return hits >= 2;
}

/**
 * Prefer pins that clearly relate to the assistant text; if none correlate
 * (paraphrase / soft cite), fall back to usable pins so chips still appear.
 */
export function correlatedCitations(content: string, citations: CitationPin[] | undefined): CitationPin[] {
  if (!citations?.length) return [];
  const body = normCite(content);
  const usable = citations.filter((c) => c && (c.file_id || c.snippet || c.quote));
  if (!usable.length) return [];
  if (!body) return usable.slice(0, 6);

  const correlated = usable.filter((c) => {
    const quote = normCite(c.snippet || c.quote || "");
    if (quote.length >= 12) {
      const head = quote.slice(0, Math.min(72, quote.length));
      if (body.includes(head)) return true;
      if (quote.length > 40 && body.includes(quote.slice(8, 48))) return true;
      if (tokenOverlap(body, quote)) return true;
    }
    const name = (c.filename || "").trim().toLowerCase();
    if (name.length >= 3 && body.includes(name)) return true;
    return false;
  });
  return (correlated.length ? correlated : usable).slice(0, 6);
}

export async function loadCitationSpan(
  pin: CitationPin,
  opts?: { debug?: boolean },
): Promise<{ label: string; text: string }> {
  if (!pin.file_id) {
    return {
      label: pinLabel(pin, opts),
      text: pin.snippet || pin.quote || "No source file for this quote.",
    };
  }
  const qs = new URLSearchParams();
  if (pin.chunk_id) qs.set("chunk_id", pin.chunk_id);
  if (pin.ordinal != null) qs.set("ordinal", String(pin.ordinal));
  if (pin.locator) qs.set("locator", pin.locator);
  if (pin.start != null) qs.set("start", String(pin.start));
  if (pin.end != null) qs.set("end", String(pin.end));
  try {
    const r = await api<{
      filename?: string;
      locator?: string;
      span?: string;
      text?: string;
      start?: number | null;
      end?: number | null;
    }>(`/files/${pin.file_id}/span?${qs.toString()}`);
    const body = (r.span || r.text || pin.snippet || pin.quote || "").trim();
    return {
      label: formatPlaceLabel(r.filename || pin.filename, r.locator || pin.locator, opts),
      text: body || "No quote text available.",
    };
  } catch (err) {
    return {
      label: pinLabel(pin, opts),
      text: err instanceof Error ? err.message : "Could not load quote location",
    };
  }
}

/**
 * Compact citation chips. Click opens a right Sheet with the quote location.
 * Deep-link: ?cite=<chunk|file:start:end|file> opens the matching chip.
 * Mike IA feel only — no AGPL / Mike OSS source.
 */
export function CitationChips({
  content,
  citations,
  debugOn = false,
}: {
  content: string;
  citations?: CitationPin[];
  /** LA Debug On keeps System ids in place copy; Off is human file + place only. */
  debugOn?: boolean;
}) {
  const cites = correlatedCitations(content, citations);
  const router = useRouter();
  const pathname = usePathname();
  const searchParams = useSearchParams();
  const [open, setOpen] = useState(false);
  const [loading, setLoading] = useState(false);
  const [preview, setPreview] = useState<{ label: string; text: string; snippet?: string } | null>(null);
  const [activeKey, setActiveKey] = useState<string | null>(null);
  const openedFromUrl = useRef<string | null>(null);
  const placeOpts = { debug: Boolean(debugOn) };

  const setCiteParam = useCallback(
    (key: string | null) => {
      const params = new URLSearchParams(searchParams?.toString() || "");
      if (key) params.set("cite", key);
      else params.delete("cite");
      const q = params.toString();
      router.replace(q ? `${pathname}?${q}` : pathname, { scroll: false });
    },
    [pathname, router, searchParams],
  );

  const openPin = useCallback(
    async (pin: CitationPin, index: number, syncUrl = true) => {
      const key = citeKey(pin, index);
      setActiveKey(key);
      setOpen(true);
      setLoading(true);
      setPreview({
        label: pinLabel(pin, placeOpts),
        text: "",
        snippet: pin.snippet || pin.quote || undefined,
      });
      if (syncUrl) setCiteParam(key);
      const span = await loadCitationSpan(pin, placeOpts);
      setPreview({ ...span, snippet: pin.snippet || pin.quote || undefined });
      setLoading(false);
    },
    [setCiteParam, debugOn],
  );

  const citeIds = cites.map((c, i) => citeKey(c, i)).join("|");
  const wantedCite = searchParams?.get("cite") || "";

  // Deep-link: open matching chip when ?cite= is present.
  useEffect(() => {
    if (!wantedCite || !citeIds) {
      openedFromUrl.current = null;
      return;
    }
    if (openedFromUrl.current === wantedCite) return;
    const list = citeIds.split("|");
    const idx = list.indexOf(wantedCite);
    if (idx < 0) return;
    const pin = cites[idx];
    if (!pin) return;
    openedFromUrl.current = wantedCite;
    void openPin(pin, idx, false);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [wantedCite, citeIds]);

  if (!cites.length) return null;

  function onOpenChange(next: boolean) {
    setOpen(next);
    if (!next) {
      setActiveKey(null);
      openedFromUrl.current = null;
      setCiteParam(null);
    }
  }

  return (
    <>
      <div className="chat-cites" aria-label="Citations">
        {cites.map((c, i) => {
          const key = citeKey(c, i);
          return (
            <button
              key={key}
              type="button"
              className="chat-cite-chip"
              title={c.snippet || c.quote || pinLabel(c, placeOpts)}
              data-cite={key}
              aria-current={activeKey === key ? "true" : undefined}
              onClick={() => void openPin(c, i)}
            >
              {chipLabel(c, i)}
            </button>
          );
        })}
      </div>
      <Sheet open={open} onOpenChange={onOpenChange}>
        <SheetContent side="right" className="cite-sheet" aria-describedby={undefined}>
          <SheetHeader>
            <SheetTitle>{preview?.label || "Citation"}</SheetTitle>
            <SheetDescription>Quote location from Matter Files</SheetDescription>
          </SheetHeader>
          {preview?.snippet ? (
            <p className="cite-sheet-snippet muted">{preview.snippet.slice(0, 320)}</p>
          ) : null}
          {loading ? <p className="muted">Loading quote…</p> : null}
          {!loading && preview?.text ? <pre className="cite-sheet-body">{preview.text}</pre> : null}
          {!loading && preview && !preview.text ? <p className="muted">No quote text available.</p> : null}
        </SheetContent>
      </Sheet>
    </>
  );
}
