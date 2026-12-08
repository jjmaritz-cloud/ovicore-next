"""LR2 company/module BMP programme grants and audit, preserving existing admins."""
from alembic import op
import sqlalchemy as sa
from datetime import datetime, timezone
revision='d93c4e720a06'
down_revision='c82b3e720a05'
branch_labels=None
depends_on=None
MODULES={'Broilers':'enable_broilers','Commercial Rearing':'enable_layers','Commercial Layers':'enable_layers','Breeder Rearing':'enable_breeders','Breeder Production':'enable_breeders'}

def upgrade():
    grants=op.create_table('bmp_user_permissions',sa.Column('id',sa.Integer,primary_key=True),
        sa.Column('company_id',sa.Integer,sa.ForeignKey('companies.id',ondelete='CASCADE'),nullable=False),
        sa.Column('user_id',sa.Integer,sa.ForeignKey('app_users.id',ondelete='CASCADE'),nullable=False),
        sa.Column('production_type',sa.String(50),nullable=False),
        sa.Column('view_released',sa.Boolean,nullable=False),sa.Column('view_drafts',sa.Boolean,nullable=False),
        sa.Column('create_amend',sa.Boolean,nullable=False),sa.Column('revision',sa.Integer,nullable=False),
        sa.UniqueConstraint('company_id','user_id','production_type',name='uq_bmp_user_permission'))
    events=op.create_table('bmp_permission_events',sa.Column('id',sa.Integer,primary_key=True),
        sa.Column('company_id',sa.Integer,sa.ForeignKey('companies.id'),nullable=False),
        sa.Column('user_id',sa.Integer,nullable=False),sa.Column('production_type',sa.String(50),nullable=False),sa.Column('event',sa.JSON,nullable=False))
    op.create_index('ix_bmp_permission_events_company_id','bmp_permission_events',['company_id'])
    # Compatibility migration: existing active Company Admins retain their prior programme access.
    # Newly created users (including admins) receive no grants until configured.
    bind=op.get_bind()
    rows=bind.execute(sa.text('SELECT u.id AS user_id,u.full_name,u.company_id,c.enable_broilers,c.enable_layers,c.enable_breeders FROM app_users u JOIN companies c ON c.id=u.company_id WHERE u.active=true AND u.is_company_admin=true AND u.is_global_admin=false AND c.active=true')).mappings().all()
    at=datetime.now(timezone.utc).isoformat()
    allowed=dict(view_released=True,view_drafts=True,create_amend=True)
    for row in rows:
        for kind,flag in MODULES.items():
            if not row[flag]: continue
            key=dict(company_id=row['company_id'],user_id=row['user_id'],production_type=kind)
            bind.execute(grants.insert().values(**key,**allowed,revision=1))
            bind.execute(events.insert().values(**key,event=dict(actor_id=None,actor_name='LR2 migration',user_name=row['full_name'],at=at,reason='Preserve existing active Company Admin programme access',before={k:False for k in allowed},after=allowed,revision=1)))

def downgrade():
    raise RuntimeError('Permission audit records may exist; use verified backup')
