"use client";

import { FormEvent, useEffect, useRef, useState } from "react";
import { api } from "./api";

export type SkillRow = {
  id: string;
  slug: string;
  name: string;
  description?: string;
  body?: string;
  enabled?: boolean;
  closed?: boolean;
  requires_egress?: boolean;
  builtin?: boolean;
  kind?: "system" | "user" | string;
  owner_user_id?: string | null;
  revertible?: boolean;
  deletable?: boolean;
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

type Mode = "list" | "create" | "import" | "edit";

export function SkillsPane({ scope = "user" }: { scope?: "user" | "system" | "all" }) {
  const [systemSkills, setSystemSkills] = useState<SkillRow[]>([]);
  const [userSkills, setUserSkills] = useState<SkillRow[]>([]);
  const [openId, setOpenId] = useState("");
  const [mode, setMode] = useState<Mode>("list");
  const [editing, setEditing] = useState<SkillRow | null>(null);
  const [error, setError] = useState("");
  const [note, setNote] = useState("");
  const [pending, setPending] = useState(false);

  const [name, setName] = useState("");
  const [slug, setSlug] = useState("");
  const [description, setDescription] = useState("");
  const [body, setBody] = useState("");
  const [enabled, setEnabled] = useState(true);
  const fileRef = useRef<HTMLInputElement | null>(null);

  async function reload() {
    const r = await api<{
      system_skills?: SkillRow[];
      user_skills?: SkillRow[];
      skills?: SkillRow[];
    }>("/skills");
    const system = r.system_skills || (r.skills || []).filter((s) => s.builtin || s.kind === "system");
    const user = r.user_skills || (r.skills || []).filter((s) => !s.builtin && s.kind !== "system");
    setSystemSkills(system);
    setUserSkills(user);
  }

  useEffect(() => {
    reload().catch((err) => setError(err instanceof Error ? err.message : "load failed"));
  }, []);

  function resetForm() {
    setName("");
    setSlug("");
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

  function openEdit(skill: SkillRow) {
    setError("");
    setNote("");
    setEditing(skill);
    setName(skill.name || "");
    setSlug(skill.slug || "");
    setDescription(skill.description || "");
    setBody(skill.body || "");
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
      const nextSlug = slugify(slug || name);
      const r = await api<{ skill: SkillRow }>("/skills", {
        method: "POST",
        body: JSON.stringify({
          slug: nextSlug,
          name: name.trim() || nextSlug,
          description: description.trim(),
          body: body,
          enabled,
          closed: true,
          requires_egress: false,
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
      const payload: { markdown: string; slug?: string; name?: string; enabled?: boolean } = {
        markdown,
        enabled,
      };
      if (slug.trim()) payload.slug = slugify(slug);
      if (name.trim()) payload.name = name.trim();
      const r = await api<{ skill: SkillRow }>("/skills/import", {
        method: "POST",
        body: JSON.stringify(payload),
      });
      setNote(`Imported skill “${r.skill?.name || r.skill?.slug || "skill"}”`);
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
          description: description.trim(),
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
    if (!window.confirm(`Delete user skill “${skill.name}”?`)) return;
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

  function skillCard(skill: SkillRow, pane: "system" | "user") {
    const open = openId === skill.id;
    return (
      <li key={skill.id} className={`skills-card${open ? " is-open" : ""}`}>
        <button
          type="button"
          className="skills-card-toggle"
          aria-expanded={open}
          onClick={() => setOpenId(open ? "" : skill.id)}
        >
          <span className="skills-card-title">{skill.name}</span>
          <span className="skills-card-meta">
            {skill.slug}
            {skill.enabled === false ? " · disabled" : ""}
            {skill.requires_egress ? " · egress" : ""}
          </span>
        </button>
        {open ? (
          <div className="skills-card-body">
            {skill.description ? <p className="skills-desc">{skill.description}</p> : null}
            <pre className="skills-contents">{skill.body || "(empty)"}</pre>
            <div className="row matters-toolbar skills-actions">
              <button className="btn" type="button" disabled={pending} onClick={() => openEdit(skill)}>
                Modify
              </button>
              {skill.revertible ? (
                <button className="btn" type="button" disabled={pending} onClick={() => void onRevert(skill)}>
                  Revert to Default
                </button>
              ) : null}
              {pane === "user" && skill.deletable !== false && !skill.builtin ? (
                <button className="btn danger" type="button" disabled={pending} onClick={() => void onDelete(skill)}>
                  Delete
                </button>
              ) : null}
            </div>
          </div>
        ) : null}
      </li>
    );
  }

  if (mode === "create") {
    return (
      <div className="stack skills-pane">
        <button className="text-btn" type="button" onClick={backToList}>
          ← Back to skills
        </button>
        <h2 className="matter-workspace-section">Create New Skill</h2>
        <form className="stack" onSubmit={(e) => void onCreate(e)}>
          <label className="field">
            Name
            <input
              value={name}
              onChange={(e) => {
                const v = e.target.value;
                setName(v);
                if (!slug || slug === slugify(name)) setSlug(slugify(v));
              }}
              required
              placeholder="My review checklist"
              autoComplete="off"
            />
          </label>
          <label className="field">
            Slug
            <input
              value={slug}
              onChange={(e) => setSlug(slugify(e.target.value))}
              required
              placeholder="my_review_checklist"
              autoComplete="off"
            />
          </label>
          <label className="field">
            Description
            <input value={description} onChange={(e) => setDescription(e.target.value)} placeholder="Optional" />
          </label>
          <label className="field">
            Contents (markdown)
            <textarea
              value={body}
              onChange={(e) => setBody(e.target.value)}
              rows={12}
              placeholder={"# My skill\n\nInstructions for Donna…"}
            />
          </label>
          <label className="check-row">
            <input type="checkbox" checked={enabled} onChange={(e) => setEnabled(e.target.checked)} />
            Enabled
          </label>
          <Err text={error} />
          <button className="btn primary" type="submit" disabled={pending || !name.trim()}>
            {pending ? "Creating…" : "Create skill"}
          </button>
        </form>
      </div>
    );
  }

  if (mode === "import") {
    return (
      <div className="stack skills-pane">
        <button className="text-btn" type="button" onClick={backToList}>
          ← Back to skills
        </button>
        <h2 className="matter-workspace-section">Import New Skill</h2>
        <form className="stack" onSubmit={(e) => void onImport(e)}>
          <label className="field">
            SKILL.md file
            <input ref={fileRef} type="file" accept=".md,text/markdown,text/plain" />
          </label>
          <label className="field">
            Or paste markdown
            <textarea
              value={body}
              onChange={(e) => setBody(e.target.value)}
              rows={12}
              placeholder={"---\nid: my_skill\nname: My skill\n---\n\n# My skill\n"}
            />
          </label>
          <label className="field">
            Override name (optional)
            <input value={name} onChange={(e) => setName(e.target.value)} autoComplete="off" />
          </label>
          <label className="field">
            Override slug (optional)
            <input value={slug} onChange={(e) => setSlug(slugify(e.target.value))} autoComplete="off" />
          </label>
          <label className="check-row">
            <input type="checkbox" checked={enabled} onChange={(e) => setEnabled(e.target.checked)} />
            Enabled
          </label>
          <Err text={error} />
          <button className="btn primary" type="submit" disabled={pending}>
            {pending ? "Importing…" : "Import skill"}
          </button>
        </form>
      </div>
    );
  }

  if (mode === "edit" && editing) {
    return (
      <div className="stack skills-pane">
        <button className="text-btn" type="button" onClick={backToList}>
          ← Back to skills
        </button>
        <h2 className="matter-workspace-section">Modify {editing.builtin ? "System" : "User"} Skill</h2>
        <p className="muted">Slug: {editing.slug}</p>
        <form className="stack" onSubmit={(e) => void onSaveEdit(e)}>
          <label className="field">
            Name
            <input value={name} onChange={(e) => setName(e.target.value)} required autoComplete="off" />
          </label>
          <label className="field">
            Description
            <input value={description} onChange={(e) => setDescription(e.target.value)} />
          </label>
          <label className="field">
            Contents (markdown)
            <textarea value={body} onChange={(e) => setBody(e.target.value)} rows={14} />
          </label>
          <label className="check-row">
            <input type="checkbox" checked={enabled} onChange={(e) => setEnabled(e.target.checked)} />
            Enabled
          </label>
          <Err text={error} />
          <div className="row matters-toolbar">
            <button className="btn primary" type="submit" disabled={pending}>
              {pending ? "Saving…" : "Save"}
            </button>
            {editing.revertible && (
              <button
                className="btn"
                type="button"
                disabled={pending}
                onClick={() => {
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
              </button>
            )}
          </div>
        </form>
      </div>
    );
  }

  const showSystem = scope === "system" || scope === "all";
  const showUser = scope === "user" || scope === "all";

  return (
    <div className="stack skills-pane">
      <Err text={error} />
      {note ? <p className="ok">{note}</p> : null}

      {showSystem ? (
        <section className="skills-section">
          <h2 className="workflows-section-title">System Tools</h2>
          <Note>Built-in skills. Expand to view contents. Modify or Revert to Default — not deletable.</Note>
          {systemSkills.length === 0 ? (
            <Note>No system tools seeded yet.</Note>
          ) : (
            <ul className="skills-list">{systemSkills.map((s) => skillCard(s, "system"))}</ul>
          )}
        </section>
      ) : null}

      {showUser ? (
        <section className="skills-section">
          <div className="row matters-toolbar skills-section-head">
            <h2 className="workflows-section-title">User Skills</h2>
            <div className="row matters-toolbar">
              <button className="btn" type="button" onClick={openCreate}>
                Create New Skill
              </button>
              <button className="btn" type="button" onClick={openImport}>
                Import New Skill
              </button>
            </div>
          </div>
          {userSkills.length === 0 ? (
            <Note>No user skills yet. Create or import a .md skill pack.</Note>
          ) : (
            <ul className="skills-list">{userSkills.map((s) => skillCard(s, "user"))}</ul>
          )}
        </section>
      ) : null}
    </div>
  );
}
