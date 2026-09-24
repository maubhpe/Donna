/** Hardcoded LA function params (CH4). Persist locally; Revert restores defaults. Not a composer chip. */

export const LA_FUNCTION_PARAMS_KEY = "donna.adminDebug.params";

export type PromptId = "cite_sources" | "search_vault" | "write_deliverable" | "read_matter_files";

export type PromptAction = { id: PromptId; label: string; prompt: string };

export type FillParams = {
  name: string;
  filename: string;
  format: string;
  fields: Record<string, string>;
};

export type LaFunctionParams = {
  prompts: Record<PromptId, { prompt: string }>;
  playbooks: { title: string };
  workflows: Record<string, never>;
  fill: FillParams;
  preview: { prefer_bytes: boolean };
};

export const DEFAULT_PROMPT_ACTIONS: PromptAction[] = [
  {
    id: "cite_sources",
    label: "Cite",
    prompt:
      "Attach quote locations (file and page or section) to the claims in the current matter context. Use only Matter Files; do not search the web or fetch outside pages.",
  },
  {
    id: "search_vault",
    label: "Libraries",
    prompt:
      "Search this matter's files for material relevant to the question below and return quote locations for citation. Use only Matter Files; do not search the web or fetch outside pages.\n\nQuestion: ",
  },
  {
    id: "read_matter_files",
    label: "Read/Show Matter Files",
    prompt:
      "List and read the documents in Matter Files for this matter, then summarize what is available for work. Use only Matter Files; do not search the web or fetch outside pages.",
  },
  {
    id: "write_deliverable",
    label: "Draft New Document",
    prompt:
      "Draft a matter deliverable. For notes, write markdown into Matter Outputs; for Word, Excel, PowerPoint, CSV, or filling a Library form template with client info, produce the Office file into Matter Outputs. Stay on this matter; do not search the web, fetch outside pages, or use external connectors.",
  },
];

export const LA_FUNCTION_DEFAULTS: LaFunctionParams = {
  prompts: {
    cite_sources: { prompt: DEFAULT_PROMPT_ACTIONS[0].prompt },
    search_vault: { prompt: DEFAULT_PROMPT_ACTIONS[1].prompt },
    write_deliverable: { prompt: DEFAULT_PROMPT_ACTIONS[3].prompt },
    read_matter_files: { prompt: DEFAULT_PROMPT_ACTIONS[2].prompt },
  },
  playbooks: { title: "" },
  workflows: {},
  fill: { name: "fill_pdf_form", filename: "", format: "pdf", fields: {} },
  preview: { prefer_bytes: true },
};

function isPromptId(id: string): id is PromptId {
  return id === "cite_sources" || id === "search_vault" || id === "write_deliverable" || id === "read_matter_files";
}

function asStringMap(raw: unknown): Record<string, string> {
  if (!raw || typeof raw !== "object" || Array.isArray(raw)) return {};
  const out: Record<string, string> = {};
  for (const [k, v] of Object.entries(raw as Record<string, unknown>)) {
    if (!k) continue;
    out[k] = v == null ? "" : String(v);
  }
  return out;
}

function mergeParams(partial: Partial<LaFunctionParams> | null | undefined): LaFunctionParams {
  const src = partial || {};
  const prompts = { ...LA_FUNCTION_DEFAULTS.prompts };
  if (src.prompts && typeof src.prompts === "object") {
    for (const [id, row] of Object.entries(src.prompts)) {
      if (!isPromptId(id) || !row || typeof row !== "object") continue;
      const prompt = String((row as { prompt?: unknown }).prompt ?? "").trim();
      if (prompt) prompts[id] = { prompt };
    }
  }
  const fillSrc = src.fill && typeof src.fill === "object" ? src.fill : {};
  const name = String((fillSrc as FillParams).name || "").trim() || LA_FUNCTION_DEFAULTS.fill.name;
  const fillName = name === "produce_office" ? "produce_office" : "fill_pdf_form";
  return {
    prompts,
    playbooks: {
      title: String(src.playbooks?.title ?? LA_FUNCTION_DEFAULTS.playbooks.title),
    },
    workflows: {},
    fill: {
      name: fillName,
      filename: String((fillSrc as FillParams).filename ?? ""),
      format: String((fillSrc as FillParams).format ?? LA_FUNCTION_DEFAULTS.fill.format) || "pdf",
      fields: asStringMap((fillSrc as FillParams).fields),
    },
    preview: {
      prefer_bytes: src.preview?.prefer_bytes !== false,
    },
  };
}

export function loadLaFunctionParams(): LaFunctionParams {
  if (typeof window === "undefined") return { ...LA_FUNCTION_DEFAULTS, prompts: { ...LA_FUNCTION_DEFAULTS.prompts } };
  try {
    const raw = window.localStorage.getItem(LA_FUNCTION_PARAMS_KEY);
    if (!raw) return mergeParams(null);
    return mergeParams(JSON.parse(raw) as Partial<LaFunctionParams>);
  } catch {
    return mergeParams(null);
  }
}

export function saveLaFunctionParams(next: LaFunctionParams): LaFunctionParams {
  const merged = mergeParams(next);
  if (typeof window !== "undefined") {
    try {
      window.localStorage.setItem(LA_FUNCTION_PARAMS_KEY, JSON.stringify(merged));
    } catch {
      /* quota / private mode */
    }
  }
  return merged;
}

export function revertLaFunctionParams(): LaFunctionParams {
  if (typeof window !== "undefined") {
    try {
      window.localStorage.removeItem(LA_FUNCTION_PARAMS_KEY);
    } catch {
      /* ignore */
    }
  }
  return mergeParams(null);
}

export function revertLaFunction(id: keyof LaFunctionParams): LaFunctionParams {
  const current = loadLaFunctionParams();
  const next = { ...current, [id]: LA_FUNCTION_DEFAULTS[id] };
  return saveLaFunctionParams(next as LaFunctionParams);
}

export function promptActions(): PromptAction[] {
  const params = loadLaFunctionParams();
  return DEFAULT_PROMPT_ACTIONS.map((action) => ({
    ...action,
    prompt: params.prompts[action.id]?.prompt || action.prompt,
  }));
}

/** Private/loopback origin only — never invent a public cloud URL. */
export function localApiOrigin(): string {
  const fallback = "http://127.0.0.1:3000";
  if (typeof window === "undefined") return fallback;
  try {
    const { protocol, hostname } = window.location;
    if (protocol !== "http:" && protocol !== "https:") return fallback;
    const host = hostname.replace(/^\[|\]$/g, "").toLowerCase();
    const loopback = host === "127.0.0.1" || host === "localhost" || host === "::1";
    const rfc1918 = /^10\.|^192\.168\.|^172\.(1[6-9]|2\d|3[0-1])\./.test(host);
    const dockerDns = !host.includes(".") && /^[a-z0-9]([a-z0-9-]*[a-z0-9])?$/.test(host);
    if (loopback || rfc1918 || dockerDns) return window.location.origin;
  } catch {
    /* ignore */
  }
  return fallback;
}

export function exampleCurl(method: string, path: string, body: unknown): string {
  const origin = localApiOrigin();
  const url = `${origin}${path.startsWith("/") ? path : `/${path}`}`;
  const lines = [
    `curl -sS -X ${method.toUpperCase()} '${url}' \\`,
    `  -H 'Content-Type: application/json' \\`,
    `  -H 'X-CSRF-Token: $DONNA_CSRF' \\`,
    `  --cookie 'donna_session=$DONNA_SESSION'`,
  ];
  if (body != null && method.toUpperCase() !== "GET" && method.toUpperCase() !== "HEAD") {
    const json = JSON.stringify(body, null, 2).replace(/'/g, "'\\''");
    lines[lines.length - 1] += " \\";
    lines.push(`  -d '${json}'`);
  }
  return lines.join("\n");
}
