export type MatterRow = {
  id: string;
  title: string;
  client_name?: string;
  status?: string;
  created_at?: string;
  description?: string;
};

const KEY = "donna.recentMatterIds";
const MAX_RECENTS = 20;

export function recentIds(): string[] {
  if (typeof window === "undefined") return [];
  try {
    const raw = localStorage.getItem(KEY);
    const ids = raw ? (JSON.parse(raw) as unknown) : [];
    return Array.isArray(ids) ? ids.filter((x) => typeof x === "string") : [];
  } catch {
    return [];
  }
}

export function touchRecent(id: string) {
  const next = [id, ...recentIds().filter((x) => x !== id)].slice(0, MAX_RECENTS);
  localStorage.setItem(KEY, JSON.stringify(next));
}

/**
 * Last matter the user opened that still exists (localStorage donna.recentMatterIds).
 * Used by Legal Assistant boot / home navigation so leave→return restores the same matter
 * instead of resetting to "Your First Matter" (TU3).
 */
export function lastOpenMatter(matters: MatterRow[]): MatterRow | undefined {
  const byId = new Map(matters.map((m) => [m.id, m]));
  for (const id of recentIds()) {
    const m = byId.get(id);
    if (m) return m;
  }
  return undefined;
}

/**
 * Matters the user recently opened (localStorage order).
 * Does not pad with unopened matters — empty list means none yet.
 * Server last_opened_at can replace this in a later phase.
 */
export function recentsFor(matters: MatterRow[], _admin?: boolean, limit = MAX_RECENTS): MatterRow[] {
  const byId = new Map(matters.map((m) => [m.id, m]));
  const ordered: MatterRow[] = [];
  for (const id of recentIds()) {
    const m = byId.get(id);
    if (m) ordered.push(m);
  }
  return ordered.slice(0, limit);
}

export function filterMatters(matters: MatterRow[], query: string): MatterRow[] {
  const q = query.trim().toLowerCase();
  if (!q) return matters;
  return matters.filter((m) => {
    const hay = `${m.title} ${m.client_name || ""} ${m.status || ""} ${m.description || ""}`.toLowerCase();
    return hay.includes(q);
  });
}
