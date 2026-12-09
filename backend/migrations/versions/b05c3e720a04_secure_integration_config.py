"""Add encrypted draft API configuration without changing activation status."""
from alembic import op
import sqlalchemy as sa
revision = 'b05c3e720a04'
down_revision = 'e04d5e720a07'
branch_labels = None
depends_on = None

def upgrade():
    for name, typ in [('endpoint_host', sa.String(253)), ('auth_type', sa.String(20)), ('encrypted_config', sa.Text()), ('config_actor_id', sa.Integer()), ('config_updated_at', sa.DateTime(timezone=True))]:
        op.add_column('integration_api_connections', sa.Column(name, typ, nullable=True))

def downgrade():
    raise RuntimeError('Preserve encrypted configuration; use a reviewed forward migration.')
