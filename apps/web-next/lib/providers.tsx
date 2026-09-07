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

type EditState = {
  url: string;
  key: string;
  chatModel: string;
  embedModel: string;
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

function chatModelsOf(p: ProviderRow): string[] {
  return (p.models || []).filter((m) => (m.kind || "chat") !== "embed").map((m) => m.name);
}

function embedModelsOf(p: ProviderRow): string[] {
  const embeds = (p.models || []).filter((m) => m.kind === "embed").map((m) => m.name);
  return embeds.length ? embeds : (p.models || []).map((m) => m.name);
}

function savedEmbedOf(p: ProviderRow): string {
  return (p.models || []).find((m) => m.kind === "embed")?.name || "";
}

/** Discover URL; pass embed so server marks kind=embed and does not wipe the choice. */
function discoverUrl(providerId: string, embedModel?: string): string {
  const base = `/admin/providers/${providerId}/discover`;
  const embed = (embedModel || "").trim();
  if (!embed) return base;
  return `${base}?embed_model=${encodeURIComponent(embed)}`;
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
  const [embedModel, setEmbedModel] = useState("");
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
    const chief = (agents.agents || []).find((a) => a.kind === "chief_of_staff") || null;
    setCos(chief);
    setEdits((prev) => {
      const next: typeof prev = {};
      for (const p of list) {
        const chats = chatModelsOf(p);
        const embeds = embedModelsOf(p);
        const savedEmbed = savedEmbedOf(p);
        const prevEdit = prev[p.id];
        const chosenChat =
          prevEdit?.chatModel ||
          (chief?.provider_id === p.id ? chief.model_name || "" : "") ||
          chats[0] ||
          p.models[0]?.name ||
          "";
        // Prefer DB kind=embed so reopen/refresh shows the saved Embed, not models[0].
        const chosenEmbed = savedEmbed || prevEdit?.embedModel || embeds[0] || "";
        next[p.id] = {
          url: prevEdit?.url ?? p.base_url,
          key: prevEdit?.key ?? (p.has_key ? KEY_MASK : ""),
          chatModel: chosenChat,
          embedModel: chosenEmbed,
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
      setModel((cur) => (found.includes(cur) ? cur : found[0] || ""));
      setEmbedModel((cur) => (found.includes(cur) ? cur : found[0] || ""));
      setNote(found.length ? `Found ${found.length} model${found.length === 1 ? "" : "s"}` : "Connected, no models listed");
    } catch (err) {
      setModels([]);
      setModel("");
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
            chatModel: found.includes(now.chatModel) ? now.chatModel : found[0] || "",
            embedModel: found.includes(now.embedModel) ? now.embedModel : found[0] || "",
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
      const chosenEmbed = embedModel || names[0] || "";
      try {
        const disc = await api<{ models: string[] }>(discoverUrl(created.provider.id, chosenEmbed));
        names = disc.models || names;
      } catch (err) {
        setNote(err instanceof Error ? `Saved, discover failed: ${err.message}` : "Saved, discover failed");
        if (chosenEmbed) {
          try {
            await api(`/admin/providers/${created.provider.id}`, {
              method: "PATCH",
              body: JSON.stringify({
                name: `Local ${rows.length + 1}`,
                kind: "openai_compatible",
                base_url: url.trim(),
                api_key: "",
                enabled: true,
                embed_model: chosenEmbed,
              }),
            });
          } catch {
            /* best-effort embed persist when discover failed */
          }
        }
      }
      const chosen = model || names[0] || "";
      if (bindNew && chosen) await bindCos(created.provider.id, chosen);
      if (chosenEmbed) setEmbedModel(chosenEmbed);
      setModels(names);
      if (chosen) setModel(chosen);
      if (!note) setNote("Provider added");
      setCreating(false);
      setBindNew(false);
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
    const prevEmbed = row ? savedEmbedOf(row) || "" : "";
    setError("");
    setNote("");
    setPending(true);
    try {
      const chosenEmbed = edit.embedModel || "";
      await api(`/admin/providers/${id}`, {
        method: "PATCH",
        body: JSON.stringify({
          name: row?.name || "Local",
          kind: row?.kind || "openai_compatible",
          base_url: edit.url.trim(),
          api_key: edit.key === KEY_MASK ? "" : edit.key,
          enabled: true,
          embed_model: chosenEmbed,
        }),
      });
      let names = edit.models.length ? edit.models : (row?.models || []).map((m) => m.name);
      try {
        const disc = await api<{ models: string[] }>(discoverUrl(id, chosenEmbed));
        names = disc.models || names;
      } catch (err) {
        const msg = err instanceof Error ? err.message : "discover failed";
        setEdits((cur) => ({ ...cur, [id]: { ...edit, discoverError: msg, models: names } }));
      }
      const chosen = names.includes(edit.chatModel) ? edit.chatModel : names[0] || "";
      if (edit.bindAssistant && chosen) await bindCos(id, chosen);
      const embedChanged = Boolean(edit.embedModel && prevEmbed && edit.embedModel !== prevEmbed);
      setNote(
        embedChanged
          ? "Provider updated. Changing the embed model requires a Qdrant re-ingest of the vault."
          : "Provider updated",
      );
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
              Chat model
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
            <label className="field">
              Embed model
              <select value={embedModel} onChange={(e) => setEmbedModel(e.target.value)} disabled={!models.length}>
                {models.length ? (
                  models.map((m) => (
                    <option key={`e-${m}`} value={m}>
                      {m}
                    </option>
                  ))
                ) : (
                  <option value="">No models</option>
                )}
              </select>
            </label>
            <label className="field">
              <input type="checkbox" checked={bindNew} onChange={(e) => setBindNew(e.target.checked)} /> Bind Legal
              Assistant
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
          const edit =
            edits[p.id] ||
            ({
              url: p.base_url,
              key: p.has_key ? KEY_MASK : "",
              chatModel: "",
              embedModel: "",
              bindAssistant: false,
              discoverError: "",
              models: (p.models || []).map((m) => m.name),
            } satisfies EditState);
          const options = Array.from(new Set([...edit.models, ...(p.models || []).map((m) => m.name), edit.chatModel, edit.embedModel].filter(Boolean)));
          const embedChanged = Boolean(edit.embedModel && savedEmbedOf(p) && savedEmbedOf(p) !== edit.embedModel);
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
                    Chat model
                    <select
                      value={edit.chatModel}
                      onChange={(e) => setEdits((cur) => ({ ...cur, [p.id]: { ...edit, chatModel: e.target.value } }))}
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
                  <label className="field">
                    Embed model
                    <select
                      value={edit.embedModel}
                      onChange={(e) => setEdits((cur) => ({ ...cur, [p.id]: { ...edit, embedModel: e.target.value } }))}
                      disabled={!options.length}
                    >
                      {options.length ? (
                        options.map((m) => (
                          <option key={`emb-${m}`} value={m}>
                            {m}
                          </option>
                        ))
                      ) : (
                        <option value="">No models</option>
                      )}
                    </select>
                  </label>
                  {embedChanged || (edit.embedModel && savedEmbedOf(p) && edit.embedModel !== savedEmbedOf(p)) ? (
                    <p className="danger" role="status">
                      Changing the embed model requires a Qdrant re-ingest of the vault.
                    </p>
                  ) : null}
                  <label className="field">
                    <input
                      type="checkbox"
                      checked={edit.bindAssistant}
                      onChange={(e) => setEdits((cur) => ({ ...cur, [p.id]: { ...edit, bindAssistant: e.target.checked } }))}
                    />{" "}
                    Bind Legal Assistant
                  </label>
                  {edit.discoverError ? (
                    <p className="danger" role="alert">
                      {edit.discoverError}
                    </p>
                  ) : null}
                  <div className="row">
                    <button className="btn" type="button" disabled={pending || !edit.url.trim()} onClick={() => void testExisting(p.id)}>
                      Test Provider
                    </button>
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
