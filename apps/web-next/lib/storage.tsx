"use client";

import { useEffect, useState } from "react";
import { api } from "./api";

const KEY_MASK = "••••••••";

const DEFAULT_S3_URL = "http://minio:9000";
const DEFAULT_VECTOR_URL = "http://qdrant:6333";

type S3Row = {
  id: string;
  name: string;
  endpoint: string;
  region: string;
  bucket: string;
  secure: boolean;
  prefix: string;
  has_keys?: boolean;
};

type VectorRow = {
  id: string;
  name: string;
  driver: string;
  url: string;
  collection: string;
  has_key?: boolean;
};

type S3Draft = {
  name: string;
  endpoint: string;
  region: string;
  bucket: string;
  access_key: string;
  secret_key: string;
  secure: boolean;
  prefix: string;
};

type VectorDraft = {
  name: string;
  driver: "qdrant";
  url: string;
  collection: string;
  api_key: string;
};

function Err({ text }: { text: string }) {
  return text ? (
    <p className="danger" role="alert">
      {text}
    </p>
  ) : null;
}

function sendKey(value: string) {
  return value === KEY_MASK ? "" : value;
}

function testNote(data: unknown): { ok: boolean; text: string } {
  if (data && typeof data === "object") {
    const row = data as { ok?: boolean; error?: string };
    if (row.ok === false) {
      return { ok: false, text: row.error || "test failed" };
    }
    if (row.error) {
      return { ok: false, text: row.error };
    }
  }
  return { ok: true, text: "Connected" };
}

function s3Payload(draft: S3Draft) {
  return {
    name: draft.name.trim() || "default",
    endpoint: draft.endpoint.trim(),
    region: draft.region.trim() || "us-east-1",
    bucket: draft.bucket.trim() || "donna",
    access_key: sendKey(draft.access_key),
    secret_key: sendKey(draft.secret_key),
    secure: draft.secure,
    prefix: draft.prefix.trim() || "vault",
  };
}

function vectorPayload(draft: VectorDraft) {
  return {
    name: draft.name.trim() || "default",
    driver: "qdrant" as const,
    url: draft.url.trim(),
    collection: draft.collection.trim() || "donna_chunks",
    api_key: sendKey(draft.api_key),
  };
}

export function StoragePane() {
  const [error, setError] = useState("");
  const [note, setNote] = useState("");
  const [pending, setPending] = useState(false);
  const [row, setRow] = useState<S3Row | null>(null);
  const [draft, setDraft] = useState<S3Draft>({
    name: "default",
    endpoint: DEFAULT_S3_URL,
    region: "us-east-1",
    bucket: "donna",
    access_key: "",
    secret_key: "",
    secure: false,
    prefix: "vault",
  });
  const [edit, setEdit] = useState<S3Draft | null>(null);

  async function reload() {
    const r = await api<{ s3: S3Row | null }>("/admin/s3");
    const saved = r.s3 || null;
    setRow(saved);
    if (saved) {
      setEdit({
        name: saved.name || "default",
        endpoint: saved.endpoint || "",
        region: saved.region || "us-east-1",
        bucket: saved.bucket || "donna",
        access_key: saved.has_keys ? KEY_MASK : "",
        secret_key: saved.has_keys ? KEY_MASK : "",
        secure: Boolean(saved.secure),
        prefix: saved.prefix || "vault",
      });
    } else {
      setEdit(null);
    }
  }

  useEffect(() => {
    reload().catch((err) => setError(err instanceof Error ? err.message : "load failed"));
  }, []);

  async function testStorage() {
    if (!draft.endpoint.trim()) return;
    setError("");
    setNote("");
    setPending(true);
    try {
      const r = await api("/admin/s3/test", {
        method: "POST",
        body: JSON.stringify(s3Payload(draft)),
      });
      const result = testNote(r);
      if (result.ok) setNote(result.text);
      else setError(result.text);
    } catch (err) {
      setError(err instanceof Error ? err.message : "test failed");
    } finally {
      setPending(false);
    }
  }

  async function addStorage() {
    if (!draft.endpoint.trim()) return;
    setError("");
    setNote("");
    setPending(true);
    try {
      await api("/admin/s3", {
        method: "PUT",
        body: JSON.stringify(s3Payload(draft)),
      });
      setNote("Storage saved");
      await reload();
    } catch (err) {
      setError(err instanceof Error ? err.message : "add failed");
    } finally {
      setPending(false);
    }
  }

  async function modifyStorage() {
    if (!edit || !edit.endpoint.trim()) return;
    setError("");
    setNote("");
    setPending(true);
    try {
      await api("/admin/s3", {
        method: "PUT",
        body: JSON.stringify(s3Payload(edit)),
      });
      setNote("Storage updated");
      await reload();
    } catch (err) {
      setError(err instanceof Error ? err.message : "modify failed");
    } finally {
      setPending(false);
    }
  }

  const urlReady = Boolean(draft.endpoint.trim());

  return (
    <div className="provider-split">
      <section className="provider-col">
        <p className="provider-lead">Configure your local object store here</p>
        <label className="field">
          Name
          <input value={draft.name} onChange={(e) => setDraft({ ...draft, name: e.target.value })} autoComplete="off" />
        </label>
        <label className="field">
          URL
          <input value={draft.endpoint} onChange={(e) => setDraft({ ...draft, endpoint: e.target.value })} autoComplete="off" />
        </label>
        <label className="field">
          Bucket
          <input value={draft.bucket} onChange={(e) => setDraft({ ...draft, bucket: e.target.value })} autoComplete="off" />
        </label>
        <label className="field">
          Region
          <input value={draft.region} onChange={(e) => setDraft({ ...draft, region: e.target.value })} autoComplete="off" />
        </label>
        <label className="field">
          Prefix
          <input value={draft.prefix} onChange={(e) => setDraft({ ...draft, prefix: e.target.value })} autoComplete="off" />
        </label>
        <label className="field">
          Access key
          <input value={draft.access_key} onChange={(e) => setDraft({ ...draft, access_key: e.target.value })} autoComplete="off" />
        </label>
        <label className="field">
          Secret key
          <input value={draft.secret_key} onChange={(e) => setDraft({ ...draft, secret_key: e.target.value })} autoComplete="off" />
        </label>
        <label className="field">
          Secure
          <select
            value={draft.secure ? "true" : "false"}
            onChange={(e) => setDraft({ ...draft, secure: e.target.value === "true" })}
          >
            <option value="false">false</option>
            <option value="true">true</option>
          </select>
        </label>
        <div className="row">
          <button className="btn" type="button" disabled={pending || !urlReady} onClick={() => void testStorage()}>
            Test
          </button>
          <button className="btn primary" type="button" disabled={pending || !urlReady} onClick={() => void addStorage()}>
            Add
          </button>
        </div>
        <Err text={error} />
        {note ? <p className="muted">{note}</p> : null}
      </section>
      <section className="provider-col">
        <h2 className="provider-lead">Configured Storage</h2>
        {!row || !edit ? (
          <p className="muted">None yet</p>
        ) : (
          <article className="provider-card">
            <p className="provider-num">1</p>
            <label className="field">
              Name
              <input value={edit.name} onChange={(e) => setEdit({ ...edit, name: e.target.value })} autoComplete="off" />
            </label>
            <label className="field">
              URL
              <input value={edit.endpoint} onChange={(e) => setEdit({ ...edit, endpoint: e.target.value })} autoComplete="off" />
            </label>
            <label className="field">
              Bucket
              <input value={edit.bucket} onChange={(e) => setEdit({ ...edit, bucket: e.target.value })} autoComplete="off" />
            </label>
            <label className="field">
              Region
              <input value={edit.region} onChange={(e) => setEdit({ ...edit, region: e.target.value })} autoComplete="off" />
            </label>
            <label className="field">
              Prefix
              <input value={edit.prefix} onChange={(e) => setEdit({ ...edit, prefix: e.target.value })} autoComplete="off" />
            </label>
            <label className="field">
              Access key
              <input
                type="password"
                value={edit.access_key}
                onChange={(e) => setEdit({ ...edit, access_key: e.target.value })}
                autoComplete="off"
              />
            </label>
            <label className="field">
              Secret key
              <input
                type="password"
                value={edit.secret_key}
                onChange={(e) => setEdit({ ...edit, secret_key: e.target.value })}
                autoComplete="off"
              />
            </label>
            <label className="field">
              Secure
              <select
                value={edit.secure ? "true" : "false"}
                onChange={(e) => setEdit({ ...edit, secure: e.target.value === "true" })}
              >
                <option value="false">false</option>
                <option value="true">true</option>
              </select>
            </label>
            <div className="row">
              <button className="btn" type="button" disabled={pending || !edit.endpoint.trim()} onClick={() => void modifyStorage()}>
                Modify
              </button>
            </div>
          </article>
        )}
      </section>
    </div>
  );
}

export function KnowledgePane() {
  const [error, setError] = useState("");
  const [note, setNote] = useState("");
  const [pending, setPending] = useState(false);
  const [row, setRow] = useState<VectorRow | null>(null);
  const [draft, setDraft] = useState<VectorDraft>({
    name: "default",
    driver: "qdrant",
    url: DEFAULT_VECTOR_URL,
    collection: "donna_chunks",
    api_key: "",
  });
  const [edit, setEdit] = useState<VectorDraft | null>(null);

  async function reload() {
    const r = await api<{ vector: VectorRow | null }>("/admin/vector");
    const saved = r.vector || null;
    setRow(saved);
    if (saved) {
      setEdit({
        name: saved.name || "default",
        driver: "qdrant",
        url: saved.url || "",
        collection: saved.collection || "donna_chunks",
        // GET /admin/vector does not return has_key; mask so Modify never echoes a secret.
        api_key: saved.has_key ? KEY_MASK : "",
      });
    } else {
      setEdit(null);
    }
  }

  useEffect(() => {
    reload().catch((err) => setError(err instanceof Error ? err.message : "load failed"));
  }, []);

  async function testKnowledge() {
    if (!draft.url.trim()) return;
    setError("");
    setNote("");
    setPending(true);
    try {
      const r = await api("/admin/vector/test", {
        method: "POST",
        body: JSON.stringify(vectorPayload(draft)),
      });
      const result = testNote(r);
      if (result.ok) setNote(result.text);
      else setError(result.text);
    } catch (err) {
      setError(err instanceof Error ? err.message : "test failed");
    } finally {
      setPending(false);
    }
  }

  async function addKnowledge() {
    if (!draft.url.trim()) return;
    setError("");
    setNote("");
    setPending(true);
    try {
      await api("/admin/vector", {
        method: "PUT",
        body: JSON.stringify(vectorPayload(draft)),
      });
      setNote("Knowledge saved");
      await reload();
    } catch (err) {
      setError(err instanceof Error ? err.message : "add failed");
    } finally {
      setPending(false);
    }
  }

  async function modifyKnowledge() {
    if (!edit || !edit.url.trim()) return;
    setError("");
    setNote("");
    setPending(true);
    try {
      await api("/admin/vector", {
        method: "PUT",
        body: JSON.stringify(vectorPayload(edit)),
      });
      setNote("Knowledge updated");
      await reload();
    } catch (err) {
      setError(err instanceof Error ? err.message : "modify failed");
    } finally {
      setPending(false);
    }
  }

  const urlReady = Boolean(draft.url.trim());

  return (
    <div className="provider-split">
      <section className="provider-col">
        <p className="provider-lead">Configure your local Qdrant here</p>
        <label className="field">
          Name
          <input value={draft.name} onChange={(e) => setDraft({ ...draft, name: e.target.value })} autoComplete="off" />
        </label>
        <label className="field">
          URL
          <input value={draft.url} onChange={(e) => setDraft({ ...draft, url: e.target.value })} autoComplete="off" />
        </label>
        <label className="field">
          Collection
          <input value={draft.collection} onChange={(e) => setDraft({ ...draft, collection: e.target.value })} autoComplete="off" />
        </label>
        <label className="field">
          Driver
          <input value="qdrant" readOnly disabled />
        </label>
        <label className="field">
          API key
          <input value={draft.api_key} onChange={(e) => setDraft({ ...draft, api_key: e.target.value })} autoComplete="off" />
        </label>
        <div className="row">
          <button className="btn" type="button" disabled={pending || !urlReady} onClick={() => void testKnowledge()}>
            Test
          </button>
          <button className="btn primary" type="button" disabled={pending || !urlReady} onClick={() => void addKnowledge()}>
            Add
          </button>
        </div>
        <Err text={error} />
        {note ? <p className="muted">{note}</p> : null}
      </section>
      <section className="provider-col">
        <h2 className="provider-lead">Configured Knowledge</h2>
        {!row || !edit ? (
          <p className="muted">None yet</p>
        ) : (
          <article className="provider-card">
            <p className="provider-num">1</p>
            <label className="field">
              Name
              <input value={edit.name} onChange={(e) => setEdit({ ...edit, name: e.target.value })} autoComplete="off" />
            </label>
            <label className="field">
              URL
              <input value={edit.url} onChange={(e) => setEdit({ ...edit, url: e.target.value })} autoComplete="off" />
            </label>
            <label className="field">
              Collection
              <input value={edit.collection} onChange={(e) => setEdit({ ...edit, collection: e.target.value })} autoComplete="off" />
            </label>
            <label className="field">
              Driver
              <input value="qdrant" readOnly disabled />
            </label>
            <label className="field">
              API key
              <input
                type="password"
                value={edit.api_key}
                onChange={(e) => setEdit({ ...edit, api_key: e.target.value })}
                autoComplete="off"
              />
            </label>
            <div className="row">
              <button className="btn" type="button" disabled={pending || !edit.url.trim()} onClick={() => void modifyKnowledge()}>
                Modify
              </button>
            </div>
          </article>
        )}
      </section>
    </div>
  );
}
