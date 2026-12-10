"""Company-scoped diagnostic audit metadata; never store vendor payloads or credentials."""
from sqlalchemy import Column, Integer, String, DateTime, ForeignKey, Index, func
from app.db import Base

class APIActivity(Base):
    __tablename__ = 'integration_api_activity'
    id = Column(Integer, primary_key=True)
    company_id = Column(Integer, ForeignKey('companies.id'), nullable=False)
    connection_id = Column(Integer, nullable=False)  # historical reference, not a live relationship
    actor_id = Column(Integer, nullable=False)
    activity = Column(String(32), nullable=False)
    direction = Column(String(16), nullable=False)
    status = Column(String(24), nullable=False)
    http_status = Column(Integer)
    elapsed_ms = Column(Integer)
    error_code = Column(String(40))
    correlation_id = Column(String(36), nullable=False)
    created_at = Column(DateTime(timezone=True), nullable=False, server_default=func.now())
    __table_args__ = (Index('ix_integration_activity_company_id', 'company_id', 'id'),)


def record_activity(db, company_id, connection_id, actor_id, activity, correlation_id, result=None, failure=None, elapsed_ms=None):
    result = result or {}
    validation = result.get('validation') or {}
    if failure:
        status, code = 'failed', failure
    elif not result.get('ok'):
        status, code = 'failed', 'endpoint_response_failed'
    elif activity == 'mapping_preview' and not validation.get('ready'):
        status, code = 'validation_failed', 'mapping_validation_failed'
    else:
        status, code = 'success', None
    # Only fixed codes and bounded numeric metadata; no URLs, headers, raw errors or response bodies.
    http = result.get('http_status')
    duration = result.get('elapsed_ms', elapsed_ms)
    row = APIActivity(company_id=company_id, connection_id=connection_id, actor_id=actor_id,
                      activity=activity, direction='inbound', status=status,
                      http_status=http if type(http) is int and 100 <= http <= 599 else None,
                      elapsed_ms=duration if type(duration) is int and 0 <= duration <= 2147483647 else None,
                      error_code=code, correlation_id=correlation_id)
    db.add(row)
    db.commit()


def activity_view(row):
    return {k:getattr(row,k) for k in ('id','connection_id','actor_id','activity','direction','status','http_status','elapsed_ms','error_code','correlation_id','created_at')}
