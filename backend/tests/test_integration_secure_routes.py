"""Route tests; require the project's real authentication dependencies installed."""
from types import SimpleNamespace
from unittest.mock import MagicMock
import pytest
from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient
from cryptography.fernet import Fernet
from app.integrations.router import router, configure_connection, list_connections, scoped_connection, get_current_user, get_db
from app.integrations.secure_config import SecureConfig, unseal

@pytest.fixture
def setup(monkeypatch):
    monkeypatch.setenv('OVICORE_INTEGRATION_ALLOWED_HOSTS','api.vendor.example')
    monkeypatch.setenv('OVICORE_INTEGRATION_ENCRYPTION_KEY',Fernet.generate_key().decode())
    db=MagicMock()
    c=SimpleNamespace(id=5,company_id=1,name='demo',vendor='demo',profile_id=2,interval_minutes=60,status='draft',endpoint_host=None,auth_type=None,encrypted_config=None,config_actor_id=None,config_updated_at=None)
    db.query.return_value.filter_by.return_value.first.return_value=object()
    db.query.return_value.filter_by.return_value.with_for_update.return_value.first.return_value=c
    db.query.return_value.filter_by.return_value.order_by.return_value.all.return_value=[c]
    app=FastAPI(); app.include_router(router)
    app.dependency_overrides[get_db]=lambda:db
    app.dependency_overrides[get_current_user]=lambda:SimpleNamespace(id=7,is_global_admin=True)
    return TestClient(app),db,c,app

URL='/api/admin/integrations/1/connections/5/configuration'
HEADERS={'X-OviCore-Integration':'1'}
PAYLOAD={'endpoint':'https://api.vendor.example/v1','auth_type':'bearer','secret':'not-for-browser'}

def test_save_list_clear_and_no_secret(setup):
    client,db,c,_=setup
    r=client.put(URL,json=PAYLOAD,headers=HEADERS)
    assert r.status_code==200 and r.json()['configured'] and r.json()['status']=='draft'
    assert 'not-for-browser' not in r.text and c.encrypted_config not in r.text
    assert unseal(c.encrypted_config,1,5).secret.get_secret_value()=='not-for-browser'
    db.query.return_value.filter_by.return_value.with_for_update.return_value.first.assert_called()
    assert 'not-for-browser' not in client.get('/api/admin/integrations/1/connections').text
    r=client.delete(URL,headers=HEADERS)
    assert r.status_code==200 and not r.json()['configured'] and c.encrypted_config is None
    assert c.config_actor_id==7

def test_cross_company_and_non_admin(setup):
    client,db,c,app=setup
    db.query.return_value.filter_by.return_value.with_for_update.return_value.first.return_value=None
    r=client.put(URL.replace('/1/connections','/2/connections'),json=PAYLOAD,headers=HEADERS)
    assert r.status_code==404
    db.query.return_value.filter_by.assert_called_with(company_id=2,id=5)
    app.dependency_overrides[get_current_user]=lambda:SimpleNamespace(id=7,is_global_admin=False)
    assert client.put(URL,json=PAYLOAD,headers=HEADERS).status_code==403
    assert c.encrypted_config is None
    db.commit.assert_not_called()

def test_malformed_missing_header_and_no_echo(setup):
    client,db,c,_=setup
    assert client.put(URL,json=PAYLOAD).status_code==415
    r=client.put(URL,json={**PAYLOAD,'secret':{'private':'not-for-browser'}},headers=HEADERS)
    assert r.status_code==400 and 'not-for-browser' not in r.text
    assert client.put(URL,content=b'x'*17000,headers={**HEADERS,'Content-Type':'application/json'}).status_code==413
    assert client.delete(URL).status_code==400
    db.commit.assert_not_called()


def test_manual_probe_permissions_and_no_writes(setup,monkeypatch):
    from unittest.mock import patch
    client,db,c,app=setup
    test_url=URL.replace('/configuration','/test')
    monkeypatch.delenv('OVICORE_INTEGRATION_LIVE_TEST_ENABLED',raising=False)
    assert client.post(test_url,headers=HEADERS).status_code==503
    monkeypatch.setenv('OVICORE_INTEGRATION_LIVE_TEST_ENABLED','1')
    assert client.post(test_url).status_code==400
    db.query.return_value.filter_by.return_value.first.return_value=None
    # Company query also uses first; use side effects to differentiate.
    db.query.return_value.filter_by.return_value.first.side_effect=[object(),None]
    assert client.post(test_url.replace('/1/connections','/2/connections'),headers=HEADERS).status_code==404
    db.query.return_value.filter_by.return_value.first.side_effect=None
    db.query.return_value.filter_by.return_value.first.return_value=c
    assert client.post(test_url,headers=HEADERS).status_code==409
    assert client.put(URL,json=PAYLOAD,headers=HEADERS).status_code==200
    db.commit.reset_mock()
    with patch('app.integrations.live_test.run_probe',return_value={'ok':True,'http_status':200}) as probe:
        assert client.post(test_url,headers=HEADERS).status_code==200
        probe.assert_called_once()
        db.commit.assert_called_once()
        audit=db.add.call_args.args[0]
        assert audit.company_id==1 and audit.connection_id==5 and audit.actor_id==7
        assert audit.direction=='inbound' and audit.status=='success'
        app.dependency_overrides[get_current_user]=lambda:SimpleNamespace(id=7,is_global_admin=False)
        assert client.post(test_url,headers=HEADERS).status_code==403
        assert probe.call_count==1


def test_api_draft_mapping_scoped_and_cleared(setup,monkeypatch):
    client,db,c,app=setup
    assert client.put(URL,json=PAYLOAD,headers=HEADERS).status_code==200
    monkeypatch.setattr('app.integrations.router.company_sheds',lambda db,company_id:[SimpleNamespace(id=1)])
    url=URL.replace('/configuration','/mapping')
    data=dict(config_revision=c.config_updated_at.isoformat(),record_path='$[*]',date_path='$[*].date',date_format='%Y-%m-%d',shed_path='$[*].shed',shed_map={'A':1},metrics={'feed_kg':{'path':'$[*].feed','unit':'kg'}})
    assert client.put(url,json=data).status_code==415
    assert client.put(url,json={**data,'config_revision':'2000-01-01T00:00:00+00:00'},headers=HEADERS).status_code==409
    assert client.put(url,json={**data,'shed_map':{'A':2}},headers=HEADERS).status_code==400
    assert client.put(url,json=data,headers=HEADERS).status_code==200
    assert c.api_mapping['saved_by']==7 and c.status=='draft'
    db.query.return_value.filter_by.return_value.first.return_value=c
    assert client.get(url).json()['mapping']['record_path']=='$[*]'
    db.query.return_value.filter_by.return_value.with_for_update.return_value.first.return_value=None
    assert client.put(url.replace('/1/connections','/2/connections'),json=data,headers=HEADERS).status_code==404
    db.query.return_value.filter_by.return_value.with_for_update.return_value.first.return_value=c
    app.dependency_overrides[get_current_user]=lambda:SimpleNamespace(id=7,is_global_admin=False)
    assert client.put(url,json=data,headers=HEADERS).status_code==403
    assert client.get(url).status_code==403
    app.dependency_overrides[get_current_user]=lambda:SimpleNamespace(id=7,is_global_admin=True)
    assert client.delete(URL,headers=HEADERS).status_code==200 and c.api_mapping is None


def test_mapping_preview_permissions_and_no_writes(setup,monkeypatch):
    from unittest.mock import patch
    client,db,c,app=setup
    preview=URL.replace('/configuration','/preview')
    monkeypatch.delenv('OVICORE_INTEGRATION_LIVE_TEST_ENABLED',raising=False)
    assert client.post(preview,headers=HEADERS).status_code==503
    monkeypatch.setenv('OVICORE_INTEGRATION_LIVE_TEST_ENABLED','1')
    assert client.post(preview).status_code==400
    first=db.query.return_value.filter_by.return_value.first
    first.side_effect=[object(),None]
    assert client.post(preview.replace('/1/connections','/2/connections'),headers=HEADERS).status_code==404
    first.side_effect=None
    first.return_value=c
    assert client.post(preview,headers=HEADERS).status_code==409
    assert client.put(URL,json=PAYLOAD,headers=HEADERS).status_code==200
    monkeypatch.setattr('app.integrations.router.company_sheds',lambda db,company_id:[SimpleNamespace(id=1)])
    data=dict(config_revision=c.config_updated_at.isoformat(),record_path='$[*]',date_path='$[*].date',date_format='%Y-%m-%d',shed_path='$[*].shed',shed_map={'A':1},metrics={'feed_kg':{'path':'$[*].feed','unit':'kg'}})
    assert client.put(URL.replace('/configuration','/mapping'),json=data,headers=HEADERS).status_code==200
    db.commit.reset_mock()
    with patch('app.integrations.live_test.run_probe',return_value={'ok':True,'validation':{'ready':True}}) as probe:
        result=client.post(preview,headers=HEADERS)
        assert result.status_code==200 and result.headers['cache-control']=='no-store'
        probe.assert_called_once()
        db.commit.assert_called_once()
        audit=db.add.call_args.args[0]
        assert audit.company_id==1 and audit.connection_id==5 and audit.actor_id==7
        assert audit.direction=='inbound' and audit.status=='success'
        app.dependency_overrides[get_current_user]=lambda:SimpleNamespace(id=7,is_global_admin=False)
        assert client.post(preview,headers=HEADERS).status_code==403
        assert probe.call_count==1
