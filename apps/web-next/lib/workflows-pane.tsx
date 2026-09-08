"use client";

import {
  Background,
  BackgroundVariant,
  Controls,
  Handle,
  MiniMap,
  Position,
  ReactFlow,
  ReactFlowProvider,
  addEdge,
  useEdgesState,
  useNodesState,
  type Connection,
  type Edge,
  type Node,
  type NodeProps,
  type NodeTypes,
} from "@xyflow/react";
import "@xyflow/react/dist/style.css";

import { FormEvent, useCallback, useEffect, useMemo, useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Badge } from "@/components/ui/badge";
import { Switch } from "@/components/ui/switch";
import { api } from "./api";
import { queryKeys } from "./query";
import type { MatterRow } from "./recents";

/** MVP tile types for edit + run (WF2/WF3). */
export const TILE_TYPES = ["ingest", "research", "draft", "review", "produce"] as const;
export type TileType = (typeof TILE_TYPES)[number];

const TILE_LABEL: Record<TileType, string> = {
  ingest: "Ingest",
  research: "Research",
  draft: "Draft",
  review: "Review",
  produce: "Produce",
};

type WorkflowStep = {
  order?: number;
  kind?: string;
  skill?: string;
  slug?: string;
  name?: string;
  worker_type?: string;
  prompt?: string;
  schema?: unknown;
  node_id?: string;
};

type WorkflowGraph = {
  nodes: Node[];
  edges: Edge[];
};

type WorkflowRow = {
  id: string;
  name: string;
  enabled?: boolean;
  description?: string;
  steps?: WorkflowStep[];
  graph?: WorkflowGraph | null;
};

type TileData = {
  label: string;
  kind: string;
  skill?: string;
  slug?: string;
  worker_type?: string;
  prompt?: string;
  schema?: unknown;
};

type Density = "compact" | "comfortable";
type CanvasStyle = "classic" | "new";

function Err({ text }: { text: string }) {
  return text ? (
    <p className="danger" role="alert">
      {text}
    </p>
  ) : null;
}

function stepLabel(step: WorkflowStep): string {
  const kind = String(step.kind || "skill");
  if (kind === "tabular_review") return step.name?.trim() || "Review";
  if (step.name?.trim()) return step.name.trim();
  const skill = String(step.skill || step.slug || "").trim();
  if (skill) return `${kind}: ${skill}`;
  if (step.worker_type) return String(step.worker_type).replace(/_/g, " ");
  return TILE_LABEL[kind as TileType] || kind;
}

function kindToTile(kind?: string, workerType?: string): TileType {
  const k = String(kind || "").toLowerCase();
  if ((TILE_TYPES as readonly string[]).includes(k)) return k as TileType;
  if (k === "tabular_review" || k === "reviewer") return "review";
  if (k === "skill" || k === "skills") return "produce";
  if (k === "retriever" || workerType === "retriever") return "research";
  if (k === "drafter" || workerType === "drafter") return "draft";
  if (workerType === "reviewer") return "review";
  if (k === "ingest" || k === "files" || k === "file") return "ingest";
  if (k === "tools" || k === "agent" || k === "matters") return "research";
  if (k === "libraries" || k === "library") return "research";
  return "research";
}

function graphFromSteps(steps: WorkflowStep[]): WorkflowGraph {
  const sorted = steps
    .slice()
    .sort((a, b) => Number(a.order || 0) - Number(b.order || 0));
  const nodes: Node[] = sorted.map((s, i) => {
    const tile = kindToTile(s.kind, s.worker_type);
    return {
      id: s.node_id || `step-${i + 1}`,
      type: tile,
      position: { x: 48 + i * 200, y: 96 },
      data: {
        label: stepLabel(s),
        kind: tile,
        skill: s.skill,
        slug: s.slug,
        worker_type: s.worker_type,
        prompt: s.prompt,
        schema: s.schema,
      } satisfies TileData,
    };
  });
  const edges: Edge[] = nodes.slice(0, -1).map((n, i) => ({
    id: `e-${n.id}-${nodes[i + 1].id}`,
    source: n.id,
    target: nodes[i + 1].id,
  }));
  return { nodes, edges };
}

function TileNode({ data, selected }: NodeProps) {
  const d = data as TileData;
  const tile = kindToTile(d.kind, d.worker_type);
  return (
    <div className={selected ? "wf-node on" : "wf-node"} data-tile={tile}>
      <Handle type="target" position={Position.Left} className="wf-handle" />
      <span className="wf-node-kind">{TILE_LABEL[tile]}</span>
      <span className="wf-node-label">{d.label || TILE_LABEL[tile]}</span>
      <Handle type="source" position={Position.Right} className="wf-handle" />
    </div>
  );
}

const nodeTypes: NodeTypes = {
  ingest: TileNode,
  research: TileNode,
  draft: TileNode,
  review: TileNode,
  produce: TileNode,
};

function newNodeId(): string {
  if (typeof crypto !== "undefined" && "randomUUID" in crypto) {
    return `n-${crypto.randomUUID().slice(0, 8)}`;
  }
  return `n-${Date.now().toString(36)}`;
}

function CanvasEditor({
  initial,
  onDirty,
  nodes,
  edges,
  setNodes,
  setEdges,
  onNodesChange,
  onEdgesChange,
  density,
  canvasStyle,
}: {
  initial: WorkflowGraph;
  onDirty: () => void;
  nodes: Node[];
  edges: Edge[];
  setNodes: ReturnType<typeof useNodesState>[1];
  setEdges: ReturnType<typeof useEdgesState>[1];
  onNodesChange: ReturnType<typeof useNodesState>[2];
  onEdgesChange: ReturnType<typeof useEdgesState>[2];
  density: Density;
  canvasStyle: CanvasStyle;
}) {
  useEffect(() => {
    setNodes(initial.nodes);
    setEdges(initial.edges);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [initial]);

  const onConnect = useCallback(
    (connection: Connection) => {
      setEdges((eds) =>
        addEdge({ ...connection, id: `e-${connection.source}-${connection.target}-${eds.length}` }, eds),
      );
      onDirty();
    },
    [onDirty, setEdges],
  );

  return (
    <ReactFlow
      nodes={nodes}
      edges={edges}
      onNodesChange={onNodesChange}
      onEdgesChange={onEdgesChange}
      onConnect={onConnect}
      onNodeDragStop={() => onDirty()}
      onNodesDelete={() => onDirty()}
      onEdgesDelete={() => onDirty()}
      onInit={(inst) => inst.fitView({ padding: 0.18 })}
      nodeTypes={nodeTypes}
      fitView
      proOptions={{ hideAttribution: true }}
      deleteKeyCode={["Backspace", "Delete"]}
      className="wf-canvas"
      data-density={density}
      data-style={canvasStyle}
    >
      <Background
        variant={BackgroundVariant.Dots}
        gap={density === "compact" ? 14 : 20}
        size={1}
        color="var(--border)"
      />
      <Controls showInteractive={false} />
      <MiniMap pannable zoomable className="wf-minimap" />
    </ReactFlow>
  );
}

function WorkflowCanvasBody({
  detail,
  matters,
  onSaved,
  density,
  canvasStyle,
}: {
  detail: WorkflowRow;
  matters: MatterRow[];
  onSaved: (w: WorkflowRow) => void;
  density: Density;
  canvasStyle: CanvasStyle;
}) {
  const seed = useMemo(() => {
    if (detail.graph?.nodes?.length) {
      return {
        nodes: detail.graph.nodes as Node[],
        edges: (detail.graph.edges || []) as Edge[],
      };
    }
    return graphFromSteps(detail.steps || []);
  }, [detail]);

  const [name, setName] = useState(detail.name);
  const [enabled, setEnabled] = useState(detail.enabled !== false);
  const [matterId, setMatterId] = useState(matters[0]?.id || "");
  const [nodes, setNodes, onNodesChange] = useNodesState(seed.nodes);
  const [edges, setEdges, onEdgesChange] = useEdgesState(seed.edges);
  const [dirty, setDirty] = useState(false);
  const [pending, setPending] = useState(false);
  const [runPending, setRunPending] = useState(false);
  const [error, setError] = useState("");
  const [note, setNote] = useState("");
  const [seedKey, setSeedKey] = useState(0);

  useEffect(() => {
    setName(detail.name);
    setEnabled(detail.enabled !== false);
    setDirty(false);
    setError("");
    setNote("");
    setSeedKey((k) => k + 1);
  }, [detail.id, detail.name, detail.enabled, detail.graph, detail.steps]);

  useEffect(() => {
    if (!matterId && matters.length) setMatterId(matters[0].id);
  }, [matters, matterId]);

  function markDirty() {
    setDirty(true);
    setNote("");
  }

  function addTile(tile: TileType) {
    const id = newNodeId();
    const offset = nodes.length;
    const gap = density === "compact" ? 24 : 36;
    setNodes((nds) => [
      ...nds,
      {
        id,
        type: tile,
        position: { x: 56 + (offset % 4) * gap, y: 56 + offset * (gap - 4) },
        data: {
          label: TILE_LABEL[tile],
          kind: tile,
        } satisfies TileData,
      },
    ]);
    markDirty();
  }

  async function onSave(e?: FormEvent) {
    e?.preventDefault();
    setError("");
    setNote("");
    setPending(true);
    try {
      const r = await api<{ workflow: WorkflowRow }>(`/workflows/${detail.id}`, {
        method: "PATCH",
        body: JSON.stringify({
          name: name.trim() || detail.name,
          enabled,
          graph: { nodes, edges },
        }),
      });
      setDirty(false);
      setNote("Saved");
      onSaved(r.workflow);
    } catch (err) {
      setError(err instanceof Error ? err.message : "save failed");
    } finally {
      setPending(false);
    }
  }

  async function onRun() {
    setError("");
    setNote("");
    if (!enabled) {
      setError("Enable before run");
      return;
    }
    if (!matterId) {
      setError("Select a matter");
      return;
    }
    if (dirty) {
      setError("Save before run");
      return;
    }
    setRunPending(true);
    try {
      const r = await api<{
        run?: { id?: string; status?: string };
        results?: unknown[];
      }>(`/workflows/${detail.id}/run`, {
        method: "POST",
        body: JSON.stringify({ matter_id: matterId }),
      });
      const status = r.run?.status || "completed";
      const id = r.run?.id ? ` · ${r.run.id}` : "";
      const n = Array.isArray(r.results) ? r.results.length : 0;
      setNote(`Run ${status}${id} · ${n} result${n === 1 ? "" : "s"}`);
    } catch (err) {
      setError(err instanceof Error ? err.message : "run failed");
    } finally {
      setRunPending(false);
    }
  }

  return (
    <div className="wf-editor" data-density={density} data-style={canvasStyle}>
      <form className="wf-toolbar" onSubmit={(e) => void onSave(e)}>
        <div className="wf-toolbar-main">
          <label className="field wf-name-field">
            <span className="sr-only">Name</span>
            <Input
              value={name}
              onChange={(e) => {
                setName(e.target.value);
                markDirty();
              }}
              aria-label="Workflow name"
            />
          </label>
          <label className="wf-enabled">
            <Switch
              checked={enabled}
              onCheckedChange={(v) => {
                setEnabled(v);
                markDirty();
              }}
              aria-label="Enabled"
            />
            <span>{enabled ? "On" : "Off"}</span>
          </label>
          <Badge variant={dirty ? "secondary" : "muted"}>{dirty ? "Unsaved" : "Saved"}</Badge>
        </div>
        <div className="wf-toolbar-blocks" role="group" aria-label="Add tile">
          {TILE_TYPES.map((t) => (
            <Button key={t} type="button" size="sm" variant="secondary" onClick={() => addTile(t)}>
              {TILE_LABEL[t]}
            </Button>
          ))}
        </div>
        <div className="wf-toolbar-actions">
          <label className="field wf-matter-field">
            <span className="sr-only">Matter</span>
            <select
              value={matterId}
              onChange={(e) => setMatterId(e.target.value)}
              aria-label="Matter for workflow run"
              disabled={!matters.length}
            >
              {matters.length === 0 ? <option value="">No matters</option> : null}
              {matters.map((m) => (
                <option key={m.id} value={m.id}>
                  {m.title}
                  {m.client_name?.trim() ? ` · ${m.client_name}` : ""}
                </option>
              ))}
            </select>
          </label>
          <Button type="submit" disabled={pending || !dirty}>
            {pending ? "Saving…" : "Save"}
          </Button>
          <Button
            type="button"
            variant="secondary"
            disabled={runPending || !enabled || !matterId || dirty}
            onClick={() => void onRun()}
          >
            {runPending ? "Running…" : "Run"}
          </Button>
        </div>
      </form>
      <div className="wf-canvas-shell">
        <ReactFlowProvider>
          <CanvasEditor
            key={`${detail.id}-${seedKey}`}
            initial={seed}
            onDirty={markDirty}
            nodes={nodes}
            edges={edges}
            setNodes={setNodes}
            setEdges={setEdges}
            onNodesChange={onNodesChange}
            onEdgesChange={onEdgesChange}
            density={density}
            canvasStyle={canvasStyle}
          />
        </ReactFlowProvider>
      </div>
      <Err text={error} />
      {note ? <p className="muted">{note}</p> : null}
    </div>
  );
}

export function WorkflowsPane({ matters }: { matters: MatterRow[] }) {
  const qc = useQueryClient();
  const [selected, setSelected] = useState("");
  const [creating, setCreating] = useState(false);
  const [createError, setCreateError] = useState("");
  const [density, setDensity] = useState<Density>("compact");
  const [canvasStyle, setCanvasStyle] = useState<CanvasStyle>("new");

  const listQuery = useQuery({
    queryKey: queryKeys.workflows.all,
    queryFn: async () => {
      const r = await api<{ workflows: WorkflowRow[] }>("/workflows");
      return r.workflows || [];
    },
  });
  const rows = listQuery.data || [];
  const loading = listQuery.isPending;
  const error =
    listQuery.error instanceof Error ? listQuery.error.message : listQuery.error ? "load failed" : "";

  const detailQuery = useQuery({
    queryKey: queryKeys.workflows.detail(selected),
    queryFn: async () => {
      const r = await api<{ workflow: WorkflowRow }>(`/workflows/${selected}`);
      return r.workflow || null;
    },
    enabled: Boolean(selected),
  });
  const detail = selected ? detailQuery.data || null : null;
  const detailLoading = Boolean(selected) && detailQuery.isPending;
  const detailError =
    detailQuery.error instanceof Error
      ? detailQuery.error.message
      : detailQuery.error
        ? "detail failed"
        : "";

  async function onCreate() {
    setCreateError("");
    setCreating(true);
    try {
      const r = await api<{ workflow: WorkflowRow }>("/workflows", {
        method: "POST",
        body: JSON.stringify({
          name: "New workflow",
          enabled: true,
          steps: [],
          graph: {
            nodes: [
              {
                id: "n-ingest",
                type: "ingest",
                position: { x: 40, y: 120 },
                data: { label: "Ingest", kind: "ingest" },
              },
              {
                id: "n-research",
                type: "research",
                position: { x: 240, y: 120 },
                data: { label: "Research", kind: "research" },
              },
              {
                id: "n-draft",
                type: "draft",
                position: { x: 440, y: 120 },
                data: { label: "Draft", kind: "draft" },
              },
              {
                id: "n-review",
                type: "review",
                position: { x: 640, y: 120 },
                data: { label: "Review", kind: "review" },
              },
              {
                id: "n-produce",
                type: "produce",
                position: { x: 840, y: 120 },
                data: { label: "Produce", kind: "produce" },
              },
            ],
            edges: [
              { id: "e-1", source: "n-ingest", target: "n-research" },
              { id: "e-2", source: "n-research", target: "n-draft" },
              { id: "e-3", source: "n-draft", target: "n-review" },
              { id: "e-4", source: "n-review", target: "n-produce" },
            ],
          },
        }),
      });
      await qc.invalidateQueries({ queryKey: queryKeys.workflows.all });
      setSelected(r.workflow.id);
    } catch (err) {
      setCreateError(err instanceof Error ? err.message : "create failed");
    } finally {
      setCreating(false);
    }
  }

  function onSaved(w: WorkflowRow) {
    void qc.invalidateQueries({ queryKey: queryKeys.workflows.all });
    void qc.invalidateQueries({ queryKey: queryKeys.workflows.detail(w.id) });
  }

  if (loading) return <p className="muted">Loading</p>;
  if (error) return <Err text={error} />;

  return (
    <div className="history-layout workflows-layout wf-layout" data-density={density} data-style={canvasStyle}>
      <div className="stack history-list">
        <div className="row wf-list-head">
          <Button type="button" size="sm" disabled={creating} onClick={() => void onCreate()}>
            {creating ? "…" : "New"}
          </Button>
          <div className="wf-view-controls" role="group" aria-label="Canvas view">
            <Button
              type="button"
              size="sm"
              variant={density === "compact" ? "default" : "secondary"}
              aria-pressed={density === "compact"}
              onClick={() => setDensity(density === "compact" ? "comfortable" : "compact")}
            >
              Density
            </Button>
            <Button
              type="button"
              size="sm"
              variant={canvasStyle === "new" ? "default" : "secondary"}
              aria-pressed={canvasStyle === "new"}
              onClick={() => setCanvasStyle(canvasStyle === "new" ? "classic" : "new")}
            >
              New Style
            </Button>
          </div>
        </div>
        <p className="muted matters-count">{rows.length}</p>
        <Err text={createError} />
        {rows.length === 0 ? (
          <p className="muted">None</p>
        ) : (
          <ul className="matter-list">
            {rows.map((w) => {
              const n = Array.isArray(w.steps) ? w.steps.length : 0;
              const on = w.enabled !== false;
              return (
                <li key={w.id}>
                  <button
                    className={selected === w.id ? "matter-card on" : "matter-card"}
                    type="button"
                    onClick={() => setSelected(w.id)}
                  >
                    <span className="matter-card-title">{w.name}</span>
                    <span className="matter-card-meta">
                      {on ? "On" : "Off"}
                      {` · ${n}`}
                    </span>
                  </button>
                </li>
              );
            })}
          </ul>
        )}
      </div>
      <div className="stack history-detail wf-detail">
        {!selected ? (
          <p className="muted">Select</p>
        ) : detailLoading ? (
          <p className="muted">Loading…</p>
        ) : detailError ? (
          <Err text={detailError} />
        ) : !detail ? (
          <p className="muted">Not found</p>
        ) : (
          <WorkflowCanvasBody
            detail={detail}
            matters={matters}
            onSaved={onSaved}
            density={density}
            canvasStyle={canvasStyle}
          />
        )}
      </div>
    </div>
  );
}
