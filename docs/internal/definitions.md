# Definitions

Living glossary for Project Donna. One line per term. Meaning for **User** or **Admin** — not how it is coded.
Audience rules stay in [`TEAM.md`](TEAM.md) §Standards → Audience. Add or change terms in the same cut that needs them.

| Term | Meaning | Audience |
|------|---------|----------|
| **User** | Day-to-day Donna account. Product copy may say lawyer(s); the locked role name is User. | User |
| **Admin** | A User who also has Administration panel access. The only delta vs User is Administration. | Admin |
| **System Admin** | Host/deploy person (install, update, Docker, PCAI). Not an in-app role — never conflate with Admin. | System-internal (host) |
| **Matter** | One client case workspace: Matter Files, history, Memory, and work on that matter. | User |
| **Matter Files** | Case documents on a Matter (User language for the matter file store). | User |
| **Matter Outputs** | Write lane for produced or filled files on a Matter. Library bytes are never overwritten. | User |
| **Library** | Firm shelf of shared sources/templates — not a second Matter file store. | User |
| **Memory** | Standing notes (user / matter / firm) that inject into the next run. Local only. | User |
| **System Tools** | Administration catalog of closed tools (On/Off, influence). Disk packs: `packages/tools/donna_tools/packs/`. Not Skills; not LA Debug chrome. | Admin |
| **Skills** | Firm or User skill catalog (Enable/Disable, inherit, import). Firm packs: repo-root `skills/` (firm-*); loader `packages/skills`. Separate from System Tools. | User / Admin |
| **file type · size** | Short human file label on lists (e.g. `DOCX · 240 KB`). Not raw MIME. | User |
| **place** | Where a quote sits in the source (e.g. `nda.pdf · Page 2`). With **Debug Off**, no File/Library/Thread IDs. Extends **quote location**. | User |
| **LA Debug** | Legal Assistant composer **Debug: On/Off** chrome (extra run detail). Not a composer chip; not Administration → Debug. | User (chrome) |
| **Admin Debug** | Administration → Debug (runs, request/tools sandbox, local invoke helpers). Admin-only plumbing OK here. | Admin |
