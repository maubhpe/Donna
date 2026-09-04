"use client";

import { useCallback, useEffect, useState } from "react";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { Badge } from "@/components/ui/badge";
import { api } from "../api";
import { LegalAssistant } from "../legal-assistant";
import { touchRecent } from "../recents";
import type { PinPreview } from "../assistant/citations";
import { DocsTab } from "./docs-tab";
import { ArtifactsTab } from "./artifacts-tab";
import { RunsTab } from "./runs-tab";
import { ReviewTab } from "./review-tab";
import { MemoryTab } from "./memory-tab";
import {
  type ConvoMini,
  type DocPinTarget,
  type GoFn,
  type MatterSurface,
  type OpenMatter,
  type RunRow,
  type VaultFile,
} from "./types";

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

export function MatterWorkspace({
  id,
  onTitle,
  onOpenAssistant,
  onGo,
}: {
  id: string;
  onTitle: OpenMatter;
  onOpenAssistant: OpenMatter;
  onGo?: GoFn;
}) {
  const [error, setError] = useState("");
  const [row, setRow] = useState<{
    title?: string;
    client_name?: string;
    description?: string;
    status?: string;
  } | null>(null);
  const [files, setFiles] = useState<VaultFile[]>([]);
  const [runs, setRuns] = useState<RunRow[]>([]);
  const [convos, setConvos] = useState<ConvoMini[]>([]);
  const [filesLoading, setFilesLoading] = useState(false);
  const [refreshKey, setRefreshKey] = useState(0);
  const [surface, setSurface] = useState<MatterSurface>("docs");
  const [pinTarget, setPinTarget] = useState<DocPinTarget | null>(null);

  useEffect(() => {
    if (!id) return;
    let c = false;
    setError("");
    setRow(null);
    setRuns([]);
    setConvos([]);
    api<{
      matter: {
        id: string;
        title: string;
        client_name?: string;
        description?: string;
        status?: string;
      };
      files?: VaultFile[];
      conversations?: ConvoMini[];
    }>(`/matters/${id}`)
      .then((r) => {
        if (c) return;
        setRow(r.matter);
        setConvos(r.conversations || []);
        if (r.files) setFiles(r.files);
        touchRecent(id);
        onTitle(id, r.matter.title);
      })
      .catch((err) => {
        if (!c) setError(err instanceof Error ? err.message : "load failed");
      });
    return () => {
      c = true;
    };
  }, [id, onTitle, refreshKey]);

  useEffect(() => {
    if (!id) return;
    let c = false;
    setRuns([]);
    api<{ runs: RunRow[] }>(`/matters/${id}/runs`)
      .then((r) => {
        if (!c) setRuns(r.runs || []);
      })
      .catch(() => {
        if (!c) setRuns([]);
      });
    return () => {
      c = true;
    };
  }, [id, refreshKey]);

  useEffect(() => {
    if (!id) return;
    let c = false;
    setFilesLoading(true);
    api<{ files: VaultFile[] }>(`/matters/${id}/files`)
      .then((r) => {
        if (c) return;
        setFiles(r.files || []);
      })
      .catch(() => {
        if (c) return;
        setFiles([]);
      })
      .finally(() => {
        if (!c) setFilesLoading(false);
      });
    return () => {
      c = true;
    };
  }, [id, refreshKey]);

  const openInLA = useCallback(() => {
    onOpenAssistant(id, row?.title);
  }, [id, onOpenAssistant, row?.title]);

  const onCitationOpenInDocs = useCallback((preview: PinPreview) => {
    if (!preview.fileId) return;
    setPinTarget({
      fileId: preview.fileId,
      locator: preview.locator,
      quote: preview.quote,
      label: preview.label,
    });
    setSurface("docs");
  }, []);

  if (error) return <Err text={error} />;
  if (!row) return <Note>Loading</Note>;

  const statusLabel = (row.status || "open").trim() || "open";
  const parties = row.client_name?.trim() || "No client";

  return (
    <div className="stack matter-workspace">
      <header className="matter-workspace-header">
        <div>
          <div className="row matter-ethical-wall">
            <p className="matter-workspace-title">{row.title || id}</p>
            <Badge variant="secondary" title="Matter status">
              {statusLabel}
            </Badge>
          </div>
          <p className="muted matter-workspace-meta">
            <span className="matter-parties">Parties: {parties}</span>
          </p>
          {row.description?.trim() ? (
            <p className="muted matter-workspace-desc">{row.description.trim()}</p>
          ) : null}
        </div>
        <div className="row matter-workspace-actions">
          <button className="btn primary" type="button" onClick={openInLA}>
            Open in Legal Assistant
          </button>
        </div>
      </header>

      <Tabs
        value={surface}
        onValueChange={(v) => setSurface(v as MatterSurface)}
        className="matter-workspace-tabs"
      >
        <TabsList aria-label="Matter surfaces">
          <TabsTrigger value="docs">Docs</TabsTrigger>
          <TabsTrigger value="assistant">Assistant</TabsTrigger>
          <TabsTrigger value="review">Review</TabsTrigger>
          <TabsTrigger value="artifacts">Artifacts</TabsTrigger>
          <TabsTrigger value="runs">Runs</TabsTrigger>
          <TabsTrigger value="memory">Memory</TabsTrigger>
        </TabsList>

        <TabsContent value="docs">
          <DocsTab
            matterId={id}
            files={files}
            filesLoading={filesLoading}
            onRefresh={() => setRefreshKey((n) => n + 1)}
            pinTarget={pinTarget}
            onPinConsumed={() => setPinTarget(null)}
          />
        </TabsContent>

        <TabsContent value="assistant" className="matter-assistant-tab">
          <LegalAssistant
            resumeMatterId={id}
            embedded
            onCitationOpenInDocs={onCitationOpenInDocs}
          />
          {convos.length ? (
            <ul className="matter-list" style={{ marginTop: "1rem" }}>
              {convos.slice(0, 8).map((c) => (
                <li key={c.id}>
                  <button
                    className="matter-card"
                    type="button"
                    onClick={() => onGo?.("home", { matter: id, convo: c.id })}
                  >
                    <span className="matter-card-title">{c.title?.trim() || "Thread"}</span>
                    <span className="matter-card-meta">{c.model_name || "Continue"}</span>
                  </button>
                </li>
              ))}
            </ul>
          ) : null}
        </TabsContent>

        <TabsContent value="review">
          <ReviewTab matterId={id} />
        </TabsContent>

        <TabsContent value="artifacts">
          <ArtifactsTab matterId={id} />
        </TabsContent>

        <TabsContent value="runs">
          <RunsTab runs={runs} onOpenAssistant={openInLA} />
        </TabsContent>

        <TabsContent value="memory">
          <MemoryTab matterId={id} />
        </TabsContent>
      </Tabs>
    </div>
  );
}
