"""Company-specific persistent BMP approval positions (configuration only)."""
from alembic import op
import sqlalchemy as sa
revision = "b71a3e720a04"
down_revision = "af4b3e720a03"
branch_labels = None
depends_on = None


def upgrade():
    if sa.inspect(op.get_bind()).has_table("bmp_approval_positions"):
        return
    op.create_table("bmp_approval_positions",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("company_id", sa.Integer(), sa.ForeignKey("companies.id", ondelete="CASCADE"), nullable=False),
        sa.Column("production_type", sa.String(50), nullable=False),
        sa.Column("level", sa.Integer(), nullable=False),
        sa.Column("user_id", sa.Integer(), sa.ForeignKey("app_users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("last_name", sa.String(255), nullable=False),
        sa.Column("history", sa.JSON(), nullable=False),
        sa.UniqueConstraint("company_id", "production_type", "user_id", name="uq_bmp_approval_position_user"))
    op.create_index("ix_bmp_approval_positions_company_id", "bmp_approval_positions", ["company_id"])


def downgrade():
    raise RuntimeError("Approval configuration history may exist; restore a verified backup instead")
