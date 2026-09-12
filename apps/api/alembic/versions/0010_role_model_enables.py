"""AM2 role_model_enables for Admin Models assign flags.

Revision ID: 0010_role_model_enables
Revises: 0009_library_store
Create Date: 2026-09-12
"""

from alembic import op
import sqlalchemy as sa

from donna_api.models import Base

revision = "0010_role_model_enables"
down_revision = "0009_library_store"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    # Creates role_model_enables (and any other missing model tables).
    Base.metadata.create_all(bind=bind)
    insp = sa.inspect(bind)
    if "role_model_enables" not in insp.get_table_names():
        op.create_table(
            "role_model_enables",
            sa.Column("id", sa.String(length=36), primary_key=True),
            sa.Column("org_id", sa.String(length=36), sa.ForeignKey("orgs.id"), nullable=False),
            sa.Column("role", sa.String(length=32), nullable=False),
            sa.Column(
                "provider_id", sa.String(length=36), sa.ForeignKey("providers.id"), nullable=False
            ),
            sa.Column("model_name", sa.String(length=200), server_default="", nullable=False),
            sa.Column("enabled", sa.Boolean(), server_default=sa.false(), nullable=False),
            sa.UniqueConstraint(
                "org_id",
                "role",
                "provider_id",
                "model_name",
                name="uq_role_model_enables_org_role_provider_model",
            ),
        )
        op.create_index(
            "ix_role_model_enables_org_id", "role_model_enables", ["org_id"]
        )
        op.create_index(
            "ix_role_model_enables_provider_id", "role_model_enables", ["provider_id"]
        )


def downgrade() -> None:
    bind = op.get_bind()
    insp = sa.inspect(bind)
    if "role_model_enables" in insp.get_table_names():
        op.drop_table("role_model_enables")
