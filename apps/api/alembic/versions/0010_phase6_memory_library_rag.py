"""Phase 6: Memory standing instructions + library_chunks RAG.

Revision ID: 0010_phase6
Revises: 0009_review_pins
Create Date: 2026-09-04
"""

from alembic import op

from donna_api.models import Base

revision = "0010_phase6"
down_revision = "0009_review_pins"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    Base.metadata.create_all(bind=bind)


def downgrade() -> None:
    pass
