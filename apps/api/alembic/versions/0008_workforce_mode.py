"""Journal workforce_mode opt-in flag (cw-6).

Revision ID: 0008_workforce
Revises: 0007_promote
Create Date: 2026-09-03
"""

from alembic import op
import sqlalchemy as sa

from donna_api.models import Base

revision = "0008_workforce"
down_revision = "0007_promote"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    Base.metadata.create_all(bind=bind)
    insp = sa.inspect(bind)
    if "journal_runs" in insp.get_table_names():
        existing = {c["name"] for c in insp.get_columns("journal_runs")}
        if "workforce_mode" not in existing:
            with op.batch_alter_table("journal_runs") as batch:
                batch.add_column(
                    sa.Column("workforce_mode", sa.Boolean(), server_default=sa.false())
                )


def downgrade() -> None:
    pass
