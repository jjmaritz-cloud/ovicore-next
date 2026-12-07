"""Universal integration staging, profiles and import audit."""
from alembic import op
from app.integrations.models import ImportProfile, ImportBatch, Observation
revision = '8e2d9c710a01'
down_revision = '7c1d8f210c01'
branch_labels = None
depends_on = None

def upgrade():
    for model in (ImportProfile, ImportBatch, Observation):
        model.__table__.create(op.get_bind(), checkfirst=True)

def downgrade():
    raise RuntimeError('Preserve integration history; use a reviewed forward migration.')
