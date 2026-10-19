import type { ArtifactChip } from "./stream";

/** One download chip for a Matter Output (shared by chat replies and workflow runs). */
export function normalizeArtifact(raw: ArtifactChip | null | undefined): ArtifactChip | null {
  if (!raw || typeof raw !== "object") return null;
  const id = String(raw.id || raw.output_id || "").trim();
  const filename = String(raw.filename || "").trim() || "download";
  let download = String(raw.download_url || raw.url || "").trim();
  if (!download && id) download = `/v1/outputs/${id}/download`;
  if (!download) return null;
  return {
    id,
    filename,
    mime: raw.mime || "",
    download_url: download,
    byte_size: raw.byte_size,
    format: raw.format,
  };
}
