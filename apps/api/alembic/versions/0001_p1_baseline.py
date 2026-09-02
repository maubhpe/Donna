"""Baseline schema from SQLAlchemy models.

Revision ID: 0001_p1
Revises:
Create Date: 2026-08-31
"""

from alembic import op

from donna_api.models import Base

revision = "0001_p1"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    Base.metadata.create_all(bind=bind)


def downgrade() -> None:
    pass
