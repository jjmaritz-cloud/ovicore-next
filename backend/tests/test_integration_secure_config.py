import pytest
from cryptography.fernet import Fernet
from pydantic import ValidationError
from app.integrations.secure_config import SecureConfig, ConfigError, ConfigUnavailable, seal, unseal, validated_host

@pytest.fixture(autouse=True)
def settings(monkeypatch):
    monkeypatch.setenv('OVICORE_INTEGRATION_ALLOWED_HOSTS','api.vendor.example')
    monkeypatch.setenv('OVICORE_INTEGRATION_ENCRYPTION_KEY',Fernet.generate_key().decode())

@pytest.mark.parametrize('auth,extra',[('none',{}),('bearer',{'secret':'secret-token'}),('api_key',{'secret':'secret-token','api_key_header':'X-API-Key'}),('basic',{'secret':'secret-token','username':'user'})])
def test_roundtrip_and_context(auth,extra):
    cfg=SecureConfig(endpoint='https://api.vendor.example/v1',auth_type=auth,**extra)
    host,token=seal(cfg,1,2)
    assert host=='api.vendor.example'
    assert 'secret-token' not in token and 'https://' not in token
    restored=unseal(token,1,2)
    assert restored==cfg
    for company,connection in [(2,2),(1,3)]:
        with pytest.raises(ConfigError): unseal(token,company,connection)
    with pytest.raises(ConfigError): unseal(token[:-4]+'abcd',1,2)

@pytest.mark.parametrize('endpoint',['http://api.vendor.example','https://127.0.0.1','https://[::1]','https://localhost','https://api.vendor.example.evil.example','https://api.vendor.example@evil.example','https://api.vendor.example:8443','https://api.vendor.example/a?secret=x','https://api.vendor.example/a#b','https://api.vendor.example/a/../b','https://api.vendor.example/%2f','https://api.vendor.example\\evil','https://api.vendor.example\n/a','https://unapproved.example'])
def test_reject_endpoint(endpoint):
    with pytest.raises(ConfigError): validated_host(endpoint)

@pytest.mark.parametrize('auth,extra',[('none',{'secret':'oops'}),('bearer',{}),('bearer',{'secret':'bad\r\nheader'}),('api_key',{'secret':'abc','api_key_header':'Host'}),('basic',{'secret':'abc','username':'x:y'}),('bearer',{'secret':'abc','username':'u'}),('bearer',{'secret':'abc','company_id':99})])
def test_invalid_auth(auth,extra):
    with pytest.raises(ValidationError): SecureConfig(endpoint='https://api.vendor.example',auth_type=auth,**extra)

def test_key_required_and_rotation(monkeypatch):
    c=SecureConfig(endpoint='https://api.vendor.example',auth_type='none')
    _,token=seal(c,1,2)
    monkeypatch.delenv('OVICORE_INTEGRATION_ENCRYPTION_KEY')
    with pytest.raises(ConfigUnavailable): seal(c,1,2)
    monkeypatch.setenv('OVICORE_INTEGRATION_ENCRYPTION_KEY',Fernet.generate_key().decode())
    with pytest.raises(ConfigError): unseal(token,1,2)

def test_allowlist_required_and_rechecked(monkeypatch):
    c=SecureConfig(endpoint='https://api.vendor.example',auth_type='none')
    _,token=seal(c,1,2)
    monkeypatch.setenv('OVICORE_INTEGRATION_ALLOWED_HOSTS','other.example')
    with pytest.raises(ConfigError): unseal(token,1,2)
    monkeypatch.delenv('OVICORE_INTEGRATION_ALLOWED_HOSTS')
    with pytest.raises(ConfigUnavailable): seal(c,1,2)


def test_additive_migration_preserves_draft():
    import importlib.util
    from pathlib import Path
    import sqlalchemy as sa
    from alembic.migration import MigrationContext
    from alembic.operations import Operations
    path = Path(__file__).resolve().parents[1] / 'migrations/versions/b05c3e720a04_secure_integration_config.py'
    spec = importlib.util.spec_from_file_location('secure_config_migration',path)
    m=importlib.util.module_from_spec(spec); spec.loader.exec_module(m)
    engine=sa.create_engine('sqlite://')
    with engine.begin() as conn:
        conn.exec_driver_sql("CREATE TABLE integration_api_connections (id INTEGER PRIMARY KEY, status TEXT NOT NULL CHECK(status='draft'))")
        conn.exec_driver_sql("INSERT INTO integration_api_connections VALUES (1,'draft')")
        with Operations.context(MigrationContext.configure(conn)):
            m.upgrade()
        row=conn.execute(sa.text('SELECT * FROM integration_api_connections')).mappings().one()
        assert row['id']==1 and row['status']=='draft' and row['encrypted_config'] is None
        with pytest.raises(sa.exc.IntegrityError):
            conn.execute(sa.text("UPDATE integration_api_connections SET status='enabled'"))
