"""Citation pin columns on chunks and citations.

Revision ID: 0003_pins
Revises: 0002_p2
Create Date: 2026-08-31
"""

from alembic import op
from sqlalchemy import inspect, text

from donna_api.models import Base

revision = "0003_pins"
down_revision = "0002_p2"
branch_labels = None
depends_on = None

_COLUMNS = [
    ("chunks", "char_start", "INTEGER"),
    ("chunks", "char_end", "INTEGER"),
    ("citations", "chunk_id", "VARCHAR(36)"),
    ("citations", "ordinal", "INTEGER DEFAULT 0"),
    ("citations", "start_char", "INTEGER"),
    ("citations", "end_char", "INTEGER"),
]


def upgrade() -> None:
    bind = op.get_bind()
    Base.metadata.create_all(bind=bind)
    insp = inspect(bind)
    tables = set(insp.get_table_names())
    for table, column, ddl in _COLUMNS:
        if table not in tables:
            continue
        existing = {c["name"] for c in insp.get_columns(table)}
        if column in existing:
            continue
        bind.execute(text("ALTER TABLE %s ADD COLUMN %s %s" % (table, column, ddl)))


def downgrade() -> None:
    pass
