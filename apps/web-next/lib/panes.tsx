"use client";

import { FormEvent, useEffect, useMemo, useState } from "react";
import { api } from "./api";
import { LegalAssistant } from "./legal-assistant";
import { AgentsPane } from "./agents";
import { ReviewTablesPane } from "./review-tables";
import { ProvidersPane } from "./providers";
import { StoragePane, KnowledgePane } from "./storage";
import { UsersPane } from "./users";
import { CommandCenterPane } from "./command-center";
import * as Icon from "./icons";
import { filterMatters, recentsFor, type MatterRow } from "./recents";
import { loadPrefs, savePrefs, type Prefs } from "./prefs";
import { MatterWorkspace } from "./matter/workspace";
import { type OpenMatter, type Pane, PANE_TITLE } from "./panes/types";
import {
  MattersPane,
  RecentMattersPane,
  AssistantHistoryPane,
  NewMatterPane,
} from "./panes/matters";

export type { Pane, OpenMatter };
export { PANE_TITLE };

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
  convoId?: string;
  query: string;
  admin: boolean;
  displayName: string;
  email: string;
  matters: MatterRow[];
  onMatters: (rows: MatterRow[]) => void;
  onOpenMatter: OpenMatter;
  onOpenMatterHome?: OpenMatter;
  onMatterMeta?: OpenMatter;
  onQuery: (q: string) => void;
  onContinueConvo?: (matterId: string, convoId: string) => void;
  onGo?: (pane: Pane, extra?: { matter?: string; q?: string; convo?: string }) => void;
  onDisplayName?: (name: string) => void;
}) {
  switch (props.pane) {
    case "home":
      return (
        <LegalAssistant resumeConvoId={props.convoId || ""} resumeMatterId={props.matterId || ""} />
      );
    case "matters":
      return (
        <MattersPane
          matters={props.matters}
          query={props.query}
          onQuery={props.onQuery}
          onOpen={props.onOpenMatter}
          onOpenHome={props.onOpenMatterHome || props.onOpenMatter}
          onMatters={props.onMatters}
        />
      );
    case "libraries":
    case "vaults":
      return <LibrariesPane onGo={props.onGo} />;
    case "workflows":
      return <WorkflowsPane matters={props.matters} />;
    case "review-tables":
      return <ReviewTablesPane matters={props.matters} />;
    case "recent-matters":
      return <RecentMattersPane matters={props.matters} onOpen={props.onOpenMatter} />;
    case "assistant-history":
      return (
        <AssistantHistoryPane
          matters={props.matters}
          onContinue={props.onContinueConvo}
        />
      );
    case "new-matter":
      return <NewMatterPane onCreated={props.onOpenMatter} />;
    case "agents":
      return <AgentsPane />;
    case "command-center":
      return <CommandCenterPane admin={props.admin} />;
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
          onOpenHome={props.onOpenMatterHome || props.onOpenMatter}
          onMatters={props.onMatters}
          searchOnly
        />
      );
    case "matter":
      return (
        <MatterWorkspace
          id={props.matterId}
          onTitle={props.onMatterMeta || props.onOpenMatter}
          onOpenAssistant={props.onOpenMatter}
          onGo={props.onGo}
        />
      );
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
        <ProfilePane
          displayName={props.displayName}
          email={props.email}
          onDisplayName={props.onDisplayName}
          onGo={props.onGo}
        />
      );
    case "privacy":
      return <Note>Placeholder</Note>;
    case "settings":
      return <SettingsPane admin={props.admin} onGo={props.onGo} />;
    default:
      return null;
  }
}

function LibrariesPane({
  onGo,
}: {
  onGo?: (pane: Pane, extra?: { matter?: string; q?: string; convo?: string }) => void;
}) {
  const [collections, setCollections] = useState<{ key: string; name: string; description?: string }[]>([]);
  const [items, setItems] = useState<
    {
      id: string;
      title: string;
      summary?: string;
      collection_key?: string;
      collection_name?: string;
      rag_indexed?: boolean;
      approved_by?: string;
    }[]
  >([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");

  useEffect(() => {
    let cancelled = false;
    (async () => {
      setLoading(true);
      setError("");
      try {
        const [c, i] = await Promise.all([
          api<{ collections: { key: string; name: string; description?: string }[] }>("/libraries/collections"),
          api<{ items: typeof items }>("/libraries/items"),
        ]);
        if (cancelled) return;
        setCollections(c.collections || []);
        setItems(i.items || []);
      } catch (err) {
        if (!cancelled) setError(err instanceof Error ? err.message : "Failed to load Libraries");
      } finally {
        if (!cancelled) setLoading(false);
      }
    })();
    return () => {
      cancelled = true;
    };
  }, []);

  const empty = !loading && items.length === 0;

  return (
    <div className="stack libraries-pane">
      <p className="muted libraries-subtitle">Firm library</p>
      {error ? <Err text={error} /> : null}
      {loading ? <Note>Loading Libraries…</Note> : null}
      {!loading && collections.length ? (
        <div className="libraries-collections" role="list" aria-label="Library collections">
          {collections.map((c) => (
            <div key={c.key} className="libraries-collection-card" role="listitem">
              <strong>{c.name}</strong>
              {c.description ? <p className="muted">{c.description}</p> : null}
              <p className="muted">
                {items.filter((it) => it.collection_key === c.key).length} published
              </p>
            </div>
          ))}
        </div>
      ) : null}
      {empty ? (
        <div className="empty-state">
          <p className="empty-title">Firm library is empty</p>
          <p className="muted">Promote useful matter work here.</p>
          {onGo ? (
            <button className="btn" type="button" onClick={() => onGo("home")}>
              Open Legal Assistant
            </button>
          ) : null}
        </div>
      ) : null}
      {!empty ? (
        <section className="libraries-items" aria-label="Published library items">
          <h2 className="matter-workspace-section">Published</h2>
          <ul className="libraries-item-list">
            {items.map((it) => (
              <li key={it.id} className="libraries-item">
                <div className="libraries-item-head">
                  <strong>{it.title}</strong>
                  <span className="muted">{it.collection_name || it.collection_key || ""}</span>
                </div>
                {it.summary ? <p className="muted">{it.summary.slice(0, 280)}</p> : null}
                <p className="muted libraries-item-meta">
                  {it.rag_indexed ? "RAG indexed" : "Shelf only — not in firm RAG"}
                </p>
              </li>
            ))}
          </ul>
        </section>
      ) : null}
    </div>
  );
}

type WorkflowStep = {
  order?: number;
  kind?: string;
  skill?: string;
  slug?: string;
  name?: string;
  schema?: unknown;
};

type WorkflowRow = {
  id: string;
  name: string;
  enabled?: boolean;
  steps?: WorkflowStep[];
};

function stepLabel(step: WorkflowStep): string {
  const kind = String(step.kind || "skill");
  if (kind === "tabular_review") {
    return step.name?.trim() || "Tabular review";
  }
  const skill = String(step.skill || step.slug || "").trim();
  return skill ? `${kind}: ${skill}` : kind;
}

function WorkflowsPane({ matters }: { matters: MatterRow[] }) {
  const [rows, setRows] = useState<WorkflowRow[]>([]);
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(true);
  const [filter, setFilter] = useState("");
  const [selected, setSelected] = useState("");
  const [detail, setDetail] = useState<WorkflowRow | null>(null);
  const [detailError, setDetailError] = useState("");
  const [detailLoading, setDetailLoading] = useState(false);
  const [matterId, setMatterId] = useState("");
  const [runPending, setRunPending] = useState(false);
  const [runError, setRunError] = useState("");
  const [runResult, setRunResult] = useState("");

  useEffect(() => {
    if (!matterId && matters.length) setMatterId(matters[0].id);
  }, [matters, matterId]);

  useEffect(() => {
    let c = false;
    setLoading(true);
    setError("");
    api<{ workflows: WorkflowRow[] }>("/workflows")
      .then((r) => {
        if (!c) setRows(r.workflows || []);
      })
      .catch((err) => {
        if (!c) {
          setError(err instanceof Error ? err.message : "load failed");
          setRows([]);
        }
      })
      .finally(() => {
        if (!c) setLoading(false);
      });
    return () => {
      c = true;
    };
  }, []);

  useEffect(() => {
    if (!selected) {
      setDetail(null);
      setDetailError("");
      setRunError("");
      setRunResult("");
      return;
    }
    let c = false;
    setDetailLoading(true);
    setDetailError("");
    setRunError("");
    setRunResult("");
    api<{ workflow: WorkflowRow }>(`/workflows/${selected}`)
      .then((r) => {
        if (!c) setDetail(r.workflow || null);
      })
      .catch((err) => {
        if (!c) {
          setDetail(null);
          setDetailError(err instanceof Error ? err.message : "detail failed");
        }
      })
      .finally(() => {
        if (!c) setDetailLoading(false);
      });
    return () => {
      c = true;
    };
  }, [selected]);

  const needle = filter.trim().toLowerCase();
  const visible = needle
    ? rows.filter((w) => {
        const blob = `${w.name || ""} ${w.enabled === false ? "disabled" : "enabled"}`.toLowerCase();
        return blob.includes(needle);
      })
    : rows;

  async function onRun() {
    if (!selected || !detail) return;
    setRunError("");
    setRunResult("");
    if (!detail.enabled) {
      setRunError("Workflow is disabled");
      return;
    }
    if (!matterId) {
      setRunError("Select a matter to run this workflow");
      return;
    }
    setRunPending(true);
    try {
      const r = await api<{
        run?: { id?: string; status?: string };
        results?: unknown[];
      }>(`/workflows/${selected}/run`, {
        method: "POST",
        body: JSON.stringify({ matter_id: matterId }),
      });
      const status = r.run?.status || "completed";
      const id = r.run?.id ? ` (${r.run.id})` : "";
      const n = Array.isArray(r.results) ? r.results.length : 0;
      setRunResult(`Run ${status}${id} · ${n} step result${n === 1 ? "" : "s"}`);
    } catch (err) {
      setRunError(err instanceof Error ? err.message : "run failed");
    } finally {
      setRunPending(false);
    }
  }

  if (loading) return <p className="muted">Loading</p>;
  if (error) return <Err text={error} />;
  if (rows.length === 0) {
    return (
      <div className="empty-state">
        <p className="empty-title">No playbooks yet</p>
        <p className="muted">Admins publish firm processes here.</p>
      </div>
    );
  }

  const steps = detail?.steps || [];
  const enabled = detail?.enabled !== false;

  return (
    <div className="history-layout workflows-layout">
      <div className="stack history-list">
        <label className="field">
          Filter
          <input
            value={filter}
            onChange={(e) => setFilter(e.target.value)}
            aria-label="Filter workflows"
            placeholder="Name or enabled/disabled"
          />
        </label>
        <p className="muted matters-count">
          {visible.length} workflow{visible.length === 1 ? "" : "s"}
          {needle ? ` matching “${filter.trim()}”` : ""}
        </p>
        {visible.length === 0 ? (
          <div className="empty-state">
            <p className="empty-title">No matching workflows</p>
            <p className="muted">Try a different name or clear the filter.</p>
          </div>
        ) : (
          <ul className="matter-list">
            {visible.map((w) => {
              const n = Array.isArray(w.steps) ? w.steps.length : 0;
              const on = w.enabled !== false;
              return (
                <li key={w.id}>
                  <button
                    className={selected === w.id ? "matter-card on" : "matter-card"}
                    type="button"
                    onClick={() => setSelected(w.id)}
                  >
                    <span className="matter-card-title">{w.name}</span>
                    <span className="matter-card-meta">
                      {on ? "Enabled" : "Disabled"}
                      {` · ${n} step${n === 1 ? "" : "s"}`}
                    </span>
                  </button>
                </li>
              );
            })}
          </ul>
        )}
      </div>
      <div className="stack history-detail">
        {!selected ? (
          <p className="muted">Select a workflow to view steps and run it on a matter.</p>
        ) : detailLoading ? (
          <p className="muted">Loading detail…</p>
        ) : detailError ? (
          <Err text={detailError} />
        ) : !detail ? (
          <div className="empty-state">
            <p className="empty-title">Workflow not found</p>
            <p className="muted">It may have been removed. Refresh the list from the left.</p>
          </div>
        ) : (
          <>
            <div className="row history-actions">
              <div>
                <p className="matter-card-title">{detail.name}</p>
                <p className="matter-card-meta">
                  {enabled ? "Enabled" : "Disabled"}
                  {` · ${steps.length} step${steps.length === 1 ? "" : "s"}`}
                </p>
              </div>
            </div>
            <h2 className="workflows-section-title">Steps</h2>
            {steps.length === 0 ? (
              <p className="muted">No steps in this workflow definition.</p>
            ) : (
              <ol className="workflow-steps">
                {steps
                  .slice()
                  .sort((a, b) => Number(a.order || 0) - Number(b.order || 0))
                  .map((s, i) => (
                    <li key={`${s.order ?? i}-${stepLabel(s)}`}>
                      <span className="workflow-step-order">{s.order ?? i + 1}</span>
                      <span>{stepLabel(s)}</span>
                    </li>
                  ))}
              </ol>
            )}
            <h2 className="workflows-section-title">Run</h2>
            {!enabled ? (
              <p className="muted">This workflow is disabled — run is unavailable until it is enabled.</p>
            ) : matters.length === 0 ? (
              <div className="empty-state">
                <p className="empty-title">No matters to run against</p>
                <p className="muted">Create a matter first, then run this workflow on it.</p>
              </div>
            ) : (
              <div className="stack workflow-run">
                <label className="field">
                  Matter
                  <select
                    value={matterId}
                    onChange={(e) => setMatterId(e.target.value)}
                    aria-label="Matter for workflow run"
                  >
                    {matters.map((m) => (
                      <option key={m.id} value={m.id}>
                        {m.title}
                        {m.client_name?.trim() ? ` · ${m.client_name}` : ""}
                      </option>
                    ))}
                  </select>
                </label>
                <button
                  className="btn primary"
                  type="button"
                  disabled={runPending || !matterId}
                  onClick={() => void onRun()}
                >
                  {runPending ? "Running…" : "Run workflow"}
                </button>
              </div>
            )}
            <Err text={runError} />
            {runResult ? <p className="muted">{runResult}</p> : null}
          </>
        )}
      </div>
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

function ProfilePane({
  displayName,
  email,
  onDisplayName,
  onGo,
}: {
  displayName: string;
  email: string;
  onDisplayName?: (name: string) => void;
  onGo?: (pane: Pane) => void;
}) {
  const [name, setName] = useState(displayName || "");
  const [nameNote, setNameNote] = useState("");
  const [nameError, setNameError] = useState("");
  const [namePending, setNamePending] = useState(false);
  const [currentPassword, setCurrentPassword] = useState("");
  const [newPassword, setNewPassword] = useState("");
  const [confirmPassword, setConfirmPassword] = useState("");
  const [pwNote, setPwNote] = useState("");
  const [pwError, setPwError] = useState("");
  const [pwPending, setPwPending] = useState(false);

  useEffect(() => {
    setName(displayName || "");
  }, [displayName]);

  async function saveName(e: FormEvent) {
    e.preventDefault();
    setNameError("");
    setNameNote("");
    const trimmed = name.trim();
    if (!trimmed) {
      setNameError("Display name required");
      return;
    }
    setNamePending(true);
    try {
      const r = await api<{ user: { display_name: string } }>("/auth/me", {
        method: "PATCH",
        body: JSON.stringify({ display_name: trimmed }),
      });
      const next = r.user?.display_name || trimmed;
      setName(next);
      onDisplayName?.(next);
      setNameNote("Display name updated");
    } catch (err) {
      setNameError(err instanceof Error ? err.message : "update failed");
    } finally {
      setNamePending(false);
    }
  }

  async function changePassword(e: FormEvent) {
    e.preventDefault();
    setPwError("");
    setPwNote("");
    if (newPassword.length < 8) {
      setPwError("New password must be at least 8 characters");
      return;
    }
    if (newPassword !== confirmPassword) {
      setPwError("New password and confirmation do not match");
      return;
    }
    setPwPending(true);
    try {
      await api("/auth/password", {
        method: "POST",
        body: JSON.stringify({
          current_password: currentPassword,
          new_password: newPassword,
        }),
      });
      setPwNote("Password changed. Sign in again on other devices.");
      setCurrentPassword("");
      setNewPassword("");
      setConfirmPassword("");
    } catch (err) {
      setPwError(err instanceof Error ? err.message : "password change failed");
    } finally {
      setPwPending(false);
    }
  }

  return (
    <div className="stack profile-pane">
      <dl className="kv">
        <dt>Email</dt>
        <dd>{email}</dd>
      </dl>
      <form className="stack profile-block" onSubmit={(e) => void saveName(e)}>
        <h2 className="workflows-section-title">Display name</h2>
        <label className="field">
          Name
          <input value={name} onChange={(e) => setName(e.target.value)} autoComplete="nickname" />
        </label>
        <Err text={nameError} />
        {nameNote ? <p className="muted">{nameNote}</p> : null}
        <button className="btn primary" type="submit" disabled={namePending}>
          Save name
        </button>
      </form>
      <form className="stack profile-block" onSubmit={(e) => void changePassword(e)}>
        <h2 className="workflows-section-title">Change password</h2>
        <p className="muted">Local account only — no identity provider.</p>
        <label className="field">
          Current password
          <input
            type="password"
            value={currentPassword}
            onChange={(e) => setCurrentPassword(e.target.value)}
            autoComplete="current-password"
            required
          />
        </label>
        <label className="field">
          New password
          <input
            type="password"
            value={newPassword}
            onChange={(e) => setNewPassword(e.target.value)}
            autoComplete="new-password"
            minLength={8}
            required
          />
        </label>
        <label className="field">
          Confirm new password
          <input
            type="password"
            value={confirmPassword}
            onChange={(e) => setConfirmPassword(e.target.value)}
            autoComplete="new-password"
            minLength={8}
            required
          />
        </label>
        <Err text={pwError} />
        {pwNote ? <p className="muted">{pwNote}</p> : null}
        <button className="btn primary" type="submit" disabled={pwPending}>
          Change password
        </button>
      </form>
      {onGo ? (
        <div className="row">
          <button className="btn" type="button" onClick={() => onGo("agents")}>
            Agents
          </button>
          <button className="btn" type="button" onClick={() => onGo("skills")}>
            Skills
          </button>
          <button className="btn" type="button" onClick={() => onGo("settings")}>
            Settings
          </button>
        </div>
      ) : null}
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
