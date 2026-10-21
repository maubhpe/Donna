/** Shared User-facing file type · size labels (no raw MIME / byte dumps). */

const MIME_TO_TYPE: Record<string, string> = {
  "application/pdf": "PDF",
  "application/msword": "DOC",
  "application/vnd.openxmlformats-officedocument.wordprocessingml.document": "DOCX",
  "application/vnd.ms-excel": "XLS",
  "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet": "XLSX",
  "application/vnd.ms-powerpoint": "PPT",
  "application/vnd.openxmlformats-officedocument.presentationml.presentation": "PPTX",
  "text/plain": "TXT",
  "text/markdown": "MD",
  "text/csv": "CSV",
  "text/html": "HTML",
  "application/json": "JSON",
  "application/rtf": "RTF",
  "application/zip": "ZIP",
  "image/png": "PNG",
  "image/jpeg": "JPG",
  "image/gif": "GIF",
  "image/webp": "WEBP",
  "application/octet-stream": "FILE",
};

function trimSize(n: number, unit: string): string {
  const rounded = n >= 10 ? Math.round(n) : Math.round(n * 10) / 10;
  const s = Number.isInteger(rounded) ? String(rounded) : rounded.toFixed(1);
  return `${s} ${unit}`;
}

/** Human size: `240 KB`, `1.5 MB`. Empty when unknown. */
export function formatBytes(n?: number | null): string {
  if (n == null || Number.isNaN(n) || n < 0) return "";
  if (n < 1024) return `${Math.round(n)} B`;
  if (n < 1024 * 1024) return trimSize(n / 1024, "KB");
  if (n < 1024 * 1024 * 1024) return trimSize(n / (1024 * 1024), "MB");
  return trimSize(n / (1024 * 1024 * 1024), "GB");
}

/** Short type label from MIME and/or filename extension (e.g. DOCX, PDF). */
export function humanFileType(filename?: string | null, mime?: string | null): string {
  const mimeKey = (mime || "").split(";")[0].trim().toLowerCase();
  if (mimeKey && MIME_TO_TYPE[mimeKey]) return MIME_TO_TYPE[mimeKey];
  if (mimeKey.startsWith("text/")) return "TXT";
  if (mimeKey.startsWith("image/")) return "IMAGE";
  const name = (filename || "").trim();
  const dot = name.lastIndexOf(".");
  if (dot >= 0 && dot < name.length - 1) {
    const ext = name.slice(dot + 1).replace(/[^a-z0-9]/gi, "").toUpperCase();
    if (ext && ext.length <= 5) return ext === "JPEG" ? "JPG" : ext;
  }
  return "";
}

/** `DOCX · 240 KB` (whichever parts exist). */
export function formatTypeSize(opts: {
  filename?: string | null;
  mime?: string | null;
  byte_size?: number | null;
}): string {
  const type = humanFileType(opts.filename, opts.mime);
  const size = formatBytes(opts.byte_size);
  if (type && size) return `${type} · ${size}`;
  return type || size || "";
}

/**
 * Human quote-location place (Page / Section / Slide / Library).
 * With debug Off, strip File/Library/Thread (and similar) System ids.
 */
function knownPlace(raw: string, debug: boolean): string | null {
  const lib = /^library:(.+)$/i.exec(raw);
  if (lib) {
    const id = lib[1].trim();
    return debug && id ? `Library · ${id}` : "Library";
  }
  const page = /^p\.?(\d+)$/i.exec(raw);
  if (page) return `Page ${page[1]}`;
  const slide = /^slide\.?(\d+)$/i.exec(raw);
  if (slide) return `Slide ${slide[1]}`;
  const section = /^c\.?(\d+)$/i.exec(raw);
  if (section) return `Section ${section[1]}`;
  return null;
}

export function humanPlace(
  locator?: string | null,
  opts?: { debug?: boolean },
): string {
  const raw = (locator || "").trim();
  if (!raw) return "";
  const debug = Boolean(opts?.debug);

  const known = knownPlace(raw, debug);
  if (known) return known;
  if (debug) return raw;

  // Scrub System-internal id dumps from free-form locators (Debug Off).
  const scrubbed = raw
    .replace(/\b(?:file|library|thread|chunk|convo|conversation|run)_?ids?\s*[=:]\s*\S+/gi, "")
    .replace(/\b(?:file|library|thread)\s*ids?\s*[=:]\s*\S+/gi, "")
    .replace(/\b[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}\b/gi, "")
    .replace(/\blib:[^\s·]+/gi, "Library")
    .replace(/\s*[·|]\s*/g, " · ")
    .replace(/(?:\s*·\s*)+/g, " · ")
    .replace(/^[·\s]+|[·\s]+$/g, "")
    .replace(/\s{2,}/g, " ")
    .trim();
  if (!scrubbed) return "";
  return knownPlace(scrubbed, false) || scrubbed;
}

/** Filename · human place (Debug Off hides System ids in the place part). */
export function formatPlaceLabel(
  filename?: string | null,
  locator?: string | null,
  opts?: { debug?: boolean },
): string {
  const name = (filename || "Matter file").trim() || "Matter file";
  const place = humanPlace(locator, opts);
  return place ? `${name} · ${place}` : name;
}
