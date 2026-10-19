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
import { Textarea } from "@/components/ui/textarea";
import { ConfirmDeleteTile } from "./confirm-delete-tile";
import { DownloadChips } from "./download-chips";
import { AssistantMarkdown } from "./markdown";
import { workflowRunMessage, type WorkflowRunMessage, type WorkflowRunResponse } from "./workflow-run";
import { api } from "./api";
import { queryKeys } from "./query";
import type { MatterRow } from "./recents";

/** Stage kinds for add-tile + canvas nodes (TU6 restores add/remove/rename). */
export const TILE_TYPES = ["ingest", "research", "draft", "review", "produce"] as const;
export type TileType = (typeof TILE_TYPES)[number];
/** Same set as TILE_TYPES — used for add-stage buttons. */
export const STAGE_KINDS = TILE_TYPES;

const TILE_LABEL: Record<TileType, string> = {
  ingest: "Ingest",
  research: "Research",
  draft: "Draft",
  review: "Review",
  produce: "Produce",
};

/** Restricted / egress tools never appear in stage binds (same as Review Tables). */
const RESTRICTED_ACTION_SLUGS = new Set([
  "web_search",
  "fetch_url",
  "bash_sandbox",
  "http",
  "http_fetch",
  "generic_http",
  "graph",
  "mcp",
  "bash",
]);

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
  tools?: string[];
  skills?: string[];
  instructions?: string;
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
  tools?: string[];
  skills?: string[];
  /** Ad-hoc instructions saved with the workflow and fed into this stage's run. */
  instructions?: string;
};

type ClosedToolRow = {
  name: string;
  skill?: string;
  description?: string;
};

type SkillRow = {
  id: string;
  slug: string;
  name: string;
  description?: string;
  enabled?: boolean;
  closed?: boolean;
  builtin?: boolean;
  kind?: string;
  scope?: string;
};

/** Shown in the right pane when no workflow is selected (exact User copy). */
export const WORKFLOWS_EMPTY_PANE = "Create, Select, or Delete a Workflow";

function Err({ text }: { text: string }) {
  return text ? (
    <p className="danger" role="alert">
      {text}
    </p>
  ) : null;
}

function asStringList(raw: unknown): string[] {
  if (!Array.isArray(raw)) return [];
  const out: string[] = [];
  const seen = new Set<string>();
  for (const item of raw) {
    const s = String(item || "").trim();
    if (!s || seen.has(s)) continue;
    seen.add(s);
    out.push(s);
  }
  return out;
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

function isSystemToolSkill(s: SkillRow): boolean {
  return Boolean(s.builtin) || s.kind === "system" || s.scope === "system";
}

function graphFromSteps(steps: WorkflowStep[]): WorkflowGraph {
  const sorted = steps
    .slice()
    .sort((a, b) => Number(a.order || 0) - Number(b.order || 0));
  const nodes: Node[] = sorted.map((s, i) => {
    const tile = kindToTile(s.kind, s.worker_type);
    const skills = asStringList(s.skills);
    if (s.skill && !skills.includes(s.skill)) skills.push(s.skill);
    else if (s.slug && !skills.includes(s.slug)) skills.push(s.slug);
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
        tools: asStringList(s.tools),
        skills,
        instructions: typeof s.instructions === "string" ? s.instructions : "",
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

function bindSummary(data: TileData): string {
  const nTools = asStringList(data.tools).length;
  const nSkills = asStringList(data.skills).length;
  if (!nTools && !nSkills) return "No binds";
  const parts: string[] = [];
  if (nTools) parts.push(`${nTools} tool${nTools === 1 ? "" : "s"}`);
  if (nSkills) parts.push(`${nSkills} skill${nSkills === 1 ? "" : "s"}`);
  return parts.join(" · ");
}

function TileNode({ data, selected }: NodeProps) {
  const d = data as TileData;
  const tile = kindToTile(d.kind, d.worker_type);
  return (
    <div className={selected ? "wf-node on" : "wf-node"} data-tile={tile}>
      <Handle type="target" position={Position.Left} className="wf-handle" />
      <span className="wf-node-kind">{TILE_LABEL[tile]}</span>
      <span className="wf-node-label">{d.label || TILE_LABEL[tile]}</span>
      <span className="wf-node-binds muted">{bindSummary(d)}</span>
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
  onSelectNode,
}: {
  initial: WorkflowGraph;
  onDirty: () => void;
  nodes: Node[];
  edges: Edge[];
  setNodes: ReturnType<typeof useNodesState>[1];
  setEdges: ReturnType<typeof useEdgesState>[1];
  onNodesChange: ReturnType<typeof useNodesState>[2];
  onEdgesChange: ReturnType<typeof useEdgesState>[2];
  onSelectNode: (id: string) => void;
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

  const onSelectionChange = useCallback(
    ({ nodes: sel }: { nodes: Node[] }) => {
      onSelectNode(sel[0]?.id || "");
    },
    [onSelectNode],
  );

  return (
    <ReactFlow
      nodes={nodes}
      edges={edges}
      onNodesChange={onNodesChange}
      onEdgesChange={onEdgesChange}
      onConnect={onConnect}
      onSelectionChange={onSelectionChange}
      onNodeDragStop={() => onDirty()}
      onNodesDelete={() => onDirty()}
      onEdgesDelete={() => onDirty()}
      onInit={(inst) => inst.fitView({ padding: 0.18 })}
      nodeTypes={nodeTypes}
      fitView
      proOptions={{ hideAttribution: true }}
      nodesDraggable
      nodesConnectable
      elementsSelectable
      deleteKeyCode={["Backspace", "Delete"]}
      className="wf-canvas"
    >
      <Background
        variant={BackgroundVariant.Dots}
        gap={14}
        size={1}
        color="var(--border)"
      />
      <Controls showInteractive={false} />
      <MiniMap pannable zoomable className="wf-minimap" />
    </ReactFlow>
  );
}

function StageBindPanel({
  node,
  closedTools,
  skillOptions,
  onChangeBinds,
  onRename,
  onInstructions,
  onRemove,
}: {
  node: Node | null;
  closedTools: ClosedToolRow[];
  skillOptions: SkillRow[];
  onChangeBinds: (nodeId: string, tools: string[], skills: string[]) => void;
  onRename: (nodeId: string, label: string) => void;
  onInstructions: (nodeId: string, instructions: string) => void;
  onRemove: (nodeId: string) => void;
}) {
  if (!node) {
    return <p className="muted wf-bind-hint">Select a stage to rename, remove, or bind tools/skills</p>;
  }
  const data = (node.data || {}) as TileData;
  const tile = kindToTile(data.kind, data.worker_type);
  const tools = asStringList(data.tools);
  const skills = asStringList(data.skills);
  const toolSet = new Set(tools);
  const skillSet = new Set(skills);

  function toggleTool(name: string) {
    if (!node) return;
    const next = toolSet.has(name) ? tools.filter((t) => t !== name) : [...tools, name];
    onChangeBinds(node.id, next, skills);
  }

  function toggleSkill(slug: string) {
    if (!node) return;
    const next = skillSet.has(slug) ? skills.filter((s) => s !== slug) : [...skills, slug];
    onChangeBinds(node.id, tools, next);
  }

  return (
    <div className="wf-bind-panel" aria-label={`Stage ${data.label || TILE_LABEL[tile]}`}>
      <div className="wf-stage-edit">
        <label className="field wf-stage-name-field">
          <span className="sr-only">Stage name</span>
          <Input
            value={data.label || ""}
            onChange={(e) => onRename(node.id, e.target.value)}
            aria-label="Stage name"
            placeholder={TILE_LABEL[tile]}
          />
        </label>
        <Button type="button" size="sm" variant="secondary" onClick={() => onRemove(node.id)}>
          Remove
        </Button>
      </div>
      <label className="field wf-stage-instructions">
        Instructions (ad-hoc)
        <Textarea
          value={data.instructions || ""}
          onChange={(e) => onInstructions(node.id, e.target.value)}
          rows={2}
          placeholder="What should this stage do on the Matter?"
          aria-label="Stage instructions"
        />
      </label>
      <div className="wf-bind-cols">
        <fieldset className="wf-bind-group">
          <legend>Tools</legend>
          {closedTools.length === 0 ? (
            <p className="muted">No closed tools</p>
          ) : (
            <ul className="wf-bind-list">
              {closedTools.map((t) => (
                <li key={t.name}>
                  <label className="wf-bind-item">
                    <input
                      type="checkbox"
                      checked={toolSet.has(t.name)}
                      onChange={() => toggleTool(t.name)}
                    />
                    <span>
                      <span className="wf-bind-name">{t.name}</span>
                      {t.skill ? <span className="muted"> · {t.skill}</span> : null}
                    </span>
                  </label>
                </li>
              ))}
            </ul>
          )}
        </fieldset>
        <fieldset className="wf-bind-group">
          <legend>Skills</legend>
          {skillOptions.length === 0 ? (
            <p className="muted">No enabled skills</p>
          ) : (
            <ul className="wf-bind-list">
              {skillOptions.map((s) => (
                <li key={s.slug}>
                  <label className="wf-bind-item">
                    <input
                      type="checkbox"
                      checked={skillSet.has(s.slug)}
                      onChange={() => toggleSkill(s.slug)}
                    />
                    <span>
                      <span className="wf-bind-name">{s.name || s.slug}</span>
                      <span className="muted"> · {s.slug}</span>
                    </span>
                  </label>
                </li>
              ))}
            </ul>
          )}
        </fieldset>
      </div>
    </div>
  );
}

function WorkflowCanvasBody({
  detail,
  matters,
  onSaved,
  closedTools,
  skillOptions,
}: {
  detail: WorkflowRow;
  matters: MatterRow[];
  onSaved: (w: WorkflowRow) => void;
  closedTools: ClosedToolRow[];
  skillOptions: SkillRow[];
}) {
  const seed = useMemo(() => {
    if (detail.graph?.nodes?.length) {
      return {
        nodes: (detail.graph.nodes as Node[]).map((n) => {
          const data = { ...(n.data as TileData) };
          data.tools = asStringList(data.tools);
          data.skills = asStringList(data.skills);
          return { ...n, data };
        }),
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
  const [selectedNodeId, setSelectedNodeId] = useState("");
  const [dirty, setDirty] = useState(false);
  const [pending, setPending] = useState(false);
  const [runPending, setRunPending] = useState(false);
  const [error, setError] = useState("");
  const [note, setNote] = useState("");
  // Last Run on this screen: same plain per-stage reply + download chips as the Workflow chip.
  const [runMessage, setRunMessage] = useState<WorkflowRunMessage | null>(null);
  const [seedKey, setSeedKey] = useState(0);

  useEffect(() => {
    setName(detail.name);
    setEnabled(detail.enabled !== false);
    setDirty(false);
    setError("");
    setNote("");
    setRunMessage(null);
    setSelectedNodeId("");
    setSeedKey((k) => k + 1);
  }, [detail.id, detail.name, detail.enabled, detail.graph, detail.steps]);

  useEffect(() => {
    if (!matterId && matters.length) setMatterId(matters[0].id);
  }, [matters, matterId]);

  function markDirty() {
    setDirty(true);
    setNote("");
  }

  const selectedNode = useMemo(
    () => nodes.find((n) => n.id === selectedNodeId) || null,
    [nodes, selectedNodeId],
  );

  useEffect(() => {
    if (selectedNodeId && !nodes.some((n) => n.id === selectedNodeId)) {
      setSelectedNodeId("");
    }
  }, [nodes, selectedNodeId]);

  function addTile(tile: TileType) {
    const id = newNodeId();
    const offset = nodes.length;
    const gap = 24;
    setNodes((nds) => [
      ...nds,
      {
        id,
        type: tile,
        position: { x: 56 + (offset % 4) * gap, y: 56 + offset * (gap - 4) },
        data: {
          label: TILE_LABEL[tile],
          kind: tile,
          tools: [],
          skills: [],
          instructions: "",
        } satisfies TileData,
      },
    ]);
    setSelectedNodeId(id);
    markDirty();
  }

  const onChangeBinds = useCallback(
    (nodeId: string, tools: string[], skills: string[]) => {
      setNodes((nds) =>
        nds.map((n) => {
          if (n.id !== nodeId) return n;
          const data = { ...(n.data as TileData), tools, skills };
          return { ...n, data };
        }),
      );
      markDirty();
    },
    [setNodes],
  );

  const onRenameStage = useCallback(
    (nodeId: string, label: string) => {
      setNodes((nds) =>
        nds.map((n) => {
          if (n.id !== nodeId) return n;
          const data = { ...(n.data as TileData), label };
          return { ...n, data };
        }),
      );
      markDirty();
    },
    [setNodes],
  );

  const onStageInstructions = useCallback(
    (nodeId: string, instructions: string) => {
      setNodes((nds) =>
        nds.map((n) => {
          if (n.id !== nodeId) return n;
          const data = { ...(n.data as TileData), instructions };
          return { ...n, data };
        }),
      );
      markDirty();
    },
    [setNodes],
  );

  const onRemoveStage = useCallback(
    (nodeId: string) => {
      setNodes((nds) => nds.filter((n) => n.id !== nodeId));
      setEdges((eds) => eds.filter((e) => e.source !== nodeId && e.target !== nodeId));
      setSelectedNodeId((cur) => (cur === nodeId ? "" : cur));
      markDirty();
    },
    [setNodes, setEdges],
  );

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
    setRunMessage(null);
    try {
      // Matter Files only here (no Library picker on this screen); Use Library lives on the chip.
      const r = await api<WorkflowRunResponse>(`/workflows/${detail.id}/run`, {
        method: "POST",
        body: JSON.stringify({ matter_id: matterId }),
      });
      setRunMessage(workflowRunMessage(r, name.trim() || detail.name));
    } catch (err) {
      setError(err instanceof Error ? err.message : "run failed");
    } finally {
      setRunPending(false);
    }
  }

  return (
    <div className="wf-editor">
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
        <div className="wf-toolbar-blocks" role="group" aria-label="Add stage">
          {STAGE_KINDS.map((t) => (
            <Button key={t} type="button" size="sm" variant="secondary" onClick={() => addTile(t)}>
              {TILE_LABEL[t]}
            </Button>
          ))}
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
            onSelectNode={setSelectedNodeId}
          />
        </ReactFlowProvider>
      </div>
      <StageBindPanel
        node={selectedNode}
        closedTools={closedTools}
        skillOptions={skillOptions}
        onChangeBinds={onChangeBinds}
        onRename={onRenameStage}
        onInstructions={onStageInstructions}
        onRemove={onRemoveStage}
      />
      <Err text={error} />
      {note ? <p className="muted">{note}</p> : null}
      {runMessage ? (
        <div className="wf-run-reply" role="status" aria-label="Workflow run result">
          <AssistantMarkdown content={runMessage.content} />
          <DownloadChips artifacts={runMessage.artifacts} />
        </div>
      ) : null}
    </div>
  );
}

function defaultFiveStageGraph(): WorkflowGraph {
  return {
    nodes: [
      {
        id: "n-ingest",
        type: "ingest",
        position: { x: 40, y: 120 },
        data: { label: "Ingest", kind: "ingest", tools: [], skills: [] },
      },
      {
        id: "n-research",
        type: "research",
        position: { x: 240, y: 120 },
        data: { label: "Research", kind: "research", tools: [], skills: [] },
      },
      {
        id: "n-draft",
        type: "draft",
        position: { x: 440, y: 120 },
        data: { label: "Draft", kind: "draft", tools: [], skills: [] },
      },
      {
        id: "n-review",
        type: "review",
        position: { x: 640, y: 120 },
        data: { label: "Review", kind: "review", tools: [], skills: [] },
      },
      {
        id: "n-produce",
        type: "produce",
        position: { x: 840, y: 120 },
        data: { label: "Produce", kind: "produce", tools: [], skills: [] },
      },
    ],
    edges: [
      { id: "e-1", source: "n-ingest", target: "n-research" },
      { id: "e-2", source: "n-research", target: "n-draft" },
      { id: "e-3", source: "n-draft", target: "n-review" },
      { id: "e-4", source: "n-review", target: "n-produce" },
    ],
  };
}

export function WorkflowsPane({ matters }: { matters: MatterRow[] }) {
  const qc = useQueryClient();
  const [selected, setSelected] = useState("");
  const [creating, setCreating] = useState(false);
  const [createError, setCreateError] = useState("");
  const [confirmDelete, setConfirmDelete] = useState(false);
  const [deletePending, setDeletePending] = useState(false);
  const [deleteError, setDeleteError] = useState("");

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

  const catalogQuery = useQuery({
    queryKey: queryKeys.skills.all,
    queryFn: async () => {
      const r = await api<{
        skills?: SkillRow[];
        system_skills?: SkillRow[];
        firm_skills?: SkillRow[];
        user_skills?: SkillRow[];
        closed_tools?: ClosedToolRow[];
      }>("/skills");
      const skills = [
        ...(r.skills || []),
        ...(r.system_skills || []),
        ...(r.firm_skills || []),
        ...(r.user_skills || []),
      ];
      const bySlug = new Map<string, SkillRow>();
      for (const s of skills) {
        if (s?.slug) bySlug.set(s.slug, s);
      }
      return {
        closedTools: (r.closed_tools || []).filter(
          (t) => t?.name && !RESTRICTED_ACTION_SLUGS.has(t.name),
        ),
        skills: Array.from(bySlug.values()),
      };
    },
  });

  const closedTools = catalogQuery.data?.closedTools || [];
  const skillOptions = useMemo(() => {
    const all = catalogQuery.data?.skills || [];
    return all
      .filter(
        (s) =>
          s.enabled === true &&
          !isSystemToolSkill(s) &&
          !RESTRICTED_ACTION_SLUGS.has((s.slug || "").trim()),
      )
      .slice()
      .sort((a, b) => (a.name || a.slug).localeCompare(b.name || b.slug));
  }, [catalogQuery.data?.skills]);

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
          graph: defaultFiveStageGraph(),
        }),
      });
      await qc.invalidateQueries({ queryKey: queryKeys.workflows.all });
      selectWorkflow(r.workflow.id);
    } catch (err) {
      setCreateError(err instanceof Error ? err.message : "create failed");
    } finally {
      setCreating(false);
    }
  }

  function selectWorkflow(id: string) {
    setSelected(id);
    setConfirmDelete(false);
    setDeleteError("");
  }

  async function onDelete() {
    if (!selected) return;
    const id = selected;
    setDeletePending(true);
    setDeleteError("");
    try {
      await api(`/workflows/${id}`, { method: "DELETE" });
      // Drop it from the list right away, then refetch so a reload agrees.
      qc.setQueryData<WorkflowRow[]>(queryKeys.workflows.all, (prev) =>
        Array.isArray(prev) ? prev.filter((w) => w.id !== id) : prev,
      );
      qc.removeQueries({ queryKey: queryKeys.workflows.detail(id) });
      setConfirmDelete(false);
      setSelected("");
      await qc.invalidateQueries({ queryKey: queryKeys.workflows.all });
    } catch (err) {
      setDeleteError(err instanceof Error ? err.message : "Could not delete this workflow");
    } finally {
      setDeletePending(false);
    }
  }

  function onSaved(w: WorkflowRow) {
    void qc.invalidateQueries({ queryKey: queryKeys.workflows.all });
    void qc.invalidateQueries({ queryKey: queryKeys.workflows.detail(w.id) });
  }

  const selectedName = rows.find((w) => w.id === selected)?.name || detail?.name || "Workflow";

  if (loading) return <p className="muted">Loading</p>;
  if (error) return <Err text={error} />;

  return (
    <div className="history-layout workflows-layout wf-layout">
      <div className="stack history-list">
        <div className="row wf-list-head">
          <Button type="button" size="sm" disabled={creating} onClick={() => void onCreate()}>
            {creating ? "…" : "New"}
          </Button>
          <Button
            type="button"
            size="sm"
            variant="secondary"
            disabled={!selected || deletePending || confirmDelete}
            onClick={() => {
              setDeleteError("");
              setConfirmDelete(true);
            }}
            aria-label={selected ? `Delete ${selectedName}` : "Delete"}
          >
            Delete
          </Button>
        </div>
        {confirmDelete && selected ? (
          <ConfirmDeleteTile
            name={selectedName}
            pending={deletePending}
            onConfirm={() => void onDelete()}
            onCancel={() => setConfirmDelete(false)}
          />
        ) : null}
        <Err text={deleteError} />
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
                    onClick={() => selectWorkflow(w.id)}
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
          <p className="muted wf-empty-pane">{WORKFLOWS_EMPTY_PANE}</p>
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
            closedTools={closedTools}
            skillOptions={skillOptions}
          />
        )}
      </div>
    </div>
  );
}
