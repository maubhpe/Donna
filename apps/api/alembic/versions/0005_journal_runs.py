"""Cowork run journal + steps (cw-1).

Revision ID: 0005_journal
Revises: 0004_usage
Create Date: 2026-09-03
"""

from alembic import op

from donna_api.models import Base

revision = "0005_journal"
down_revision = "0004_usage"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    Base.metadata.create_all(bind=bind)


def downgrade() -> None:
    pass
