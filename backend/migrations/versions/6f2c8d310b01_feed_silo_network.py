"""Physical silo register and supply network (frozen revision schema)."""
from alembic import op
from sqlalchemy import (Boolean, CheckConstraint, Column, DateTime, ForeignKey, Integer,
                        JSON, Numeric, String, Text, UniqueConstraint, Table, inspect)
from sqlalchemy.orm import declarative_base
from datetime import datetime, timezone
revision = '6f2c8d310b01'
down_revision = 'da731ec02026'
branch_labels = None
depends_on = None
Base = declarative_base()
for parent in ('companies','broiler_farms','broiler_sheds'):
    Table(parent, Base.metadata, Column('id',Integer,primary_key=True))

def now(): return datetime.now(timezone.utc)

class FeedSilo(Base):
    __tablename__ = 'feed_silos'
    id = Column(Integer, primary_key=True)
    company_id = Column(Integer, ForeignKey('companies.id'), nullable=False, index=True)
    farm_id = Column(Integer, ForeignKey('broiler_farms.id'), nullable=False, index=True)
    code = Column(String(40), nullable=False)
    name = Column(String(160), nullable=False)
    capacity_t = Column(Numeric(12, 3), nullable=False)
    usable_t = Column(Numeric(12, 3), nullable=False)
    reserve_t = Column(Numeric(12, 3), nullable=False)
    measurement = Column(String(20), nullable=False)
    active = Column(Boolean, nullable=False, default=True)
    notes = Column(Text, nullable=False, default='')
    revision = Column(Integer, nullable=False, default=1)
    created_by = Column(Integer, nullable=False)
    updated_by = Column(Integer, nullable=False)
    created_at = Column(DateTime(timezone=True), nullable=False, default=now)
    updated_at = Column(DateTime(timezone=True), nullable=False, default=now)
    __table_args__ = (UniqueConstraint('farm_id', 'code', name='uq_feed_silo_farm_code'),
                      CheckConstraint('capacity_t > 0 AND usable_t > 0 AND usable_t <= capacity_t AND reserve_t >= 0 AND reserve_t <= usable_t', name='ck_feed_silo_capacity'))


class FeedSiloShed(Base):
    __tablename__ = 'feed_silo_sheds'
    id = Column(Integer, primary_key=True)
    silo_id = Column(Integer, ForeignKey('feed_silos.id'), nullable=False, index=True)
    shed_id = Column(Integer, ForeignKey('broiler_sheds.id'), nullable=False)
    priority = Column(Integer, nullable=False)
    __table_args__ = (UniqueConstraint('silo_id', 'shed_id', name='uq_feed_silo_shed'),)


class FeedSiloLink(Base):
    __tablename__ = 'feed_silo_links'
    id = Column(Integer, primary_key=True)
    source_id = Column(Integer, ForeignKey('feed_silos.id'), nullable=False, index=True)
    target_id = Column(Integer, ForeignKey('feed_silos.id'), nullable=False)
    priority = Column(Integer, nullable=False)
    __table_args__ = (UniqueConstraint('source_id', 'target_id', name='uq_feed_silo_link'),
                      CheckConstraint('source_id <> target_id', name='ck_feed_silo_link_self'))


class FeedSiloAudit(Base):
    __tablename__ = 'feed_silo_audit'
    id = Column(Integer, primary_key=True)
    silo_id = Column(Integer, ForeignKey('feed_silos.id'), nullable=False, index=True)
    revision = Column(Integer, nullable=False)
    actor_id = Column(Integer, nullable=False)
    changed_at = Column(DateTime(timezone=True), nullable=False, default=now)
    snapshot = Column(JSON, nullable=False)
    __table_args__ = (UniqueConstraint('silo_id', 'revision', name='uq_feed_silo_audit_revision'),)


TABLES = [FeedSilo.__table__, FeedSiloShed.__table__, FeedSiloLink.__table__, FeedSiloAudit.__table__]



def upgrade():
    # Existing startup calls create_all; verify basic schema if tables already exist.
    bind = op.get_bind()
    for table in TABLES:
        inspector = inspect(bind)
        if inspector.has_table(table.name):
            actual = {c['name'] for c in inspector.get_columns(table.name)}
            if actual != set(table.c.keys()):
                raise RuntimeError(f'Unexpected existing schema: {table.name}; review before migration')
            existing_unique = {frozenset(c['column_names']) for c in inspector.get_unique_constraints(table.name)}
            required_unique = {frozenset(c.columns.keys()) for c in table.constraints if isinstance(c,UniqueConstraint)}
            if not required_unique.issubset(existing_unique):
                raise RuntimeError(f'Missing unique constraints: {table.name}; review before migration')
            actual_fk = {(tuple(c['constrained_columns']),c['referred_table'],tuple(c['referred_columns'])) for c in inspector.get_foreign_keys(table.name)}
            required_fk = {(tuple(fk.parent.name for fk in cons.elements),cons.referred_table.name,tuple(fk.column.name for fk in cons.elements)) for cons in table.foreign_key_constraints}
            if not required_fk.issubset(actual_fk):
                raise RuntimeError(f'Missing foreign keys: {table.name}; review before migration')
        else:
            table.create(bind)


def downgrade():
    raise RuntimeError('Silo network downgrade is intentionally disabled; preserve data and use a reviewed forward migration.')
