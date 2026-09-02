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

export function CommandCenterPane({ admin }: { admin: boolean }) {
  const [windowKey, setWindowKey] = useState<WindowKey>("week");
  const [userId, setUserId] = useState("");
  const [groupId, setGroupId] = useState("");
  const [modelName, setModelName] = useState("");
  const [summary, setSummary] = useState<UsageSummary | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");

  const queryKey = useMemo(
    () =>
      [
        windowKey,
        userId.trim(),
        groupId.trim(),
        modelName.trim(),
      ].join("|"),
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

    api<UsageSummary>(`/admin/usage/summary?${params.toString()}`)
      .then((r) => {
        if (!cancelled) setSummary(r || null);
      })
      .catch((err) => {
        if (cancelled) return;
        setSummary(null);
        const msg = err instanceof Error ? err.message : "load failed";
        const lower = msg.toLowerCase();
        if (
          lower.includes("403") ||
          lower.includes("forbidden") ||
          lower.includes("not allowed") ||
          lower.includes("app_admin") ||
          lower.includes("admin")
        ) {
          setError(
            msg.includes("Forbidden") || msg.includes("403")
              ? msg
              : `Forbidden — Command Center requires app_admin. ${msg}`,
          );
        } else {
          setError(msg);
        }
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

      <section className="cc-card" aria-labelledby="cc-users-title">
        <h2 id="cc-users-title" className="empty-title">
          Top Power Users / Active Users
        </h2>
        <div className="empty-state">
          <p className="muted">Charts land in a later cut.</p>
        </div>
      </section>

      <section className="cc-card" aria-labelledby="cc-matters-title">
        <h2 id="cc-matters-title" className="empty-title">
          Matters &amp; files
        </h2>
        <div className="empty-state">
          <p className="muted">Matter metrics land in a later cut.</p>
        </div>
      </section>
    </div>
  );
}
