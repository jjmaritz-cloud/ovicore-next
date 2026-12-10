from sqlalchemy import Column, JSON, Integer, String, Text, DateTime, ForeignKey, ForeignKeyConstraint, UniqueConstraint, CheckConstraint, func
from app.db import Base

class APIConnection(Base):
    __tablename__ = "integration_api_connections"
    id = Column(Integer, primary_key=True)
    company_id = Column(Integer, ForeignKey("companies.id"), nullable=False, index=True)
    profile_id = Column(Integer, nullable=True)
    data_category = Column(String(32), nullable=False, server_default="poultry_production")
    direction = Column(String(16), nullable=False, server_default="inbound")
    name = Column(String(120), nullable=False)
    vendor = Column(String(120), nullable=False)
    interval_minutes = Column(Integer, nullable=False)
    actor_id = Column(Integer, nullable=False)
    created_at = Column(DateTime, server_default=func.now(), nullable=False)
    status = Column(String(20), nullable=False, server_default="draft")
    endpoint_host = Column(String(253), nullable=True)
    auth_type = Column(String(20), nullable=True)
    encrypted_config = Column(Text, nullable=True)
    api_mapping = Column(JSON, nullable=True)
    config_actor_id = Column(Integer, nullable=True)
    config_updated_at = Column(DateTime(timezone=True), nullable=True)
    __table_args__ = (
        ForeignKeyConstraint(["company_id", "profile_id"], ["integration_profiles.company_id", "integration_profiles.id"], name="fk_api_connection_tenant_profile"),
        UniqueConstraint("company_id", "name", name="uq_api_connection_tenant_name"),
        CheckConstraint("data_category IN ('poultry_production','environmental','erp_procurement','inventory','financial','documents','other')", name="ck_api_connection_category"),
        CheckConstraint("direction IN ('inbound','outbound','bidirectional')", name="ck_api_connection_direction"),
        CheckConstraint("(data_category = 'poultry_production' AND direction = 'inbound' AND profile_id IS NOT NULL AND (auth_type IS NULL OR auth_type <> 'oauth_client')) OR (NOT (data_category = 'poultry_production' AND direction = 'inbound') AND profile_id IS NULL AND (encrypted_config IS NULL OR (data_category = 'erp_procurement' AND lower(vendor) = 'microsoft dynamics 365 business central' AND auth_type IS NOT NULL AND auth_type = 'oauth_client' AND api_mapping IS NULL)))", name="ck_api_connection_supported_path"),
        CheckConstraint("status = 'draft'", name="ck_api_connection_draft_only"),
        CheckConstraint("interval_minutes IN (15,30,60,360,1440)", name="ck_api_connection_interval"),
    )
