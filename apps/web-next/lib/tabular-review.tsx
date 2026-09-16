"use client";

import type { MatterRow } from "./recents";
import { ReviewTablesPane } from "./review-tables";

/**
 * CH3 — Tabular Review rail entry.
 *
 * Public Mike-pattern (capability/feel only — never paste AGPL Mike source):
 * spreadsheet-style cited extraction across matter documents (cells → quote+location).
 *
 * TODO(ch3-flow-reshape): Researcher MODE B notes are not in-repo yet under docs/specs/.
 * Until those land, this pane reuses Review Tables (primary + correlate, cited grid) so
 * lawyers get a stable rail destination. Follow-up should reshape UX toward document-row
 * tabular flow using Donna's existing review-tables APIs only — no Mike/AGPL code.
 */
export function TabularReviewPane(props: { matters?: MatterRow[] | null }) {
  return <ReviewTablesPane matters={props.matters} />;
}
