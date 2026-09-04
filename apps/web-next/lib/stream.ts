import { csrfToken } from "./api";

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

export type PlanStepEvent = {
  id: string;
  worker_type?: string;
  label?: string;
  instruction?: string;
  status?: string;
  order?: number;
  tools?: string[];
  detail?: string;
};

export type ChatEvent = {
  type: string;
  text?: string;
  error?: string;
  message?: string;
  conversation_id?: string;
  model?: string;
  run_id?: string;
  status?: string;
  tool?: string;
  ok?: boolean;
  hits?: number;
  step_id?: string;
  worker_type?: string;
  label?: string;
  summary?: string;
  args?: Record<string, unknown>;
  pin?: CitationPin;
  filename?: string;
  media_type?: string;
  id?: string;
  citations?: CitationPin[];
  run?: { id?: string; status?: string };
  steps?: PlanStepEvent[];
  plan?: {
    rationale?: string;
    workers?: string[];
    steps?: PlanStepEvent[];
  };
  conflict?: {
    worker_type?: string;
    reason?: string;
    candidates?: { step_id?: string; summary?: string; text?: string }[];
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
  const res = await fetch(`/v1/matters/${matterId}/chat`, {
    method: "POST",
    credentials: "include",
    headers,
    body: JSON.stringify(body),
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
