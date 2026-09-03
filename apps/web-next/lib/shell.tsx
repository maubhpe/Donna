"use client";

import { useCallback, useEffect, useState, type FormEvent, type ReactNode } from "react";
import { useRouter, useSearchParams } from "next/navigation";
import { api, type DonnaUser } from "./api";
import * as Icon from "./icons";
import { applyPrefs, loadPrefs } from "./prefs";
import { touchRecent, type MatterRow } from "./recents";
import { PANE_TITLE, RightPane, type Pane } from "./panes";

const PANES = new Set<Pane>(Object.keys(PANE_TITLE) as Pane[]);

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
  const [matters, setMatters] = useState<MatterRow[]>([]);
  const [userOpen, setUserOpen] = useState(false);
  const [searchOpen, setSearchOpen] = useState(Boolean(query) || pane === "matters");
  const [searchDraft, setSearchDraft] = useState(query);
  const [matterTitle, setMatterTitle] = useState("");

  useEffect(() => {
    applyPrefs(loadPrefs());
  }, []);

  // Fail-closed: non-admins cannot keep Command Center open via ?pane=
  useEffect(() => {
    if (pane === "command-center" && !admin) {
      router.replace("/");
    }
  }, [pane, admin, router]);

  useEffect(() => {
    setSearchDraft(query);
    if (query) setSearchOpen(true);
  }, [query]);

  const loadMatters = useCallback(() => {
    return api<{ matters: MatterRow[] }>("/matters")
      .then((r) => setMatters(r.matters || []))
      .catch(() => setMatters([]));
  }, []);

  useEffect(() => {
    void loadMatters();
  }, [loadMatters]);

  // Refresh list when entering Matters / Recent Matters so creates elsewhere show up.
  useEffect(() => {
    if (pane === "matters" || pane === "recent-matters") void loadMatters();
  }, [pane, loadMatters]);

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
    <div className="shell">
      <aside className="rail">
        <div className="rail-top">
          <button className="wordmark rail-logo" type="button" onClick={() => go("home")}>
            Donna
          </button>
          <div className="rail-tools">
            <button className="icon-btn" type="button" aria-label="Notifications">
              <Icon.Bell />
            </button>
            <button
              className="icon-btn"
              type="button"
              aria-label="Search"
              aria-pressed={searchOpen}
              onClick={() => setSearchOpen((v) => !v)}
            >
              <Icon.Search />
            </button>
          </div>
        </div>
        {searchOpen ? (
          <form className="rail-search" onSubmit={runSearch}>
            <input
              value={searchDraft}
              onChange={(e) => setSearchDraft(e.target.value)}
              placeholder="Search matters"
              aria-label="Search matters"
              autoFocus
            />
          </form>
        ) : null}
        <nav className="rail-nav">
          <RailBtn
            icon={<Icon.Chat />}
            label="Legal Assistant"
            on={pane === "home"}
            onClick={() => go("home")}
          />
          <RailBtn
            icon={<Icon.Folder />}
            label="Matters"
            title="Case workspaces for documents, chats, and reviews"
            on={pane === "matters" || pane === "matter"}
            onClick={() => go("matters")}
          />
          <RailBtn
            icon={<Icon.Library />}
            label="Libraries"
            title="Firm knowledge you can reuse"
            on={pane === "libraries" || pane === "vaults"}
            onClick={() => go("libraries")}
          />
          <RailBtn
            icon={<Icon.Workflow />}
            label="Workflows"
            on={pane === "workflows"}
            onClick={() => go("workflows")}
          />
          <RailBtn
            icon={<Icon.Chart />}
            label="Review Tables"
            title="Compare documents side by side in a table"
            on={pane === "review-tables"}
            onClick={() => go("review-tables")}
          />
          <div className="rail-spacer" aria-hidden />
          <RailBtn
            icon={<Icon.Clock />}
            label="Recent Matters"
            on={pane === "recent-matters"}
            onClick={() => go("recent-matters")}
          />
          <RailBtn
            icon={<Icon.Chat />}
            label="Assistant History"
            on={pane === "assistant-history"}
            onClick={() => go("assistant-history")}
          />
          {admin ? (
            <>
              <p className="rail-group">Administration</p>
              <RailBtn
                label="Model Providers"
                on={pane === "admin-providers"}
                onClick={() => go("admin-providers")}
              />
              <RailBtn label="Storage" on={pane === "admin-storage"} onClick={() => go("admin-storage")} />
              <RailBtn
                label="Knowledge"
                on={pane === "admin-knowledge"}
                onClick={() => go("admin-knowledge")}
              />
              <RailBtn label="Users/Groups" on={pane === "admin-users"} onClick={() => go("admin-users")} />
              <RailBtn
                icon={<Icon.Chart />}
                label="Command Center"
                title="See how the firm is using Donna"
                on={pane === "command-center"}
                onClick={() => go("command-center")}
              />
            </>
          ) : null}
        </nav>
        <div className="rail-foot">
          <button className="rail-user" type="button" onClick={() => setUserOpen((v) => !v)}>
            <Icon.User />
            <span>{displayName || me.email}</span>
          </button>
          {userOpen ? (
            <div className="rail-menu">
              <button type="button" onClick={() => go("profile")}>
                Profile
              </button>
              <button type="button" onClick={() => go("settings")}>
                Settings
              </button>
              <button type="button" onClick={() => go("agents")}>
                Agents
              </button>
              <button type="button" onClick={() => go("skills")}>
                Skills
              </button>
              <button type="button" onClick={() => go("privacy")}>
                Privacy
              </button>
              <button type="button" onClick={signOut}>
                Log out
              </button>
            </div>
          ) : null}
        </div>
      </aside>
      <section className="stage">
        <header className="stage-bar">
          <h1>{title}</h1>
          <button className="icon-btn" type="button" aria-label="Settings" onClick={() => go("settings")}>
            <Icon.Cog />
          </button>
        </header>
        <div className={pane === "home" ? "stage-body chat-fill" : "stage-body"}>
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
            onMatters={setMatters}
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
      title={title}
      onClick={onClick}
    >
      {icon}
      <span>{label}</span>
    </button>
  );
}
