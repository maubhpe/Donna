"use client";

import { useEffect, useMemo, useState } from "react";
import { api } from "./api";

type WindowKey = "week" | "month" | "quarter";

type UsageSummary = {
  window?: string;
  since?: string;
  events?: number;
  prompt_tokens?: number;
  completion_tokens?: number;
  unique_users?: number;
  unique_models?: number;
};

type PowerUserRow = {
  user_id?: string | null;
  display_name?: string;
  events?: number;
  prompt_tokens?: number;
  completion_tokens?: number;
  total_tokens?: number;
};

type ActiveDay = {
  day?: string;
  active_users?: number;
  events?: number;
};

type MatterOverview = {
  matters_managed?: number;
  matters_open?: number;
  matters_resolved?: number;
  matters_with_usage?: number;
  files_total?: number;
};

type FilesPerMatterRow = {
  matter_id?: string | null;
  title?: string;
  status?: string;
  file_count?: number;
};

type MatterUsageRow = {
  matter_id?: string | null;
  title?: string;
  events?: number;
  total_tokens?: number;
};

function Err({ text }: { text: string }) {
  return text ? (
    <p className="danger" role="alert">
      {text}
    </p>
  ) : null;
}

function Note({ children }: { children: string }) {
  return <p className="muted">{children}</p>;
}

function formatCount(n: number | undefined): string {
  if (n == null || Number.isNaN(n)) return "0";
  return String(n);
}

function shortId(id: string | null | undefined): string {
  if (!id) return "unknown";
  return id.length > 10 ? `${id.slice(0, 8)}…` : id;
}

function userLabel(row: PowerUserRow): string {
  const name = (row.display_name || "").trim();
  return name || shortId(row.user_id);
}

function forbidMessage(msg: string): string {
  const lower = msg.toLowerCase();
  if (
    lower.includes("403") ||
    lower.includes("forbidden") ||
    lower.includes("insufficient role") ||
    lower.includes("app_admin")
  ) {
    return msg.includes("Forbidden") || msg.includes("403")
      ? msg
      : `Forbidden — Command Center requires app_admin. ${msg}`;
  }
  return msg;
}

export function CommandCenterPane({ admin }: { admin: boolean }) {
  const [windowKey, setWindowKey] = useState<WindowKey>("week");
  const [userId, setUserId] = useState("");
  const [groupId, setGroupId] = useState("");
  const [modelName, setModelName] = useState("");
  const [summary, setSummary] = useState<UsageSummary | null>(null);
  const [powerUsers, setPowerUsers] = useState<PowerUserRow[]>([]);
  const [activeSeries, setActiveSeries] = useState<ActiveDay[]>([]);
  const [matterOverview, setMatterOverview] = useState<MatterOverview | null>(null);
  const [filesPerMatter, setFilesPerMatter] = useState<FilesPerMatterRow[]>([]);
  const [matterUsage, setMatterUsage] = useState<MatterUsageRow[]>([]);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");

  const queryKey = useMemo(
    () => [windowKey, userId.trim(), groupId.trim(), modelName.trim()].join("|"),
    [windowKey, userId, groupId, modelName],
  );

  useEffect(() => {
    if (!admin) return;
    let cancelled = false;
    setLoading(true);
    setError("");

    const params = new URLSearchParams();
    params.set("window", windowKey);
    const uid = userId.trim();
    const gid = groupId.trim();
    const model = modelName.trim();
    if (uid) params.set("user_id", uid);
    if (gid) params.set("group_id", gid);
    if (model) params.set("model_name", model);
    const qs = params.toString();

    Promise.all([
      api<UsageSummary>(`/admin/usage/summary?${qs}`),
      api<{ items?: PowerUserRow[] }>(`/admin/usage/by-user?${qs}`),
      api<{ series?: ActiveDay[] }>(`/admin/usage/active-users?${qs}`),
      api<MatterOverview>(`/admin/usage/matters-overview?${qs}`),
      api<{ items?: FilesPerMatterRow[] }>(`/admin/usage/files-per-matter?${qs}`),
      api<{ items?: MatterUsageRow[] }>(`/admin/usage/by-matter?${qs}`),
    ])
      .then(([sum, byUser, active, matters, files, byMatter]) => {
        if (cancelled) return;
        setSummary(sum || null);
        setPowerUsers(Array.isArray(byUser?.items) ? byUser.items : []);
        setActiveSeries(Array.isArray(active?.series) ? active.series : []);
        setMatterOverview(matters || null);
        setFilesPerMatter(Array.isArray(files?.items) ? files.items : []);
        setMatterUsage(Array.isArray(byMatter?.items) ? byMatter.items : []);
      })
      .catch((err) => {
        if (cancelled) return;
        setSummary(null);
        setPowerUsers([]);
        setActiveSeries([]);
        setMatterOverview(null);
        setFilesPerMatter([]);
        setMatterUsage([]);
        const msg = err instanceof Error ? err.message : "load failed";
        setError(forbidMessage(msg));
      })
      .finally(() => {
        if (!cancelled) setLoading(false);
      });

    return () => {
      cancelled = true;
    };
    // queryKey encodes window + filter ids
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [admin, queryKey]);

  if (!admin) {
    return (
      <div className="empty-state">
        <p className="empty-title">Command Center</p>
        <p className="muted">Command Center is available to administrators.</p>
      </div>
    );
  }

  const events = Number(summary?.events || 0);
  const hasEvents = events > 0;
  const maxTokens = Math.max(1, ...powerUsers.map((u) => Number(u.total_tokens || 0)));
  const maxActive = Math.max(1, ...activeSeries.map((d) => Number(d.active_users || 0)));

  return (
    <div className="stack cc-shell">
      <p className="muted">
        Local usage from <code>/v1/admin/usage</code> (ids + counts only). No
        external analytics egress.
      </p>

      <div className="cc-filters row">
        <label className="field">
          Window
          <select
            value={windowKey}
            onChange={(e) => setWindowKey(e.target.value as WindowKey)}
            aria-label="Usage window"
          >
            <option value="week">Week</option>
            <option value="month">Month</option>
            <option value="quarter">Quarter</option>
          </select>
        </label>
        <label className="field">
          User id
          <input
            value={userId}
            onChange={(e) => setUserId(e.target.value)}
            placeholder="Optional user_id"
            aria-label="Filter by user_id"
            autoComplete="off"
          />
        </label>
        <label className="field">
          Group id
          <input
            value={groupId}
            onChange={(e) => setGroupId(e.target.value)}
            placeholder="Optional group_id"
            aria-label="Filter by group_id"
            autoComplete="off"
          />
        </label>
        <label className="field">
          Model name
          <input
            value={modelName}
            onChange={(e) => setModelName(e.target.value)}
            placeholder="Optional model_name"
            aria-label="Filter by model_name"
            autoComplete="off"
          />
        </label>
      </div>

      <Err text={error} />

      {loading && !summary && !error ? <Note>Loading usage…</Note> : null}

      {!error && !loading && !hasEvents ? (
        <div className="empty-state">
          <p className="empty-title">No usage yet</p>
          <p className="muted">
            No usage in this window yet. Events appear after chat/orchestrate
            turns.
          </p>
        </div>
      ) : null}

      {!error && hasEvents ? (
        <div className="cc-metrics" aria-label="Usage summary">
          <div className="cc-metric">
            <span className="cc-metric-label">Events</span>
            <span className="cc-metric-value">{formatCount(summary?.events)}</span>
          </div>
          <div className="cc-metric">
            <span className="cc-metric-label">Prompt tokens</span>
            <span className="cc-metric-value">
              {formatCount(summary?.prompt_tokens)}
            </span>
          </div>
          <div className="cc-metric">
            <span className="cc-metric-label">Completion tokens</span>
            <span className="cc-metric-value">
              {formatCount(summary?.completion_tokens)}
            </span>
          </div>
          <div className="cc-metric">
            <span className="cc-metric-label">Unique users</span>
            <span className="cc-metric-value">
              {formatCount(summary?.unique_users)}
            </span>
          </div>
          <div className="cc-metric">
            <span className="cc-metric-label">Unique models</span>
            <span className="cc-metric-value">
              {formatCount(summary?.unique_models)}
            </span>
          </div>
        </div>
      ) : null}

      {loading && summary ? <Note>Refreshing…</Note> : null}

      <section className="cc-card" aria-labelledby="cc-power-title">
        <h2 id="cc-power-title" className="empty-title">
          Top Power Users
        </h2>
        {!error && powerUsers.length === 0 ? (
          <div className="empty-state">
            <p className="muted">No user usage in this window yet.</p>
          </div>
        ) : null}
        {!error && powerUsers.length > 0 ? (
          <ul className="cc-bars" aria-label="Top power users by tokens">
            {powerUsers.map((row) => {
              const tokens = Number(row.total_tokens || 0);
              const pct = Math.max(4, Math.round((tokens / maxTokens) * 100));
              return (
                <li key={row.user_id || userLabel(row)} className="cc-bar-row">
                  <div className="cc-bar-meta">
                    <span className="cc-bar-label" title={row.user_id || ""}>
                      {userLabel(row)}
                    </span>
                    <span className="cc-bar-value">
                      {formatCount(tokens)} tokens · {formatCount(row.events)}{" "}
                      events
                    </span>
                  </div>
                  <div className="cc-bar-track" aria-hidden>
                    <div className="cc-bar-fill" style={{ width: `${pct}%` }} />
                  </div>
                </li>
              );
            })}
          </ul>
        ) : null}
      </section>

      <section className="cc-card" aria-labelledby="cc-active-title">
        <h2 id="cc-active-title" className="empty-title">
          Active Users history
        </h2>
        {!error && activeSeries.length === 0 ? (
          <div className="empty-state">
            <p className="muted">No daily active-user history in this window yet.</p>
          </div>
        ) : null}
        {!error && activeSeries.length > 0 ? (
          <div className="cc-history" aria-label="Active users by day">
            {activeSeries.map((d) => {
              const n = Number(d.active_users || 0);
              const pct = Math.max(6, Math.round((n / maxActive) * 100));
              return (
                <div key={d.day || String(n)} className="cc-history-col">
                  <div className="cc-history-value">{formatCount(n)}</div>
                  <div className="cc-history-track" aria-hidden>
                    <div className="cc-history-fill" style={{ height: `${pct}%` }} />
                  </div>
                  <div className="cc-history-day">{(d.day || "").slice(5)}</div>
                </div>
              );
            })}
          </div>
        ) : null}
      </section>

      <section className="cc-card" aria-labelledby="cc-matters-title">
        <h2 id="cc-matters-title" className="empty-title">
          Matters managed / resolved
        </h2>
        {!error && matterOverview ? (
          <div className="cc-metrics" aria-label="Matter overview">
            <div className="cc-metric">
              <span className="cc-metric-label">Managed (window)</span>
              <span className="cc-metric-value">
                {formatCount(matterOverview.matters_managed)}
              </span>
            </div>
            <div className="cc-metric">
              <span className="cc-metric-label">Resolved (window)</span>
              <span className="cc-metric-value">
                {formatCount(matterOverview.matters_resolved)}
              </span>
            </div>
            <div className="cc-metric">
              <span className="cc-metric-label">Open (all)</span>
              <span className="cc-metric-value">
                {formatCount(matterOverview.matters_open)}
              </span>
            </div>
            <div className="cc-metric">
              <span className="cc-metric-label">With usage</span>
              <span className="cc-metric-value">
                {formatCount(matterOverview.matters_with_usage)}
              </span>
            </div>
            <div className="cc-metric">
              <span className="cc-metric-label">Files total</span>
              <span className="cc-metric-value">
                {formatCount(matterOverview.files_total)}
              </span>
            </div>
          </div>
        ) : null}
        {!error && !matterOverview && !loading ? (
          <div className="empty-state">
            <p className="muted">No matter overview available.</p>
          </div>
        ) : null}
      </section>

      <section className="cc-card" aria-labelledby="cc-files-title">
        <h2 id="cc-files-title" className="empty-title">
          Files per Matter
        </h2>
        {!error && filesPerMatter.length === 0 ? (
          <div className="empty-state">
            <p className="muted">No matters/files to list yet.</p>
          </div>
        ) : null}
        {!error && filesPerMatter.length > 0 ? (
          <ul className="cc-bars" aria-label="Files per matter">
            {filesPerMatter.map((row) => {
              const maxFiles = Math.max(
                1,
                ...filesPerMatter.map((r) => Number(r.file_count || 0)),
              );
              const n = Number(row.file_count || 0);
              const pct = Math.max(4, Math.round((n / maxFiles) * 100));
              const label = (row.title || "").trim() || shortId(row.matter_id);
              return (
                <li key={row.matter_id || label} className="cc-bar-row">
                  <div className="cc-bar-meta">
                    <span className="cc-bar-label" title={row.matter_id || ""}>
                      {label}
                      {row.status ? (
                        <span className="muted"> · {row.status}</span>
                      ) : null}
                    </span>
                    <span className="cc-bar-value">{formatCount(n)} files</span>
                  </div>
                  <div className="cc-bar-track" aria-hidden>
                    <div className="cc-bar-fill" style={{ width: `${pct}%` }} />
                  </div>
                </li>
              );
            })}
          </ul>
        ) : null}
      </section>

      <section className="cc-card" aria-labelledby="cc-matter-usage-title">
        <h2 id="cc-matter-usage-title" className="empty-title">
          Usage by Matter
        </h2>
        {!error && matterUsage.length === 0 ? (
          <div className="empty-state">
            <p className="muted">No matter-scoped usage in this window yet.</p>
          </div>
        ) : null}
        {!error && matterUsage.length > 0 ? (
          <ul className="cc-bars" aria-label="Usage by matter">
            {matterUsage.map((row) => {
              const maxTok = Math.max(
                1,
                ...matterUsage.map((r) => Number(r.total_tokens || 0)),
              );
              const tokens = Number(row.total_tokens || 0);
              const pct = Math.max(4, Math.round((tokens / maxTok) * 100));
              const label = (row.title || "").trim() || shortId(row.matter_id);
              return (
                <li key={row.matter_id || label} className="cc-bar-row">
                  <div className="cc-bar-meta">
                    <span className="cc-bar-label" title={row.matter_id || ""}>
                      {label}
                    </span>
                    <span className="cc-bar-value">
                      {formatCount(tokens)} tokens · {formatCount(row.events)}{" "}
                      events
                    </span>
                  </div>
                  <div className="cc-bar-track" aria-hidden>
                    <div className="cc-bar-fill" style={{ width: `${pct}%` }} />
                  </div>
                </li>
              );
            })}
          </ul>
        ) : null}
      </section>
    </div>
  );
}
