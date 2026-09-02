"""P2 shared tasks, skill body, review row file_id.

Revision ID: 0002_p2
Revises: 0001_p1
Create Date: 2026-08-30
"""

from alembic import op

from donna_api.models import Base

revision = "0002_p2"
down_revision = "0001_p1"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    Base.metadata.create_all(bind=bind)


def downgrade() -> None:
    pass
