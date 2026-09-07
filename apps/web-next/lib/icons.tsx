type P = { className?: string };
const s = { width: 18, height: 18, viewBox: "0 0 24 24", fill: "none", stroke: "currentColor", strokeWidth: 1.75, strokeLinecap: "round" as const, strokeLinejoin: "round" as const };

export function Bell(p: P) {
  return (
    <svg {...s} className={p.className} aria-hidden>
      <path d="M6 8a6 6 0 1 1 12 0c0 7 3 9 3 9H3s3-2 3-9" />
      <path d="M10.3 21a1.7 1.7 0 0 0 3.4 0" />
    </svg>
  );
}
export function Search(p: P) {
  return (
    <svg {...s} className={p.className} aria-hidden>
      <circle cx="11" cy="11" r="7" />
      <path d="m20 20-3.5-3.5" />
    </svg>
  );
}
export function Plus(p: P) {
  return (
    <svg {...s} className={p.className} aria-hidden>
      <path d="M12 5v14M5 12h14" />
    </svg>
  );
}
export function Robot(p: P) {
  return (
    <svg {...s} className={p.className} aria-hidden>
      <rect x="5" y="8" width="14" height="11" rx="2" />
      <path d="M12 8V5" />
      <circle cx="9" cy="13" r="1" fill="currentColor" />
      <circle cx="15" cy="13" r="1" fill="currentColor" />
    </svg>
  );
}
export function Folder(p: P) {
  return (
    <svg {...s} className={p.className} aria-hidden>
      <path d="M3 7h6l2 2h10v10H3z" />
    </svg>
  );
}
export function Chart(p: P) {
  return (
    <svg {...s} className={p.className} aria-hidden>
      <path d="M4 19V5M4 19h16" />
      <path d="M8 16v-5M12 16V8M16 16v-8" />
    </svg>
  );
}
export function Laptop(p: P) {
  return (
    <svg {...s} className={p.className} aria-hidden>
      <rect x="5" y="5" width="14" height="10" rx="1" />
      <path d="M3 19h18" />
    </svg>
  );
}
export function Bulb(p: P) {
  return (
    <svg {...s} className={p.className} aria-hidden>
      <path d="M9 18h6M10 21h4" />
      <path d="M8 14a5 5 0 1 1 8 0c-1 1.2-2 2-2 4h-4c0-2-1-2.8-2-4z" />
    </svg>
  );
}
export function Dots(p: P) {
  return (
    <svg {...s} className={p.className} aria-hidden>
      <circle cx="6" cy="12" r="1.2" fill="currentColor" />
      <circle cx="12" cy="12" r="1.2" fill="currentColor" />
      <circle cx="18" cy="12" r="1.2" fill="currentColor" />
    </svg>
  );
}
export function Clock(p: P) {
  return (
    <svg {...s} className={p.className} aria-hidden>
      <circle cx="12" cy="12" r="8" />
      <path d="M12 8v5l3 2" />
    </svg>
  );
}
export function Cog(p: P) {
  return (
    <svg {...s} className={p.className} aria-hidden>
      <circle cx="12" cy="12" r="3" />
      <path d="M12 3v2M12 19v2M4.9 6.5l1.5 1.5M17.6 16l1.5 1.5M3 12h2M19 12h2M4.9 17.5l1.5-1.5M17.6 8l1.5-1.5" />
    </svg>
  );
}
export function User(p: P) {
  return (
    <svg {...s} className={p.className} aria-hidden>
      <circle cx="12" cy="8" r="3.2" />
      <path d="M5 19a7 7 0 0 1 14 0" />
    </svg>
  );
}
export function Chat(p: P) {
  return (
    <svg {...s} className={p.className} aria-hidden>
      <path d="M4 6.5A2.5 2.5 0 0 1 6.5 4h11A2.5 2.5 0 0 1 20 6.5v7A2.5 2.5 0 0 1 17.5 16H11l-4 3.5V16H6.5A2.5 2.5 0 0 1 4 13.5z" />
    </svg>
  );
}
export function Library(p: P) {
  return (
    <svg {...s} className={p.className} aria-hidden>
      <path d="M4 5h3v14H4zM9 5h3v14H9zM14 6.5l5-1.5v14l-5 1.5z" />
    </svg>
  );
}
export function Workflow(p: P) {
  return (
    <svg {...s} className={p.className} aria-hidden>
      <rect x="3" y="4" width="6" height="6" rx="1" />
      <rect x="15" y="14" width="6" height="6" rx="1" />
      <path d="M9 7h4a3 3 0 0 1 3 3v4" />
      <path d="m14 12 2 2 2-2" />
    </svg>
  );
}

export function Pencil(p: P) {
  return (
    <svg {...s} className={p.className} aria-hidden>
      <path d="M12 20h9" />
      <path d="M16.5 3.5a2.1 2.1 0 0 1 3 3L7 19l-4 1 1-4Z" />
    </svg>
  );
}

export function ArrowUp(p: P) {
  return (
    <svg {...s} className={p.className} aria-hidden>
      <path d="M12 19V5M5 12l7-7 7 7" />
    </svg>
  );
}
export function Mic(p: P) {
  return (
    <svg {...s} className={p.className} aria-hidden>
      <rect x="9" y="2" width="6" height="12" rx="3" />
      <path d="M5 11a7 7 0 0 0 14 0M12 18v3M9 21h6" />
    </svg>
  );
}

export function Shield(p: P) {
  return (
    <svg {...s} className={p.className} aria-hidden>
      <path d="M12 3 5 6v6c0 5 3.5 8.5 7 9 3.5-.5 7-4 7-9V6z" />
    </svg>
  );
}

export function Chevron(p: P & { open?: boolean }) {
  return (
    <svg
      {...s}
      className={p.className}
      aria-hidden
      style={p.open ? { transform: "rotate(90deg)" } : undefined}
    >
      <path d="m9 6 6 6-6 6" />
    </svg>
  );
}
