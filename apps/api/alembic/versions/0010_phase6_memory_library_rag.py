"""Phase 6: Memory standing instructions + library_chunks RAG.

Revision ID: 0010_phase6
Revises: 0009_review_pins
Create Date: 2026-09-04
"""

from alembic import op
from sqlalchemy import inspect, text

from donna_api.models import Base

revision = "0010_phase6"
down_revision = "0009_review_pins"
branch_labels = None
depends_on = None

# Existing tables: create_all will not ADD columns — mirror 0003 pattern.
_COLUMNS = [
    ("library_items", "rag_indexed", "BOOLEAN DEFAULT 0"),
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
