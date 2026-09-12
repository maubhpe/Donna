"use client";

import { Button } from "@/components/ui/button";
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

type EditState = {
  name: string;
  url: string;
  key: string;
  bindAssistant: boolean;
  discoverError: string;
  models: string[];
};

function Err({ text }: { text: string }) {
  return text ? (
    <p className="danger" role="alert">
      {text}
    </p>
  ) : null;
}

function suggestedName(count: number): string {
  return `Local ${count + 1}`;
}

function discoverUrl(providerId: string): string {
  return `/admin/providers/${providerId}/discover`;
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
  const cos = (listed.agents || []).find((a) => (a.kind === "legal_assistant" || a.kind === "chief_of_staff"));
  if (!cos) return;
  await api(`/agents/${cos.id}`, {
    method: "PATCH",
    body: JSON.stringify({
      name: cos.name,
      kind: cos.kind,
      worker_type: cos.worker_type || "legal_assistant",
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
  const [name, setName] = useState(suggestedName(0));
  const [url, setUrl] = useState(DEFAULT_URL);
  const [key, setKey] = useState(DEFAULT_KEY);
  const [models, setModels] = useState<string[]>([]);
  const [bindNew, setBindNew] = useState(false);
  const [pending, setPending] = useState(false);
  const [creating, setCreating] = useState(false);
  const [expandedId, setExpandedId] = useState<string | null>(null);
  const [edits, setEdits] = useState<Record<string, EditState>>({});

  async function reload() {
    const [prov, agents] = await Promise.all([
      api<{ providers: ProviderRow[] }>("/admin/providers"),
      api<{ agents: AgentRow[] }>("/agents").catch(() => ({ agents: [] as AgentRow[] })),
    ]);
    const list = prov.providers || [];
    setRows(list);
    const chief = (agents.agents || []).find((a) => (a.kind === "legal_assistant" || a.kind === "chief_of_staff")) || null;
    setCos(chief);
    setEdits((prev) => {
      const next: typeof prev = {};
      for (const p of list) {
        const prevEdit = prev[p.id];
        next[p.id] = {
          name: prevEdit?.name ?? (p.name || ""),
          url: prevEdit?.url ?? p.base_url,
          key: prevEdit?.key ?? (p.has_key ? KEY_MASK : ""),
          bindAssistant: prevEdit?.bindAssistant ?? false,
          discoverError: prevEdit?.discoverError || "",
          models: prevEdit?.models?.length ? prevEdit.models : (p.models || []).map((m) => m.name),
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
      setNote(found.length ? `Found ${found.length} model${found.length === 1 ? "" : "s"}` : "Connected, no models listed");
    } catch (err) {
      setModels([]);
      setError(err instanceof Error ? err.message : "test failed");
    } finally {
      setPending(false);
    }
  }

  async function testExisting(id: string) {
    const edit = edits[id];
    if (!edit) return;
    setError("");
    setNote("");
    setPending(true);
    setEdits((cur) => ({ ...cur, [id]: { ...edit, discoverError: "" } }));
    try {
      const r = await api<{ models: string[] }>("/admin/providers/test", {
        method: "POST",
        body: JSON.stringify({
          base_url: edit.url.trim(),
          api_key: edit.key === KEY_MASK ? "" : edit.key,
        }),
      });
      const found = (r.models || []).filter(Boolean);
      setEdits((cur) => {
        const now = cur[id] || edit;
        return {
          ...cur,
          [id]: {
            ...now,
            models: found,
            discoverError: found.length ? "" : "Connected, no models listed",
          },
        };
      });
      setNote(found.length ? `Found ${found.length} model${found.length === 1 ? "" : "s"}` : "Connected, no models listed");
    } catch (err) {
      const msg = err instanceof Error ? err.message : "test failed";
      setEdits((cur) => ({ ...cur, [id]: { ...(cur[id] || edit), discoverError: msg } }));
      setError(msg);
    } finally {
      setPending(false);
    }
  }

  async function addProvider() {
    const displayName = name.trim() || suggestedName(rows.length);
    setError("");
    setNote("");
    setPending(true);
    try {
      const created = await api<{ provider: { id: string } }>("/admin/providers", {
        method: "POST",
        body: JSON.stringify({
          name: displayName,
          kind: "openai_compatible",
          base_url: url.trim(),
          api_key: key,
          enabled: true,
        }),
      });
      let names = models;
      let savedNote = "";
      try {
        const disc = await api<{ models: string[] }>(discoverUrl(created.provider.id));
        names = disc.models || names;
      } catch (err) {
        savedNote = err instanceof Error ? `Saved, discover failed: ${err.message}` : "Saved, discover failed";
      }
      const chosen = names[0] || "";
      if (bindNew) await bindCos(created.provider.id, chosen);
      setModels(names);
      setNote(
        savedNote ||
          (names.length ? `Provider added · ${names.length} model${names.length === 1 ? "" : "s"}` : "Provider added"),
      );
      setCreating(false);
      setBindNew(false);
      setName(suggestedName(rows.length + 1));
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
    const row = rows.find((p) => p.id === id);
    const displayName = edit.name.trim() || row?.name || suggestedName(0);
    setError("");
    setNote("");
    setPending(true);
    try {
      await api(`/admin/providers/${id}`, {
        method: "PATCH",
        body: JSON.stringify({
          name: displayName,
          kind: row?.kind || "openai_compatible",
          base_url: edit.url.trim(),
          api_key: edit.key === KEY_MASK ? "" : edit.key,
          enabled: true,
        }),
      });
      let names = edit.models.length ? edit.models : (row?.models || []).map((m) => m.name);
      try {
        const disc = await api<{ models: string[] }>(discoverUrl(id));
        names = disc.models || names;
      } catch (err) {
        const msg = err instanceof Error ? err.message : "discover failed";
        setEdits((cur) => ({ ...cur, [id]: { ...edit, name: displayName, discoverError: msg, models: names } }));
      }
      const keepModel = cos?.provider_id === id ? cos.model_name || "" : "";
      const chosen = keepModel && names.includes(keepModel) ? keepModel : names[0] || "";
      if (edit.bindAssistant) await bindCos(id, chosen);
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
    setName(suggestedName(rows.length));
  }

  return (
    <div className="admin-cards-pane">
      <div className="admin-cards-toolbar">
        <Button type="button" onClick={openCreate} disabled={creating}>
          New
        </Button>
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
            <Button variant="secondary" type="button" onClick={() => setCreating(false)} disabled={pending}>
              Cancel
            </Button>
          </div>
          <div className="admin-card-body">
            <label className="field">
              Name
              <input value={name} onChange={(e) => setName(e.target.value)} autoComplete="off" />
            </label>
            <label className="field">
              URL
              <input value={url} onChange={(e) => setUrl(e.target.value)} autoComplete="off" />
            </label>
            <label className="field">
              Key
              <input value={key} onChange={(e) => setKey(e.target.value)} autoComplete="off" />
            </label>
            <label className="row" style={{ gap: "0.35rem" }}>
              <input type="checkbox" checked={bindNew} onChange={(e) => setBindNew(e.target.checked)} />
              Bind Legal Assistant
            </label>
            <div className="row">
              <Button variant="secondary" type="button" disabled={pending || !url.trim()} onClick={() => void testProvider()}>
                Test Provider
              </Button>
              <Button type="button" disabled={pending || !url.trim() || !name.trim()} onClick={() => void addProvider()}>
                Add Provider
              </Button>
            </div>
          </div>
        </article>
      ) : null}

      {rows.length === 0 && !creating ? <p className="muted">None yet — use New to add a provider.</p> : null}

      <div className="admin-card-list">
        {rows.map((p) => {
          const open = expandedId === p.id;
          const edit =
            edits[p.id] ||
            ({
              name: p.name || "",
              url: p.base_url,
              key: p.has_key ? KEY_MASK : "",
              bindAssistant: false,
              discoverError: "",
              models: (p.models || []).map((m) => m.name),
            } satisfies EditState);
          return (
            <article key={p.id} className={`admin-card${open ? " admin-card-open" : ""}`}>
              <div className="admin-card-head">
                <div className="admin-card-titleblock">
                  <span className="admin-card-name">{p.name || "Provider"}</span>
                  <span className="admin-card-status">{providerStatus(p, cos)}</span>
                </div>
                <Button variant="secondary" className="icon-btn" type="button" aria-label={open ? "Collapse editor" : "Edit provider"} aria-expanded={open} onClick={() => toggleExpand(p.id)}
                >
                  <Pencil />
                </Button>
              </div>
              {open ? (
                <div className="admin-card-body">
                  <label className="field">
                    Name
                    <input
                      value={edit.name}
                      onChange={(e) => setEdits((cur) => ({ ...cur, [p.id]: { ...edit, name: e.target.value } }))}
                      autoComplete="off"
                    />
                  </label>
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
                  <label className="row" style={{ gap: "0.35rem" }}>
                    <input
                      type="checkbox"
                      checked={edit.bindAssistant}
                      onChange={(e) => setEdits((cur) => ({ ...cur, [p.id]: { ...edit, bindAssistant: e.target.checked } }))}
                    />
                    Bind Legal Assistant
                  </label>
                  {edit.discoverError ? (
                    <p className="danger" role="alert">
                      {edit.discoverError}
                    </p>
                  ) : null}
                  <div className="row">
                    <Button variant="secondary" type="button" disabled={pending || !edit.url.trim()} onClick={() => void testExisting(p.id)}>
                      Test Provider
                    </Button>
                    <Button variant="secondary" type="button" disabled={pending || !edit.name.trim()} onClick={() => void modifyProvider(p.id)}>
                      Modify
                    </Button>
                    <Button variant="secondary" type="button" disabled={pending} onClick={() => void removeProvider(p.id)}>
                      Remove
                    </Button>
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
