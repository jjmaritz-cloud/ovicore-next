from sqlalchemy import Column, Integer, String, DateTime, ForeignKey, JSON, UniqueConstraint, Date, Float, func
from app.db import Base

class ImportProfile(Base):
    __tablename__ = 'integration_profiles'
    id = Column(Integer, primary_key=True)
    company_id = Column(Integer, ForeignKey('companies.id'), nullable=False, index=True)
    name = Column(String(120), nullable=False)
    source = Column(String(120), nullable=False)
    config = Column(JSON, nullable=False)
    actor_id = Column(Integer, nullable=False)
    created_at = Column(DateTime, server_default=func.now(), nullable=False)
    __table_args__ = (UniqueConstraint('company_id','name',name='uq_integration_profile_name'), UniqueConstraint('company_id','id',name='uq_integration_profile_tenant_id'),)

class ImportBatch(Base):
    __tablename__ = 'integration_batches'
    id = Column(Integer, primary_key=True)
    company_id = Column(Integer, ForeignKey('companies.id'), nullable=False, index=True)
    profile_id = Column(Integer, ForeignKey('integration_profiles.id'), nullable=False)
    filename = Column(String(255), nullable=False)
    sha256 = Column(String(64), nullable=False)
    actor_id = Column(Integer, nullable=False)
    summary = Column(JSON, nullable=False)
    created_at = Column(DateTime, server_default=func.now(), nullable=False)

class Observation(Base):
    __tablename__ = 'integration_observations'
    id = Column(Integer, primary_key=True)
    company_id = Column(Integer, ForeignKey('companies.id'), nullable=False, index=True)
    batch_id = Column(Integer, ForeignKey('integration_batches.id'), nullable=False)
    source = Column(String(120), nullable=False)
    shed_id = Column(Integer, ForeignKey('broiler_sheds.id'), nullable=False)
    day = Column(Date, nullable=False)
    metric = Column(String(60), nullable=False)
    value = Column(Float, nullable=False)
    raw = Column(JSON, nullable=False)
    __table_args__ = (UniqueConstraint('company_id','source','shed_id','day','metric',name='uq_integration_observation'),)
