"""Persist company-scoped API diagnostic history."""
from alembic import op
import sqlalchemy as sa
revision = 'd27e5f940a01'
down_revision = 'c16d4f830a01'
branch_labels = None
depends_on = None


def upgrade():
    op.create_table('integration_api_activity',
        sa.Column('id', sa.Integer(), primary_key=True),
        sa.Column('company_id', sa.Integer(), sa.ForeignKey('companies.id'), nullable=False),
        sa.Column('connection_id', sa.Integer(), nullable=False),
        sa.Column('actor_id', sa.Integer(), nullable=False),
        sa.Column('activity', sa.String(32), nullable=False),
        sa.Column('direction', sa.String(16), nullable=False),
        sa.Column('status', sa.String(24), nullable=False),
        sa.Column('http_status', sa.Integer()),
        sa.Column('elapsed_ms', sa.Integer()),
        sa.Column('error_code', sa.String(40)),
        sa.Column('correlation_id', sa.String(36), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False))
    op.create_index('ix_integration_activity_company_id','integration_api_activity',['company_id','id'])


def downgrade():
    raise RuntimeError('Preserve API audit records; use a reviewed forward migration.')
