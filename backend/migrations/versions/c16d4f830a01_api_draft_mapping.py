"""Add connection-scoped draft API mapping."""
from alembic import op
import sqlalchemy as sa
revision = 'c16d4f830a01'
down_revision = 'b05c3e720a04'
branch_labels = None
depends_on = None

def upgrade():
    op.add_column('integration_api_connections', sa.Column('api_mapping', sa.JSON(), nullable=True))

def downgrade():
    raise RuntimeError('Preserve API mappings; use a reviewed forward migration.')
