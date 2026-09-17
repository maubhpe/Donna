from __future__ import annotations

from sqlalchemy.orm import Session

from donna_api.models import (
    Agent,
    Connector,
    Group,
    Matter,
    ObjectStoreConfig,
    Org,
    Provider,
    Role,
    Skill,
    SystemSetting,
    User,
    UserRole,
    VectorStoreConfig,
    Workflow,
)
from donna_api.agent_defaults import (
    KIND_LEGAL_ASSISTANT,
    KIND_WORKER,
    LEGAL_ASSISTANT_INSTRUCTIONS,
    LEGAL_ASSISTANT_NAME,
    LEGAL_WORKER_INSTRUCTIONS,
    SPECIALIST_WORKER_NAME,
    WORKER_SPECIALIST,
    should_replace_assistant_instructions,
    should_replace_worker_instructions,
)
from donna_api.runtime import s3_endpoint, vector_url
from donna_api.security import ROLES, encrypt_secret, hash_password

# TC1: one system skill row per closed tool (1:1 slug). Legacy packs kept for
# back-compat enable gates / disk revert on older installs.
DEFAULT_TOOL_SKILLS = [
    ("vault_search", "Vault search", True, True, "Closed tool: hybrid retrieval over the matter."),
    ("read_file", "Read file", True, True, "Closed tool: read a vault file by id."),
    ("list_files", "List files", True, True, "Closed tool: list matter vault files."),
    ("grep_files", "Grep files", True, True, "Closed tool: search file text for a pattern."),
    ("write_output", "Write output", True, True, "Closed tool: write a Matter output file."),
    ("edit_output", "Edit output", True, True, "Closed tool: replace a Matter output by id."),
    ("cite", "Cite", True, True, "Closed tool: attach locators to answers."),
    (
        "produce_office",
        "Produce Office",
        True,
        True,
        "Closed tool: DOCX/XLSX/PPTX/CSV produce and Library Form-Template fill.",
    ),
    ("inspect_pdf_form", "Inspect PDF form", True, True, "Closed tool: inspect PDF AcroForm fields."),
    ("fill_pdf_form", "Fill PDF form", True, True, "Closed tool: fill PDF AcroForm → Matter Outputs only."),
    ("ocr_document", "OCR document", True, True, "Closed tool: OCR (fail-closed until worker configured)."),
    ("render_pdf_page", "Render PDF page", True, True, "Closed tool: rasterize PDF page to PNG bytes."),
    ("run_sidecar", "Run sidecar", True, True, "Closed tool: allowlisted local sidecar (docling)."),
]
DEFAULT_LEGACY_TOOL_SKILLS = [
    ("read_matter_files", "Read matter files", True, True, "Legacy pack: gates read_file / list_files."),
    ("search_vault", "Search vault", True, True, "Legacy pack: gates vault_search / grep_files."),
    ("cite_sources", "Cite sources", True, True, "Legacy pack: gates cite."),
    ("write_deliverable", "Write deliverable", True, True, "Legacy pack: gates write_output / edit_output."),
]
DEFAULT_SKILLS = [
    *DEFAULT_TOOL_SKILLS,
    *DEFAULT_LEGACY_TOOL_SKILLS,
    # TC2: Admin-gated egress — default Off until System Tools enable + endpoint.
    ("web_search", "Web search", False, False, "Admin-gated egress: Off until enabled with endpoint."),
    ("fetch_url", "Fetch URL", False, False, "Admin-gated egress: Off until enabled with endpoint."),
    ("graph", "Microsoft Graph", False, False, "Admin-gated egress: Off until enabled with endpoint."),
    ("mcp", "MCP", False, False, "Admin-gated egress: Off until enabled with endpoint."),
    ("http", "Generic HTTP", False, False, "Admin-gated egress: Off until enabled with endpoint."),
    # Forever closed (Admin cannot enable).
    ("bash_sandbox", "Bash sandbox", False, False, "Forever disabled host-shell tool."),
]
# Donna-authored AU firm catalog stubs (Administration → Skills). Original text only.
DEFAULT_FIRM_SKILLS = [
    ("firm-compare", "Compare", True, True, "Matter-primary Compare: agree / challenge / negate vs Library (quotes + places)."),
    ("firm-tax-basics", "Firm tax basics (AU)", False, True, "Donna firm stub: AU tax framing from vault."),
    ("firm-legal-compliance-check", "Firm legal compliance check (AU)", False, True, "Donna firm stub: AU compliance checklist."),
    ("firm-fair-work-basics", "Firm Fair Work basics (AU)", False, True, "Donna firm stub: Fair Work themes from vault."),
    ("firm-gst-basics", "Firm GST basics (AU)", False, True, "Donna firm stub: GST signals in matter docs."),
    ("firm-privacy-basics", "Firm privacy basics (AU)", False, True, "Donna firm stub: APP-oriented privacy review."),
]
WORKERS = [
    ("Retriever", "retriever", "Retrieve cited passages from the vault."),
    ("Reviewer", "reviewer", "Review documents against a playbook."),
    ("Drafter", "drafter", "Draft deliverables from retrieved context."),
    ("Researcher", "researcher", "Additional research. Web search stays off."),
]


def seed_all(db: Session, config: dict) -> None:
    org = db.query(Org).first()
    if org is None:
        org = Org(name=str((config.get("app") or {}).get("name") or "Donna"))
        db.add(org)
        db.flush()
    existing = {r.name for r in db.query(Role).all()}
    for name in ROLES:
        if name not in existing:
            db.add(Role(name=name, description=name.replace("_", " ")))
    db.flush()
    roles = {r.name: r for r in db.query(Role).all()}
    auth = config.get("auth") or {}
    email = str(auth.get("bootstrap_email") or "").strip().lower()
    password = str(auth.get("bootstrap_password") or "").strip()
    if email and password and db.query(User).filter(User.email == email).first() is None:
        user = User(org_id=org.id, email=email, display_name="Administrator", password_hash=hash_password(password))
        db.add(user)
        db.flush()
        db.add(UserRole(user_id=user.id, role_id=roles["app_admin"].id))
    if db.query(Group).count() == 0:
        db.add(Group(org_id=org.id, name="Everyone", description="Default group"))
    if db.query(Matter).filter(Matter.org_id == org.id).count() == 0:
        owner = db.query(User).filter(User.org_id == org.id).order_by(User.created_at.asc()).first()
        if owner is not None:
            db.add(
                Matter(
                    org_id=org.id,
                    title="Your First Matter",
                    client_name="",
                    description="Starter legal case stub. Rename or replace with a real matter.",
                    owner_id=owner.id,
                    status="open",
                )
            )
    inference = config.get("inference") or {}
    if inference.get("base_url") and db.query(Provider).filter(Provider.name == "configured").first() is None:
        db.add(
            Provider(
                org_id=org.id,
                name="configured",
                kind="openai_compatible",
                base_url=str(inference.get("base_url") or ""),
                api_key_enc=encrypt_secret(str(inference.get("api_key") or ""), config),
            )
        )
    s3 = config.get("s3") or {}
    if db.query(ObjectStoreConfig).first() is None:
        db.add(
            ObjectStoreConfig(
                org_id=org.id,
                name="default",
                endpoint=s3_endpoint(config),
                region=str(s3.get("region") or "us-east-1"),
                bucket=str(s3.get("bucket") or "donna"),
                access_key_enc=encrypt_secret(str(s3.get("access_key") or ""), config),
                secret_key_enc=encrypt_secret(str(s3.get("secret_key") or ""), config),
                secure=bool(s3.get("secure")),
                prefix=str(s3.get("prefix") or ""),
            )
        )
    vec = config.get("vector") or {}
    if db.query(VectorStoreConfig).first() is None:
        db.add(
            VectorStoreConfig(
                org_id=org.id,
                name="default",
                driver=str(vec.get("driver") or "qdrant"),
                url=vector_url(config),
                collection=str(vec.get("collection") or "donna_chunks"),
                api_key_enc=encrypt_secret(str(vec.get("api_key") or ""), config),
            )
        )
    cos = (
        db.query(Agent)
        .filter(Agent.kind.in_([KIND_LEGAL_ASSISTANT, "chief_of_staff"]))
        .first()
    )
    if cos is None:
        db.add(
            Agent(
                org_id=org.id,
                name=LEGAL_ASSISTANT_NAME,
                kind=KIND_LEGAL_ASSISTANT,
                worker_type=KIND_LEGAL_ASSISTANT,
                instructions=LEGAL_ASSISTANT_INSTRUCTIONS,
                model_name=str(inference.get("chat_model") or ""),
                enabled=True,
                idle=False,
            )
        )
    else:
        if cos.kind != KIND_LEGAL_ASSISTANT:
            cos.kind = KIND_LEGAL_ASSISTANT
        if (cos.worker_type or "").strip() in ("", "chief_of_staff"):
            cos.worker_type = KIND_LEGAL_ASSISTANT
        if (cos.name or "").strip() in ("", "Chief of Staff"):
            cos.name = LEGAL_ASSISTANT_NAME
        if should_replace_assistant_instructions(cos.instructions or ""):
            cos.instructions = LEGAL_ASSISTANT_INSTRUCTIONS
    legal = (
        db.query(Agent)
        .filter(
            Agent.kind == KIND_WORKER,
            Agent.worker_type.in_([WORKER_SPECIALIST, "legal_worker"]),
        )
        .first()
    )
    if legal is None:
        legal = (
            db.query(Agent)
            .filter(Agent.kind == KIND_WORKER, Agent.name.in_([SPECIALIST_WORKER_NAME, "Legal Worker"]))
            .first()
        )
    if legal is None:
        db.add(
            Agent(
                org_id=org.id,
                name=SPECIALIST_WORKER_NAME,
                kind=KIND_WORKER,
                worker_type=WORKER_SPECIALIST,
                instructions=LEGAL_WORKER_INSTRUCTIONS,
                model_name=str(inference.get("chat_model") or ""),
                enabled=True,
                idle=False,
            )
        )
    else:
        legal.worker_type = WORKER_SPECIALIST
        if (legal.name or "").strip() in ("", "Legal Worker"):
            legal.name = SPECIALIST_WORKER_NAME
        if should_replace_worker_instructions(legal.instructions or ""):
            legal.instructions = LEGAL_WORKER_INSTRUCTIONS
    have_w = {a.worker_type for a in db.query(Agent).filter(Agent.kind == "worker")}
    for name, wtype, instr in WORKERS:
        if wtype not in have_w:
            db.add(Agent(org_id=org.id, name=name, kind="worker", worker_type=wtype, instructions=instr, enabled=True, idle=False))
        else:
            for a in db.query(Agent).filter(Agent.kind == "worker", Agent.worker_type == wtype):
                a.idle = False
                a.enabled = True
    have_s = {s.slug for s in db.query(Skill).all()}
    packs = {}
    try:
        from donna_skills.loader import load_packs
        from donna_api.skills_defaults import pack_roots

        for root in pack_roots(config):
            for pack in load_packs(root):
                packs[pack["slug"]] = pack
    except Exception:
        packs = {}
    import json as _json

    for slug, name, enabled, closed, desc in DEFAULT_SKILLS:
        pack = packs.get(slug) or {}
        if slug not in have_s:
            egress_slugs = {"web_search", "fetch_url", "graph", "mcp", "http", "bash_sandbox"}
            db.add(
                Skill(
                    slug=slug,
                    name=pack.get("name") or name,
                    enabled=enabled,
                    closed=closed,
                    description=pack.get("description") or desc,
                    body=pack.get("body") or "",
                    tools_json=_json.dumps(pack.get("tools") or []),
                    requires_egress=bool(pack.get("requires_egress")) or slug in egress_slugs,
                    builtin=True,
                    scope="system",
                    owner_user_id=None,
                )
            )
        else:
            row = db.query(Skill).filter(Skill.slug == slug).first()
            if row:
                row.builtin = True
                row.scope = "system"
                if pack.get("body") and not row.body:
                    row.body = pack["body"]
                    row.tools_json = _json.dumps(pack.get("tools") or [])
                tool_slugs = {
                    "vault_search",
                    "read_file",
                    "list_files",
                    "grep_files",
                    "write_output",
                    "edit_output",
                    "cite",
                    "produce_office",
                    "inspect_pdf_form",
                    "fill_pdf_form",
                    "ocr_document",
                    "render_pdf_page",
                    "run_sidecar",
                    # Legacy packs remain enable-gates when present.
                    "read_matter_files",
                    "search_vault",
                    "cite_sources",
                    "write_deliverable",
                }
                if slug in tool_slugs:
                    row.enabled = True
                # TC2: only forever-forbid bash on reseed; leave Admin egress toggles intact.
                if slug in {"bash_sandbox", "bash"}:
                    row.enabled = False
                if slug in {"web_search", "fetch_url", "graph", "mcp", "http"}:
                    row.requires_egress = True
                # Keep system closed-tool contracts / tools_json aligned with disk packs.
                if pack.get("tools") is not None and slug in tool_slugs:
                    row.tools_json = _json.dumps(pack.get("tools") or [])
                if pack.get("body") and slug in tool_slugs and not (row.body or "").strip():
                    row.body = pack["body"]
                    row.name = pack.get("name") or row.name
                    row.description = pack.get("description") or row.description
    # Firm catalog (Administration → Skills): Donna-authored stubs from disk packs.
    from donna_api.skills_defaults import default_body_markdown

    firm_slugs = {s[0] for s in DEFAULT_FIRM_SKILLS}
    for slug, name, enabled, closed, desc in DEFAULT_FIRM_SKILLS:
        pack = packs.get(slug) or {}
        body = ""
        if pack:
            try:
                body = default_body_markdown(pack)
            except Exception:
                body = pack.get("body") or ""
        if slug not in have_s:
            db.add(
                Skill(
                    slug=slug,
                    name=pack.get("name") or name,
                    enabled=bool(pack.get("enabled_default")) if pack else enabled,
                    closed=closed,
                    description=pack.get("description") or desc,
                    body=body or (pack.get("body") or ""),
                    tools_json=_json.dumps(pack.get("tools") or []),
                    requires_egress=bool(pack.get("requires_egress")),
                    builtin=False,
                    scope="firm",
                    owner_user_id=None,
                )
            )
        else:
            row = db.query(Skill).filter(Skill.slug == slug).first()
            if row and not row.builtin:
                row.scope = "firm"
                row.owner_user_id = None
                if pack.get("body") and not (row.body or "").strip():
                    row.body = body or pack.get("body") or ""
                    row.tools_json = _json.dumps(pack.get("tools") or [])
    # Any other disk pack marked scope=firm (not already in DEFAULT_FIRM_SKILLS).
    have_s = {s.slug for s in db.query(Skill).all()}
    for slug, pack in packs.items():
        if slug in firm_slugs or slug in have_s:
            continue
        if str(pack.get("scope") or "").lower() != "firm":
            continue
        try:
            body = default_body_markdown(pack)
        except Exception:
            body = pack.get("body") or ""
        db.add(
            Skill(
                slug=slug,
                name=pack.get("name") or slug,
                enabled=bool(pack.get("enabled_default")),
                closed=bool(pack.get("closed", True)),
                description=pack.get("description") or "",
                body=body,
                tools_json=_json.dumps(pack.get("tools") or []),
                requires_egress=bool(pack.get("requires_egress")),
                builtin=False,
                scope="firm",
                owner_user_id=None,
            )
        )
    seeded_row = db.get(SystemSetting, "seeded")
    if seeded_row is None or seeded_row.value not in {"p2", "p3"}:
        for a in db.query(Agent).filter(Agent.kind == "worker", Agent.worker_type.in_([w[1] for w in WORKERS])):
            a.idle = False
    connector_kinds = (
        ("web_search", "Web search"),
        ("fetch_url", "Fetch URL"),
        ("graph", "Microsoft Graph"),
        ("mcp", "MCP"),
        ("http", "Generic HTTP"),
    )
    have_c = {c.kind for c in db.query(Connector).filter(Connector.org_id == org.id)}
    for kind, name in connector_kinds:
        if kind not in have_c:
            db.add(Connector(org_id=org.id, kind=kind, name=name, enabled=False, config_json="{}"))
    # TC2: do not wipe Admin connector enables / endpoints on reseed.
    if db.query(Workflow).filter(Workflow.org_id == org.id).count() == 0:
        db.add(
            Workflow(
                org_id=org.id,
                name="Vault briefing",
                description="Retrieve cited passages then draft a deliverable. CoS coordinates.",
                enabled=True,
                definition=_json.dumps(
                    {
                        "steps": [
                            {"order": 1, "kind": "ingest", "name": "Ingest", "node_id": "n-ingest"},
                            {
                                "order": 2,
                                "kind": "research",
                                "name": "Research",
                                "worker_type": "retriever",
                                "prompt": "Retrieve cited passages.",
                                "node_id": "n-research",
                            },
                            {
                                "order": 3,
                                "kind": "draft",
                                "name": "Draft",
                                "worker_type": "drafter",
                                "prompt": "Draft a deliverable.",
                                "node_id": "n-draft",
                            },
                            {
                                "order": 4,
                                "kind": "review",
                                "name": "Review",
                                "worker_type": "reviewer",
                                "prompt": "Review retrieved passages.",
                                "node_id": "n-review",
                            },
                            {"order": 5, "kind": "produce", "name": "Produce", "node_id": "n-produce"},
                        ],
                        "graph": {
                            "nodes": [
                                {
                                    "id": "n-ingest",
                                    "type": "ingest",
                                    "position": {"x": 40, "y": 120},
                                    "data": {"label": "Ingest", "kind": "ingest"},
                                },
                                {
                                    "id": "n-research",
                                    "type": "research",
                                    "position": {"x": 240, "y": 120},
                                    "data": {
                                        "label": "Research",
                                        "kind": "research",
                                        "worker_type": "retriever",
                                        "prompt": "Retrieve cited passages.",
                                    },
                                },
                                {
                                    "id": "n-draft",
                                    "type": "draft",
                                    "position": {"x": 440, "y": 120},
                                    "data": {
                                        "label": "Draft",
                                        "kind": "draft",
                                        "worker_type": "drafter",
                                        "prompt": "Draft a deliverable.",
                                    },
                                },
                                {
                                    "id": "n-review",
                                    "type": "review",
                                    "position": {"x": 640, "y": 120},
                                    "data": {
                                        "label": "Review",
                                        "kind": "review",
                                        "worker_type": "reviewer",
                                        "prompt": "Review retrieved passages.",
                                    },
                                },
                                {
                                    "id": "n-produce",
                                    "type": "produce",
                                    "position": {"x": 840, "y": 120},
                                    "data": {"label": "Produce", "kind": "produce"},
                                },
                            ],
                            "edges": [
                                {"id": "e-1", "source": "n-ingest", "target": "n-research"},
                                {"id": "e-2", "source": "n-research", "target": "n-draft"},
                                {"id": "e-3", "source": "n-draft", "target": "n-review"},
                                {"id": "e-4", "source": "n-review", "target": "n-produce"},
                            ],
                        },
                    }
                ),
            )
        )
    seeded = seeded_row or db.get(SystemSetting, "seeded")
    if seeded is None:
        db.add(SystemSetting(key="seeded", value="p3"))
    else:
        seeded.value = "p3"
    db.commit()
