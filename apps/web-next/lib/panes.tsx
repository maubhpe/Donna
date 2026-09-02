"use client";

import { FormEvent, useEffect, useMemo, useState } from "react";
import { api } from "./api";
import { LegalAssistant } from "./legal-assistant";
import { AgentsPane } from "./agents";
import { ProvidersPane } from "./providers";
import { StoragePane, KnowledgePane } from "./storage";
import { filterMatters, recentsFor, touchRecent, type MatterRow } from "./recents";
import { loadPrefs, savePrefs, type Prefs } from "./prefs";

export type Pane =
  | "home"
  | "matters"
  | "libraries"
  | "workflows"
  | "review-tables"
  | "recent-matters"
  | "assistant-history"
  | "new-matter"
  | "agents"
  | "vaults"
  | "command-center"
  | "skills"
  | "more"
  | "history"
  | "matter"
  | "admin-providers"
  | "admin-storage"
  | "admin-knowledge"
  | "admin-users"
  | "profile"
  | "privacy"
  | "settings";

export const PANE_TITLE: Record<Pane, string> = {
  home: "Legal Assistant",
  matters: "Matters",
  libraries: "Libraries",
  workflows: "Workflows",
  "review-tables": "Review Tables",
  "recent-matters": "Recent Matters",
  "assistant-history": "Assistant History",
  "new-matter": "New Matter",
  agents: "Agents",
  vaults: "Libraries",
  "command-center": "Command Center",
  skills: "Skills",
  more: "More",
  history: "History",
  matter: "Matter",
  "admin-providers": "Model Providers",
  "admin-storage": "Storage",
  "admin-knowledge": "Knowledge",
  "admin-users": "Users/Groups",
  profile: "Profile",
  privacy: "Privacy",
  settings: "Settings",
};

type OpenMatter = (id: string, title?: string) => void;

function Note({ children }: { children: string }) {
  return <p className="muted">{children}</p>;
}

function Err({ text }: { text: string }) {
  return text ? (
    <p className="danger" role="alert">
      {text}
    </p>
  ) : null;
}

export function RightPane(props: {
  pane: Pane;
  matterId: string;
  query: string;
  admin: boolean;
  displayName: string;
  email: string;
  matters: MatterRow[];
  onMatters: (rows: MatterRow[]) => void;
  onOpenMatter: OpenMatter;
  onQuery: (q: string) => void;
  onGo?: (pane: Pane) => void;
}) {
  switch (props.pane) {
    case "home":
      return <LegalAssistant />;
    case "matters":
      return (
        <MattersPane
          matters={props.matters}
          query={props.query}
          onQuery={props.onQuery}
          onOpen={props.onOpenMatter}
          onMatters={props.onMatters}
        />
      );
    case "libraries":
    case "vaults":
      return <Note>Placeholder — document libraries (formerly Vaults).</Note>;
    case "workflows":
      return <ListPane path="/workflows" keyName="workflows" empty="No workflows yet" />;
    case "review-tables":
      return <Note>Placeholder</Note>;
    case "recent-matters":
      return <RecentMattersPane matters={props.matters} onOpen={props.onOpenMatter} />;
    case "assistant-history":
      return (
        <Note>Past Legal Assistant conversations — list UI in a later phase.</Note>
      );
    case "new-matter":
      return <NewMatterPane onCreated={props.onOpenMatter} />;
    case "agents":
      return <AgentsPane />;
    case "command-center":
      return <Note>Placeholder</Note>;
    case "skills":
      return <ListPane path="/skills" keyName="skills" />;
    case "more":
      return <Note>Placeholder</Note>;
    case "history":
      // Legacy bookmark: same Matters-scoped search results as rail magnifying glass.
      return (
        <MattersPane
          matters={props.matters}
          query={props.query}
          onQuery={props.onQuery}
          onOpen={props.onOpenMatter}
          onMatters={props.onMatters}
          searchOnly
        />
      );
    case "matter":
      return <MatterPane id={props.matterId} onTitle={props.onOpenMatter} />;
    case "admin-providers":
      return <ProvidersPane />;
    case "admin-storage":
      return <StoragePane />;
    case "admin-knowledge":
      return <KnowledgePane />;
    case "admin-users":
      return <UsersPane />;
    case "profile":
      return (
        <dl className="kv">
          <dt>Name</dt>
          <dd>{props.displayName || props.email}</dd>
          <dt>Email</dt>
          <dd>{props.email}</dd>
        </dl>
      );
    case "privacy":
      return <Note>Placeholder</Note>;
    case "settings":
      return <SettingsPane admin={props.admin} onGo={props.onGo} />;
    default:
      return null;
  }
}

function MattersPane({
  matters,
  query,
  onQuery,
  onOpen,
  onMatters,
  searchOnly = false,
}: {
  matters: MatterRow[];
  query: string;
  onQuery: (q: string) => void;
  onOpen: OpenMatter;
  onMatters: (rows: MatterRow[]) => void;
  searchOnly?: boolean;
}) {
  const [creating, setCreating] = useState(false);
  const [localQuery, setLocalQuery] = useState(query);

  useEffect(() => {
    setLocalQuery(query);
  }, [query]);

  const rows = useMemo(() => filterMatters(matters, localQuery), [matters, localQuery]);

  function applyQuery(next: string) {
    setLocalQuery(next);
    onQuery(next);
  }

  async function refreshMatters() {
    try {
      const r = await api<{ matters: MatterRow[] }>("/matters");
      onMatters(r.matters || []);
    } catch {
      /* keep existing list */
    }
  }

  if (creating && !searchOnly) {
    return (
      <div className="stack matters-pane">
        <button className="text-btn" type="button" onClick={() => setCreating(false)}>
          ← Back to matters
        </button>
        <NewMatterPane
          onCreated={async (id, title) => {
            setCreating(false);
            await refreshMatters();
            onOpen(id, title);
          }}
        />
      </div>
    );
  }

  return (
    <div className="stack matters-pane">
      {!searchOnly ? (
        <div className="row matters-toolbar">
          <button className="btn primary" type="button" onClick={() => setCreating(true)}>
            New Matter
          </button>
          <p className="muted matters-count">
            {matters.length === 0
              ? "No matters yet"
              : `${rows.length}${localQuery.trim() ? ` of ${matters.length}` : ""} matter${
                  matters.length === 1 ? "" : "s"
                }`}
          </p>
        </div>
      ) : (
        <p className="muted">Search results across your matters (title, client, status).</p>
      )}
      <label className="field">
        Search matters
        <input
          value={localQuery}
          onChange={(e) => applyQuery(e.target.value)}
          placeholder="Filter by title or client"
          aria-label="Filter matters"
        />
      </label>
      {matters.length === 0 ? (
        <div className="empty-state">
          <p className="empty-title">No matters yet</p>
          <p className="muted">
            Create a matter to organize client work, vault files, and Legal Assistant chat.
          </p>
          {!searchOnly ? (
            <button className="btn primary" type="button" onClick={() => setCreating(true)}>
              Create your first matter
            </button>
          ) : null}
        </div>
      ) : rows.length === 0 ? (
        <div className="empty-state">
          <p className="empty-title">No matching matters</p>
          <p className="muted">Try a different title or client name.</p>
        </div>
      ) : (
        <ul className="matter-list">
          {rows.map((m) => (
            <li key={m.id}>
              <button
                className="matter-card"
                type="button"
                onClick={() => onOpen(m.id, m.title)}
              >
                <span className="matter-card-title">{m.title}</span>
                <span className="matter-card-meta">
                  {m.client_name?.trim() || "No client"}
                  {m.status ? ` · ${m.status}` : ""}
                </span>
              </button>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}

function RecentMattersPane({
  matters,
  onOpen,
}: {
  matters: MatterRow[];
  onOpen: OpenMatter;
}) {
  const rows = useMemo(() => recentsFor(matters, false, 20), [matters]);
  if (rows.length === 0) {
    return (
      <div className="empty-state">
        <p className="empty-title">No recent matters</p>
        <p className="muted">
          Open a matter from Matters and it will show up here (stored in this browser for now).
        </p>
      </div>
    );
  }
  return (
    <div className="stack">
      <p className="muted matters-count">Up to 20 recently opened matters</p>
      <ul className="matter-list">
        {rows.map((m) => (
          <li key={m.id}>
            <button className="matter-card" type="button" onClick={() => onOpen(m.id, m.title)}>
              <span className="matter-card-title">{m.title}</span>
              <span className="matter-card-meta">{m.client_name?.trim() || "No client"}</span>
            </button>
          </li>
        ))}
      </ul>
    </div>
  );
}

function NewMatterPane({ onCreated }: { onCreated: OpenMatter }) {
  const [error, setError] = useState("");
  const [pending, setPending] = useState(false);
  async function onSubmit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    setError("");
    setPending(true);
    const fd = new FormData(e.currentTarget);
    try {
      const r = await api<{ matter: { id: string; title: string } }>("/matters", {
        method: "POST",
        body: JSON.stringify({
          title: String(fd.get("title") || ""),
          client_name: String(fd.get("client_name") || ""),
          description: String(fd.get("description") || ""),
        }),
      });
      await Promise.resolve(onCreated(r.matter.id, r.matter.title));
    } catch (err) {
      setError(err instanceof Error ? err.message : "create failed");
    } finally {
      setPending(false);
    }
  }
  return (
    <form className="stack" onSubmit={onSubmit}>
      <p className="muted">Create a matter to hold client work and Legal Assistant context.</p>
      <label className="field">
        Title
        <input name="title" required placeholder="Matter title" />
      </label>
      <label className="field">
        Client
        <input name="client_name" placeholder="Client name" />
      </label>
      <label className="field">
        Description
        <input name="description" placeholder="Optional description" />
      </label>
      <Err text={error} />
      <button className="btn primary" type="submit" disabled={pending}>
        {pending ? "Creating…" : "Create"}
      </button>
    </form>
  );
}

function MatterPane({ id, onTitle }: { id: string; onTitle: OpenMatter }) {
  const [error, setError] = useState("");
  const [row, setRow] = useState<{
    title?: string;
    client_name?: string;
    description?: string;
    status?: string;
  } | null>(null);
  useEffect(() => {
    if (!id) return;
    let c = false;
    api<{
      matter: {
        id: string;
        title: string;
        client_name?: string;
        description?: string;
        status?: string;
      };
    }>(`/matters/${id}`)
      .then((r) => {
        if (c) return;
        setRow(r.matter);
        touchRecent(id);
        onTitle(id, r.matter.title);
      })
      .catch((err) => {
        if (!c) setError(err instanceof Error ? err.message : "load failed");
      });
    return () => {
      c = true;
    };
  }, [id, onTitle]);
  if (error) return <Err text={error} />;
  if (!row) return <Note>Loading</Note>;
  return (
    <div className="stack">
      <dl className="kv">
        <dt>Title</dt>
        <dd>{row.title || id}</dd>
        <dt>Client</dt>
        <dd>{row.client_name?.trim() || "—"}</dd>
        <dt>Status</dt>
        <dd>{row.status || "—"}</dd>
        <dt>Description</dt>
        <dd>{row.description?.trim() || "—"}</dd>
      </dl>
      <p className="muted">
        Use Legal Assistant from the left rail for chat on a matter; vault browse expands in a later
        Libraries phase.
      </p>
    </div>
  );
}

function ListPane({
  path,
  keyName,
  empty = "None",
}: {
  path: string;
  keyName: string;
  empty?: string;
}) {
  const [error, setError] = useState("");
  const [rows, setRows] = useState<{ id: string; name: string }[]>([]);
  useEffect(() => {
    let c = false;
    api<Record<string, { id: string; name: string }[]>>(path)
      .then((r) => {
        if (!c) setRows(r[keyName] || []);
      })
      .catch((err) => {
        if (!c) setError(err instanceof Error ? err.message : "load failed");
      });
    return () => {
      c = true;
    };
  }, [path, keyName]);
  if (error) return <Err text={error} />;
  if (rows.length === 0) return <Note>{empty}</Note>;
  return (
    <ul className="plain-list">
      {rows.map((r) => (
        <li key={r.id}>{r.name}</li>
      ))}
    </ul>
  );
}

function UsersPane() {
  const [error, setError] = useState("");
  const [users, setUsers] = useState<{ id: string; email: string; display_name: string; roles: string[] }[]>([]);
  const [groups, setGroups] = useState<{ id: string; name: string }[]>([]);
  useEffect(() => {
    Promise.all([
      api<{ users: typeof users }>("/admin/users"),
      api<{ groups: typeof groups }>("/admin/groups"),
    ])
      .then(([u, g]) => {
        setUsers(u.users || []);
        setGroups(g.groups || []);
      })
      .catch((err) => setError(err instanceof Error ? err.message : "load failed"));
  }, []);
  if (error) return <Err text={error} />;
  return (
    <div className="stack">
      <h2>Users</h2>
      <ul className="plain-list">
        {users.map((u) => (
          <li key={u.id}>
            {u.display_name || u.email} {u.roles?.join(", ")}
          </li>
        ))}
      </ul>
      <h2>Groups</h2>
      <ul className="plain-list">
        {groups.map((g) => (
          <li key={g.id}>{g.name}</li>
        ))}
      </ul>
    </div>
  );
}

function SettingsPane({ admin, onGo }: { admin: boolean; onGo?: (pane: Pane) => void }) {
  const [prefs, setPrefs] = useState<Prefs>({ theme: "dark", fontPx: 16 });
  useEffect(() => setPrefs(loadPrefs()), []);
  function patch(next: Prefs) {
    setPrefs(next);
    savePrefs(next);
  }
  return (
    <div className="stack">
      <label className="field">
        Theme
        <select
          value={prefs.theme}
          onChange={(e) => patch({ ...prefs, theme: e.target.value === "light" ? "light" : "dark" })}
        >
          <option value="dark">Dark</option>
          <option value="light">Light</option>
        </select>
      </label>
      <label className="field">
        Font size
        <input
          type="number"
          min={12}
          max={22}
          value={prefs.fontPx}
          onChange={(e) => patch({ ...prefs, fontPx: Number(e.target.value) || 16 })}
        />
      </label>
      {onGo ? (
        <div className="row">
          <button className="btn" type="button" onClick={() => onGo("agents")}>
            Agents
          </button>
          <button className="btn" type="button" onClick={() => onGo("skills")}>
            Skills
          </button>
        </div>
      ) : null}
      {admin ? (
        <Note>Administration tools remain in the left rail for admins.</Note>
      ) : (
        <Note>Agents and skills are available from Settings or your profile menu.</Note>
      )}
    </div>
  );
}
