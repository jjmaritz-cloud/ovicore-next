"""Allow encrypted BC authentication drafts only; no operational transactions."""
from alembic import op
revision = 'f49a71a60a01'
down_revision = 'e38f60950a01'
branch_labels = None
depends_on = None

def upgrade():
    op.drop_constraint('ck_api_connection_supported_path', 'integration_api_connections', type_='check')
    op.create_check_constraint('ck_api_connection_supported_path', 'integration_api_connections', "(data_category = 'poultry_production' AND direction = 'inbound' AND profile_id IS NOT NULL AND (auth_type IS NULL OR auth_type <> 'oauth_client')) OR (NOT (data_category = 'poultry_production' AND direction = 'inbound') AND profile_id IS NULL AND (encrypted_config IS NULL OR (data_category = 'erp_procurement' AND lower(vendor) = 'microsoft dynamics 365 business central' AND auth_type IS NOT NULL AND auth_type = 'oauth_client' AND api_mapping IS NULL)))")

def downgrade():
    raise RuntimeError('Preserve stored authentication drafts; use a reviewed forward migration.')
