"""Review row verified pin JSON (phase 2).

Revision ID: 0009_review_pins
Revises: 0008_workforce
Create Date: 2026-09-04
"""

from alembic import op
import sqlalchemy as sa

from donna_api.models import Base

revision = "0009_review_pins"
down_revision = "0008_workforce"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    Base.metadata.create_all(bind=bind)
    insp = sa.inspect(bind)
    if "review_rows" in insp.get_table_names():
        existing = {c["name"] for c in insp.get_columns("review_rows")}
        if "pin_json" not in existing:
            with op.batch_alter_table("review_rows") as batch:
                batch.add_column(sa.Column("pin_json", sa.Text(), server_default=""))


def downgrade() -> None:
    pass
