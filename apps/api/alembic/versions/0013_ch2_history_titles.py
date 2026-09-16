"""CH2: History cards — clear auto-seeded first-query titles.

Conversation.title holds an optional one-liner summary for Assistant History.
Legacy rows used the first user message; CH2 falls back to Matter + date/time
when title is empty/Thread, so clear prior auto-seeds.

Revision ID: 0013_ch2_history_titles
Revises: 0012_am4_drop_prov_flags
Create Date: 2026-09-16
"""

from alembic import op
import sqlalchemy as sa

revision = "0013_ch2_history_titles"
down_revision = "0012_am4_drop_prov_flags"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    insp = sa.inspect(bind)
    if "conversations" not in insp.get_table_names():
        return
    bind.execute(sa.text("UPDATE conversations SET title = 'Thread'"))


def downgrade() -> None:
    # Cleared first-query titles are not restored.
    pass
