"""Usage events for local Command Center metering.

Revision ID: 0004_usage
Revises: 0003_pins
Create Date: 2026-09-03
"""

from alembic import op

from donna_api.models import Base

revision = "0004_usage"
down_revision = "0003_pins"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    Base.metadata.create_all(bind=bind)


def downgrade() -> None:
    pass
