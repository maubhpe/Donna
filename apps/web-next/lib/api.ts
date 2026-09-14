const API_PREFIX = "/v1";
const CSRF_COOKIE_NAMES = ["donna_session_csrf", "donna_csrf"];

export function csrfToken(): string {
  if (typeof document === "undefined") return "";
  const parts = document.cookie.split("; ");
  for (const name of CSRF_COOKIE_NAMES) {
    const prefix = `${name}=`;
    const hit = parts.find((c) => c.startsWith(prefix));
    if (hit) {
      return decodeURIComponent(hit.slice(prefix.length));
    }
  }
  return "";
}

function errorMessage(data: unknown, fallback: string): string {
  if (data && typeof data === "object" && "detail" in data) {
    const detail = (data as { detail: unknown }).detail;
    if (typeof detail === "string") return detail;
    if (detail != null) return JSON.stringify(detail);
  }
  return fallback;
}

export async function api<T = unknown>(path: string, init: RequestInit = {}): Promise<T> {
  const headers = new Headers(init.headers);
  const method = (init.method || "GET").toUpperCase();
  if (init.body && !(init.body instanceof FormData) && !headers.has("Content-Type")) {
    headers.set("Content-Type", "application/json");
  }
  if (method !== "GET" && method !== "HEAD" && method !== "OPTIONS") {
    headers.set("X-CSRF-Token", csrfToken());
  }
  const url = path.startsWith("/v1/") || path === "/v1" ? path : `${API_PREFIX}${path.startsWith("/") ? path : `/${path}`}`;
  const res = await fetch(url, { ...init, headers, credentials: "include" });
  const text = await res.text();
  let data: unknown = null;
  try {
    data = text ? JSON.parse(text) : null;
  } catch {
    data = { detail: text };
  }
  if (!res.ok) {
    throw new Error(errorMessage(data, res.statusText));
  }
  return data as T;
}

export type DonnaUser = {
  id: string;
  email: string;
  display_name: string;
  org_id?: string;
  roles?: string[];
};

/** Fetch binary vault/output bytes through the API (session cookies). */
export async function apiBytes(path: string, init: RequestInit = {}): Promise<{ data: ArrayBuffer; mime: string; filename: string }> {
  const headers = new Headers(init.headers);
  const method = (init.method || "GET").toUpperCase();
  if (method !== "GET" && method !== "HEAD" && method !== "OPTIONS") {
    headers.set("X-CSRF-Token", csrfToken());
  }
  const url = path.startsWith("/v1/") || path === "/v1" ? path : `${API_PREFIX}${path.startsWith("/") ? path : `/${path}`}`;
  const res = await fetch(url, { ...init, headers, credentials: "include" });
  if (!res.ok) {
    const textBody = await res.text();
    let detail = res.statusText || "request failed";
    try {
      const data = JSON.parse(textBody) as { detail?: unknown };
      if (typeof data.detail === "string") detail = data.detail;
    } catch {
      if (textBody.trim()) detail = textBody.slice(0, 200);
    }
    throw new Error(detail);
  }
  const cd = res.headers.get("Content-Disposition") || "";
  const m = /filename\*?=(?:UTF-8''|")?([^";]+)/i.exec(cd);
  const filename = m ? decodeURIComponent(m[1].replace(/"/g, "").trim()) : "file";
  const mime = (res.headers.get("Content-Type") || "application/octet-stream").split(";")[0].trim();
  return { data: await res.arrayBuffer(), mime, filename };
}
