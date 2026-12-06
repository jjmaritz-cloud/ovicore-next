"""Shed allocated capacity and physical stock observations."""
from alembic import op
import sqlalchemy as sa
revision='7c1d8f210c01'
down_revision='6f2c8d310b01'
branch_labels=None
depends_on=None

def upgrade():
    op.create_table('shed_feed_capacity',sa.Column('shed_id',sa.Integer(),sa.ForeignKey('broiler_sheds.id'),primary_key=True),sa.Column('capacity_t',sa.Numeric(12,3),nullable=False),sa.Column('actor_id',sa.Integer(),nullable=False),sa.Column('updated_at',sa.DateTime(timezone=True),nullable=False),sa.CheckConstraint('capacity_t > 0',name='ck_shed_feed_capacity_positive'))
    op.create_table('shed_feed_observations',sa.Column('id',sa.Integer(),primary_key=True),sa.Column('shed_id',sa.Integer(),sa.ForeignKey('broiler_sheds.id'),nullable=False),sa.Column('stock_t',sa.Numeric(12,3),nullable=False),sa.Column('kind',sa.String(20),nullable=False),sa.Column('notes',sa.String(500),nullable=False),sa.Column('actor_id',sa.Integer(),nullable=False),sa.Column('recorded_at',sa.DateTime(timezone=True),nullable=False),sa.CheckConstraint('stock_t >= 0',name='ck_shed_feed_stock_nonnegative'),sa.CheckConstraint("kind IN ('opening','stocktake')",name='ck_shed_feed_kind'))
    op.create_index('ix_shed_feed_observations_shed_id','shed_feed_observations',['shed_id'])

def downgrade():
    raise RuntimeError('Preserve stock history; use a reviewed forward migration.')
