"""Company-scoped draft API connection registry."""
from alembic import op
import sqlalchemy as sa
revision = "9f3e2d710a02"
down_revision = "8e2d9c710a01"
branch_labels = None
depends_on = None

def upgrade():
    if not any(c["name"] == "uq_integration_profile_tenant_id" for c in sa.inspect(op.get_bind()).get_unique_constraints("integration_profiles")):
        op.create_unique_constraint("uq_integration_profile_tenant_id", "integration_profiles", ["company_id", "id"])
    op.create_table("integration_api_connections",
        sa.Column("id",sa.Integer(),primary_key=True),
        sa.Column("company_id",sa.Integer(),sa.ForeignKey("companies.id"),nullable=False),
        sa.Column("profile_id",sa.Integer(),nullable=False),
        sa.Column("name",sa.String(120),nullable=False),
        sa.Column("vendor",sa.String(120),nullable=False),
        sa.Column("interval_minutes",sa.Integer(),nullable=False),
        sa.Column("actor_id",sa.Integer(),nullable=False),
        sa.Column("created_at",sa.DateTime(),server_default=sa.func.now(),nullable=False),
        sa.Column("status",sa.String(20),server_default="draft",nullable=False),
        sa.ForeignKeyConstraint(["company_id","profile_id"],["integration_profiles.company_id","integration_profiles.id"],name="fk_api_connection_tenant_profile"),
        sa.UniqueConstraint("company_id","name",name="uq_api_connection_tenant_name"),
        sa.CheckConstraint("status = 'draft'",name="ck_api_connection_draft_only"),
        sa.CheckConstraint("interval_minutes IN (15,30,60,360,1440)",name="ck_api_connection_interval"))
    op.create_index("ix_integration_api_connections_company_id","integration_api_connections",["company_id"])

def downgrade():
    raise RuntimeError("Preserve integration configuration; use a reviewed forward migration.")
