# CH3b — Tabular Review reshape (MODE B)

**Audience:** PM / Developer  
**Status:** Unlocks CH3b after CH3a land  
**Source studied (public):** https://github.com/open-legal-products/mike/tree/main/backend/src/lib/tabular (+ frontend `components/tabular`, e2e)  
**Source date:** retrieved 2026-09-16  
**License gate:** Mike OSS is **AGPL-3.0** — **BLOCK** paste, copy, or dependency. Pattern / capability notes only. Donna implements afresh under MIT/Apache/BSD stack only.

---

## Finding (one sentence)

Mike’s tabular product is a cited spreadsheet review: documents as rows, lawyer questions as columns, cells stream through pending → generating → done/error with quote-backed answers and reconnectable progress — usable as *feel* only, never as source.

## License

- **SPDX:** `AGPL-3.0` (repo `LICENSE`, verified 2026-09-16)
- **Donna rule:** Block AGPL. Do **not** import Mike packages, transpile Mike TS, or transplant files.
- **Recommend:** do not use Mike code; **use** this Donna-authored IA below.

## Fit for Donna

Maps cleanly onto constitution Tabular Review (“same questions across a set; every cell cites a quote and location”) on the open Matter, with Library files as optional correlate — already partially surfaced by CH3a rail + Review Tables APIs.

---

## MODE B — Lawyer UX spec (CH3b)

### Screens / states

1. **Rail: Tabular Review** (CH3a done)  
   Under Review Tables. Same New Style chrome as Review Tables. No Admin leakage.

2. **Empty (no matter / no files / no table)**  
   Dense, no pun copy. Primary CTA: pick Matter + add/select documents. Secondary: “Try again” only on load failure (CH3a).

3. **Setup strip (top)**  
   - Matter selector  
   - Primary file (row set) + optional Correlate / Intersect files (Matter · / Library · labels — keep F2/FIX-RT behavior)  
   - Columns = questions (add / rename / reorder / remove)  
   - Run control (fills outstanding cells)

4. **Grid (main canvas)**  
   - Column 0: document name (Matter file; Library labeled if correlate)  
   - Columns 1…n: question headers  
   - Cells: short answer + citation affordance; expand for full quote + location  
   - Live fill: pending → generating → done | error (no silent blank)

5. **Expanded cell**  
   Contained surface (not a second page): answer prose, verified quote, location (page/span), source file chip. No invented pins — extract/cite must verify spans.

6. **Optional side chat (stretch, later cut)**  
   Chat scoped to this review + open Matter — not a second lawyer home. Park unless PM opens a follow-up ticket.

### Primary actions

| Action | Where | Notes |
|--------|--------|--------|
| New / open tabular on matter | Setup / list | Persist on Matter; Matter Outputs for exports |
| Add documents | Setup / empty CTA | Matter files; Library only via correlate picker |
| Add / edit column (question) | Column header menu | Prompt + optional format (text / yes-no / date / short list) |
| Run / Fill outstanding | Toolbar | Send-is-approval: one click runs local closed tools only |
| Retry cell / column | Cell / header | Idempotent: skip cells already done |
| Export | Toolbar | CSV/XLSX via existing SPDX-OK produce path → Matter Outputs |
| Try again | Error states | Refetch / remount (CH3a) |

### Suggested copy

- Empty: “Pick a matter and documents to start a tabular review.”  
- Run: “Fill table”  
- Generating cell: “Filling…”  
- Error cell: “Couldn’t fill — retry”  
- Citation chip: “Quote · location”  
- Correlate picker labels: `Matter · {name}` / `Library · {collection} · {name}`  
- No menu blurbs / lead paragraphs (UC1 standing rule).

### Behind the scenes (do not show)

- Generation lease / stamp so concurrent runs don’t clobber cells (Mike *idea*; Donna-owned implementation).  
- Streaming progress + reconnect observer for long fills.  
- Per-row extract of outstanding columns only (idempotent re-run).  
- Document → text extract via Donna ingest (`ingest_bytes` / readable Office-PDF), not Mike extractors.  
- Model from Admin-enabled Worker/Assistant roles; closed tools only unless Admin-gated egress is On.  
- Library bytes never overwritten; writes land on Matter / Matter Outputs.

### Explicit non-goals for CH3b

- No Mike source, prompts, or UI components.  
- No Supabase / Mike queue / Redis copy.  
- No new AGPL or unknown-license deps.  
- No visible composer chips on this surface (not LA).  
- Side chat and fancy column presets can trail in a later ticket.

### Recommend / do not use

| Candidate | License | Recommend |
|-----------|---------|-----------|
| Mike `backend/src/lib/tabular` + `frontend/.../tabular` | AGPL-3.0 | **Do not use** (pattern reference only) |
| Donna Review Tables APIs + CH3a rail | Donna | **Use** as CH3b substrate |
| Existing Office produce (MIT path) for export | MIT/Apache/BSD stack | **Use** for CSV/XLSX → Matter Outputs |

### Dev handoff (one paragraph)

Reshape `tabular-review.tsx` from a thin Review Tables wrap into a Matter-scoped grid with document rows, question columns, cited cells, and Fill-outstanding — reuse Review Tables correlate/APIs where they already match; implement cell state machine and cite verification in Donna code only. CoS clear required before any Mike-feel reshape lands; Reviewer AGPL gate remains hard.

