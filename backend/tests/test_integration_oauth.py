import json
from types import SimpleNamespace
from unittest.mock import MagicMock, patch
import pytest
from cryptography.fernet import Fernet
from pydantic import ValidationError
from app.integrations.secure_config import SecureConfig, seal, unseal, ConfigError
from app.integrations.oauth_test import _token_test
from app.integrations.live_test import auth_headers, ProbeError
from app.integrations.router import bc_auth_path, require_poultry_path, BC_VENDOR
from fastapi import HTTPException

GUID='12345678-1234-1234-1234-123456789abc'
ENDPOINT=f'https://login.microsoftonline.com/{GUID}/oauth2/v2.0/token'

@pytest.fixture
def cfg(monkeypatch):
    monkeypatch.setenv('OVICORE_INTEGRATION_ALLOWED_HOSTS','login.microsoftonline.com')
    monkeypatch.setenv('OVICORE_INTEGRATION_ENCRYPTION_KEY',Fernet.generate_key().decode())
    return SecureConfig(endpoint=ENDPOINT,auth_type='oauth_client',client_id=GUID,secret='dummy-secret')

def test_encrypted_scope(cfg):
    host,token=seal(cfg,1,2)
    assert host=='login.microsoftonline.com' and 'dummy-secret' not in token
    assert unseal(token,1,2)==cfg
    with pytest.raises(ConfigError): unseal(token,2,2)
    with pytest.raises(ConfigError): unseal(token,1,3)
    with pytest.raises(ProbeError): auth_headers(cfg)

@pytest.mark.parametrize('changes',[{'endpoint':'https://evil.example/token'},{'endpoint':'https://login.microsoftonline.com/common/oauth2/v2.0/token'},{'client_id':'wrong'},{'username':'wrong'},{'secret':None},{'auth_type':'bearer'}])
def test_reject_unsafe_fields(changes):
    with pytest.raises(ValidationError): SecureConfig(**dict({'endpoint':ENDPOINT,'auth_type':'oauth_client','client_id':GUID,'secret':'dummy-secret'},**changes))

@pytest.mark.parametrize('status,payload,ok',[(200,{'access_token':'never-display-this','token_type':'Bearer','expires_in':3600},True),(401,{'error_description':'never-display-this'},False),(302,{},False),(200,{'access_token':'never-display-this'},False)])
def test_token_diagnostic(cfg,status,payload,ok):
    conn=MagicMock(); response=conn.getresponse.return_value
    response.status=status
    response.getheader.side_effect=lambda key,default='': 'application/json' if key=='Content-Type' else default
    response.read1.side_effect=[json.dumps(payload).encode(),b'']
    with patch('app.integrations.oauth_test.public_addresses',return_value=['8.8.8.8']),patch('app.integrations.oauth_test.PinnedHTTPS',return_value=conn):
        result=_token_test(cfg)
    assert result['ok'] is ok and result['http_status']==status
    assert 'never-display-this' not in str(result) and 'dummy-secret' not in str(result)
    assert conn.request.call_args.args[0]=='POST'
    assert b'grant_type=client_credentials' in conn.request.call_args.kwargs['body']
    conn.close.assert_called_once()

def test_bc_still_not_poultry():
    c=SimpleNamespace(vendor=BC_VENDOR,data_category='erp_procurement',direction='bidirectional')
    assert bc_auth_path(c)
    with pytest.raises(HTTPException): require_poultry_path(c)
