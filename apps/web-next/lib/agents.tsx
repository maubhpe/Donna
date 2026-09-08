"use client";

import { Button } from "@/components/ui/button";
import { useEffect, useState } from "react";
import { api } from "./api";

/** Keep in sync with apps/api/donna_api/agent_defaults.py (F5). */
const LEGAL_ASSISTANT_INSTRUCTIONS =
  "You are the Chief of Staff. Plan, coordinate specialist workers, and answer to the User. The user always talks to you.";
const LEGAL_WORKER_INSTRUCTIONS =
  "You are the Specialist worker. Use Tools and Skills to answer to the Chief of Staff. The Chief of Staff always talks to you.";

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

type ProviderRow = {
  id: string;
  name: string;
  models: { id: string; name: string }[];
};

type Draft = {
  name: string;
  providerId: string;
  model: string;
  enabled: boolean;
  instructions: string;
};

function Err({ text }: { text: string }) {
  return text ? (
    <p className="danger" role="alert">
      {text}
    </p>
  ) : null;
}

function emptyDraft(): Draft {
  return { name: "", providerId: "", model: "", enabled: true, instructions: "" };
}

function fromRow(row: AgentRow | null, fallbackName: string, fallbackInstructions = ""): Draft {
  if (!row) return { ...emptyDraft(), name: fallbackName, instructions: fallbackInstructions };
  return {
    name: row.name || fallbackName,
    providerId: row.provider_id || "",
    model: row.model_name || "",
    enabled: row.enabled !== false,
    instructions: row.instructions || fallbackInstructions,
  };
}

function patchBody(row: AgentRow, draft: Draft, kind: string, workerType: string) {
  return {
    name: draft.name.trim() || row.name,
    kind,
    worker_type: row.worker_type || workerType,
    instructions: draft.instructions,
    provider_id: draft.providerId || null,
    model_name: draft.model,
    fallback_provider_id: row.fallback_provider_id || null,
    fallback_model_name: row.fallback_model_name || "",
    enabled: draft.enabled,
    idle: row.idle !== false,
    skill_ids: row.skill_ids || [],
  };
}

export function AgentsPane() {
  const [error, setError] = useState("");
  const [note, setNote] = useState("");
  const [pending, setPending] = useState(false);
  const [cos, setCos] = useState<AgentRow | null>(null);
  const [worker, setWorker] = useState<AgentRow | null>(null);
  const [cosDraft, setCosDraft] = useState<Draft>(fromRow(null, "Legal Assistant", LEGAL_ASSISTANT_INSTRUCTIONS));
  const [workerDraft, setWorkerDraft] = useState<Draft>(fromRow(null, "Legal Worker", LEGAL_WORKER_INSTRUCTIONS));
  const [providers, setProviders] = useState<ProviderRow[]>([]);

  async function reload() {
    const listed = await api<{ agents: AgentRow[] }>("/agents");
    let rows = listed.agents || [];
    let chief = rows.find((a) => a.kind === "chief_of_staff") || null;
    if (!chief) {
      await api("/agents", {
        method: "POST",
        body: JSON.stringify({
          name: "Legal Assistant",
          kind: "chief_of_staff",
          worker_type: "chief_of_staff",
          enabled: true,
          instructions: LEGAL_ASSISTANT_INSTRUCTIONS,
        }),
      });
      rows = (await api<{ agents: AgentRow[] }>("/agents")).agents || [];
      chief = rows.find((a) => a.kind === "chief_of_staff") || null;
    }
    let legal =
      rows.find((a) => a.kind !== "chief_of_staff" && (a.worker_type === "legal_worker" || a.name === "Legal Worker")) ||
      null;
    if (!legal) {
      await api("/agents", {
        method: "POST",
        body: JSON.stringify({
          name: "Legal Worker",
          kind: "worker",
          worker_type: "legal_worker",
          enabled: true,
          provider_id: chief?.provider_id || null,
          model_name: chief?.model_name || "",
          instructions: LEGAL_WORKER_INSTRUCTIONS,
        }),
      });
      rows = (await api<{ agents: AgentRow[] }>("/agents")).agents || [];
      legal =
        rows.find((a) => a.kind !== "chief_of_staff" && (a.worker_type === "legal_worker" || a.name === "Legal Worker")) ||
        null;
    }
    setCos(chief);
    setWorker(legal);
    setCosDraft(fromRow(chief, "Legal Assistant", LEGAL_ASSISTANT_INSTRUCTIONS));
    setWorkerDraft(fromRow(legal, "Legal Worker", LEGAL_WORKER_INSTRUCTIONS));
    const prov = await api<{ providers: ProviderRow[] }>("/admin/providers").catch(() => ({ providers: [] as ProviderRow[] }));
    setProviders(prov.providers || []);
  }

  useEffect(() => {
    reload().catch((err) => setError(err instanceof Error ? err.message : "load failed"));
  }, []);

  async function save(which: "cos" | "worker") {
    const row = which === "cos" ? cos : worker;
    const draft = which === "cos" ? cosDraft : workerDraft;
    if (!row) return;
    setError("");
    setNote("");
    setPending(true);
    try {
      await api(`/agents/${row.id}`, {
        method: "PATCH",
        body: JSON.stringify(
          patchBody(row, draft, which === "cos" ? "chief_of_staff" : "worker", which === "cos" ? "chief_of_staff" : "legal_worker"),
        ),
      });
      setNote(which === "cos" ? "Legal Assistant saved" : "Legal Worker saved");
      await reload();
    } catch (err) {
      setError(err instanceof Error ? err.message : "save failed");
    } finally {
      setPending(false);
    }
  }

  function modelSelect(draft: Draft, set: (d: Draft) => void) {
    const options: { providerId: string; name: string }[] = [];
    for (const p of providers) {
      for (const m of p.models || []) {
        if (m.name) options.push({ providerId: p.id, name: m.name });
      }
    }
    if (draft.model && !options.some((o) => o.providerId === draft.providerId && o.name === draft.model)) {
      options.unshift({ providerId: draft.providerId, name: draft.model });
    }
    const value = draft.providerId && draft.model ? `${draft.providerId}::${draft.model}` : draft.model ? `::${draft.model}` : "";
    return (
      <select
        value={value}
        onChange={(e) => {
          const raw = e.target.value;
          const idx = raw.indexOf("::");
          const providerId = idx >= 0 ? raw.slice(0, idx) : "";
          const model = idx >= 0 ? raw.slice(idx + 2) : raw;
          set({ ...draft, providerId, model });
        }}
        disabled={!options.length}
      >
        {options.length ? (
          options.map((o) => (
            <option key={`${o.providerId}::${o.name}`} value={`${o.providerId}::${o.name}`}>
              {o.name}
            </option>
          ))
        ) : (
          <option value="">No models</option>
        )}
      </select>
    );
  }

  function card(title: string, role: string, draft: Draft, set: (d: Draft) => void, which: "cos" | "worker", ready: boolean) {
    return (
      <section className="provider-col">
        <p className="provider-lead">{title}</p>
        <article className="provider-card">
          <p className="faint">{role}</p>
          <label className="field">
            Name
            <input value={draft.name} onChange={(e) => set({ ...draft, name: e.target.value })} autoComplete="off" />
          </label>
          <label className="field">
            Model
            {modelSelect(draft, set)}
          </label>
          <label className="field">
            Enabled
            <select
              value={draft.enabled ? "true" : "false"}
              onChange={(e) => set({ ...draft, enabled: e.target.value === "true" })}
            >
              <option value="true">true</option>
              <option value="false">false</option>
            </select>
          </label>
          <label className="field">
            Instructions
            <textarea
              rows={6}
              value={draft.instructions}
              onChange={(e) => set({ ...draft, instructions: e.target.value })}
            />
          </label>
          <div className="row">
            <Button type="button" disabled={pending || !ready} onClick={() => void save(which)}>
              Save
            </Button>
          </div>
        </article>
      </section>
    );
  }

  return (
    <div className="provider-split">
      {card("Legal Assistant", "Matter chat agent", cosDraft, setCosDraft, "cos", Boolean(cos))}
      {card("Legal Worker", "Specialist worker", workerDraft, setWorkerDraft, "worker", Boolean(worker))}
      <div className="provider-col" style={{ gridColumn: "1 / -1" }}>
        <Err text={error} />
        {note ? <p className="muted">{note}</p> : null}
      </div>
    </div>
  );
}