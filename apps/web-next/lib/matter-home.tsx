"use client";

import { useEffect, useState } from "react";
import { api } from "./api";
import { LegalAssistant } from "./legal-assistant";
import { ReviewTablesPane } from "./review-tables";
import { ArtifactList, MatterWorkspace, type ArtifactRow } from "./matter-workspace";
import { WorkerTimeline, itemsFromWorkerEvents } from "./worker-timeline";
import { MemoryTab } from "./matter/memory-tab";

export function MatterHome({
  matterId,
  matterTitle = "Matter",
}: {
  matterId: string;
  matterTitle?: string;
}) {
  const [artifacts, setArtifacts] = useState<ArtifactRow[]>([]);
  const [runs, setRuns] = useState<{ id: string; title?: string; status?: string }[]>([]);

  useEffect(() => {
    if (!matterId) return;
    void api<{ outputs?: ArtifactRow[] }>(`/matters/${matterId}/outputs`)
      .then((r) => setArtifacts(r.outputs || []))
      .catch(() => setArtifacts([]));
    void api<{ runs?: { id: string; title?: string; status?: string }[] }>(`/matters/${matterId}/runs`)
      .then((r) => setRuns(r.runs || []))
      .catch(() => setRuns([]));
  }, [matterId]);

  const timeline = itemsFromWorkerEvents(
    runs.map((run) => ({
      worker_id: "counsel",
      tool: "journal",
      status: run.status || "planned",
    })),
  );

  const reviewMatters = matterId
    ? [{ id: matterId, title: matterTitle || "Matter" }]
    : [];

  return (
    <div className="matter-workspace">
      <header className="matter-workspace-header">
        <div>
          <h2 className="matter-workspace-title">{matterTitle || "Matter"}</h2>
          <p className="matter-workspace-meta matter-card-meta">Workspace · citation pins open the source span</p>
        </div>
      </header>
      <MatterWorkspace
        initial="assistant"
        panes={{
          docs: (
            <p className="matter-card-meta">
              Documents stay in this matter vault. Citation clicks already open {" "}
               <code>/v1/files/{"{id}"}/span</code>.
            </p>
          ),
          assistant: <LegalAssistant resumeMatterId={matterId} />,
          review: <ReviewTablesPane matters={reviewMatters} />,
          artifacts: <ArtifactList items={artifacts} />,
          runs: (
            <div>
              <WorkerTimeline items={timeline} title="Runs" />
              {!runs.length ? <p className="matter-card-meta">No journal runs yet.</p> : null}
            </div>
          ),
          memory: <MemoryTab matterId={matterId} />,
        }}
      />
    </div>
  );
}
