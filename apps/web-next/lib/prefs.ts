export type Prefs = {
  theme: "dark" | "light";
  fontPx: number;
};

const KEY = "donna.ui";

export function loadPrefs(): Prefs {
  if (typeof window === "undefined") return { theme: "dark", fontPx: 16 };
  try {
    const raw = localStorage.getItem(KEY);
    if (!raw) return { theme: "dark", fontPx: 16 };
    const p = JSON.parse(raw) as Partial<Prefs>;
    return {
      theme: p.theme === "light" ? "light" : "dark",
      fontPx: typeof p.fontPx === "number" && p.fontPx >= 12 && p.fontPx <= 22 ? p.fontPx : 16,
    };
  } catch {
    return { theme: "dark", fontPx: 16 };
  }
}

export function savePrefs(p: Prefs) {
  localStorage.setItem(KEY, JSON.stringify(p));
  applyPrefs(p);
}

export function applyPrefs(p: Prefs) {
  document.documentElement.dataset.theme = p.theme;
  document.documentElement.style.fontSize = `${p.fontPx}px`;
}