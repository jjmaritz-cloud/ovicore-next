"""Lock BMP review rounds and record creator identity."""
from alembic import op
import sqlalchemy as sa
revision='c82b3e720a05'
down_revision='b71a3e720a04'
branch_labels=None
depends_on=None

def upgrade():
    inspector=sa.inspect(op.get_bind())
    if 'created_by_user_id' not in {c['name'] for c in inspector.get_columns('bmp_versions')}:
        op.add_column('bmp_versions',sa.Column('created_by_user_id',sa.Integer(),nullable=True))
    if not inspector.has_table('bmp_review_rounds'):
        op.create_table('bmp_review_rounds',sa.Column('id',sa.Integer(),primary_key=True),sa.Column('company_id',sa.Integer(),sa.ForeignKey('companies.id'),nullable=False),sa.Column('version_id',sa.Integer(),sa.ForeignKey('bmp_versions.id'),nullable=False),sa.Column('number',sa.Integer(),nullable=False),sa.Column('state',sa.JSON(),nullable=False),sa.UniqueConstraint('version_id','number',name='uq_bmp_review_round'))
        op.create_index('ix_bmp_review_rounds_company_id','bmp_review_rounds',['company_id'])
        op.create_index('ix_bmp_review_rounds_version_id','bmp_review_rounds',['version_id'])

def downgrade():
    raise RuntimeError('Review audit records may exist; use verified backup')
