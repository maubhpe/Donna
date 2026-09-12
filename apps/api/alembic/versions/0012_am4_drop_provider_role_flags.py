"""AM4: drop legacy role-level provider enable flags.

Configured providers are always enabled per role; only model toggles remain.
Existing DBs may have model_name='' rows that previously gated the picker —
delete them so configured providers behave as enabled.

Revision ID: 0012_am4_drop_provider_role_flags
Revises: 0011_uc4_agent_rename
Create Date: 2026-09-12
"""

from alembic import op
import sqlalchemy as sa

revision = "0012_am4_drop_provider_role_flags"
down_revision = "0011_uc4_agent_rename"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    insp = sa.inspect(bind)
    if "role_model_enables" not in insp.get_table_names():
        return
    bind.execute(sa.text("DELETE FROM role_model_enables WHERE model_name = ''"))


def downgrade() -> None:
    # Legacy provider flags are not restored; AM4 treats configured providers as on.
    pass
