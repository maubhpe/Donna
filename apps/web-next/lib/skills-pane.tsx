"use client";

import { Button } from "@/components/ui/button";
import { Switch } from "@/components/ui/switch";
import { FormEvent, useEffect, useRef, useState } from "react";
import { api } from "./api";
import { Pencil } from "./icons";

export type SkillRow = {
  id: string;
  slug: string;
  name: string;
  description?: string;
  body?: string;
  tools?: string[];
  enabled?: boolean;
  closed?: boolean;
  requires_egress?: boolean;
  builtin?: boolean;
  kind?: "system" | "user" | "firm" | string;
  scope?: "system" | "user" | "firm" | string;
  owner_user_id?: string | null;
  revertible?: boolean;
  deletable?: boolean;
};

type ClosedToolRow = {
  name: string;
  skill?: string;
  description?: string;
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

function slugify(raw: string): string {
  return raw
    .trim()
    .toLowerCase()
    .replace(/[^a-z0-9]+/g, "_")
    .replace(/^_+|_+$/g, "")
    .slice(0, 118);
}


/** UI-only: strip `# Description` so Contract shows Instructions. */
function instructionsOnly(raw: string): string {
  const text = raw || "";
  const stripped = text.replace(/^#\s*Description\b[^\n]*\n[\s\S]*?(?=^#\s|$)/gim, "");
  return stripped.replace(/^#\s*Description\b[^\n]*\n?/gim, "").trim();
}


type Mode = "list" | "create" | "import" | "inherit" | "edit";

export function SkillsPane({ scope = "user" }: { scope?: "user" | "system" | "firm" | "all" }) {
  const [systemSkills, setSystemSkills] = useState<SkillRow[]>([]);
  const [closedTools, setClosedTools] = useState<ClosedToolRow[]>([]);
  const [firmSkills, setFirmSkills] = useState<SkillRow[]>([]);
  const [userSkills, setUserSkills] = useState<SkillRow[]>([]);
  const [openId, setOpenId] = useState("");
  const [mode, setMode] = useState<Mode>("list");
  const [editing, setEditing] = useState<SkillRow | null>(null);
  const [error, setError] = useState("");
  const [note, setNote] = useState("");
  const [pending, setPending] = useState(false);

  const [name, setName] = useState("");
  const [description, setDescription] = useState("");
  const [body, setBody] = useState("");
  const [enabled, setEnabled] = useState(true);
  const fileRef = useRef<HTMLInputElement | null>(null);

  async function reload() {
    const r = await api<{
      system_skills?: SkillRow[];
      firm_skills?: SkillRow[];
      user_skills?: SkillRow[];
      skills?: SkillRow[];
      closed_tools?: ClosedToolRow[];
    }>("/skills");
    const system = r.system_skills || (r.skills || []).filter((s) => s.builtin || s.kind === "system" || s.scope === "system");
    const firm =
      r.firm_skills ||
      (r.skills || []).filter((s) => !s.builtin && (s.kind === "firm" || s.scope === "firm"));
    const user =
      r.user_skills ||
      (r.skills || []).filter(
        (s) => !s.builtin && s.kind !== "system" && s.kind !== "firm" && s.scope !== "firm" && s.scope !== "system",
      );
    setSystemSkills(system);
    setClosedTools(r.closed_tools || []);
    setFirmSkills(firm);
    setUserSkills(user);
  }

  useEffect(() => {
    reload().catch((err) => setError(err instanceof Error ? err.message : "load failed"));
  }, []);

  function resetForm() {
    setName("");
    setDescription("");
    setBody("");
    setEnabled(true);
    setEditing(null);
    if (fileRef.current) fileRef.current.value = "";
  }

  function openCreate() {
    setError("");
    setNote("");
    resetForm();
    setMode("create");
  }

  function openImport() {
    setError("");
    setNote("");
    resetForm();
    setMode("import");
  }

  function openInherit() {
    setError("");
    setNote("");
    resetForm();
    setMode("inherit");
  }

  async function onInherit(skill: SkillRow) {
    setPending(true);
    setError("");
    setNote("");
    try {
      const r = await api<{ skill: SkillRow }>(`/skills/${skill.id}/inherit`, {
        method: "POST",
        body: JSON.stringify({}),
      });
      setNote(`Inherited “${r.skill?.name || skill.name}” into your skills`);
      backToList();
      await reload();
      if (r.skill?.id) setOpenId(r.skill.id);
    } catch (err) {
      setError(err instanceof Error ? err.message : "inherit failed");
    } finally {
      setPending(false);
    }
  }

  function openEdit(skill: SkillRow) {
    setError("");
    setNote("");
    setEditing(skill);
    setName(skill.name || "");
    setDescription(skill.description || "");
    setBody(instructionsOnly(skill.body || ""));
    setEnabled(skill.enabled !== false);
    setMode("edit");
  }

  function backToList() {
    setMode("list");
    resetForm();
    setError("");
    setNote("");
  }

  async function onCreate(e: FormEvent) {
    e.preventDefault();
    setPending(true);
    setError("");
    setNote("");
    try {
      const nextSlug = slugify(name);
      const createScope = scope === "firm" ? "firm" : "user";
      const r = await api<{ skill: SkillRow }>("/skills", {
        method: "POST",
        body: JSON.stringify({
          slug: createScope === "firm" ? (nextSlug.startsWith("firm_") || nextSlug.startsWith("firm-") ? nextSlug : `firm-${nextSlug}`) : nextSlug,
          name: name.trim() || nextSlug,
          description: description.trim(),
          body: body,
          enabled,
          closed: true,
          requires_egress: false,
          scope: createScope,
        }),
      });
      setNote(`Created skill “${r.skill?.name || nextSlug}”`);
      backToList();
      await reload();
      if (r.skill?.id) setOpenId(r.skill.id);
    } catch (err) {
      setError(err instanceof Error ? err.message : "create failed");
    } finally {
      setPending(false);
    }
  }

  async function onImport(e: FormEvent) {
    e.preventDefault();
    setPending(true);
    setError("");
    setNote("");
    try {
      let markdown = body.trim();
      const file = fileRef.current?.files?.[0];
      if (file) {
        markdown = await file.text();
      }
      if (!markdown) {
        setError("Choose a .md file or paste SKILL.md contents");
        setPending(false);
        return;
      }
      // Import New Skill → user; firm pane passes scope=firm (admin-only on API).
      const importScope = scope === "firm" ? "firm" : "user";
      const r = await api<{ skill: SkillRow; skills?: SkillRow[] }>("/skills/import", {
        method: "POST",
        body: JSON.stringify({
          markdown,
          enabled,
          scope: importScope,
          ...(name.trim() ? { name: name.trim() } : {}),
        }),
      });
      const count = r.skills?.length || 1;
      const label = r.skill?.name || r.skill?.slug || "skill";
      setNote(count > 1 ? `Imported ${count} skills from pack (first: “${label}”)` : `Imported skill “${label}”`);
      backToList();
      await reload();
      if (r.skill?.id) setOpenId(r.skill.id);
    } catch (err) {
      setError(err instanceof Error ? err.message : "import failed");
    } finally {
      setPending(false);
    }
  }

  async function onSaveEdit(e: FormEvent) {
    e.preventDefault();
    if (!editing) return;
    setPending(true);
    setError("");
    setNote("");
    try {
      await api(`/skills/${editing.id}`, {
        method: "PATCH",
        body: JSON.stringify({
          name: name.trim() || editing.name,
          description: editing.description ?? description.trim(),
          body,
          enabled,
        }),
      });
      setNote("Skill saved");
      backToList();
      await reload();
      setOpenId(editing.id);
    } catch (err) {
      setError(err instanceof Error ? err.message : "save failed");
    } finally {
      setPending(false);
    }
  }

  async function onRevert(skill: SkillRow): Promise<boolean> {
    if (!window.confirm(`Revert “${skill.name}” to the default SKILL.md?`)) return false;
    setPending(true);
    setError("");
    setNote("");
    try {
      await api(`/skills/${skill.id}/revert`, { method: "POST" });
      setNote(`Reverted “${skill.name}” to default`);
      await reload();
      return true;
    } catch (err) {
      setError(err instanceof Error ? err.message : "revert failed");
      return false;
    } finally {
      setPending(false);
    }
  }

  async function onDelete(skill: SkillRow) {
    if (skill.builtin || skill.deletable === false) return;
    if (!window.confirm(`Delete ${skill.kind === "firm" || skill.scope === "firm" ? "firm" : "user"} skill “${skill.name}”?`)) return;
    setPending(true);
    setError("");
    setNote("");
    try {
      await api(`/skills/${skill.id}`, { method: "DELETE" });
      if (openId === skill.id) setOpenId("");
      setNote(`Deleted “${skill.name}”`);
      await reload();
    } catch (err) {
      setError(err instanceof Error ? err.message : "delete failed");
    } finally {
      setPending(false);
    }
  }

  async function onToggleEnabled(skill: SkillRow, next: boolean) {
    setPending(true);
    setError("");
    setNote("");
    try {
      const r = await api<{ skill: SkillRow }>(`/skills/${skill.id}/${next ? "enable" : "disable"}`, {
        method: "POST",
      });
      setNote(`${next ? "Enabled" : "Disabled"} “${r.skill?.name || skill.name}” for Legal Assistant`);
      await reload();
    } catch (err) {
      setError(err instanceof Error ? err.message : "enable/disable failed");
    } finally {
      setPending(false);
    }
  }

  function skillStatus(skill: SkillRow, pane: "system" | "user" | "firm") {
    if (skill.enabled === false || skill.requires_egress) {
      return [skill.enabled === false ? "disabled" : null, skill.requires_egress ? "egress" : null]
        .filter(Boolean)
        .join(" · ");
    }
    if (pane === "firm") return "enabled · Legal Assistant";
    return "";
  }

  function skillCard(skill: SkillRow, pane: "system" | "user" | "firm") {
    const open = openId === skill.id;
    const isOn = skill.enabled !== false;
    const showEnableSwitch = pane === "firm" || pane === "user";
    const status = skillStatus(skill, pane);
    return (
      <article key={skill.id} className={`admin-card${open ? " admin-card-open" : ""}`}>
        <div className="admin-card-head">
          <div className="admin-card-titleblock">
            <span className="admin-card-name">{skill.name}</span>
            {status ? <span className="admin-card-status">{status}</span> : null}
          </div>
          <div className="models-card-actions">
            {showEnableSwitch ? (
              <label className="skills-enable" title={isOn ? "Disable skill" : "Enable skill for Legal Assistant"}>
                <span className="skills-enable-label">{isOn ? "On" : "Off"}</span>
                <Switch
                  checked={isOn}
                  disabled={pending}
                  aria-label={`${isOn ? "Disable" : "Enable"} ${skill.name}`}
                  onCheckedChange={(next) => void onToggleEnabled(skill, next)}
                />
              </label>
            ) : null}
            <Button
              variant="secondary"
              className="icon-btn"
              type="button"
              aria-label={open ? "Collapse skill" : "Expand skill"}
              aria-expanded={open}
              onClick={() => setOpenId(open ? "" : skill.id)}
            >
              <Pencil />
            </Button>
          </div>
        </div>
        {open ? (
          <div className="admin-card-body">
            {skill.tools && skill.tools.length > 0 ? (
              <p className="muted skills-tools-line">
                Tools: {skill.tools.join(", ")}
              </p>
            ) : null}
            <pre className="skills-contents">{instructionsOnly(skill.body || "") || "(empty)"}</pre>
            <div className="row matters-toolbar skills-actions">
              <Button variant="secondary" type="button" disabled={pending} onClick={() => openEdit(skill)}>
                Modify
              </Button>
              {skill.revertible ? (
                <Button variant="secondary" type="button" disabled={pending} onClick={() => void onRevert(skill)}>
                  Revert to Default
                </Button>
              ) : null}
              {(pane === "user" || pane === "firm") && skill.deletable !== false && !skill.builtin ? (
                <Button variant="destructive" type="button" disabled={pending} onClick={() => void onDelete(skill)}>
                  Delete
                </Button>
              ) : null}
            </div>
          </div>
        ) : null}
      </article>
    );
  }

  if (mode === "create") {
    return (
      <div className="stack skills-pane">
        <Button variant="secondary" className="text-btn" type="button" onClick={backToList}>
          ← Back to skills
        </Button>
        <h2 className="matter-workspace-section">Create New Skill</h2>
        <form className="stack" onSubmit={(e) => void onCreate(e)}>
          <label className="field">
            Name
            <input
              value={name}
              onChange={(e) => setName(e.target.value)}
              required
              placeholder="My review checklist"
              autoComplete="off"
            />
          </label>
          <label className="field">
            Contract
            <textarea
              value={body}
              onChange={(e) => setBody(e.target.value)}
              rows={12}
              placeholder={"Instructions for Donna…"}
            />
          </label>
          <label className="check-row">
            <input type="checkbox" checked={enabled} onChange={(e) => setEnabled(e.target.checked)} />
            Enabled
          </label>
          <Err text={error} />
          <Button type="submit" disabled={pending || !name.trim()}>
            {pending ? "Creating…" : "Create skill"}
          </Button>
        </form>
      </div>
    );
  }

  if (mode === "import") {
    return (
      <div className="stack skills-pane">
        <Button variant="secondary" className="text-btn" type="button" onClick={backToList}>
          ← Back to skills
        </Button>
        <h2 className="matter-workspace-section">Import New Skill</h2>
        <Note>
          Local packs only. Front matter or pack manifest must include an SPDX license: MIT,
          Apache-2.0, BSD-2-Clause, or BSD-3-Clause. Missing, unknown, AGPL/GPL, and Proprietary
          are rejected. AussieAgentsSkills catalog import waits on SPDX clearance — not available here.
        </Note>
        <form className="stack" onSubmit={(e) => void onImport(e)}>
          <label className="field">
            SKILL.md or pack (.md)
            <input ref={fileRef} type="file" accept=".md,text/markdown,text/plain" />
          </label>
          <label className="field">
            Or paste markdown
            <textarea
              value={body}
              onChange={(e) => setBody(e.target.value)}
              rows={12}
              placeholder={"---\nid: my_skill\nname: My skill\nlicense: MIT\n---\n\n# My skill\n"}
            />
          </label>
          <label className="field">
            Override name (optional)
            <input value={name} onChange={(e) => setName(e.target.value)} autoComplete="off" />
          </label>
          <label className="check-row">
            <input type="checkbox" checked={enabled} onChange={(e) => setEnabled(e.target.checked)} />
            Enabled
          </label>
          <Err text={error} />
          <Button type="submit" disabled={pending}>
            {pending ? "Importing…" : "Import skill"}
          </Button>
        </form>
      </div>
    );
  }

  if (mode === "inherit") {
    return (
      <div className="stack skills-pane">
        <Button variant="secondary" className="text-btn" type="button" onClick={backToList}>
          ← Back to skills
        </Button>
        <h2 className="matter-workspace-section">Inherit from firm</h2>
        <Note>Pick a firm skill to copy into your user skills. Your copy is editable and independent of the firm catalog.</Note>
        <Err text={error} />
        {firmSkills.length === 0 ? (
          <Note>No firm skills available to inherit.</Note>
        ) : (
          <div className="admin-card-list">
            {firmSkills.map((skill) => (
              <article key={skill.id} className="admin-card">
                <div className="admin-card-head">
                  <div className="admin-card-titleblock">
                    <span className="admin-card-name">{skill.name}</span>
                    {skill.description ? <span className="admin-card-status">{skill.description}</span> : null}
                  </div>
                  <Button
                    variant="secondary"
                    type="button"
                    disabled={pending}
                    onClick={() => void onInherit(skill)}
                  >
                    {pending ? "Copying…" : "Inherit"}
                  </Button>
                </div>
              </article>
            ))}
          </div>
        )}
      </div>
    );
  }

  if (mode === "edit" && editing) {
    return (
      <div className="stack skills-pane">
        <Button variant="secondary" className="text-btn" type="button" onClick={backToList}>
          ← Back to skills
        </Button>
        <h2 className="matter-workspace-section">Modify {editing.builtin || editing.kind === "system" || editing.scope === "system" ? "System" : editing.kind === "firm" || editing.scope === "firm" ? "Firm" : "User"} Skill</h2>
        <form className="stack" onSubmit={(e) => void onSaveEdit(e)}>
          <label className="field">
            Name
            <input value={name} onChange={(e) => setName(e.target.value)} required autoComplete="off" />
          </label>
          <label className="field">
            Contract
            <textarea
              value={body}
              onChange={(e) => setBody(e.target.value)}
              rows={14}
              aria-label="Contract"
            />
          </label>
          <label className="check-row">
            <input type="checkbox" checked={enabled} onChange={(e) => setEnabled(e.target.checked)} />
            Enabled
          </label>
          <Err text={error} />
          <div className="row matters-toolbar">
            <Button type="submit" disabled={pending}>
              {pending ? "Saving…" : "Save"}
            </Button>
            {editing.revertible && (
              <Button variant="secondary" type="button" disabled={pending} onClick={() => {
                  void (async () => {
                    const ok = await onRevert(editing);
                    if (!ok) return;
                    try {
                      const r = await api<{ skill: SkillRow }>(`/skills/${editing.id}`);
                      openEdit(r.skill);
                      setMode("edit");
                      setNote("Reverted to default");
                    } catch {
                      /* list already refreshed */
                    }
                  })();
                }}
              >
                Revert to Default
              </Button>
            )}
          </div>
        </form>
      </div>
    );
  }

  const showSystem = scope === "system" || scope === "all";
  const showFirm = scope === "firm" || scope === "all";
  const showUser = scope === "user" || scope === "all";

  return (
    <div className="stack skills-pane">
      <Err text={error} />
      {note ? <p className="ok">{note}</p> : null}

      {showSystem ? (
        <section className="skills-section">
          <h2 className="workflows-section-title">System Tools</h2>
          {closedTools.length > 0 ? (
            <div className="admin-card-list" style={{ marginBottom: "1rem" }}>
              {closedTools.map((t) => (
                <article key={t.name} className="admin-card">
                  <div className="admin-card-head">
                    <div className="admin-card-titleblock">
                      <span className="admin-card-name">{t.name}</span>
                      {t.skill ? <span className="admin-card-status">skill · {t.skill}</span> : null}
                    </div>
                  </div>
                  {t.description ? <div className="admin-card-body"><p className="muted">{t.description}</p></div> : null}
                </article>
              ))}
            </div>
          ) : null}
          {systemSkills.length === 0 ? (
            <Note>No system tools seeded yet.</Note>
          ) : (
            <div className="admin-card-list">{systemSkills.map((s) => skillCard(s, "system"))}</div>
          )}
        </section>
      ) : null}

      {showFirm ? (
        <section className="skills-section">
          <div className="row matters-toolbar skills-section-head">
            <h2 className="workflows-section-title">Firm Skills</h2>
            <div className="row matters-toolbar">
              <Button variant="secondary" type="button" onClick={openCreate}>
                Create New Skill
              </Button>
              <Button variant="secondary" type="button" onClick={openImport}>
                Import New Skill
              </Button>
            </div>
          </div>
          {firmSkills.length === 0 ? (
            <Note>No firm skills seeded yet.</Note>
          ) : (
            <div className="admin-card-list">{firmSkills.map((s) => skillCard(s, "firm"))}</div>
          )}
        </section>
      ) : null}

      {showUser ? (
        <section className="skills-section">
          <div className="row matters-toolbar skills-section-head">
            <h2 className="workflows-section-title">User Skills</h2>
            <div className="row matters-toolbar">
              <Button variant="secondary" type="button" onClick={openCreate}>
                Create New Skill
              </Button>
              <Button variant="secondary" type="button" onClick={openInherit}>
                Inherit from firm
              </Button>
              <Button variant="secondary" type="button" onClick={openImport}>
                Import New Skill
              </Button>
            </div>
          </div>
          {userSkills.length === 0 ? (
            <Note>No user skills yet. Create, inherit from firm, or import a .md skill pack.</Note>
          ) : (
            <div className="admin-card-list">{userSkills.map((s) => skillCard(s, "user"))}</div>
          )}
        </section>
      ) : null}
    </div>
  );
}
