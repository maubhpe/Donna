"""Add P2 columns on existing databases. create_all handles new tables."""

from __future__ import annotations

from sqlalchemy import inspect, text
from sqlalchemy.engine import Engine

_COLUMNS: list[tuple[str, str, str]] = [
    ("skills", "body", "TEXT DEFAULT ''"),
    ("skills", "tools_json", "TEXT DEFAULT '[]'"),
    ("skills", "requires_egress", "BOOLEAN DEFAULT 0"),
    ("skills", "builtin", "BOOLEAN DEFAULT 0"),
    ("skills", "owner_user_id", "VARCHAR(36)"),
    ("skills", "scope", "VARCHAR(16) DEFAULT 'user'"),
    ("workflows", "description", "TEXT DEFAULT ''"),
    ("workflows", "created_at", "TIMESTAMP"),
    ("review_tables", "created_at", "TIMESTAMP"),
    ("review_rows", "file_id", "VARCHAR(36)"),
    ("review_rows", "label", "VARCHAR(400) DEFAULT ''"),
    ("agent_runs", "kind", "VARCHAR(32) DEFAULT 'chat'"),
    ("agent_runs", "payload_json", "TEXT DEFAULT '{}'"),
    ("agent_runs", "result_json", "TEXT DEFAULT ''"),
    ("agent_runs", "parent_id", "VARCHAR(36)"),
    ("outputs", "text_body", "TEXT DEFAULT ''"),
    ("outputs", "created_by", "VARCHAR(36) DEFAULT ''"),
    ("chunks", "char_start", "INTEGER"),
    ("chunks", "char_end", "INTEGER"),
    ("citations", "chunk_id", "VARCHAR(36)"),
    ("citations", "ordinal", "INTEGER DEFAULT 0"),
    ("citations", "start_char", "INTEGER"),
    ("citations", "end_char", "INTEGER"),
    ("journal_steps", "model_id", "VARCHAR(200) DEFAULT ''"),
    ("journal_steps", "route_id", "VARCHAR(64) DEFAULT ''"),
    ("journal_runs", "workforce_mode", "BOOLEAN DEFAULT 0"),
]


def migrate(engine: Engine) -> None:
    insp = inspect(engine)
    tables = set(insp.get_table_names())
    with engine.begin() as conn:
        for table, column, ddl in _COLUMNS:
            if table not in tables:
                continue
            existing = {c["name"] for c in insp.get_columns(table)}
            if column in existing:
                continue
            conn.execute(text(f"ALTER TABLE {table} ADD COLUMN {column} {ddl}"))
