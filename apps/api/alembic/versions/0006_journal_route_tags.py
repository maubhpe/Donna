"""Journal step model/route tags (cw-3).

Revision ID: 0006_route_tags
Revises: 0005_journal
Create Date: 2026-09-03
"""

from alembic import op
import sqlalchemy as sa

from donna_api.models import Base

revision = "0006_route_tags"
down_revision = "0005_journal"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    Base.metadata.create_all(bind=bind)
    # Additive columns for existing journal_steps tables (SQLite/Postgres).
    insp = sa.inspect(bind)
    if "journal_steps" in insp.get_table_names():
        existing = {c["name"] for c in insp.get_columns("journal_steps")}
        with op.batch_alter_table("journal_steps") as batch:
            if "model_id" not in existing:
                batch.add_column(sa.Column("model_id", sa.String(200), server_default=""))
            if "route_id" not in existing:
                batch.add_column(sa.Column("route_id", sa.String(64), server_default=""))


def downgrade() -> None:
    pass
