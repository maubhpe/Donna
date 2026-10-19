"use client";

import { csrfToken } from "./api";
import { normalizeArtifact } from "./artifacts";
import type { ArtifactChip } from "./stream";

export async function downloadArtifact(art: ArtifactChip) {
  const href = art.download_url || art.url;
  if (!href) throw new Error("missing download url");
  const res = await fetch(href, { credentials: "include", headers: { "X-CSRF-Token": csrfToken() } });
  const buf = await res.arrayBuffer();
  if (!res.ok) {
    const text = new TextDecoder().decode(buf);
    let detail = res.statusText || "download failed";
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
  const filename = m?.[1] || art.filename || "download";
  const blob = new Blob([buf], { type: art.mime || "application/octet-stream" });
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = filename;
  document.body.appendChild(a);
  a.click();
  a.remove();
  URL.revokeObjectURL(url);
}

/** Download chips for Matter Outputs (chat replies and workflow runs). */
export function DownloadChips({ artifacts }: { artifacts?: ArtifactChip[] }) {
  const chips = (artifacts || []).map(normalizeArtifact).filter(Boolean) as ArtifactChip[];
  if (!chips.length) return null;
  return (
    <div className="chat-downloads" aria-label="Downloads">
      {chips.map((art, i) => (
        <button
          key={`${art.id || art.download_url || art.filename}-${i}`}
          type="button"
          className="chat-download-chip"
          title={`Download ${art.filename}`}
          onClick={() => {
            void downloadArtifact(art).catch((err) => {
              console.error(err);
            });
          }}
        >
          {art.filename}
        </button>
      ))}
    </div>
  );
}
