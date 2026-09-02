"use client";

import { FormEvent, useCallback, useEffect, useRef, useState } from "react";
import { api } from "./api";
import { type MatterRow, touchRecent } from "./recents";
import { streamChat, type ChatEvent } from "./stream";

type AgentRow = {
  id: string;
  name: string;
  kind: string;
  model_name?: string;
  enabled?: boolean;
};

type Msg = { id: string; role: string; content: string };

type PlanStep = { id: string; worker_type?: string; instruction?: string; status?: string };

export function LegalAssistant() {
  const [error, setError] = useState("");
  const [ready, setReady] = useState(false);
  const [matterId, setMatterId] = useState("");
  const [convoId, setConvoId] = useState("");
  const [model, setModel] = useState("unconfigured");
  const [models, setModels] = useState<string[]>(["unconfigured"]);
  const [messages, setMessages] = useState<Msg[]>([]);
  const [draft, setDraft] = useState("");
  const [pending, setPending] = useState(false);
  const [runId, setRunId] = useState("");
  const [planSteps, setPlanSteps] = useState<PlanStep[]>([]);
  const [planStatus, setPlanStatus] = useState("");
  const bottom = useRef<HTMLDivElement>(null);

  useEffect(() => {
    bottom.current?.scrollIntoView({ block: "end" });
  }, [messages, pending, planSteps]);

  const boot = useCallback(async () => {
    setError("");
    const agentsRes = await api<{ agents: AgentRow[] }>("/agents").catch(() => ({ agents: [] as AgentRow[] }));
    let agents = agentsRes.agents || [];
    let cos = agents.find((a) => a.kind === "chief_of_staff" && a.enabled !== false);
    if (!cos) {
      try {
        await api("/agents", {
          method: "POST",
          body: JSON.stringify({
            name: "Legal Assistant",
            kind: "chief_of_staff",
            worker_type: "chief_of_staff",
            enabled: true,
          }),
        });
        agents = (await api<{ agents: AgentRow[] }>("/agents")).agents || [];
        cos = agents.find((a) => a.kind === "chief_of_staff");
      } catch (err) {
        setError(err instanceof Error ? err.message : "Chief of Staff is not configured");
      }
    }
    const names = Array.from(
      new Set(agents.map((a) => a.model_name).filter((n): n is string => Boolean(n))),
    );
    setModels(names.length ? names : ["unconfigured"]);
    if (cos?.model_name) setModel(cos.model_name);

    const listed = await api<{ matters: MatterRow[] }>("/matters");
    let matter = (listed.matters || []).find((m) => m.title === "Legal Assistant") || listed.matters?.[0];
    if (!matter) {
      const created = await api<{ matter: { id: string; title: string } }>("/matters", {
        method: "POST",
        body: JSON.stringify({ title: "Legal Assistant" }),
      });
      matter = { id: created.matter.id, title: created.matter.title };
    }
    setMatterId(matter.id);
    touchRecent(matter.id);

    const convos = await api<{ conversations: { id: string; model_name?: string }[] }>(
      `/matters/${matter.id}/conversations`,
    );
    const latest = (convos.conversations || []).at(-1);
    if (latest) {
      setConvoId(latest.id);
      if (latest.model_name) setModel(latest.model_name);
      const hist = await api<{ messages: Msg[]; model_name?: string }>(`/conversations/${latest.id}/messages`);
      setMessages(hist.messages || []);
      if (hist.model_name) setModel(hist.model_name);
    }
    setReady(true);
  }, []);

  useEffect(() => {
    boot().catch((err) => setError(err instanceof Error ? err.message : "load failed"));
  }, [boot]);

  async function send(extra: Record<string, unknown> = {}) {
    if (!matterId) return;
    const text = typeof extra.text === "string" ? extra.text : draft.trim();
    if (!text && !extra.action) return;
    setError("");
    setPending(true);
    if (!extra.action) {
      setDraft("");
      setMessages((m) => [...m, { id: `local-${Date.now()}`, role: "user", content: text }]);
    }
    let assistant = "";
    try {
      await streamChat(
        matterId,
        {
          text,
          conversation_id: convoId || null,
          run: false,
          ...extra,
        },
        (ev: ChatEvent) => {
          if (ev.type === "meta") {
            if (ev.conversation_id) setConvoId(ev.conversation_id);
            if (ev.model) setModel(ev.model);
            if (ev.run_id) setRunId(ev.run_id);
          }
          if (ev.type === "plan") {
            setPlanSteps(ev.steps || []);
            setPlanStatus(ev.run?.status || ev.status || "");
            if (ev.run?.id) setRunId(ev.run.id);
          }
          if (ev.type === "token" && ev.text) {
            assistant += ev.text;
            setMessages((m) => {
              const next = [...m];
              const last = next[next.length - 1];
              if (last && last.id === "stream") {
                next[next.length - 1] = { ...last, content: assistant };
              } else {
                next.push({ id: "stream", role: "assistant", content: assistant });
              }
              return next;
            });
          }
          if (ev.type === "error" && ev.error) {
            assistant = assistant || ev.error;
            setError(ev.error);
          }
          if (ev.type === "done") {
            if (ev.conversation_id) setConvoId(ev.conversation_id);
            if (ev.model) setModel(ev.model);
            if (ev.run_id) setRunId(ev.run_id);
            if (ev.status) setPlanStatus(ev.status);
          }
        },
      );
    } catch (err) {
      setError(err instanceof Error ? err.message : "chat failed");
    } finally {
      setPending(false);
    }
  }

  function onSubmit(e: FormEvent) {
    e.preventDefault();
    void send();
  }

  const empty = messages.length === 0;

  return (
    <div className="chat">
      <div className="chat-thread">
        {empty ? <p className="chat-prompt">What&apos;s the Matter?</p> : null}
        {messages.map((m) => (
          <div key={m.id} className={m.role === "user" ? "chat-bubble user" : "chat-bubble"}>
            <p>{m.content}</p>
          </div>
        ))}
        {planSteps.length ? (
          <div className="chat-plan">
            <p className="muted">Plan {planStatus}</p>
            <ol>
              {planSteps.map((s) => (
                <li key={s.id}>
                  {s.worker_type} {s.instruction} {s.status}
                </li>
              ))}
            </ol>
            {runId && planStatus && planStatus !== "rejected" && planStatus !== "completed" ? (
              <div className="row">
                <button className="btn primary" type="button" disabled={pending} onClick={() => void send({ action: "approve", run_id: runId, text: "approve" })}>
                  Approve
                </button>
                <button className="btn" type="button" disabled={pending} onClick={() => void send({ action: "reject", run_id: runId, text: "reject" })}>
                  Reject
                </button>
              </div>
            ) : null}
          </div>
        ) : null}
        {error ? (
          <p className="danger" role="alert">
            {error}
          </p>
        ) : null}
        <div ref={bottom} />
      </div>
      <form className="chat-composer" onSubmit={onSubmit}>
        <div className="chat-tools">
          <label className="field model-field">
            Model
            <select value={model} onChange={(e) => setModel(e.target.value)} disabled={!models.length}>
              {models.map((m) => (
                <option key={m} value={m}>
                  {m}
                </option>
              ))}
            </select>
          </label>
        </div>
        <textarea
          value={draft}
          onChange={(e) => setDraft(e.target.value)}
          rows={3}
          disabled={!ready || pending}
          placeholder={ready ? "" : "Loading"}
        />
        <button className="btn primary" type="submit" disabled={!ready || pending || !draft.trim()}>
          Send
        </button>
      </form>
    </div>
  );
}