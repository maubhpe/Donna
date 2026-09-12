"use client";

import { Button } from "@/components/ui/button";
import { useEffect, useState } from "react";
import { api } from "./api";

/** Keep in sync with apps/api/donna_api/agent_defaults.py (F5). */
const LEGAL_ASSISTANT_INSTRUCTIONS =
  "You are the Chief of Staff. Analyse the User question, use your skills and tools where needed, and provide a response according to the question asked by the User.\n" +
  "Unless requested otherwise, be concise in your first response, and offer the User with the option to request further information (for example: Citations leveraged, Tables, Templates, Further Documents, etc)\n" +
  "The user talks only to you.\n" +
  "You can plan and coordinate specialist workers as required.";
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

type Draft = {
  name: string;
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
  return { name: "", instructions: "" };
}

function fromRow(row: AgentRow | null, fallbackName: string, fallbackInstructions = ""): Draft {
  if (!row) return { ...emptyDraft(), name: fallbackName, instructions: fallbackInstructions };
  return {
    name: row.name || fallbackName,
    instructions: row.instructions || fallbackInstructions,
  };
}

function patchBody(row: AgentRow, draft: Draft, kind: string, workerType: string) {
  return {
    name: draft.name.trim() || row.name,
    kind,
    worker_type: row.worker_type || workerType,
    instructions: draft.instructions,
    // Model / Enabled assignment moves to Models pack (AM2); preserve server values.
    provider_id: row.provider_id || null,
    model_name: row.model_name || "",
    fallback_provider_id: row.fallback_provider_id || null,
    fallback_model_name: row.fallback_model_name || "",
    enabled: row.enabled !== false,
    idle: row.idle !== false,
    skill_ids: row.skill_ids || [],
  };
}

/** Legal Assistant + Legal Worker chips (Name + Instructions + Save). Hosted under User Settings. */
export function AgentsPane() {
  const [error, setError] = useState("");
  const [note, setNote] = useState("");
  const [pending, setPending] = useState(false);
  const [cos, setCos] = useState<AgentRow | null>(null);
  const [worker, setWorker] = useState<AgentRow | null>(null);
  const [cosDraft, setCosDraft] = useState<Draft>(fromRow(null, "Chief of Staff", LEGAL_ASSISTANT_INSTRUCTIONS));
  const [workerDraft, setWorkerDraft] = useState<Draft>(fromRow(null, "Legal Worker", LEGAL_WORKER_INSTRUCTIONS));

  async function reload() {
    const listed = await api<{ agents: AgentRow[] }>("/agents");
    let rows = listed.agents || [];
    let chief = rows.find((a) => a.kind === "chief_of_staff") || null;
    if (!chief) {
      await api("/agents", {
        method: "POST",
        body: JSON.stringify({
          name: "Chief of Staff",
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
    setCosDraft(fromRow(chief, "Chief of Staff", LEGAL_ASSISTANT_INSTRUCTIONS));
    setWorkerDraft(fromRow(legal, "Legal Worker", LEGAL_WORKER_INSTRUCTIONS));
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

  function card(title: string, draft: Draft, set: (d: Draft) => void, which: "cos" | "worker", ready: boolean) {
    return (
      <section className="provider-col">
        <p className="provider-lead">{title}</p>
        <article className="provider-card">
          <label className="field">
            Name
            <input value={draft.name} onChange={(e) => set({ ...draft, name: e.target.value })} autoComplete="off" />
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
      {card("Legal Assistant", cosDraft, setCosDraft, "cos", Boolean(cos))}
      {card("Legal Worker", workerDraft, setWorkerDraft, "worker", Boolean(worker))}
      <div className="provider-col" style={{ gridColumn: "1 / -1" }}>
        <Err text={error} />
        {note ? <p className="muted">{note}</p> : null}
      </div>
    </div>
  );
}
