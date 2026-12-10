"""Classify API drafts without enabling new transaction paths."""
from alembic import op
import sqlalchemy as sa
revision = 'e38f60950a01'
down_revision = 'd27e5f940a01'
branch_labels = None
depends_on = None


def upgrade():
    t = 'integration_api_connections'
    op.add_column(t, sa.Column('data_category', sa.String(32), nullable=False, server_default='poultry_production'))
    op.add_column(t, sa.Column('direction', sa.String(16), nullable=False, server_default='inbound'))
    op.alter_column(t, 'profile_id', existing_type=sa.Integer(), nullable=True)
    op.create_check_constraint('ck_api_connection_category', t, "data_category IN ('poultry_production','environmental','erp_procurement','inventory','financial','documents','other')")
    op.create_check_constraint('ck_api_connection_direction', t, "direction IN ('inbound','outbound','bidirectional')")
    op.create_check_constraint('ck_api_connection_supported_path', t, "(data_category = 'poultry_production' AND direction = 'inbound' AND profile_id IS NOT NULL) OR (NOT (data_category = 'poultry_production' AND direction = 'inbound') AND profile_id IS NULL AND encrypted_config IS NULL)")


def downgrade():
    raise RuntimeError('Preserve integration drafts; use a reviewed forward migration.')
