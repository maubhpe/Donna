# Naming

Locked product names for Project Donna. Do not invent a second name for an existing thing.
Rules live in [`TEAM.md`](TEAM.md) §Standards → Naming.

## Locked role names

| Locked name | Kind | Notes |
|-------------|------|-------|
| **User** | In-app role | Day-to-day account. Product copy may say lawyer(s). |
| **Admin** | In-app role | User + Administration only. |
| **System Admin** | Host/deploy label | Install/update/Docker/PCAI. **Not** an in-app role. |

## Locked product terms (prefer)

| Prefer | Instead of (User-facing) | Notes |
|--------|--------------------------|-------|
| **Matter Files** | vault, matter vault | Bucket/lane keys stay Admin/System-only |
| **Matter Outputs** | outputs path / object-store jargon in User copy | Write lane; Library never overwritten |
| **Library** | second vault | Firm shelf |
| **quote location** / **place** | pin, span; File/Library/Thread IDs (User UI, Debug Off) | Prefer `filename · Page N` / Section / Slide / Library; cite anchors + IDs stay System-internal / Debug On |
| **file type · size** | raw MIME (`application/vnd…`), bare byte counts | e.g. `DOCX · 240 KB` on Matters / Libraries / Matter Docs |
| **Review Tables** / **source row** / **Library compare** | primary+correlate enrich-only; Tabular Review rail | Matter Files as the set; ≤1 Library check per file; rail stays gone |
| **column action** | Tool / skill; `Tool · {slug}` on User binds | Skills or plain instruction only on User RT |
| **Compare** (Skill) | equal-weight dual-doc enrich; System Tool name on bind | Matter-primary Library check via Compare Skill |
| **added to this Matter** | RAG, chunks (User copy) | Indexing internals not User-facing |
| **System Tools** | calling them Skills; mixing packs under `skills/` | Disk: `packages/tools/donna_tools/packs/`; ≠ Skills ≠ LA Debug |
| **Skills** | calling them Tools; System Tool packs under Skills path | Firm packs: `skills/` (firm-*); loader `packages/skills` |
| **LA Debug** / **Admin Debug** | one “Debug” for both | Composer chrome vs Administration → Debug |

## Forbidden aliases (do not use as roles or labels)

- **Operator** (scrapped as a role/label) — say **Admin** or **System Admin**
- **Partner** / **Associate** ladders as roles
- Using **System Admin** / **sysadmin** to mean in-app Admin
- Using **Admin** to mean host/deploy System Admin
- User-facing **vault**, **pin**, **span**, **RAG**, **chunk**, System Tool **ids**, **bucket** keys, **cURL**, raw **MIME**, File/Library/Thread **IDs** with Debug Off (Admin docs / Admin Debug / Debug On may keep plumbing)

## Label surfaces

- **User-facing:** human words only. Prefer locked terms above.
- **Admin-facing:** Administration plumbing labels OK; never dump into User chat or User-facing README.
