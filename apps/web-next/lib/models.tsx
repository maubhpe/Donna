"use client";

import { useEffect, useState } from "react";
import { Button } from "@/components/ui/button";
import { Switch } from "@/components/ui/switch";
import { api } from "./api";
import { Pencil } from "./icons";

type Role = "assistant" | "worker" | "embedder";

type ProviderModel = { id: string; name: string; kind?: string };

type ProviderRow = {
  id: string;
  name: string;
  enabled?: boolean;
  models: ProviderModel[];
};

type RoleAssign = {
  providers: Record<string, boolean>;
  models: { provider_id: string; name: string; enabled: boolean }[];
};

type Snapshot = {
  providers: ProviderRow[];
  assignments: Record<Role, RoleAssign>;
};

const ROLES: { id: Role; title: string }[] = [
  { id: "assistant", title: "Assistant" },
  { id: "worker", title: "Worker" },
  { id: "embedder", title: "Embedder" },
];

const TITLE_EMPTY = "Add a Model Provider to access Models";
const TITLE_READY = "Assign Models to each Agent";
const EMBED_WARN =
  "Changing the embedder model can disrupt existing embeddings. Accept to continue, or Cancel to keep the current model.";

function Err({ text }: { text: string }) {
  return text ? (
    <p className="danger" role="alert">
      {text}
    </p>
  ) : null;
}

function emptyAssign(): RoleAssign {
  return { providers: {}, models: [] };
}

function isProviderOn(assign: RoleAssign | undefined, providerId: string): boolean {
  return Boolean(assign?.providers?.[providerId]);
}

function isModelOn(assign: RoleAssign | undefined, providerId: string, name: string): boolean {
  return Boolean(assign?.models?.some((m) => m.provider_id === providerId && m.name === name && m.enabled));
}

function enabledCount(assign: RoleAssign | undefined, providerId: string, names: string[]): number {
  return names.filter((n) => isModelOn(assign, providerId, n)).length;
}

function currentEmbed(assign: RoleAssign | undefined): { provider_id: string; name: string } | null {
  const hit = (assign?.models || []).find((m) => m.enabled);
  return hit ? { provider_id: hit.provider_id, name: hit.name } : null;
}

export function ModelsPane({ onTitle }: { onTitle?: (title: string) => void }) {
  const [error, setError] = useState("");
  const [pending, setPending] = useState(false);
  const [snap, setSnap] = useState<Snapshot>({
    providers: [],
    assignments: { assistant: emptyAssign(), worker: emptyAssign(), embedder: emptyAssign() },
  });
  const [expanded, setExpanded] = useState<Record<Role, string | null>>({
    assistant: null,
    worker: null,
    embedder: null,
  });
  const [embedWarn, setEmbedWarn] = useState<null | {
    provider_id: string;
    model_name?: string;
    provider_enabled?: boolean;
    model_enabled?: boolean;
  }>(null);
  const [loaded, setLoaded] = useState(false);

  const providers = snap.providers || [];

  useEffect(() => {
    if (!loaded) return;
    onTitle?.(providers.length ? TITLE_READY : TITLE_EMPTY);
  }, [loaded, providers.length, onTitle]);

  async function reload() {
    const r = await api<Snapshot>("/admin/models");
    setSnap({
      providers: r.providers || [],
      assignments: {
        assistant: r.assignments?.assistant || emptyAssign(),
        worker: r.assignments?.worker || emptyAssign(),
        embedder: r.assignments?.embedder || emptyAssign(),
      },
    });
    setLoaded(true);
  }

  useEffect(() => {
    reload().catch((err) => {
      setError(err instanceof Error ? err.message : "load failed");
      setLoaded(true);
    });
  }, []);

  async function patch(body: Record<string, unknown>) {
    setError("");
    setPending(true);
    try {
      const r = await api<Snapshot>("/admin/models", {
        method: "PATCH",
        body: JSON.stringify(body),
      });
      setSnap({
        providers: r.providers || [],
        assignments: {
          assistant: r.assignments?.assistant || emptyAssign(),
          worker: r.assignments?.worker || emptyAssign(),
          embedder: r.assignments?.embedder || emptyAssign(),
        },
      });
    } catch (err) {
      setError(err instanceof Error ? err.message : "save failed");
    } finally {
      setPending(false);
    }
  }

  function requestEmbedChange(next: {
    provider_id: string;
    model_name?: string;
    provider_enabled?: boolean;
    model_enabled?: boolean;
  }) {
    const cur = currentEmbed(snap.assignments.embedder);
    const changingModel =
      next.model_name != null &&
      Boolean(cur) &&
      (next.model_enabled
        ? cur!.provider_id !== next.provider_id || cur!.name !== next.model_name
        : cur!.provider_id === next.provider_id && cur!.name === next.model_name);
    const disablingHolder =
      next.provider_enabled === false && cur != null && cur.provider_id === next.provider_id;
    if (changingModel || disablingHolder) {
      setEmbedWarn(next);
      return;
    }
    void patch({ role: "embedder", ...next });
  }

  return (
    <div className="models-pane">
      <Err text={error} />
      {embedWarn ? (
        <div className="matter-confirm models-embed-warn" role="alertdialog" aria-label="Confirm embedder change">
          <p className="empty-title" style={{ fontSize: "1.05rem" }}>
            Change embedder model?
          </p>
          <p className="muted">{EMBED_WARN}</p>
          <div className="row matters-toolbar">
            <Button
              type="button"
              disabled={pending}
              onClick={() => {
                const next = embedWarn;
                setEmbedWarn(null);
                void patch({ role: "embedder", ...next });
              }}
            >
              Accept
            </Button>
            <Button variant="secondary" type="button" disabled={pending} onClick={() => setEmbedWarn(null)}>
              Cancel
            </Button>
          </div>
        </div>
      ) : null}
      <div className="models-split">
        {ROLES.map((col) => (
          <RoleColumn
            key={col.id}
            role={col.id}
            title={col.title}
            providers={providers}
            assign={snap.assignments[col.id]}
            expandedId={expanded[col.id]}
            pending={pending}
            onToggleExpand={(id) =>
              setExpanded((cur) => ({ ...cur, [col.id]: cur[col.id] === id ? null : id }))
            }
            onProvider={(providerId, enabled) => {
              if (col.id === "embedder") {
                requestEmbedChange({ provider_id: providerId, provider_enabled: enabled });
                return;
              }
              void patch({ role: col.id, provider_id: providerId, provider_enabled: enabled });
            }}
            onModel={(providerId, name, enabled) => {
              if (col.id === "embedder") {
                requestEmbedChange({ provider_id: providerId, model_name: name, model_enabled: enabled });
                return;
              }
              void patch({ role: col.id, provider_id: providerId, model_name: name, model_enabled: enabled });
            }}
            onAll={(providerId) => void patch({ role: col.id, provider_id: providerId, set_all: true })}
            onNone={(providerId) => void patch({ role: col.id, provider_id: providerId, set_none: true })}
          />
        ))}
      </div>
    </div>
  );
}

function RoleColumn({
  role,
  title,
  providers,
  assign,
  expandedId,
  pending,
  onToggleExpand,
  onProvider,
  onModel,
  onAll,
  onNone,
}: {
  role: Role;
  title: string;
  providers: ProviderRow[];
  assign: RoleAssign;
  expandedId: string | null;
  pending: boolean;
  onToggleExpand: (id: string) => void;
  onProvider: (id: string, enabled: boolean) => void;
  onModel: (providerId: string, name: string, enabled: boolean) => void;
  onAll: (providerId: string) => void;
  onNone: (providerId: string) => void;
}) {
  const showBulk = role === "assistant";
  const rows = providers;
  return (
    <section className="provider-col">
      <p className="provider-lead">{title}</p>
      <article className="provider-card models-chip">
        {rows.length === 0 ? <p className="muted">No providers</p> : null}
        <div className="admin-card-list">
          {rows.map((p) => {
            const names = (p.models || []).map((m) => m.name).filter(Boolean);
            const on = isProviderOn(assign, p.id);
            const enabled = enabledCount(assign, p.id, names);
            const open = expandedId === p.id;
            return (
              <article key={p.id} className={`admin-card${open ? " admin-card-open" : ""}`}>
                <div className="admin-card-head">
                  <div className="admin-card-titleblock">
                    <span className="admin-card-name">{p.name || "Provider"}</span>
                    <span className="admin-card-status">
                      {names.length} model{names.length === 1 ? "" : "s"} available, {enabled} model
                      {enabled === 1 ? "" : "s"} enabled
                    </span>
                  </div>
                  <div className="models-card-actions">
                    <Switch
                      checked={on}
                      disabled={pending}
                      aria-label={`${on ? "Disable" : "Enable"} ${p.name || "provider"} for ${title}`}
                      onCheckedChange={(next) => onProvider(p.id, next)}
                    />
                    <Button
                      variant="secondary"
                      className="icon-btn"
                      type="button"
                      aria-label={open ? "Collapse models" : "Expand models"}
                      aria-expanded={open}
                      onClick={() => onToggleExpand(p.id)}
                    >
                      <Pencil />
                    </Button>
                  </div>
                </div>
                {open ? (
                  <div className="admin-card-body">
                    {showBulk ? (
                      <div className="models-bulk">
                        <Button variant="secondary" size="sm" type="button" disabled={pending || !names.length} onClick={() => onAll(p.id)}>
                          All
                        </Button>
                        <Button variant="secondary" size="sm" type="button" disabled={pending || !names.length} onClick={() => onNone(p.id)}>
                          None
                        </Button>
                      </div>
                    ) : null}
                    {names.length === 0 ? <p className="muted">No models</p> : null}
                    {names.map((name) => {
                      const modelOn = isModelOn(assign, p.id, name);
                      return (
                        <div key={name} className="models-model-row">
                          <span className="models-model-name">{name}</span>
                          <Switch
                            checked={modelOn}
                            disabled={pending}
                            aria-label={`${modelOn ? "Disable" : "Enable"} ${name} for ${title}`}
                            onCheckedChange={(next) => onModel(p.id, name, next)}
                          />
                        </div>
                      );
                    })}
                  </div>
                ) : null}
              </article>
            );
          })}
        </div>
      </article>
    </section>
  );
}
