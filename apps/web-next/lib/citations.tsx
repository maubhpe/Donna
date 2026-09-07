"use client";

import { useState } from "react";
import {
  Sheet,
  SheetContent,
  SheetDescription,
  SheetHeader,
  SheetTitle,
} from "@/components/ui/sheet";
import { api } from "./api";
import type { CitationPin } from "./stream";

export type { CitationPin };

export function pinLabel(c: CitationPin): string {
  const name = (c.filename || "vault").trim();
  const loc = (c.locator || "").trim();
  const span =
    c.start != null && c.end != null ? ` [${c.start}:${c.end}]` : c.ordinal != null ? ` · chunk ${c.ordinal}` : "";
  return `${name}${loc ? ` ${loc}` : ""}${span}`.trim();
}

function chipLabel(c: CitationPin, index: number): string {
  const name = (c.filename || "vault").trim();
  const short = name.length > 28 ? `${name.slice(0, 25)}…` : name;
  return `[${index + 1}] ${short}`;
}

function normCite(s: string): string {
  return s.toLowerCase().replace(/\s+/g, " ").trim();
}

/** Keep cite chips that clearly relate to the assistant text; drop uncorrelated noise. */
export function correlatedCitations(content: string, citations: CitationPin[] | undefined): CitationPin[] {
  if (!citations?.length) return [];
  const body = normCite(content);
  const usable = citations.filter((c) => c && (c.file_id || c.snippet || c.quote));
  if (!body) return [];
  const correlated = usable.filter((c) => {
    const quote = normCite(c.snippet || c.quote || "");
    if (quote.length >= 12) {
      const head = quote.slice(0, Math.min(72, quote.length));
      if (body.includes(head)) return true;
      if (quote.length > 40 && body.includes(quote.slice(8, 48))) return true;
    }
    const name = (c.filename || "").trim().toLowerCase();
    if (name.length >= 3 && body.includes(name)) return true;
    return false;
  });
  return correlated.slice(0, 6);
}

async function loadCitationSpan(pin: CitationPin): Promise<{ label: string; text: string }> {
  if (!pin.file_id) {
    return { label: pinLabel(pin), text: pin.snippet || pin.quote || "No vault file on this pin." };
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
      label: `${r.filename || pin.filename || "vault"}${r.locator ? ` · ${r.locator}` : ""}`,
      text: body || "No Postgres chunk text for this pin.",
    };
  } catch (err) {
    return {
      label: pinLabel(pin),
      text: err instanceof Error ? err.message : "Could not load citation span",
    };
  }
}

/**
 * Compact citation chips. Click opens a right Sheet with the vault source span.
 * Mike IA feel only — no AGPL / Mike OSS source.
 */
export function CitationChips({
  content,
  citations,
}: {
  content: string;
  citations?: CitationPin[];
}) {
  const cites = correlatedCitations(content, citations);
  const [open, setOpen] = useState(false);
  const [loading, setLoading] = useState(false);
  const [preview, setPreview] = useState<{ label: string; text: string; snippet?: string } | null>(null);

  if (!cites.length) return null;

  async function openPin(pin: CitationPin) {
    setOpen(true);
    setLoading(true);
    setPreview({
      label: pinLabel(pin),
      text: "",
      snippet: pin.snippet || pin.quote || undefined,
    });
    const span = await loadCitationSpan(pin);
    setPreview({ ...span, snippet: pin.snippet || pin.quote || undefined });
    setLoading(false);
  }

  return (
    <>
      <div className="chat-cites" aria-label="Citations">
        {cites.map((c, i) => {
          const citeKey = `cite-${c.chunk_id || c.file_id || i}`;
          return (
            <button
              key={citeKey}
              type="button"
              className="chat-cite-chip"
              title={c.snippet || c.quote || pinLabel(c)}
              onClick={() => void openPin(c)}
            >
              {chipLabel(c, i)}
            </button>
          );
        })}
      </div>
      <Sheet open={open} onOpenChange={setOpen}>
        <SheetContent side="right" className="cite-sheet" aria-describedby={undefined}>
          <SheetHeader>
            <SheetTitle>{preview?.label || "Citation"}</SheetTitle>
            <SheetDescription>Source span from the matter vault</SheetDescription>
          </SheetHeader>
          {preview?.snippet ? (
            <p className="cite-sheet-snippet muted">{preview.snippet.slice(0, 320)}</p>
          ) : null}
          {loading ? <p className="muted">Loading span…</p> : null}
          {!loading && preview?.text ? <pre className="cite-sheet-body">{preview.text}</pre> : null}
          {!loading && preview && !preview.text ? <p className="muted">No quote on this pin.</p> : null}
        </SheetContent>
      </Sheet>
    </>
  );
}
