"""LR3/4 exceptional BMP approval authority; all grants default denied."""
from alembic import op
import sqlalchemy as sa
revision='e04d5e720a07'
down_revision='d93c4e720a06'
branch_labels=None
depends_on=None

def upgrade():
    op.create_table('bmp_resolution_authority',sa.Column('id',sa.Integer,primary_key=True),
        sa.Column('company_id',sa.Integer,sa.ForeignKey('companies.id',ondelete='CASCADE'),nullable=False),
        sa.Column('user_id',sa.Integer,sa.ForeignKey('app_users.id',ondelete='CASCADE'),nullable=False),
        sa.Column('production_type',sa.String(50),nullable=False),
        sa.Column('can_delegate',sa.Boolean,nullable=False),sa.Column('can_substitute',sa.Boolean,nullable=False),
        sa.Column('can_override',sa.Boolean,nullable=False),sa.Column('revision',sa.Integer,nullable=False),
        sa.UniqueConstraint('company_id','user_id','production_type',name='uq_bmp_resolution_authority'))

def downgrade():
    raise RuntimeError('Exceptional approval authority audit may exist; use verified backup')
