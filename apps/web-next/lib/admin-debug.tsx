"use client";

import { useCallback, useEffect, useMemo, useState } from "react";
import { Button } from "@/components/ui/button";
import { Tabs, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { api } from "./api";
import {
  exampleCurl,
  loadLaFunctionParams,
  revertLaFunction,
  saveLaFunctionParams,
  type LaFunctionParams,
} from "./la-function-params";
import { SkillsPane } from "./skills-pane";

type DebugRunRow = {
  id: string;
  source: "agent" | "journal" | "workflow" | string;
  kind?: string;
  status?: string;
  title?: string;
  matter_id?: string;
  matter_title?: string;
  created_at?: string;
  failed?: boolean;
};

type DebugRunDetail = DebugRunRow & {
  request?: unknown;
  tools?: unknown;
  components?: unknown;
  error?: string;
  conversation_id?: string;
};

type LaFunctionRow = {
  id: keyof LaFunctionParams | string;
  label: string;
  method: string;
  path: string;
  body?: unknown;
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

function pretty(value: unknown): string {
  try {
    return JSON.stringify(value ?? {}, null, 2);
  } catch {
    return String(value ?? "");
  }
}

function formatWhen(iso: string | undefined): string {
  if (!iso) return "";
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return iso;
  return d.toLocaleString(undefined, { dateStyle: "short", timeStyle: "short" });
}

function runKey(row: { id: string; source?: string }): string {
  return `${row.source || "agent"}:${row.id}`;
}

function SandboxJson({ label, value }: { label: string; value: unknown }) {
  const text = pretty(value);
  const empty =
    value == null ||
    (Array.isArray(value) && value.length === 0) ||
    (typeof value === "object" && !Array.isArray(value) && Object.keys(value as object).length === 0);
  return (
    <div className="admin-debug-json">
      <pre className="skills-contents" aria-label={label}>
        {empty ? "None." : text}
      </pre>
    </div>
  );
}

function FunctionCard({
  row,
  params,
  onSave,
  onRevert,
  pending,
}: {
  row: LaFunctionRow;
  params: LaFunctionParams;
  onSave: (id: keyof LaFunctionParams, next: unknown) => void;
  onRevert: (id: keyof LaFunctionParams) => void;
  pending: boolean;
}) {
  const id = row.id as keyof LaFunctionParams;
  const slice = params[id];
  const [draft, setDraft] = useState(() => pretty(slice));
  const [localErr, setLocalErr] = useState("");

  useEffect(() => {
    setDraft(pretty(params[id]));
  }, [id, params]);

  const curl = useMemo(() => exampleCurl(row.method, row.path, row.body ?? undefined), [row]);

  return (
    <article className="admin-card admin-card-open">
      <div className="admin-card-head">
        <div className="admin-card-titleblock">
          <span className="admin-card-name">{row.label}</span>
          <span className="admin-card-status">
            {row.method} {row.path}
          </span>
        </div>
      </div>
      <div className="admin-card-body">
        <label className="field">
          cURL (local)
          <textarea readOnly rows={6} value={curl} aria-label={`${row.label} cURL`} className="admin-debug-curl" />
        </label>
        <label className="field">
          Hardcoded params
          <textarea
            rows={8}
            value={draft}
            aria-label={`${row.label} params`}
            onChange={(e) => {
              setDraft(e.target.value);
              setLocalErr("");
            }}
          />
        </label>
        {localErr ? <Err text={localErr} /> : null}
        <div className="row matters-toolbar skills-actions">
          <Button
            type="button"
            disabled={pending}
            onClick={() => {
              try {
                const parsed = JSON.parse(draft || "{}") as unknown;
                onSave(id, parsed);
                setLocalErr("");
              } catch {
                setLocalErr("Params must be JSON.");
              }
            }}
          >
            Save
          </Button>
          <Button variant="secondary" type="button" disabled={pending} onClick={() => onRevert(id)}>
            Revert to Default
          </Button>
        </div>
      </div>
    </article>
  );
}

export function AdminDebugStage() {
  const [failedOnly, setFailedOnly] = useState(false);
  const [runs, setRuns] = useState<DebugRunRow[]>([]);
  const [selectedKey, setSelectedKey] = useState("");
  const [detail, setDetail] = useState<DebugRunDetail | null>(null);
  const [sandboxTab, setSandboxTab] = useState<"request" | "tools" | "components">("request");
  const [functions, setFunctions] = useState<LaFunctionRow[]>([]);
  const [params, setParams] = useState<LaFunctionParams>(() => loadLaFunctionParams());
  const [error, setError] = useState("");
  const [note, setNote] = useState("");
  const [pending, setPending] = useState(false);
  const [loading, setLoading] = useState(true);

  const loadRuns = useCallback(async (failed: boolean) => {
    setLoading(true);
    setError("");
    try {
      const qs = failed ? "?failed=true" : "";
      const r = await api<{ runs?: DebugRunRow[] }>(`/admin/debug/runs${qs}`);
      setRuns(r.runs || []);
    } catch (err) {
      setError(err instanceof Error ? err.message : "load failed");
      setRuns([]);
    } finally {
      setLoading(false);
    }
  }, []);

  const loadFunctions = useCallback(async () => {
    try {
      const r = await api<{ functions?: LaFunctionRow[] }>("/admin/debug/functions");
      const rows = (r.functions || []).filter((f) =>
        ["prompts", "playbooks", "workflows", "fill", "preview"].includes(String(f.id)),
      );
      setFunctions(rows);
    } catch {
      setFunctions([
        { id: "prompts", label: "Prompts", method: "POST", path: "/v1/matters/{matter_id}/chat", body: { text: "{prompt}", run: true, workforce: false } },
        { id: "playbooks", label: "Playbook", method: "POST", path: "/v1/matters/{matter_id}/playbooks/{key}/run", body: { title: "" } },
        { id: "workflows", label: "Workflow", method: "POST", path: "/v1/workflows/{workflow_id}/run", body: { matter_id: "{matter_id}" } },
        { id: "fill", label: "Fill", method: "POST", path: "/v1/tools/invoke", body: { name: "fill_pdf_form", matter_id: "{matter_id}" } },
        { id: "preview", label: "Preview", method: "GET", path: "/v1/files/{file_id}/bytes" },
      ]);
    }
  }, []);

  useEffect(() => {
    void loadRuns(failedOnly);
    void loadFunctions();
    setParams(loadLaFunctionParams());
  }, [failedOnly, loadRuns, loadFunctions]);

  async function openRun(row: DebugRunRow) {
    setSelectedKey(runKey(row));
    setPending(true);
    setError("");
    setSandboxTab("request");
    try {
      const r = await api<{ run?: DebugRunDetail }>(
        `/admin/debug/runs/${encodeURIComponent(row.id)}?source=${encodeURIComponent(row.source || "agent")}`,
      );
      setDetail(r.run || { ...row });
    } catch (err) {
      setDetail(null);
      setError(err instanceof Error ? err.message : "run detail failed");
    } finally {
      setPending(false);
    }
  }

  function onSaveSlice(id: keyof LaFunctionParams, next: unknown) {
    const current = loadLaFunctionParams();
    const merged = { ...current, [id]: next } as LaFunctionParams;
    const saved = saveLaFunctionParams(merged);
    setParams(saved);
    setNote(`Saved ${id} params (this browser).`);
  }

  function onRevertSlice(id: keyof LaFunctionParams) {
    const saved = revertLaFunction(id);
    setParams(saved);
    setNote(`Reverted ${id} to default.`);
  }

  const selected = runs.find((r) => runKey(r) === selectedKey) || null;

  return (
    <div className="stack admin-debug-pane" aria-label="Admin Debug">
      <Err text={error} />
      {note ? <p className="ok">{note}</p> : null}

      <section className="skills-section" aria-label="Backend troubleshoot">
        <div className="row matters-toolbar skills-section-head">
          <h2 className="workflows-section-title">Backend</h2>
          <div className="row matters-toolbar">
            <Button
              variant={failedOnly ? "secondary" : "default"}
              type="button"
              size="sm"
              aria-pressed={!failedOnly}
              onClick={() => setFailedOnly(false)}
            >
              All
            </Button>
            <Button
              variant={failedOnly ? "default" : "secondary"}
              type="button"
              size="sm"
              aria-pressed={failedOnly}
              onClick={() => setFailedOnly(true)}
            >
              Failed
            </Button>
            <Button variant="secondary" type="button" size="sm" onClick={() => void loadRuns(failedOnly)}>
              {loading ? "Loading…" : "Try again"}
            </Button>
          </div>
        </div>
        {loading && runs.length === 0 ? (
          <Note>Loading runs…</Note>
        ) : runs.length === 0 ? (
          <Note>{failedOnly ? "No failed runs." : "No runs yet."}</Note>
        ) : (
          <div className="admin-card-list admin-debug-run-list">
            {runs.map((row) => {
              const key = runKey(row);
              const on = key === selectedKey;
              const status = row.status || "";
              return (
                <button
                  key={key}
                  type="button"
                  className={on ? "admin-debug-run on" : "admin-debug-run"}
                  aria-pressed={on}
                  onClick={() => void openRun(row)}
                >
                  <span className="admin-card-name">{row.title || row.kind || row.source}</span>
                  <span className="admin-card-status">
                    {row.failed ? "failed" : status}
                    {row.matter_title ? ` · ${row.matter_title}` : ""}
                    {row.created_at ? ` · ${formatWhen(row.created_at)}` : ""}
                    {` · ${row.source}`}
                  </span>
                </button>
              );
            })}
          </div>
        )}
      </section>

      <section className="skills-section" aria-label="Run detail">
        <h2 className="workflows-section-title">Run</h2>
        {!detail && !selected ? (
          <Note>Select a run.</Note>
        ) : pending && !detail ? (
          <Note>Loading run…</Note>
        ) : detail ? (
          <article className="admin-card admin-card-open">
            <div className="admin-card-head">
              <div className="admin-card-titleblock">
                <span className="admin-card-name">{detail.title || detail.kind || detail.id}</span>
                <span className="admin-card-status">
                  {detail.status || ""}
                  {detail.matter_title ? ` · ${detail.matter_title}` : ""}
                  {detail.error ? ` · ${detail.error}` : ""}
                </span>
              </div>
            </div>
            <div className="admin-card-body">
              <Tabs value={sandboxTab} onValueChange={(v) => setSandboxTab(v as typeof sandboxTab)}>
                <TabsList aria-label="Query sandbox">
                  <TabsTrigger value="request">Request</TabsTrigger>
                  <TabsTrigger value="tools">Tools</TabsTrigger>
                  <TabsTrigger value="components">Components</TabsTrigger>
                </TabsList>
              </Tabs>
              {sandboxTab === "request" ? <SandboxJson label="Request" value={detail.request} /> : null}
              {sandboxTab === "tools" ? <SandboxJson label="Tools" value={detail.tools} /> : null}
              {sandboxTab === "components" ? <SandboxJson label="Components" value={detail.components} /> : null}
            </div>
          </article>
        ) : null}
      </section>

      <section className="skills-section" aria-label="LA function APIs">
        <h2 className="workflows-section-title">LA functions</h2>
        <Note>Local endpoints only. Save stays in this browser. Legal Assistant chips unchanged.</Note>
        <div className="admin-card-list">
          {functions.map((row) => (
            <FunctionCard
              key={String(row.id)}
              row={row}
              params={params}
              pending={pending}
              onSave={onSaveSlice}
              onRevert={onRevertSlice}
            />
          ))}
        </div>
        {functions.length === 0 ? <Note>No function catalog.</Note> : null}
      </section>
    </div>
  );
}

export function AdminSkillsPane({ onTitle }: { onTitle?: (title: string) => void }) {
  const [stage, setStage] = useState<"catalog" | "debug">("catalog");

  useEffect(() => {
    onTitle?.(stage === "debug" ? "Skills · Debug" : "Skills");
    return () => onTitle?.("");
  }, [stage, onTitle]);

  return (
    <div className="stack admin-skills-wrap">
      <Tabs value={stage} onValueChange={(v) => setStage(v as typeof stage)}>
        <TabsList aria-label="Skills stages">
          <TabsTrigger value="catalog">Catalog</TabsTrigger>
          <TabsTrigger value="debug">Debug</TabsTrigger>
        </TabsList>
      </Tabs>
      {stage === "debug" ? <AdminDebugStage /> : <SkillsPane scope="firm" />}
    </div>
  );
}
