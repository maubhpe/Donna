export type MatterRow = {
  id: string;
  title: string;
  client_name?: string;
  status?: string;
  created_at?: string;
};

const KEY = "donna.recentMatterIds";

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
  const next = [id, ...recentIds().filter((x) => x !== id)].slice(0, 20);
  localStorage.setItem(KEY, JSON.stringify(next));
}

/** Ordered recent matters. Default limit mirrors the old rail strip (admin 1 / else 3). */
export function recentsFor(matters: MatterRow[], admin: boolean, limit?: number): MatterRow[] {
  const byId = new Map(matters.map((m) => [m.id, m]));
  const ordered: MatterRow[] = [];
  for (const id of recentIds()) {
    const m = byId.get(id);
    if (m) ordered.push(m);
  }
  for (const m of matters) {
    if (!ordered.some((x) => x.id === m.id)) ordered.push(m);
  }
  const max = limit ?? (admin ? 1 : 3);
  return ordered.slice(0, max);
}
