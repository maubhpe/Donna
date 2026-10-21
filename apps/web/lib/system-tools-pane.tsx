"use client";

import { Button } from "@/components/ui/button";
import { Switch } from "@/components/ui/switch";
import { FormEvent, useEffect, useMemo, useState } from "react";
import { api } from "./api";
import { Pencil } from "./icons";
import type { SkillRow } from "./skills-pane";

type ClosedToolRow = {
  name: string;
  skill?: string;
  description?: string;
  aliases?: string[];
  requires_egress?: boolean;
  needs_endpoint?: boolean;
  connector_kind?: string;
  admin_gated?: boolean;
};

type ConnectorRow = {
  id: string;
  kind: string;
  name?: string;
  enabled?: boolean;
  endpoint?: string;
  enable_allowed?: boolean;
};

/** Canonical tools — Admin System Tools card order (local closed, then egress). */
const TOOL_ORDER = [
  "vault_search",
  "read_file",
  "list_files",
  "grep_files",
  "write_output",
  "edit_output",
  "cite",
  "produce_office",
  "web_search",
  "fetch_url",
  "graph",
  "mcp",
  "http",
] as const;

/** Legacy system packs that still enable these tools when present. */
const LEGACY_SKILLS_FOR_TOOL: Record<string, string[]> = {
  read_file: ["read_matter_files"],
  list_files: ["read_matter_files"],
  vault_search: ["search_vault"],
  grep_files: ["search_vault"],
  cite: ["cite_sources"],
  write_output: ["write_deliverable"],
  edit_output: ["write_deliverable"],
  produce_office: ["write_deliverable"],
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

/** UI-only: strip `# Description` so Influence shows Instructions. */
function instructionsOnly(raw: string): string {
  const text = raw || "";
  const stripped = text.replace(/^#\s*Description\b[^\n]*\n[\s\S]*?(?=^#\s|$)/gim, "");
  return stripped.replace(/^#\s*Description\b[^\n]*\n?/gim, "").trim();
}

function titleCaseTool(name: string): string {
  return name
    .split("_")
    .filter(Boolean)
    .map((w) => w.charAt(0).toUpperCase() + w.slice(1))
    .join(" ");
}

type ToolCard = {
  name: string;
  description: string;
  aliases: string[];
  skill: SkillRow | null;
  legacySkills: SkillRow[];
  requiresEgress: boolean;
  needsEndpoint: boolean;
  connectorKind: string;
  connector: ConnectorRow | null;
};

type Mode = "list" | "edit";

export function SystemToolsPane() {
  const [catalog, setCatalog] = useState<ClosedToolRow[]>([]);
  const [systemSkills, setSystemSkills] = useState<SkillRow[]>([]);
  const [connectors, setConnectors] = useState<ConnectorRow[]>([]);
  const [openName, setOpenName] = useState("");
  const [mode, setMode] = useState<Mode>("list");
  const [editing, setEditing] = useState<ToolCard | null>(null);
  const [influence, setInfluence] = useState("");
  const [endpointDraft, setEndpointDraft] = useState<Record<string, string>>({});
  const [error, setError] = useState("");
  const [note, setNote] = useState("");
  const [pending, setPending] = useState(false);

  async function reload() {
    const r = await api<{
      system_skills?: SkillRow[];
      skills?: SkillRow[];
      closed_tools?: ClosedToolRow[];
    }>("/skills");
    const system =
      r.system_skills ||
      (r.skills || []).filter((s) => s.builtin || s.kind === "system" || s.scope === "system");
    setSystemSkills(system);
    setCatalog(r.closed_tools || []);
    try {
      const c = await api<{ connectors?: ConnectorRow[] }>("/admin/connectors");
      setConnectors(c.connectors || []);
    } catch {
      setConnectors([]);
    }
  }

  useEffect(() => {
    reload().catch((err) => setError(err instanceof Error ? err.message : "load failed"));
  }, []);

  const bySlug = useMemo(() => {
    const map = new Map<string, SkillRow>();
    for (const s of systemSkills) {
      if (s?.slug) map.set(s.slug, s);
    }
    return map;
  }, [systemSkills]);

  const connectorsByKind = useMemo(() => {
    const map = new Map<string, ConnectorRow>();
    for (const c of connectors) {
      if (c?.kind) map.set(c.kind, c);
    }
    return map;
  }, [connectors]);

  const cards: ToolCard[] = useMemo(() => {
    const catalogByName = new Map(catalog.map((t) => [t.name, t]));
    const names =
      catalog.length > 0
        ? [
            ...TOOL_ORDER.filter((n) => catalogByName.has(n)),
            ...catalog.map((t) => t.name).filter((n) => !(TOOL_ORDER as readonly string[]).includes(n as typeof TOOL_ORDER[number])),
          ]
        : [...TOOL_ORDER];
    const seen = new Set<string>();
    const out: ToolCard[] = [];
    for (const name of names) {
      if (seen.has(name)) continue;
      seen.add(name);
      const row = catalogByName.get(name);
      const primarySlug = row?.skill || name;
      const skill = bySlug.get(primarySlug) || bySlug.get(name) || null;
      const legacySkills = (LEGACY_SKILLS_FOR_TOOL[name] || [])
        .map((slug) => bySlug.get(slug))
        .filter((s): s is SkillRow => Boolean(s));
      const connectorKind = row?.connector_kind || (row?.requires_egress ? name : "");
      const connector = connectorKind ? connectorsByKind.get(connectorKind) || null : null;
      out.push({
        name,
        description: row?.description || skill?.description || "",
        aliases: row?.aliases || [],
        skill,
        legacySkills,
        requiresEgress: Boolean(row?.requires_egress || row?.admin_gated),
        needsEndpoint: Boolean(row?.needs_endpoint || row?.requires_egress),
        connectorKind,
        connector,
      });
    }
    return out;
  }, [catalog, bySlug, connectorsByKind]);

  function toolIsOn(card: ToolCard): boolean {
    const skillOn = Boolean(card.skill && card.skill.enabled);
    const legacyOn = card.legacySkills.some((s) => s.enabled);
    if (card.needsEndpoint) {
      const ep = (endpointDraft[card.name] ?? card.connector?.endpoint ?? "").trim();
      return skillOn && Boolean(ep) && Boolean(card.connector?.enabled);
    }
    return skillOn || legacyOn;
  }

  function backToList() {
    setMode("list");
    setEditing(null);
    setInfluence("");
    setError("");
  }

  function openEdit(card: ToolCard) {
    if (!card.skill) {
      setError(`No system skill row for tool “${card.name}” — re-seed to create it.`);
      return;
    }
    setError("");
    setNote("");
    setEditing(card);
    setInfluence(instructionsOnly(card.skill.body || card.skill.description || ""));
    setMode("edit");
  }

  async function onSaveInfluence(e: FormEvent) {
    e.preventDefault();
    if (!editing?.skill) return;
    setPending(true);
    setError("");
    setNote("");
    try {
      await api(`/skills/${editing.skill.id}`, {
        method: "PATCH",
        body: JSON.stringify({
          body: influence,
          description: editing.skill.description ?? "",
        }),
      });
      setNote(`Saved influence for “${editing.name}”`);
      backToList();
      await reload();
      setOpenName(editing.name);
    } catch (err) {
      setError(err instanceof Error ? err.message : "save failed");
    } finally {
      setPending(false);
    }
  }

  async function onRevert(card: ToolCard): Promise<boolean> {
    if (!card.skill?.revertible) return false;
    if (!window.confirm(`Revert influence for “${card.name}” to the default SKILL.md?`)) return false;
    setPending(true);
    setError("");
    setNote("");
    try {
      await api(`/skills/${card.skill.id}/revert`, { method: "POST" });
      setNote(`Reverted “${card.name}” to default`);
      await reload();
      return true;
    } catch (err) {
      setError(err instanceof Error ? err.message : "revert failed");
      return false;
    } finally {
      setPending(false);
    }
  }

  async function saveEndpoint(card: ToolCard, endpoint: string) {
    if (!card.connector?.id) {
      throw new Error(`No connector row for ${card.name} — re-seed connectors.`);
    }
    await api(`/admin/connectors/${card.connector.id}`, {
      method: "PUT",
      body: JSON.stringify({ endpoint }),
    });
  }

  async function onToggle(card: ToolCard, next: boolean) {
    setPending(true);
    setError("");
    setNote("");
    try {
      if (next) {
        if (card.needsEndpoint) {
          const ep = (endpointDraft[card.name] ?? card.connector?.endpoint ?? "").trim();
          if (!ep) {
            throw new Error(`Set an endpoint for “${card.name}” before enabling.`);
          }
          await saveEndpoint(card, ep);
          if (card.connector?.id) {
            await api(`/admin/connectors/${card.connector.id}/enable`, { method: "POST" });
          }
        }
        if (card.skill) {
          await api(`/skills/${card.skill.id}/enable`, { method: "POST" });
        } else if (card.legacySkills[0]) {
          await api(`/skills/${card.legacySkills[0].id}/enable`, { method: "POST" });
        } else {
          throw new Error(`No skill row to enable for ${card.name}`);
        }
        setNote(
          card.requiresEgress
            ? `Enabled egress tool “${card.name}” (Admin explicit)`
            : `Enabled tool “${card.name}” for Legal Assistant`,
        );
      } else {
        const targets = [...(card.skill ? [card.skill] : []), ...card.legacySkills];
        const seen = new Set<string>();
        for (const s of targets) {
          if (!s.id || seen.has(s.id)) continue;
          seen.add(s.id);
          await api(`/skills/${s.id}/disable`, { method: "POST" });
        }
        if (card.needsEndpoint && card.connector?.id) {
          await api(`/admin/connectors/${card.connector.id}/disable`, { method: "POST" });
        }
        setNote(`Disabled tool “${card.name}” for Legal Assistant`);
      }
      await reload();
    } catch (err) {
      setError(err instanceof Error ? err.message : "enable/disable failed");
    } finally {
      setPending(false);
    }
  }

  async function onSaveEndpoint(card: ToolCard) {
    setPending(true);
    setError("");
    setNote("");
    try {
      const ep = (endpointDraft[card.name] ?? card.connector?.endpoint ?? "").trim();
      await saveEndpoint(card, ep);
      setNote(`Saved endpoint for “${card.name}”`);
      await reload();
    } catch (err) {
      setError(err instanceof Error ? err.message : "endpoint save failed");
    } finally {
      setPending(false);
    }
  }

  if (mode === "edit" && editing?.skill) {
    return (
      <div className="stack skills-pane">
        <Button variant="secondary" className="text-btn" type="button" onClick={backToList}>
          ← Back to System Tools
        </Button>
        <h2 className="matter-workspace-section">Edit influence — {editing.name}</h2>
        <p className="muted">
          Tool core invoke/schema stays fixed in code. Influence text steers how Legal Assistant uses this tool.
        </p>
        <form className="stack" onSubmit={(e) => void onSaveInfluence(e)}>
          <label className="field">
            Influence
            <textarea
              value={influence}
              onChange={(e) => setInfluence(e.target.value)}
              rows={14}
              aria-label="Tool influence"
            />
          </label>
          <Err text={error} />
          <div className="row matters-toolbar">
            <Button type="submit" disabled={pending}>
              {pending ? "Saving…" : "Save"}
            </Button>
            {editing.skill.revertible ? (
              <Button
                variant="secondary"
                type="button"
                disabled={pending}
                onClick={() => {
                  void (async () => {
                    const ok = await onRevert(editing);
                    if (!ok) return;
                    try {
                      const r = await api<{ skill: SkillRow }>(`/skills/${editing.skill!.id}`);
                      setInfluence(instructionsOnly(r.skill.body || r.skill.description || ""));
                      setNote("Reverted to default");
                    } catch {
                      /* list already refreshed */
                    }
                  })();
                }}
              >
                Revert to Default
              </Button>
            ) : null}
          </div>
        </form>
      </div>
    );
  }

  return (
    <div className="stack skills-pane">
      <Err text={error} />
      {note ? <p className="ok">{note}</p> : null}
      <section className="skills-section" aria-label="System Tools">
        {cards.length === 0 ? (
          <Note>No closed tools catalogued yet.</Note>
        ) : (
          <div className="admin-card-list">
            {cards.map((card) => {
              const open = openName === card.name;
              const isOn = toolIsOn(card);
              const displayName = card.skill?.name || titleCaseTool(card.name);
              const aliasLine =
                card.aliases.length > 0 ? `also: ${card.aliases.join(", ")}` : null;
              const epValue = endpointDraft[card.name] ?? card.connector?.endpoint ?? "";
              return (
                <article key={card.name} className={`admin-card${open ? " admin-card-open" : ""}`}>
                  <div className="admin-card-head">
                    <div className="admin-card-titleblock">
                      <span className="admin-card-name">{displayName}</span>
                      <span className="admin-card-status">
                        Tool
                        {card.requiresEgress ? " · Admin-gated egress" : ""}
                        {aliasLine ? ` · ${aliasLine}` : ""}
                      </span>
                    </div>
                    <div className="models-card-actions">
                      <label
                        className="skills-enable"
                        title={isOn ? "Disable tool" : "Enable tool for Legal Assistant"}
                      >
                        <span className="skills-enable-label">{isOn ? "On" : "Off"}</span>
                        <Switch
                          checked={isOn}
                          disabled={pending || (!card.skill && card.legacySkills.length === 0)}
                          aria-label={`${isOn ? "Disable" : "Enable"} ${card.name}`}
                          onCheckedChange={(next) => void onToggle(card, next)}
                        />
                      </label>
                      <Button
                        variant="secondary"
                        className="icon-btn"
                        type="button"
                        aria-label={open ? "Collapse tool" : "Expand tool"}
                        aria-expanded={open}
                        onClick={() => setOpenName(open ? "" : card.name)}
                      >
                        <Pencil />
                      </Button>
                    </div>
                  </div>
                  {open ? (
                    <div className="admin-card-body">
                      <p className="muted skills-tools-line">
                        <code>{card.name}</code>
                        {card.aliases.length > 0 ? ` · aliases: ${card.aliases.join(", ")}` : ""}
                      </p>
                      {card.description ? <p className="muted">{card.description}</p> : null}
                      {card.needsEndpoint ? (
                        <div className="stack" style={{ marginBottom: "0.75rem" }}>
                          <label className="field">
                            Endpoint (required to enable)
                            <input
                              type="url"
                              value={epValue}
                              placeholder="http://127.0.0.1:8080/search"
                              aria-label={`${card.name} endpoint`}
                              onChange={(e) =>
                                setEndpointDraft((prev) => ({ ...prev, [card.name]: e.target.value }))
                              }
                            />
                          </label>
                          <Button
                            variant="secondary"
                            type="button"
                            disabled={pending || !card.connector?.id}
                            onClick={() => void onSaveEndpoint(card)}
                          >
                            Save endpoint
                          </Button>
                          <p className="muted">
                            Fail-closed: destination must pass Admin egress allowlist. No silent cloud.
                          </p>
                        </div>
                      ) : null}
                      <pre className="skills-contents">
                        {instructionsOnly(card.skill?.body || "") ||
                          card.description ||
                          "(no influence text yet)"}
                      </pre>
                      <div className="row matters-toolbar skills-actions">
                        <Button
                          variant="secondary"
                          type="button"
                          disabled={pending || !card.skill}
                          onClick={() => openEdit(card)}
                        >
                          Edit influence
                        </Button>
                        {card.skill?.revertible ? (
                          <Button
                            variant="secondary"
                            type="button"
                            disabled={pending}
                            onClick={() => void onRevert(card)}
                          >
                            Revert to Default
                          </Button>
                        ) : null}
                      </div>
                    </div>
                  ) : null}
                </article>
              );
            })}
          </div>
        )}
      </section>
    </div>
  );
}
