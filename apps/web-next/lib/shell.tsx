"use client";

import { useCallback, useEffect, useState, type FormEvent, type ReactNode } from "react";
import { useRouter, useSearchParams } from "next/navigation";
import { useQuery } from "@tanstack/react-query";
import { api, type DonnaUser } from "./api";
import { queryKeys } from "./query";
import {
  Bell,
  BookOpen,
  ChevronRight,
  Clock3,
  FolderKanban,
  GitBranch,
  History,
  MessageSquare,
  PanelLeft,
  Search,
  Settings,
  Shield,
  Table2,
  UserRound,
} from "lucide-react";
import { Button } from "@/components/ui/button";
import { Separator } from "@/components/ui/separator";
import { Input } from "@/components/ui/input";
import { applyPrefs, loadPrefs } from "./prefs";
import { touchRecent, type MatterRow } from "./recents";
import { PANE_TITLE, RightPane, type Pane } from "./panes";

const PANES = new Set<Pane>(Object.keys(PANE_TITLE) as Pane[]);
const RAIL_COLLAPSE_KEY = "donna.railCollapsed";

function loadRailCollapsed(): boolean {
  if (typeof window === "undefined") return false;
  try {
    return window.localStorage.getItem(RAIL_COLLAPSE_KEY) === "1";
  } catch {
    return false;
  }
}

/** Map legacy query-param pane ids to current IA (bookmarks stay usable). */
function migratePane(raw: Pane): Pane {
  if (raw === "vaults") return "libraries";
  if (raw === "new-matter") return "matters";
  if (raw === "history") return "matters";
  return raw;
}

function isAdmin(me: DonnaUser) {
  return (me.roles || []).includes("app_admin");
}

function parsePane(raw: string | null): Pane {
  if (raw && PANES.has(raw as Pane)) return migratePane(raw as Pane);
  return "home";
}

type Props = { me: DonnaUser };

export function AppShell({ me }: Props) {
  const router = useRouter();
  const sp = useSearchParams();
  const pane = parsePane(sp.get("pane"));
  const matterId = sp.get("matter") || "";
  const convoId = sp.get("convo") || "";
  const query = sp.get("q") || "";
  const admin = isAdmin(me);
  const [displayName, setDisplayName] = useState(me.display_name || "");
  const { data: matters = [], refetch: refetchMatters } = useQuery({
    queryKey: queryKeys.matters.all,
    queryFn: async () => {
      const r = await api<{ matters: MatterRow[] }>("/matters");
      return r.matters || [];
    },
  });
  const [userOpen, setUserOpen] = useState(false);
  const [adminOpen, setAdminOpen] = useState(false);
  const [searchOpen, setSearchOpen] = useState(Boolean(query) || pane === "matters");
  const [searchDraft, setSearchDraft] = useState(query);
  const [matterTitle, setMatterTitle] = useState("");
  const [railCollapsed, setRailCollapsed] = useState(false);

  useEffect(() => {
    setRailCollapsed(loadRailCollapsed());
  }, []);

  const toggleRailCollapsed = useCallback(() => {
    setRailCollapsed((prev) => {
      const next = !prev;
      try {
        window.localStorage.setItem(RAIL_COLLAPSE_KEY, next ? "1" : "0");
      } catch {
        /* ignore quota / private mode */
      }
      return next;
    });
  }, []);

  useEffect(() => {
    if (!railCollapsed) return;
    setAdminOpen(false);
    setUserOpen(false);
    setSearchOpen(false);
  }, [railCollapsed]);

  useEffect(() => {
    applyPrefs(loadPrefs());
  }, []);

  // Fail-closed: non-admins cannot keep admin panes open via ?pane=
  useEffect(() => {
    const adminPanes = new Set<Pane>([
      "command-center",
      "admin-providers",
      "admin-storage",
      "admin-knowledge",
      "admin-users",
      "admin-system-tools",
      "agents",
    ]);
    if (adminPanes.has(pane) && !admin) {
      router.replace("/");
    }
  }, [pane, admin, router]);

  const adminPaneActive =
    pane === "admin-providers" ||
    pane === "admin-storage" ||
    pane === "admin-knowledge" ||
    pane === "admin-users" ||
    pane === "admin-system-tools" ||
    pane === "command-center" ||
    pane === "agents";

  useEffect(() => {
    if (admin && adminPaneActive) setAdminOpen(true);
  }, [admin, adminPaneActive]);

  useEffect(() => {
    setSearchDraft(query);
    if (query) setSearchOpen(true);
  }, [query]);

  // Refresh list when entering Matters / Recent Matters so creates elsewhere show up.
  useEffect(() => {
    if (pane === "matters" || pane === "recent-matters") void refetchMatters();
  }, [pane, refetchMatters]);

  const go = useCallback(
    (next: Pane, extra?: { matter?: string; q?: string; convo?: string }) => {
      const target = migratePane(next);
      const p = new URLSearchParams();
      if (target !== "home") p.set("pane", target);
      if (extra?.matter) p.set("matter", extra.matter);
      else if (target === "matter" && matterId) p.set("matter", matterId);
      const q = extra?.q ?? (target === "matters" ? query : "");
      if (q) p.set("q", q);
      if (extra?.convo) p.set("convo", extra.convo);
      const qs = p.toString();
      router.replace(qs ? `/?${qs}` : "/");
    },
    [matterId, query, router],
  );

  /** Primary open: set matter chip + focus Legal Assistant (ul-2 T1). */
  const openMatter = useCallback(
    (id: string, title?: string) => {
      touchRecent(id);
      if (title) setMatterTitle(title);
      go("home", { matter: id });
    },
    [go],
  );

  /** Matter Home workspace (Overview | Docs | Assistant | Runs). */
  const openMatterHome = useCallback(
    (id: string, title?: string) => {
      touchRecent(id);
      if (title) setMatterTitle(title);
      go("matter", { matter: id });
    },
    [go],
  );

  /** Update title/recents without navigating (Matter Home load). */
  const setMatterMeta = useCallback((id: string, title?: string) => {
    touchRecent(id);
    if (title) setMatterTitle(title);
  }, []);

  const title = pane === "matter" ? matterTitle || "Matter" : PANE_TITLE[pane];

  async function signOut() {
    try {
      await api("/auth/logout", { method: "POST" });
    } catch {
      /* still leave */
    }
    router.replace("/login");
  }

  function runSearch(e: FormEvent) {
    e.preventDefault();
    go("matters", { q: searchDraft });
  }

  return (
    <div className={railCollapsed ? "shell rail-is-collapsed" : "shell"}>
      <aside className="rail" data-collapsed={railCollapsed ? "true" : "false"}>
        <div className="rail-top">
          <button
            className="wordmark rail-logo"
            type="button"
            onClick={() => go("home")}
            title="Donna"
            aria-label="Donna home"
          >
            <span className="rail-logo-full">Donna</span>
            <span className="rail-logo-mark" aria-hidden>
              D
            </span>
          </button>
          <div className="rail-tools">
            <Button
              variant="ghost"
              size="icon"
              type="button"
              aria-label={railCollapsed ? "Expand navigation" : "Collapse navigation"}
              aria-pressed={railCollapsed}
              title={railCollapsed ? "Expand navigation" : "Collapse navigation"}
              onClick={toggleRailCollapsed}
              className="text-[var(--muted)]"
            >
              <PanelLeft aria-hidden className="rail-lucide" />
            </Button>
            <Button variant="ghost" size="icon" type="button" aria-label="Notifications" className="text-[var(--muted)]">
              <Bell aria-hidden className="rail-lucide" />
            </Button>
            <Button
              variant="ghost"
              size="icon"
              type="button"
              aria-label="Search"
              aria-pressed={searchOpen}
              onClick={() => {
                if (railCollapsed) {
                  setRailCollapsed(false);
                  try {
                    window.localStorage.setItem(RAIL_COLLAPSE_KEY, "0");
                  } catch {
                    /* ignore */
                  }
                  setSearchOpen(true);
                  return;
                }
                setSearchOpen((v) => !v);
              }}
              className="text-[var(--muted)]"
            >
              <Search aria-hidden className="rail-lucide" />
            </Button>
          </div>
        </div>
        {searchOpen ? (
          <form className="rail-search" onSubmit={runSearch}>
            <Input
              value={searchDraft}
              onChange={(e) => setSearchDraft(e.target.value)}
              placeholder="Search matters"
              aria-label="Search matters"
              autoFocus
              className="h-9"
            />
          </form>
        ) : null}
        <nav className="rail-nav">
          <RailBtn
            icon={<MessageSquare aria-hidden className="rail-lucide" />}
            label="Legal Assistant"
            on={pane === "home"}
            onClick={() => go("home")}
          />
          <RailBtn
            icon={<FolderKanban aria-hidden className="rail-lucide" />}
            label="Matters"
            title="Case workspaces for documents, chats, and reviews"
            on={pane === "matters" || pane === "matter"}
            onClick={() => go("matters")}
          />
          <RailBtn
            icon={<BookOpen aria-hidden className="rail-lucide" />}
            label="Libraries"
            title="Firm knowledge you can reuse"
            on={pane === "libraries" || pane === "vaults"}
            onClick={() => go("libraries")}
          />
          <RailBtn
            icon={<GitBranch aria-hidden className="rail-lucide" />}
            label="Workflows"
            on={pane === "workflows"}
            onClick={() => go("workflows")}
          />
          <RailBtn
            icon={<Table2 aria-hidden className="rail-lucide" />}
            label="Review Tables"
            title="Compare documents side by side in a table"
            on={pane === "review-tables"}
            onClick={() => go("review-tables")}
          />
          <div className="rail-divider" aria-hidden>
            <Separator className="rail-sep" />
          </div>
          <RailBtn
            icon={<Clock3 aria-hidden className="rail-lucide" />}
            label="Recent Matters"
            on={pane === "recent-matters"}
            onClick={() => go("recent-matters")}
          />
          <RailBtn
            icon={<History aria-hidden className="rail-lucide" />}
            label="Assistant History"
            on={pane === "assistant-history"}
            onClick={() => go("assistant-history")}
          />
        </nav>
        <div className="rail-foot">
          {admin ? (
            <div className="rail-admin">
              <button
                className={adminOpen || adminPaneActive ? "rail-user on" : "rail-user"}
                type="button"
                aria-expanded={adminOpen}
                aria-label="Administration"
                onClick={() => {
                  setUserOpen(false);
                  if (railCollapsed) {
                    setRailCollapsed(false);
                    try {
                      window.localStorage.setItem(RAIL_COLLAPSE_KEY, "0");
                    } catch {
                      /* ignore */
                    }
                    setAdminOpen(true);
                    return;
                  }
                  setAdminOpen((v) => !v);
                }}
              >
                <Shield aria-hidden className="rail-lucide" />
                <span className="rail-label">Administration</span>
                <ChevronRight aria-hidden className={adminOpen ? "rail-lucide rail-chevron rail-chevron-open" : "rail-lucide rail-chevron"} />
              </button>
              <div
                className={adminOpen ? "rail-admin-panel is-open" : "rail-admin-panel"}
                data-open={adminOpen ? "true" : "false"}
              >
                <div className="rail-admin-panel-inner">
                  <div className="rail-admin-menu" role="menu" aria-hidden={!adminOpen}>
                    <button
                      type="button"
                      className={pane === "admin-providers" ? "on" : undefined}
                      tabIndex={adminOpen ? 0 : -1}
                      onClick={() => go("admin-providers")}
                    >
                      Model Providers
                    </button>
                    <button
                      type="button"
                      className={pane === "admin-storage" ? "on" : undefined}
                      tabIndex={adminOpen ? 0 : -1}
                      onClick={() => go("admin-storage")}
                    >
                      Object Storage
                    </button>
                    <button
                      type="button"
                      className={pane === "admin-knowledge" ? "on" : undefined}
                      tabIndex={adminOpen ? 0 : -1}
                      onClick={() => go("admin-knowledge")}
                    >
                      Vector DB
                    </button>
                    <button
                      type="button"
                      className={pane === "admin-users" ? "on" : undefined}
                      tabIndex={adminOpen ? 0 : -1}
                      onClick={() => go("admin-users")}
                    >
                      Users/Groups
                    </button>
                    <button
                      type="button"
                      className={pane === "command-center" ? "on" : undefined}
                      title="See how the firm is using Donna"
                      tabIndex={adminOpen ? 0 : -1}
                      onClick={() => go("command-center")}
                    >
                      Command Center
                    </button>
                    <button
                      type="button"
                      className={pane === "admin-system-tools" ? "on" : undefined}
                      tabIndex={adminOpen ? 0 : -1}
                      onClick={() => go("admin-system-tools")}
                    >
                      System Tools
                    </button>
                    <button
                      type="button"
                      className={pane === "agents" ? "on" : undefined}
                      tabIndex={adminOpen ? 0 : -1}
                      onClick={() => go("agents")}
                    >
                      Agents
                    </button>
                  </div>
                </div>
              </div>
            </div>
          ) : null}
          <button
            className="rail-user"
            type="button"
            onClick={() => {
              setAdminOpen(false);
              if (railCollapsed) {
                setRailCollapsed(false);
                try {
                  window.localStorage.setItem(RAIL_COLLAPSE_KEY, "0");
                } catch {
                  /* ignore */
                }
                setUserOpen(true);
                return;
              }
              setUserOpen((v) => !v);
            }}
          >
            <UserRound aria-hidden className="rail-lucide" />
            <span className="rail-label">{displayName || me.email}</span>
          </button>
          <div
            className={userOpen ? "rail-menu is-open" : "rail-menu"}
            data-open={userOpen ? "true" : "false"}
            aria-hidden={!userOpen}
          >
            <button type="button" tabIndex={userOpen ? 0 : -1} onClick={() => go("profile")}>
              Profile
            </button>
            <button type="button" tabIndex={userOpen ? 0 : -1} onClick={() => go("settings")}>
              Settings
            </button>
            <button type="button" tabIndex={userOpen ? 0 : -1} onClick={() => go("skills")}>
              Skills
            </button>
            <button type="button" tabIndex={userOpen ? 0 : -1} onClick={signOut}>
              Log out
            </button>
          </div>
        </div>
      </aside>
      <section className="stage">
        <header className="stage-bar">
          <h1>{title}</h1>
          <Button variant="ghost" size="icon" type="button" aria-label="Settings" onClick={() => go("settings")} className="text-[var(--muted)]">
            <Settings aria-hidden className="rail-lucide" />
          </Button>
        </header>
        <div key={pane} className={pane === "home" ? "stage-body chat-fill panel-enter" : "stage-body panel-enter"}>
          <RightPane
            pane={pane}
            matterId={matterId}
            convoId={convoId}
            query={query}
            admin={admin}
            displayName={displayName}
            email={me.email}
            onDisplayName={setDisplayName}
            matters={matters}
            onOpenMatter={openMatter}
            onOpenMatterHome={openMatterHome}
            onMatterMeta={setMatterMeta}
            onQuery={(q) => go("matters", { q })}
            onContinueConvo={(matter, convo) => go("home", { matter, convo })}
            onGo={go}
          />
        </div>
      </section>
    </div>
  );
}

function RailBtn({
  icon,
  label,
  title,
  on,
  onClick,
}: {
  icon?: ReactNode;
  label: string;
  title?: string;
  on: boolean;
  onClick: () => void;
}) {
  return (
    <button
      className={on ? "rail-item on" : "rail-item"}
      type="button"
      title={title || label}
      aria-label={label}
      onClick={onClick}
    >
      {icon}
      <span className="rail-label">{label}</span>
    </button>
  );
}
