"use client";

import { useCallback, useEffect, useMemo, useState, type FormEvent, type ReactNode } from "react";
import { useRouter, useSearchParams } from "next/navigation";
import { api, type DonnaUser } from "./api";
import * as Icon from "./icons";
import { applyPrefs, loadPrefs } from "./prefs";
import { recentsFor, touchRecent, type MatterRow } from "./recents";
import { PANE_TITLE, RightPane, type Pane } from "./panes";

const PANES = new Set<Pane>(Object.keys(PANE_TITLE) as Pane[]);

function isAdmin(me: DonnaUser) {
  return (me.roles || []).includes("app_admin");
}

function parsePane(raw: string | null): Pane {
  if (raw && PANES.has(raw as Pane)) return raw as Pane;
  return "home";
}

type Props = { me: DonnaUser };

export function AppShell({ me }: Props) {
  const router = useRouter();
  const sp = useSearchParams();
  const pane = parsePane(sp.get("pane"));
  const matterId = sp.get("matter") || "";
  const query = sp.get("q") || "";
  const admin = isAdmin(me);
  const [matters, setMatters] = useState<MatterRow[]>([]);
  const [userOpen, setUserOpen] = useState(false);
  const [searchOpen, setSearchOpen] = useState(pane === "history");
  const [searchDraft, setSearchDraft] = useState(query);
  const [matterTitle, setMatterTitle] = useState("");

  useEffect(() => {
    applyPrefs(loadPrefs());
  }, []);

  useEffect(() => {
    let c = false;
    api<{ matters: MatterRow[] }>("/matters")
      .then((r) => {
        if (!c) setMatters(r.matters || []);
      })
      .catch(() => {
        if (!c) setMatters([]);
      });
    return () => {
      c = true;
    };
  }, []);

  const go = useCallback(
    (next: Pane, extra?: { matter?: string; q?: string }) => {
      const p = new URLSearchParams();
      if (next !== "home") p.set("pane", next);
      const mid = extra?.matter ?? (next === "matter" ? matterId : "");
      if (mid) p.set("matter", mid);
      const q = extra?.q ?? (next === "history" ? query : "");
      if (q) p.set("q", q);
      const qs = p.toString();
      router.replace(qs ? `/?${qs}` : "/");
    },
    [matterId, query, router],
  );

  const openMatter = useCallback(
    (id: string, title?: string) => {
      touchRecent(id);
      if (title) setMatterTitle(title);
      go("matter", { matter: id });
    },
    [go],
  );

  const recents = useMemo(() => recentsFor(matters, admin), [matters, admin]);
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
    go("history", { q: searchDraft });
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
              aria-label="Search matters"
              autoFocus
            />
          </form>
        ) : null}
        <nav className="rail-nav">
          <RailBtn icon={<Icon.Plus />} label="New Matter" on={pane === "new-matter"} onClick={() => go("new-matter")} />
          <RailBtn icon={<Icon.Robot />} label="Agents" on={pane === "agents"} onClick={() => go("agents")} />
          <RailBtn icon={<Icon.Folder />} label="Vaults" on={pane === "vaults"} onClick={() => go("vaults")} />
          <RailBtn
            icon={<Icon.Chart />}
            label="Review Tables"
            on={pane === "review-tables"}
            onClick={() => go("review-tables")}
          />
          <RailBtn
            icon={<Icon.Laptop />}
            label="Command Center"
            on={pane === "command-center"}
            onClick={() => go("command-center")}
          />
          <RailBtn icon={<Icon.Bulb />} label="Skills" on={pane === "skills"} onClick={() => go("skills")} />
          <RailBtn icon={<Icon.Dots />} label="More" on={pane === "more"} onClick={() => go("more")} />
          <p className="rail-group">Recents</p>
          {recents.map((m) => (
            <button
              key={m.id}
              className={pane === "matter" && matterId === m.id ? "rail-item on" : "rail-item"}
              type="button"
              onClick={() => openMatter(m.id, m.title)}
            >
              {m.title}
            </button>
          ))}
          <RailBtn icon={<Icon.Clock />} label="View History" on={pane === "history"} onClick={() => go("history")} />
          {admin ? (
            <>
              <p className="rail-group">Administration</p>
              <RailBtn
                label="Model Providers"
                on={pane === "admin-providers"}
                onClick={() => go("admin-providers")}
              />
              <RailBtn label="Storage" on={pane === "admin-storage"} onClick={() => go("admin-storage")} />
              <RailBtn label="Knowledge" on={pane === "admin-knowledge"} onClick={() => go("admin-knowledge")} />
              <RailBtn label="Users/Groups" on={pane === "admin-users"} onClick={() => go("admin-users")} />
            </>
          ) : null}
        </nav>
        <div className="rail-foot">
          <button className="rail-user" type="button" onClick={() => setUserOpen((v) => !v)}>
            <Icon.User />
            <span>{me.display_name || me.email}</span>
          </button>
          {userOpen ? (
            <div className="rail-menu">
              <button type="button" onClick={() => go("profile")}>
                Profile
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
            query={query}
            admin={admin}
            displayName={me.display_name}
            email={me.email}
            matters={matters}
            onMatters={setMatters}
            onOpenMatter={openMatter}
            onQuery={(q) => go("history", { q })}
          />
        </div>
      </section>
    </div>
  );
}

function RailBtn({
  icon,
  label,
  on,
  onClick,
}: {
  icon?: ReactNode;
  label: string;
  on: boolean;
  onClick: () => void;
}) {
  return (
    <button className={on ? "rail-item on" : "rail-item"} type="button" onClick={onClick}>
      {icon}
      <span>{label}</span>
    </button>
  );
}