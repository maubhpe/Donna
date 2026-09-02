"use client";

import { FormEvent, useEffect, useState } from "react";
import { api } from "./api";
import { Pencil } from "./icons";

type UserRow = {
  id: string;
  email: string;
  display_name: string;
  is_active?: boolean;
  roles: string[];
};

type GroupRow = {
  id: string;
  name: string;
  description?: string;
  members: string[];
  roles: string[];
};

const DEFAULT_ROLE = "lawyer";

function Err({ text }: { text: string }) {
  return text ? (
    <p className="danger" role="alert">
      {text}
    </p>
  ) : null;
}

function roleLabel(r: string): string {
  if (r === "app_admin") return "App Admin";
  if (r === "matter_admin") return "Matter Admin";
  if (r === "lawyer") return "Lawyer";
  if (r === "reviewer") return "Reviewer";
  if (r === "viewer") return "Viewer";
  return r;
}

function userStatus(u: UserRow, groups: GroupRow[]): string {
  const bits: string[] = [];
  if (u.is_active === false) bits.push("Inactive");
  const roles = (u.roles || []).map(roleLabel);
  bits.push(roles.length ? roles.join(", ") : "No roles");
  const n = groups.filter((g) => (g.members || []).includes(u.id)).length;
  if (n) bits.push(`${n} group${n === 1 ? "" : "s"}`);
  return bits.join(" · ");
}

export function UsersPane() {
  const [error, setError] = useState("");
  const [note, setNote] = useState("");
  const [pending, setPending] = useState(false);
  const [users, setUsers] = useState<UserRow[]>([]);
  const [groups, setGroups] = useState<GroupRow[]>([]);
  const [roles, setRoles] = useState<string[]>([]);
  const [creatingUser, setCreatingUser] = useState(false);
  const [creatingGroup, setCreatingGroup] = useState(false);
  const [expandedUserId, setExpandedUserId] = useState<string | null>(null);
  const [expandedGroupId, setExpandedGroupId] = useState<string | null>(null);

  const [email, setEmail] = useState("");
  const [displayName, setDisplayName] = useState("");
  const [password, setPassword] = useState("");
  const [createRoles, setCreateRoles] = useState<string[]>([DEFAULT_ROLE]);
  const [createGroupIds, setCreateGroupIds] = useState<string[]>([]);

  const [editRoles, setEditRoles] = useState<Record<string, string[]>>({});
  const [groupName, setGroupName] = useState("");
  const [groupDescription, setGroupDescription] = useState("");

  async function reload() {
    const [u, g, r] = await Promise.all([
      api<{ users: UserRow[] }>("/users"),
      api<{ groups: GroupRow[] }>("/groups"),
      api<{ roles: string[] }>("/roles").catch(() => ({ roles: [DEFAULT_ROLE] })),
    ]);
    const list = u.users || [];
    const glist = g.groups || [];
    setUsers(list);
    setGroups(glist);
    const roleList = (r.roles || []).filter(Boolean);
    setRoles(roleList.length ? roleList : [DEFAULT_ROLE]);
    setEditRoles((prev) => {
      const next: Record<string, string[]> = {};
      for (const row of list) {
        next[row.id] = prev[row.id] ?? [...(row.roles || [])];
      }
      return next;
    });
  }

  useEffect(() => {
    reload().catch((err) => setError(err instanceof Error ? err.message : "load failed"));
  }, []);

  function toggleRole(list: string[], name: string, on: boolean): string[] {
    if (on) return list.includes(name) ? list : [...list, name];
    return list.filter((x) => x !== name);
  }

  function openCreateUser() {
    setCreatingUser(true);
    setCreatingGroup(false);
    setExpandedUserId(null);
    setExpandedGroupId(null);
    setEmail("");
    setDisplayName("");
    setPassword("");
    setCreateRoles([DEFAULT_ROLE]);
    setCreateGroupIds([]);
    setError("");
    setNote("");
  }

  function openCreateGroup() {
    setCreatingGroup(true);
    setCreatingUser(false);
    setExpandedUserId(null);
    setExpandedGroupId(null);
    setGroupName("");
    setGroupDescription("");
    setError("");
    setNote("");
  }

  async function createUser(e: FormEvent) {
    e.preventDefault();
    setError("");
    setNote("");
    const trimmedEmail = email.trim().toLowerCase();
    if (!trimmedEmail) {
      setError("Email required");
      return;
    }
    if (password.length < 8) {
      setError("Password must be at least 8 characters");
      return;
    }
    const selected = createRoles.length ? createRoles : [DEFAULT_ROLE];
    setPending(true);
    try {
      const created = await api<{ user: UserRow }>("/users", {
        method: "POST",
        body: JSON.stringify({
          email: trimmedEmail,
          password,
          display_name: displayName.trim(),
          roles: selected,
        }),
      });
      const userId = created.user?.id;
      if (userId) {
        for (const gid of createGroupIds) {
          await api(`/groups/${gid}/members`, {
            method: "POST",
            body: JSON.stringify({ user_id: userId }),
          });
        }
      }
      setNote("User created");
      setCreatingUser(false);
      setPassword("");
      await reload();
    } catch (err) {
      setError(err instanceof Error ? err.message : "create failed");
    } finally {
      setPending(false);
    }
  }

  async function saveUserRoles(userId: string) {
    setError("");
    setNote("");
    const selected = editRoles[userId] || [];
    if (!selected.length) {
      setError("Select at least one role");
      return;
    }
    setPending(true);
    try {
      await api(`/users/${userId}/roles`, {
        method: "PUT",
        body: JSON.stringify({ roles: selected }),
      });
      setNote("Roles updated");
      await reload();
    } catch (err) {
      setError(err instanceof Error ? err.message : "roles update failed");
    } finally {
      setPending(false);
    }
  }

  async function setMembership(groupId: string, userId: string, join: boolean) {
    setError("");
    setNote("");
    setPending(true);
    try {
      if (join) {
        await api(`/groups/${groupId}/members`, {
          method: "POST",
          body: JSON.stringify({ user_id: userId }),
        });
        setNote("Added to group");
      } else {
        await api(`/groups/${groupId}/members/${userId}`, { method: "DELETE" });
        setNote("Removed from group");
      }
      await reload();
    } catch (err) {
      setError(err instanceof Error ? err.message : "group membership failed");
    } finally {
      setPending(false);
    }
  }

  async function createGroup(e: FormEvent) {
    e.preventDefault();
    setError("");
    setNote("");
    const name = groupName.trim();
    if (!name) {
      setError("Group name required");
      return;
    }
    setPending(true);
    try {
      await api("/groups", {
        method: "POST",
        body: JSON.stringify({
          name,
          description: groupDescription.trim(),
          roles: [],
        }),
      });
      setNote("Group created");
      setCreatingGroup(false);
      await reload();
    } catch (err) {
      setError(err instanceof Error ? err.message : "group create failed");
    } finally {
      setPending(false);
    }
  }

  return (
    <div className="admin-cards-pane">
      <div className="admin-cards-toolbar">
        <p className="provider-lead">Create and edit users and groups (existing /v1 identity endpoints)</p>
        <div className="row">
          <button className="btn" type="button" onClick={openCreateGroup} disabled={creatingGroup}>
            New group
          </button>
          <button className="btn primary" type="button" onClick={openCreateUser} disabled={creatingUser}>
            New user
          </button>
        </div>
      </div>
      <Err text={error} />
      {note ? <p className="muted">{note}</p> : null}

      {creatingUser ? (
        <article className="admin-card admin-card-open">
          <div className="admin-card-head">
            <div className="admin-card-titleblock">
              <span className="admin-card-name">New user</span>
              <span className="admin-card-status">Default role: Lawyer</span>
            </div>
            <button className="btn" type="button" onClick={() => setCreatingUser(false)} disabled={pending}>
              Cancel
            </button>
          </div>
          <form className="admin-card-body" onSubmit={(e) => void createUser(e)}>
            <label className="field">
              Email
              <input
                type="email"
                value={email}
                onChange={(e) => setEmail(e.target.value)}
                autoComplete="off"
                required
              />
            </label>
            <label className="field">
              Display name
              <input value={displayName} onChange={(e) => setDisplayName(e.target.value)} autoComplete="nickname" />
            </label>
            <label className="field">
              Temporary password
              <input
                type="password"
                value={password}
                onChange={(e) => setPassword(e.target.value)}
                autoComplete="new-password"
                minLength={8}
                required
              />
            </label>
            <fieldset className="field">
              <legend>Roles</legend>
              <div className="row">
                {roles.map((r) => (
                  <label key={r} className="row" style={{ gap: "0.35rem" }}>
                    <input
                      type="checkbox"
                      checked={createRoles.includes(r)}
                      onChange={(e) => setCreateRoles((cur) => toggleRole(cur, r, e.target.checked))}
                    />
                    {roleLabel(r)}
                  </label>
                ))}
              </div>
            </fieldset>
            <fieldset className="field">
              <legend>Groups</legend>
              {groups.length === 0 ? (
                <p className="muted">No groups yet</p>
              ) : (
                <div className="row">
                  {groups.map((g) => (
                    <label key={g.id} className="row" style={{ gap: "0.35rem" }}>
                      <input
                        type="checkbox"
                        checked={createGroupIds.includes(g.id)}
                        onChange={(e) =>
                          setCreateGroupIds((cur) =>
                            e.target.checked ? [...cur, g.id] : cur.filter((x) => x !== g.id),
                          )
                        }
                      />
                      {g.name}
                    </label>
                  ))}
                </div>
              )}
            </fieldset>
            <label className="field">
              Business Unit
              <input value="" placeholder="TBD" disabled />
            </label>
            <label className="field">
              AI Tokens
              <input value="" placeholder="TBD" disabled />
            </label>
            <button className="btn primary" type="submit" disabled={pending}>
              Create user
            </button>
          </form>
        </article>
      ) : null}

      {creatingGroup ? (
        <article className="admin-card admin-card-open">
          <div className="admin-card-head">
            <div className="admin-card-titleblock">
              <span className="admin-card-name">New group</span>
              <span className="admin-card-status">Members added from user cards</span>
            </div>
            <button className="btn" type="button" onClick={() => setCreatingGroup(false)} disabled={pending}>
              Cancel
            </button>
          </div>
          <form className="admin-card-body" onSubmit={(e) => void createGroup(e)}>
            <label className="field">
              Name
              <input value={groupName} onChange={(e) => setGroupName(e.target.value)} required />
            </label>
            <label className="field">
              Description
              <input value={groupDescription} onChange={(e) => setGroupDescription(e.target.value)} />
            </label>
            <button className="btn primary" type="submit" disabled={pending}>
              Create group
            </button>
          </form>
        </article>
      ) : null}

      <h2 className="workflows-section-title">Users</h2>
      {users.length === 0 && !creatingUser ? <p className="muted">None yet — use New user to add one.</p> : null}
      <div className="admin-card-list">
        {users.map((u) => {
          const open = expandedUserId === u.id;
          const selected = editRoles[u.id] || [];
          return (
            <article key={u.id} className={`admin-card${open ? " admin-card-open" : ""}`}>
              <div className="admin-card-head">
                <div className="admin-card-titleblock">
                  <span className="admin-card-name">{u.display_name || u.email}</span>
                  <span className="admin-card-status">{userStatus(u, groups)}</span>
                </div>
                <button
                  className="icon-btn"
                  type="button"
                  aria-label={open ? "Collapse editor" : "Edit user"}
                  aria-expanded={open}
                  onClick={() => {
                    setExpandedUserId((cur) => (cur === u.id ? null : u.id));
                    setCreatingUser(false);
                    setCreatingGroup(false);
                    setExpandedGroupId(null);
                    setEditRoles((prev) => ({ ...prev, [u.id]: [...(u.roles || [])] }));
                    setError("");
                    setNote("");
                  }}
                >
                  <Pencil />
                </button>
              </div>
              {open ? (
                <div className="admin-card-body">
                  <dl className="kv">
                    <dt>Email</dt>
                    <dd>{u.email}</dd>
                    <dt>Display name</dt>
                    <dd>{u.display_name || "—"}</dd>
                  </dl>
                  <p className="muted">Email and display name are set at create; profile self-service can rename later.</p>
                  <fieldset className="field">
                    <legend>Roles</legend>
                    <div className="row">
                      {roles.map((r) => (
                        <label key={r} className="row" style={{ gap: "0.35rem" }}>
                          <input
                            type="checkbox"
                            checked={selected.includes(r)}
                            onChange={(e) =>
                              setEditRoles((prev) => ({
                                ...prev,
                                [u.id]: toggleRole(prev[u.id] || [], r, e.target.checked),
                              }))
                            }
                          />
                          {roleLabel(r)}
                        </label>
                      ))}
                    </div>
                  </fieldset>
                  <div className="row">
                    <button className="btn primary" type="button" disabled={pending} onClick={() => void saveUserRoles(u.id)}>
                      Save roles
                    </button>
                  </div>
                  <fieldset className="field">
                    <legend>Groups</legend>
                    {groups.length === 0 ? (
                      <p className="muted">No groups yet</p>
                    ) : (
                      <div className="stack" style={{ maxWidth: "100%" }}>
                        {groups.map((g) => {
                          const member = (g.members || []).includes(u.id);
                          return (
                            <label key={g.id} className="row" style={{ gap: "0.35rem" }}>
                              <input
                                type="checkbox"
                                checked={member}
                                disabled={pending}
                                onChange={(e) => void setMembership(g.id, u.id, e.target.checked)}
                              />
                              {g.name}
                            </label>
                          );
                        })}
                      </div>
                    )}
                  </fieldset>
                  <label className="field">
                    Business Unit
                    <input value="" placeholder="TBD" disabled />
                  </label>
                  <label className="field">
                    AI Tokens
                    <input value="" placeholder="TBD" disabled />
                  </label>
                </div>
              ) : null}
            </article>
          );
        })}
      </div>

      <h2 className="workflows-section-title">Groups</h2>
      {groups.length === 0 && !creatingGroup ? <p className="muted">None yet — use New group to add one.</p> : null}
      <div className="admin-card-list">
        {groups.map((g) => {
          const open = expandedGroupId === g.id;
          const memberNames = (g.members || [])
            .map((id) => {
              const u = users.find((x) => x.id === id);
              return u ? u.display_name || u.email : id;
            })
            .filter(Boolean);
          return (
            <article key={g.id} className={`admin-card${open ? " admin-card-open" : ""}`}>
              <div className="admin-card-head">
                <div className="admin-card-titleblock">
                  <span className="admin-card-name">{g.name}</span>
                  <span className="admin-card-status">
                    {memberNames.length
                      ? `${memberNames.length} member${memberNames.length === 1 ? "" : "s"}`
                      : "No members"}
                  </span>
                </div>
                <button
                  className="icon-btn"
                  type="button"
                  aria-label={open ? "Collapse group" : "View group"}
                  aria-expanded={open}
                  onClick={() => {
                    setExpandedGroupId((cur) => (cur === g.id ? null : g.id));
                    setCreatingUser(false);
                    setCreatingGroup(false);
                    setExpandedUserId(null);
                  }}
                >
                  <Pencil />
                </button>
              </div>
              {open ? (
                <div className="admin-card-body">
                  {g.description ? <p className="muted">{g.description}</p> : <p className="muted">No description</p>}
                  <p className="muted">Manage membership from each user card.</p>
                  <ul className="plain-list">
                    {memberNames.length ? memberNames.map((n) => <li key={n}>{n}</li>) : <li className="muted">No members</li>}
                  </ul>
                </div>
              ) : null}
            </article>
          );
        })}
      </div>
    </div>
  );
}
