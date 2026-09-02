"use client";

import { useEffect, useState } from "react";
import { api } from "./api";
import { Pencil } from "./icons";

const DEFAULT_URL = "http://localhost:11434/v1";
const DEFAULT_KEY = "DUMMY_API_KEY";
const KEY_MASK = "••••••••";

type ProviderRow = {
  id: string;
  name: string;
  kind?: string;
  base_url: string;
  enabled?: boolean;
  has_key?: boolean;
  models: { id: string; name: string; kind?: string }[];
};

type AgentRow = {
  id: string;
  name: string;
  kind: string;
  worker_type?: string;
  instructions?: string;
  provider_id?: string | null;
  model_name?: string;
  fallback_provider_id?: string | null;
  fallback_model_name?: string;
  enabled?: boolean;
  idle?: boolean;
  skill_ids?: string[];
};

function Err({ text }: { text: string }) {
  return text ? (
    <p className="danger" role="alert">
      {text}
    </p>
  ) : null;
}

function providerStatus(p: ProviderRow, cos: AgentRow | null): string {
  const bits: string[] = [];
  if (p.enabled === false) bits.push("Disabled");
  else bits.push("Enabled");
  const n = (p.models || []).length;
  bits.push(n ? `${n} model${n === 1 ? "" : "s"}` : "No models");
  if (cos?.provider_id === p.id) bits.push("Legal Assistant");
  return bits.join(" · ");
}

async function bindCos(providerId: string, modelName: string) {
  const listed = await api<{ agents: AgentRow[] }>("/agents");
  const cos = (listed.agents || []).find((a) => a.kind === "chief_of_staff");
  if (!cos) return;
  await api(`/agents/${cos.id}`, {
    method: "PATCH",
    body: JSON.stringify({
      name: cos.name,
      kind: cos.kind,
      worker_type: cos.worker_type || "chief_of_staff",
      instructions: cos.instructions || "",
      provider_id: providerId,
      model_name: modelName,
      fallback_provider_id: cos.fallback_provider_id || null,
      fallback_model_name: cos.fallback_model_name || "",
      enabled: cos.enabled !== false,
      idle: cos.idle !== false,
      skill_ids: cos.skill_ids || [],
    }),
  });
}

export function ProvidersPane() {
  const [error, setError] = useState("");
  const [note, setNote] = useState("");
  const [rows, setRows] = useState<ProviderRow[]>([]);
  const [cos, setCos] = useState<AgentRow | null>(null);
  const [url, setUrl] = useState(DEFAULT_URL);
  const [key, setKey] = useState(DEFAULT_KEY);
  const [models, setModels] = useState<string[]>([]);
  const [model, setModel] = useState("");
  const [pending, setPending] = useState(false);
  const [creating, setCreating] = useState(false);
  const [expandedId, setExpandedId] = useState<string | null>(null);
  const [edits, setEdits] = useState<Record<string, { url: string; key: string; model: string }>>({});

  async function reload() {
    const [prov, agents] = await Promise.all([
      api<{ providers: ProviderRow[] }>("/admin/providers"),
      api<{ agents: AgentRow[] }>("/agents").catch(() => ({ agents: [] as AgentRow[] })),
    ]);
    const list = prov.providers || [];
    setRows(list);
    const chief = (agents.agents || []).find((a) => a.kind === "chief_of_staff") || null;
    setCos(chief);
    setEdits((prev) => {
      const next: typeof prev = {};
      for (const p of list) {
        const chosen =
          prev[p.id]?.model ||
          (chief?.provider_id === p.id ? chief.model_name || "" : "") ||
          p.models[0]?.name ||
          "";
        next[p.id] = {
          url: prev[p.id]?.url ?? p.base_url,
          key: prev[p.id]?.key ?? (p.has_key ? KEY_MASK : ""),
          model: chosen,
        };
      }
      return next;
    });
  }

  useEffect(() => {
    reload().catch((err) => setError(err instanceof Error ? err.message : "load failed"));
  }, []);

  async function testProvider() {
    setError("");
    setNote("");
    setPending(true);
    try {
      const r = await api<{ models: string[] }>("/admin/providers/test", {
        method: "POST",
        body: JSON.stringify({ base_url: url.trim(), api_key: key }),
      });
      const found = (r.models || []).filter(Boolean);
      setModels(found);
      setModel((cur) => (found.includes(cur) ? cur : found[0] || ""));
      setNote(found.length ? `Found ${found.length} model${found.length === 1 ? "" : "s"}` : "Connected, no models listed");
    } catch (err) {
      setModels([]);
      setModel("");
      setError(err instanceof Error ? err.message : "test failed");
    } finally {
      setPending(false);
    }
  }

  async function addProvider() {
    setError("");
    setNote("");
    setPending(true);
    try {
      const created = await api<{ provider: { id: string } }>("/admin/providers", {
        method: "POST",
        body: JSON.stringify({
          name: `Local ${rows.length + 1}`,
          kind: "openai_compatible",
          base_url: url.trim(),
          api_key: key,
          enabled: true,
        }),
      });
      let names = models;
      try {
        const disc = await api<{ models: string[] }>(`/admin/providers/${created.provider.id}/discover`);
        names = disc.models || names;
      } catch {
        /* discover after save is best-effort; fail-closed allowlist lives server-side */
      }
      const chosen = model || names[0] || "";
      if (chosen) await bindCos(created.provider.id, chosen);
      setModels(names);
      if (chosen) setModel(chosen);
      setNote("Provider added");
      setCreating(false);
      setExpandedId(created.provider.id);
      await reload();
    } catch (err) {
      setError(err instanceof Error ? err.message : "add failed");
    } finally {
      setPending(false);
    }
  }

  async function modifyProvider(id: string) {
    const edit = edits[id];
    if (!edit) return;
    setError("");
    setNote("");
    setPending(true);
    try {
      const row = rows.find((p) => p.id === id);
      await api(`/admin/providers/${id}`, {
        method: "PATCH",
        body: JSON.stringify({
          name: row?.name || "Local",
          kind: row?.kind || "openai_compatible",
          base_url: edit.url.trim(),
          api_key: edit.key === KEY_MASK ? "" : edit.key,
          enabled: true,
        }),
      });
      let names = (row?.models || []).map((m) => m.name);
      try {
        const disc = await api<{ models: string[] }>(`/admin/providers/${id}/discover`);
        names = disc.models || names;
      } catch {
        /* keep listed models */
      }
      const chosen = names.includes(edit.model) ? edit.model : names[0] || "";
      if (chosen) await bindCos(id, chosen);
      setNote("Provider updated");
      await reload();
    } catch (err) {
      setError(err instanceof Error ? err.message : "modify failed");
    } finally {
      setPending(false);
    }
  }

  async function removeProvider(id: string) {
    setError("");
    setNote("");
    setPending(true);
    try {
      await api(`/admin/providers/${id}`, { method: "DELETE" });
      setNote("Provider removed");
      if (expandedId === id) setExpandedId(null);
      await reload();
    } catch (err) {
      setError(err instanceof Error ? err.message : "remove failed");
    } finally {
      setPending(false);
    }
  }

  function toggleExpand(id: string) {
    setExpandedId((cur) => (cur === id ? null : id));
    setCreating(false);
  }

  function openCreate() {
    setCreating(true);
    setExpandedId(null);
    setError("");
    setNote("");
  }

  return (
    <div className="admin-cards-pane">
      <div className="admin-cards-toolbar">
        <p className="provider-lead">Configure local model providers</p>
        <button className="btn primary" type="button" onClick={openCreate} disabled={creating}>
          New
        </button>
      </div>
      <Err text={error} />
      {note ? <p className="muted">{note}</p> : null}

      {creating ? (
        <article className="admin-card admin-card-open">
          <div className="admin-card-head">
            <div className="admin-card-titleblock">
              <span className="admin-card-name">New provider</span>
              <span className="admin-card-status">Test uses fail-closed allowlist</span>
            </div>
            <button className="btn" type="button" onClick={() => setCreating(false)} disabled={pending}>
              Cancel
            </button>
          </div>
          <div className="admin-card-body">
            <label className="field">
              URL
              <input value={url} onChange={(e) => setUrl(e.target.value)} autoComplete="off" />
            </label>
            <label className="field">
              Key
              <input value={key} onChange={(e) => setKey(e.target.value)} autoComplete="off" />
            </label>
            <label className="field">
              Models
              <select value={model} onChange={(e) => setModel(e.target.value)} disabled={!models.length}>
                {models.length ? (
                  models.map((m) => (
                    <option key={m} value={m}>
                      {m}
                    </option>
                  ))
                ) : (
                  <option value="">No models</option>
                )}
              </select>
            </label>
            <div className="row">
              <button className="btn" type="button" disabled={pending || !url.trim()} onClick={() => void testProvider()}>
                Test Provider
              </button>
              <button className="btn primary" type="button" disabled={pending || !url.trim()} onClick={() => void addProvider()}>
                Add Provider
              </button>
            </div>
          </div>
        </article>
      ) : null}

      {rows.length === 0 && !creating ? <p className="muted">None yet — use New to add a provider.</p> : null}

      <div className="admin-card-list">
        {rows.map((p) => {
          const open = expandedId === p.id;
          const edit = edits[p.id] || { url: p.base_url, key: p.has_key ? KEY_MASK : "", model: "" };
          const options = Array.from(new Set([...(p.models || []).map((m) => m.name), edit.model].filter(Boolean)));
          return (
            <article key={p.id} className={`admin-card${open ? " admin-card-open" : ""}`}>
              <div className="admin-card-head">
                <div className="admin-card-titleblock">
                  <span className="admin-card-name">{p.name || "Provider"}</span>
                  <span className="admin-card-status">{providerStatus(p, cos)}</span>
                </div>
                <button
                  className="icon-btn"
                  type="button"
                  aria-label={open ? "Collapse editor" : "Edit provider"}
                  aria-expanded={open}
                  onClick={() => toggleExpand(p.id)}
                >
                  <Pencil />
                </button>
              </div>
              {open ? (
                <div className="admin-card-body">
                  <label className="field">
                    URL
                    <input
                      value={edit.url}
                      onChange={(e) => setEdits((cur) => ({ ...cur, [p.id]: { ...edit, url: e.target.value } }))}
                      autoComplete="off"
                    />
                  </label>
                  <label className="field">
                    Key
                    <input
                      type="password"
                      value={edit.key}
                      onChange={(e) => setEdits((cur) => ({ ...cur, [p.id]: { ...edit, key: e.target.value } }))}
                      autoComplete="off"
                    />
                  </label>
                  <label className="field">
                    Model
                    <select
                      value={edit.model}
                      onChange={(e) => setEdits((cur) => ({ ...cur, [p.id]: { ...edit, model: e.target.value } }))}
                      disabled={!options.length}
                    >
                      {options.length ? (
                        options.map((m) => (
                          <option key={m} value={m}>
                            {m}
                          </option>
                        ))
                      ) : (
                        <option value="">No models</option>
                      )}
                    </select>
                  </label>
                  <div className="row">
                    <button className="btn" type="button" disabled={pending} onClick={() => void modifyProvider(p.id)}>
                      Modify
                    </button>
                    <button className="btn" type="button" disabled={pending} onClick={() => void removeProvider(p.id)}>
                      Remove
                    </button>
                  </div>
                  {cos?.provider_id === p.id && cos.model_name ? (
                    <p className="faint">Legal Assistant uses this provider · {cos.model_name}</p>
                  ) : null}
                </div>
              ) : null}
            </article>
          );
        })}
      </div>
    </div>
  );
}
