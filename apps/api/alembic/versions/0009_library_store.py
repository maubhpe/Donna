"""L1 separate Library object store columns on library_items.

Revision ID: 0009_library_store
Revises: 0008_workforce
Create Date: 2026-09-07
"""

from alembic import op
import sqlalchemy as sa

from donna_api.models import Base

revision = "0009_library_store"
down_revision = "0008_workforce"
branch_labels = None
depends_on = None

_COLS = (
    ("object_key", sa.Column("object_key", sa.String(length=600), server_default="")),
    ("object_bucket", sa.Column("object_bucket", sa.String(length=200), server_default="")),
    ("filename", sa.Column("filename", sa.String(length=400), server_default="")),
    ("mime", sa.Column("mime", sa.String(length=200), server_default="")),
    ("byte_size", sa.Column("byte_size", sa.Integer(), server_default="0")),
)


def upgrade() -> None:
    bind = op.get_bind()
    Base.metadata.create_all(bind=bind)
    insp = sa.inspect(bind)
    if "library_items" not in insp.get_table_names():
        return
    existing = {c["name"] for c in insp.get_columns("library_items")}
    with op.batch_alter_table("library_items") as batch:
        for name, col in _COLS:
            if name not in existing:
                batch.add_column(col)


def downgrade() -> None:
    bind = op.get_bind()
    insp = sa.inspect(bind)
    if "library_items" not in insp.get_table_names():
        return
    existing = {c["name"] for c in insp.get_columns("library_items")}
    with op.batch_alter_table("library_items") as batch:
        for name, _col in _COLS:
            if name in existing:
                batch.drop_column(name)
