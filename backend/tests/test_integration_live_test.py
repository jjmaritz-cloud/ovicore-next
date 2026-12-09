from unittest.mock import patch, MagicMock
import socket
import pytest
from app.integrations.live_test import public_addresses, ProbeError, auth_headers, shape, _probe, MAX_BODY
from app.integrations.secure_config import SecureConfig

@pytest.mark.parametrize('address',['127.0.0.1','10.0.0.1','169.254.169.254','192.168.0.1','100.64.0.1','224.0.0.1','0.0.0.0'])
def test_private_dns_blocked(address):
    with patch('socket.getaddrinfo',return_value=[(socket.AF_INET,socket.SOCK_STREAM,6,'',('8.8.8.8',443)),(socket.AF_INET,socket.SOCK_STREAM,6,'',(address,443))]):
        with pytest.raises(ProbeError): public_addresses('api.vendor.example')

def test_public_dns():
    with patch('socket.getaddrinfo',return_value=[(socket.AF_INET,socket.SOCK_STREAM,6,'',('8.8.8.8',443))]):
        assert public_addresses('api.vendor.example') == ['8.8.8.8']

def test_auth_and_shape():
    c=SecureConfig(endpoint='https://api.vendor.example/v1',auth_type='bearer',secret='dummy')
    assert auth_headers(c)['Authorization']=='Bearer dummy'
    assert shape([{'dummy':'secret'}])=={'root_type':'array','item_count':1,'first_object_field_count':1}

@pytest.mark.parametrize('status,ctype,body,ok',[(200,'application/json',b'[{"secret":"dummy"}]',True),(302,'application/json',b'{}',False),(401,'application/json',b'{}',False),(200,'text/html',b'<html>',False),(200,'application/json',b'bad',False),(200,'application/json',b'x'*(MAX_BODY+1),False)])
def test_probe(monkeypatch,status,ctype,body,ok):
    import io
    monkeypatch.setenv('OVICORE_INTEGRATION_ALLOWED_HOSTS','api.vendor.example')
    c=SecureConfig(endpoint='https://api.vendor.example/v1',auth_type='bearer',secret='dummy')
    with patch('app.integrations.live_test.public_addresses',return_value=['8.8.8.8']),patch('app.integrations.live_test.PinnedHTTPS') as cls:
        conn=cls.return_value; response=conn.getresponse.return_value
        response.status=status; response.getheader.side_effect=lambda key,default='':ctype if key=='Content-Type' else default
        response.read1.side_effect=io.BytesIO(body).read
        result=_probe(c)
        assert result['ok']==ok and result['http_status']==status
        assert 'dummy' not in str(result) and 'secret' not in str(result)
        cls.assert_called_once_with('api.vendor.example','8.8.8.8')
        conn.request.assert_called_once()
        conn.close.assert_called_once()
