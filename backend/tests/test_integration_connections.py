import pytest
from pydantic import ValidationError
from sqlalchemy import create_engine, MetaData, Table, Column, Integer, event
from sqlalchemy.exc import IntegrityError
from app.integrations.connections import APIConnection
from types import SimpleNamespace
from fastapi import HTTPException

def test_reject_extra_credentials_and_invalid_interval():
    from app.integrations.router import ConnectionIn
    for extra in ({"token":"secret"},{"interval_minutes":1},{"company_id":2},{"status":"enabled"}):
        with pytest.raises(ValidationError):
            ConnectionIn(name="test",vendor="test",profile_id=1,**extra)

def test_non_global_admin_denied():
    from app.integrations.router import list_connections
    user=SimpleNamespace(is_global_admin=False)
    with pytest.raises(HTTPException) as e:
        list_connections(1,user,None)
    assert e.value.status_code==403

def test_database_tenant_constraint():
    engine=create_engine("sqlite://")
    @event.listens_for(engine,"connect")
    def fk_on(dbapi,record): dbapi.execute("PRAGMA foreign_keys=ON")
    m=MetaData()
    companies=Table("companies",m,Column("id",Integer,primary_key=True))
    profiles=Table("integration_profiles",m,Column("company_id",Integer,primary_key=True),Column("id",Integer,primary_key=True))
    table=APIConnection.__table__.to_metadata(m)
    m.create_all(engine)
    with engine.begin() as c:
        c.execute(companies.insert(),[{"id":1},{"id":2}]);c.execute(profiles.insert(),{"company_id":1,"id":9})
        values=dict(profile_id=9,name="test",vendor="test",interval_minutes=60,actor_id=1,status="draft")
        c.execute(table.insert(),dict(company_id=1,**values))
        with pytest.raises(IntegrityError): c.execute(table.insert(),dict(company_id=2,**values))
        with pytest.raises(IntegrityError): c.execute(table.insert(),dict(company_id=1,**{**values,"name":"active","status":"enabled"}))


def test_cross_company_profile_rejected():
    from app.integrations.router import ConnectionIn, create_connection
    from unittest.mock import MagicMock
    db=MagicMock()
    db.query.return_value.filter_by.return_value.first.side_effect=[object(),None]
    with pytest.raises(HTTPException) as e:
        create_connection(2,ConnectionIn(name="test",vendor="test",profile_id=9),SimpleNamespace(is_global_admin=True,id=1),db)
    assert e.value.status_code==404
    db.query.return_value.filter_by.assert_called_with(company_id=2,id=9)
    db.add.assert_not_called()
