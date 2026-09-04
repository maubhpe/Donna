"use client";

import { api } from "../api";
import { pinLabel, type CitationPin } from "./types";

export type PinPreview = { label: string; text: string; fileId?: string; locator?: string; quote?: string };

/** Load vault span for a citation pin (best-effort page/locator). */
export async function openCitationPin(
  pin: CitationPin,
  setPreview: (v: PinPreview | null) => void,
): Promise<PinPreview> {
  if (!pin.file_id) {
    const preview: PinPreview = {
      label: pinLabel(pin),
      text: pin.snippet || pin.quote || "No vault file on this pin.",
      quote: pin.quote || pin.snippet || undefined,
    };
    setPreview(preview);
    return preview;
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
    const preview: PinPreview = {
      label: `${r.filename || pin.filename || "vault"}${r.locator ? ` · ${r.locator}` : ""}`,
      text: body || "No Postgres chunk text for this pin.",
      fileId: pin.file_id,
      locator: r.locator || pin.locator || undefined,
      quote: pin.quote || pin.snippet || body || undefined,
    };
    setPreview(preview);
    return preview;
  } catch (err) {
    const preview: PinPreview = {
      label: pinLabel(pin),
      text: err instanceof Error ? err.message : "Could not load citation span",
      fileId: pin.file_id || undefined,
      locator: pin.locator || undefined,
      quote: pin.quote || pin.snippet || undefined,
    };
    setPreview(preview);
    return preview;
  }
}

export function CitationDrawer({
  preview,
  onClose,
  onOpenInDocs,
}: {
  preview: PinPreview | null;
  onClose: () => void;
  onOpenInDocs?: (preview: PinPreview) => void;
}) {
  if (!preview) return null;
  return (
    <div className="chat-pin-preview citation-drawer" role="region" aria-label="Citation preview">
      <div className="chat-pin-preview-head">
        <strong>{preview.label}</strong>
        <div className="row" style={{ gap: "0.5rem" }}>
          {onOpenInDocs && preview.fileId ? (
            <button type="button" className="text-btn" onClick={() => onOpenInDocs(preview)}>
              Open in Docs
            </button>
          ) : null}
          <button type="button" className="text-btn" onClick={onClose}>
            Close
          </button>
        </div>
      </div>
      <pre className="chat-pin-preview-body">{preview.text}</pre>
    </div>
  );
}

export function CitationPins({
  citations,
  messageId,
  onOpen,
}: {
  citations: CitationPin[];
  messageId: string;
  onOpen: (pin: CitationPin) => void;
}) {
  const pins = citations.filter((c) => c.file_id || c.snippet || c.quote);
  if (!pins.length) return null;
  return (
    <div className="chat-cites" aria-label="Citations">
      {pins.map((c, i) => (
        <button
          key={`${messageId}-cite-${c.chunk_id || c.file_id || i}`}
          type="button"
          className="chat-cite-pin"
          title={c.snippet || c.quote || pinLabel(c)}
          onClick={() => onOpen(c)}
        >
          <span className="chat-cite-label">{pinLabel(c)}</span>
          {c.snippet || c.quote ? (
            <span className="chat-cite-snippet muted">{(c.snippet || c.quote || "").slice(0, 160)}</span>
          ) : null}
        </button>
      ))}
    </div>
  );
}
