"use client";

import { FormEvent, useEffect, useMemo, useState } from "react";
import { api } from "./api";
import { LegalAssistant } from "./legal-assistant";
import { AgentsPane } from "./agents";
import { ProvidersPane } from "./providers";
import { StoragePane, KnowledgePane } from "./storage";
import { recentsFor, touchRecent, type MatterRow } from "./recents";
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
          onCreated={props.onOpenMatter}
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
      return (
        <RecentMattersPane
          matters={props.matters}
          admin={props.admin}
          onOpen={props.onOpenMatter}
        />
      );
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
      return (
        <HistoryPane
          matters={props.matters}
          query={props.query}
          onQuery={props.onQuery}
          onOpen={props.onOpenMatter}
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
  onCreated,
}: {
  matters: MatterRow[];
  query: string;
  onQuery: (q: string) => void;
  onOpen: OpenMatter;
  onCreated: OpenMatter;
}) {
  const [creating, setCreating] = useState(false);
  if (creating) {
    return (
      <div className="stack">
        <button className="text-btn" type="button" onClick={() => setCreating(false)}>
          ← Back to matters
        </button>
        <NewMatterPane
          onCreated={(id, title) => {
            setCreating(false);
            onCreated(id, title);
          }}
        />
      </div>
    );
  }
  return (
    <div className="stack">
      <div className="row">
        <button className="btn primary" type="button" onClick={() => setCreating(true)}>
          New Matter
        </button>
      </div>
      <HistoryPane matters={matters} query={query} onQuery={onQuery} onOpen={onOpen} />
    </div>
  );
}

function RecentMattersPane({
  matters,
  admin,
  onOpen,
}: {
  matters: MatterRow[];
  admin: boolean;
  onOpen: OpenMatter;
}) {
  const rows = useMemo(() => recentsFor(matters, admin, 20), [matters, admin]);
  if (rows.length === 0) return <Note>No recent matters</Note>;
  return (
    <ul className="plain-list">
      {rows.map((m) => (
        <li key={m.id}>
          <button className="text-btn" type="button" onClick={() => onOpen(m.id, m.title)}>
            {m.title}
          </button>
        </li>
      ))}
    </ul>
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
      onCreated(r.matter.id, r.matter.title);
    } catch (err) {
      setError(err instanceof Error ? err.message : "create failed");
    } finally {
      setPending(false);
    }
  }
  return (
    <form className="stack" onSubmit={onSubmit}>
      <label className="field">
        Title
        <input name="title" required />
      </label>
      <label className="field">
        Client
        <input name="client_name" />
      </label>
      <label className="field">
        Description
        <input name="description" />
      </label>
      <Err text={error} />
      <button className="btn primary" type="submit" disabled={pending}>
        Create
      </button>
    </form>
  );
}

function HistoryPane({
  matters,
  query,
  onQuery,
  onOpen,
}: {
  matters: MatterRow[];
  query: string;
  onQuery: (q: string) => void;
  onOpen: OpenMatter;
}) {
  const q = query.trim().toLowerCase();
  const rows = q
    ? matters.filter((m) => `${m.title} ${m.client_name || ""}`.toLowerCase().includes(q))
    : matters;
  return (
    <div className="stack">
      <label className="field">
        Search
        <input value={query} onChange={(e) => onQuery(e.target.value)} />
      </label>
      {rows.length === 0 ? (
        <Note>No matters</Note>
      ) : (
        <ul className="plain-list">
          {rows.map((m) => (
            <li key={m.id}>
              <button className="text-btn" type="button" onClick={() => onOpen(m.id, m.title)}>
                {m.title}
              </button>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}

function MatterPane({ id, onTitle }: { id: string; onTitle: OpenMatter }) {
  const [error, setError] = useState("");
  const [row, setRow] = useState<{ title?: string } | null>(null);
  useEffect(() => {
    if (!id) return;
    let c = false;
    api<{ matter: { id: string; title: string } }>(`/matters/${id}`)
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
  return <Note>{row.title || id}</Note>;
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
