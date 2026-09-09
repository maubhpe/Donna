import { csrfToken } from "./api";

export type ArtifactChip = {
  id?: string;
  output_id?: string;
  filename?: string;
  mime?: string;
  download_url?: string;
  url?: string;
  byte_size?: number;
  format?: string;
};

export type CitationPin = {
  file_id?: string | null;
  chunk_id?: string | null;
  filename?: string;
  locator?: string;
  ordinal?: number;
  start?: number | null;
  end?: number | null;
  snippet?: string;
  quote?: string;
  score?: number;
  source?: string;
};

export type ChatEvent = {
  type: string;
  text?: string;
  error?: string;
  conversation_id?: string;
  model?: string;
  run_id?: string;
  status?: string;
  citations?: CitationPin[];
  artifact?: ArtifactChip;
  artifacts?: ArtifactChip[];
  run?: { id?: string; status?: string };
  steps?: { id: string; worker_type?: string; label?: string; instruction?: string; status?: string; order?: number }[];
  plan?: {
    rationale?: string;
    workers?: string[];
    steps?: { id: string; worker_type?: string; label?: string; instruction?: string; status?: string; order?: number }[];
  };
};

export async function streamChat(
  matterId: string,
  body: Record<string, unknown>,
  onEvent: (ev: ChatEvent) => void,
): Promise<void> {
  const headers = new Headers();
  headers.set("Content-Type", "application/json");
  headers.set("X-CSRF-Token", csrfToken());
  // Send is the approval. Ignore caller run:false leftover from the old plan gate.
  const payload = { ...body, run: true };
  const res = await fetch(`/v1/matters/${matterId}/chat`, {
    method: "POST",
    credentials: "include",
    headers,
    body: JSON.stringify(payload),
  });
  if (!res.ok) {
    const text = await res.text();
    let detail = text;
    try {
      const data = JSON.parse(text) as { detail?: unknown };
      if (typeof data.detail === "string") detail = data.detail;
    } catch {
      /* raw */
    }
    throw new Error(detail || res.statusText);
  }
  if (!res.body) throw new Error("no stream");
  const reader = res.body.getReader();
  const dec = new TextDecoder();
  let buf = "";
  while (true) {
    const { value, done } = await reader.read();
    if (done) break;
    buf += dec.decode(value, { stream: true });
    const chunks = buf.split("\n\n");
    buf = chunks.pop() || "";
    for (const chunk of chunks) {
      const line = chunk.split("\n").find((l) => l.startsWith("data: "));
      if (!line) continue;
      onEvent(JSON.parse(line.slice(6)) as ChatEvent);
    }
  }
}
