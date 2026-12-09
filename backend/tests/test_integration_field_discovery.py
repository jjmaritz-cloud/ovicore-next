from app.integrations.field_discovery import discover_fields, MAX_FIELDS
from app.integrations.secure_config import SecureConfig, validated_host, ConfigError
import pytest


def test_nested_mixed_types_and_no_values():
    result = discover_fields({'records': [{'shed': 'PRIVATE_VALUE', 'metrics': {'feed': 5}}, {'metrics': {'feed': None}, 'active': True}]})
    fields = {f['path']: f['types'] for f in result['fields']}
    assert fields['$.records[*].metrics.feed'] == ['integer', 'null']
    assert fields['$.records[*].active'] == ['boolean']
    assert 'PRIVATE_VALUE' not in str(result)


def test_limits_and_omissions():
    result = discover_fields([{'password': 'hidden', 'odd.key': 1, **{f'field{i}': i for i in range(200)}}] * 30)
    assert len(result['fields']) <= MAX_FIELDS
    assert result['sample_limited'] and result['omitted_keys'] > 0
    assert 'password' not in str(result) and 'hidden' not in str(result)


def test_depth_limit():
    data = 'value'
    for _ in range(30): data = {'nested': data}
    assert discover_fields(data)['sample_limited']


def test_empty_array_and_scalar():
    assert discover_fields([])['fields'] == []
    assert discover_fields(42)['fields'] == []


def test_trim_outer_spaces(monkeypatch):
    monkeypatch.setenv('OVICORE_INTEGRATION_ALLOWED_HOSTS', 'api.vendor.example')
    config = SecureConfig(endpoint=' https://api.vendor.example/v1 ', auth_type='none')
    assert config.endpoint == 'https://api.vendor.example/v1'
    assert validated_host(config.endpoint) == 'api.vendor.example'


@pytest.mark.parametrize('endpoint', ['https://api.vendor.example/a b', '\thttps://api.vendor.example', 'https://api.vendor.example\n', 'https://api.vendor.example/a?b=c'])
def test_trim_does_not_bypass_security(monkeypatch, endpoint):
    monkeypatch.setenv('OVICORE_INTEGRATION_ALLOWED_HOSTS', 'api.vendor.example')
    config = SecureConfig(endpoint=endpoint, auth_type='none')
    with pytest.raises(ConfigError): validated_host(config.endpoint)
