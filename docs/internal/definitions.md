# Definitions

Living glossary for Project Donna: one line per term, with the locked name to use and the words not to use. Meaning for **User** or **Admin** — not how it is coded.
Roles and who sees what: [product-rules.md](product-rules.md#roles-and-who-sees-what). Add or change terms in the same cut that needs them. Do not invent a second name for an existing thing.

| Term | Meaning | Audience | Don't say (User-facing) |
|------|---------|----------|-------------------------|
| **User** | Day-to-day Donna account. Product copy may say lawyer(s); the locked role name is User. | User | Partner / Associate as roles |
| **Admin** | A User who also has Administration panel access. The only delta vs User is Administration. | Admin | System Admin or sysadmin (to mean in-app Admin) |
| **System Admin** | Host/deploy person (install, update, Docker, Linux native). Not an in-app role — never conflate with Admin. | System-internal (host) | Admin (to mean the host/deploy person) |
| **Matter** | One client case workspace: Matter Files, history, Memory, and work on that matter. | User | — |
| **Matter Files** | Case documents on a Matter (User language for the matter file store). | User | vault, matter vault; bucket/lane keys (Admin/System only) |
| **Matter Outputs** | Write lane for produced or filled files on a Matter. Library bytes are never overwritten. | User | outputs path, object-store jargon |
| **Library** | Firm shelf of shared sources/templates — not a second Matter file store. | User | second vault |
| **Memory** | Standing notes (user / matter / firm) that inject into the next run. Local only. | User | — |
| **added to this Matter** | What the User sees after uploading a file to a Matter (it is now searchable on that Matter). | User | RAG, chunks, indexing internals |
| **System Tools** | Administration catalog of closed tools (On/Off, influence). Disk packs: `packages/tools/donna_tools/packs/`. Not Skills; not LA Debug chrome. | Admin | calling them Skills; putting tool packs under the Firm Skills folder |
| **Skills** | Firm or User skill catalog (Enable/Disable, inherit, import). Firm packs: `packages/skills/firm-skills/` (firm-*); loader `packages/skills`. Separate from System Tools. | User / Admin | calling them Tools; putting System Tool packs under the Skills path |
| **Review Tables** | Same questions across a set of Matter Files; each cell aims for a verified quote + place. | User | Tabular Review (rail stays gone); primary+correlate enrich-only |
| **source row** | Review Tables row answering columns about one Matter File. | User | — |
| **Library Compare** | Third default Review Tables column: plain instruction "Highlight challenges in the matter file considering the selected Library", no Skill. Runs on the local model with the column instruction plus the content of the Libraries set on its Library button; a finding shows only when both its Matter File quote and its Library quote are found word for word; otherwise the cell is not found. | User | per-file compare; Library compare row |
| **Skill licence approval** | An Admin's yes for one imported Skill whose licence is on the blocked-until-approved list. Kept as `skill id\|licence\|modified` in `skills.licence_approvals`; any change to the three needs a new approval. AGPL can never be approved. See [product-rules → Licences](product-rules.md#licences). | Admin | warn and wait for yes/no (for Skills); slug-only approval |
| **terms of use (Skill)** | What a User is told when a Skill's licence stops its import: "its terms of use need an Administrator's approval first" or "aren't allowed in Donna". | User | SPDX ids, licence names, approval entries on User surfaces |
| **column Library button** | Per-column Review Tables control: **Library: None** (default) / **All** / **Some** (opens the shared Library checklist; shows **Library: <names>**). Each column's run reads only its own Libraries. | User | per-file Library picker |
| **column action** | What fills a Review Tables column — bound **Skill** or plain instruction (User). System Tools stay behind the scenes. | User | Tool / skill; `Tool · {slug}` on User binds |
| **Compare** | What a Review Tables cell checked against a Library shows: the verdict (agree / challenge / negate) plus one checked quote + place from the Matter File and one from the Library. No model explanation sentence. | User | System Tool name on the bind; separate compare row |
| **file type · size** | Short human file label on lists (e.g. `DOCX · 240 KB`). Not raw MIME. | User | raw MIME (`application/vnd…`), bare byte counts |
| **place** / **quote location** | Where a quote sits in the source (e.g. `nda.pdf · Page 2`, Section, Slide, Library). With **Debug Off**, no File/Library/Thread IDs. Cite anchors and IDs stay System-internal / Debug On. | User | pin, span; File/Library/Thread IDs (Debug Off) |
| **Workflow chip** | Legal Assistant composer chip listing saved workflows; inserts "Run the <name> Workflow for this matter" and runs that workflow on **Send**; the reply has one plain line per stage, with download chips for saved files (the Workflows screen **Run** shows the same reply). Its heading says **completed** only when every stage did what was asked, otherwise **finished with problems**. | User | auto-run on pick |
| **finished with problems** | Workflow run heading (Workflow chip and Workflows screen **Run**) when any stage didn't finish, a picked Skill or Tool was refused or turned off, a line says "Couldn't …", Research only listed the files, or Draft / Produce saved no file. **completed** means every stage did what was asked. | User | "completed" when a stage failed |
| **Instructions (ad-hoc)** | Plain-text instructions on one Workflows stage. On a Review stage they become the question asked of the Matter Files (answers come back with quote + place). On Research, Draft and Produce stages the local model follows them, with the Tool or Skill picked on that stage (Research only reads Matter Files and approved files in the chosen Libraries and never saves; only Draft and Produce save, to Matter Outputs). On an Ingest (file intake) stage they are kept as a note and don't change how files are added. | User | prompt, system prompt |
| **LA Debug** | Legal Assistant composer **Debug: On/Off** chrome (extra run detail). Not a composer chip; not Administration → Debug. | User (chrome) | one "Debug" for both |
| **Admin Debug** | Administration → Debug (runs, request/tools sandbox, local invoke helpers). Admin-only plumbing OK here. | Admin | one "Debug" for both |

**Never use as a role or label:** Operator (say **Admin** or **System Admin**); Partner / Associate ladders.

**Never on User-facing surfaces:** vault, pin, span, RAG, chunk, System Tool ids, bucket keys, cURL, raw MIME, File/Library/Thread IDs with Debug Off. Admin docs, Admin Debug and Debug On may keep plumbing.
