"""Governed promote-to-library + Libraries collections (cw-5).

Revision ID: 0007_promote
Revises: 0006_journal_route_tags
Create Date: 2026-09-03
"""

from alembic import op

from donna_api.models import Base

revision = "0007_promote"
down_revision = "0006_route_tags"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    Base.metadata.create_all(bind=bind)


def downgrade() -> None:
    pass
