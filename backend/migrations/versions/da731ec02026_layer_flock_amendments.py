"""Append-only layer flock amendment history."""
from alembic import op
import sqlalchemy as sa
revision = "da731ec02026"
down_revision = "c93ab42d681e"
branch_labels = None
depends_on = None


def upgrade():
    # Startup metadata.create_all may already have created the table.
    if sa.inspect(op.get_bind()).has_table("layer_flock_amendments"):
        return
    op.create_table("layer_flock_amendments",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("company_id", sa.Integer(), nullable=False),
        sa.Column("flock_id", sa.Integer(), nullable=False),
        sa.Column("kind", sa.String(20), nullable=False),
        sa.Column("flock_code", sa.String(120), nullable=False),
        sa.Column("admin_user_id", sa.Integer(), nullable=False),
        sa.Column("admin_name", sa.String(255), nullable=False),
        sa.Column("reason", sa.Text(), nullable=False),
        sa.Column("changes", sa.JSON(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False))
    op.create_index("ix_layer_flock_amendments_company_id", "layer_flock_amendments", ["company_id"])
    op.create_index("ix_layer_flock_amendments_flock_id", "layer_flock_amendments", ["flock_id"])


def downgrade():
    raise RuntimeError("Amendment audit history must be preserved; use a verified backup.")
