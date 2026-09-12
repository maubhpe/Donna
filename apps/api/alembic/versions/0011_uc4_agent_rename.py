"""UC4 rename agent kinds: legal_assistant / specialist_worker.

Revision ID: 0011_uc4_agent_rename
Revises: 0010_role_model_enables
Create Date: 2026-09-12
"""

from alembic import op
import sqlalchemy as sa

revision = "0011_uc4_agent_rename"
down_revision = "0010_role_model_enables"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    insp = sa.inspect(bind)
    if "agents" not in insp.get_table_names():
        return
    # Chat agent kind
    bind.execute(
        sa.text(
            "UPDATE agents SET kind = 'legal_assistant', "
            "worker_type = CASE WHEN COALESCE(worker_type, '') = '' OR worker_type = 'chief_of_staff' "
            "THEN 'legal_assistant' ELSE worker_type END "
            "WHERE kind = 'chief_of_staff'"
        )
    )
    bind.execute(
        sa.text(
            "UPDATE agents SET name = 'Legal Assistant' "
            "WHERE kind = 'legal_assistant' AND name IN ('Chief of Staff', '')"
        )
    )
    # Specialist worker type
    bind.execute(
        sa.text(
            "UPDATE agents SET worker_type = 'specialist_worker' "
            "WHERE worker_type = 'legal_worker' OR (kind = 'worker' AND name = 'Legal Worker')"
        )
    )
    bind.execute(
        sa.text(
            "UPDATE agents SET name = 'Specialist Worker' "
            "WHERE worker_type = 'specialist_worker' AND name = 'Legal Worker'"
        )
    )


def downgrade() -> None:
    bind = op.get_bind()
    insp = sa.inspect(bind)
    if "agents" not in insp.get_table_names():
        return
    bind.execute(
        sa.text(
            "UPDATE agents SET kind = 'chief_of_staff', worker_type = 'chief_of_staff' "
            "WHERE kind = 'legal_assistant'"
        )
    )
    bind.execute(
        sa.text(
            "UPDATE agents SET name = 'Chief of Staff' "
            "WHERE kind = 'chief_of_staff' AND name = 'Legal Assistant'"
        )
    )
    bind.execute(
        sa.text(
            "UPDATE agents SET worker_type = 'legal_worker' WHERE worker_type = 'specialist_worker'"
        )
    )
    bind.execute(
        sa.text(
            "UPDATE agents SET name = 'Legal Worker' "
            "WHERE worker_type = 'legal_worker' AND name = 'Specialist Worker'"
        )
    )
