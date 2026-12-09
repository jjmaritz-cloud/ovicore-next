import pytest
from app.integrations.api_mapping import DraftMapping
from app.integrations.api_preview import preview_mapping

M=DraftMapping(config_revision='2026-12-09T00:00:00+00:00',record_path='$.records[*]',date_path='$.records[*].date',date_format='%Y-%m-%d',shed_path='$.records[*].shed',shed_map={'H1':1},metrics={'feed_kg':{'path':'$.records[*].feed','unit':'g'},'mortality_birds':{'path':'$.records[*].dead','unit':'birds'}})
ROW={'date':'2026-12-09','shed':'H1','feed':2500,'dead':2}

def test_conversion():
    r=preview_mapping({'records':[ROW]},M,{1})
    assert r['ready'] and r['observations']==2 and r['sample'][0]['value']==2.5

@pytest.mark.parametrize('changes',[{'date':'bad'},{'date':'2026-2-1'},{'shed':'H2'},{'feed':None},{'feed':True},{'feed':-1},{'feed':'secret garbage'},{'dead':1.5},{'feed':float('inf')}])
def test_invalid(changes):
    r=preview_mapping({'records':[{**ROW,**changes}]},M,{1})
    assert not r['ready'] and r['observations']==0 and r['error_count']==1 and 'secret garbage' not in str(r)

def test_duplicate():
    r=preview_mapping({'records':[ROW,ROW]},M,{1})
    assert not r['ready'] and r['valid_rows']==1 and r['observations']==2

def test_collection():
    assert not preview_mapping({},M,{1})['ready']

def test_company():
    with pytest.raises(ValueError): preview_mapping({'records':[ROW]},M,{2})

def test_limits():
    r=preview_mapping({'records':[ROW]*5001},M,{1})
    assert not r['ready'] and r['observations']==0


def test_live_probe_preview(monkeypatch):
    import io,json
    from unittest.mock import patch
    from app.integrations.live_test import _probe
    from app.integrations.secure_config import SecureConfig
    monkeypatch.setenv('OVICORE_INTEGRATION_ALLOWED_HOSTS','api.vendor.example')
    config=SecureConfig(endpoint='https://api.vendor.example/v1',auth_type='none')
    with patch('app.integrations.live_test.public_addresses',return_value=['8.8.8.8']),patch('app.integrations.live_test.PinnedHTTPS') as cls:
        response=cls.return_value.getresponse.return_value
        response.status=200
        response.getheader.side_effect=lambda key,default='':'application/json' if key=='Content-Type' else default
        response.read1.side_effect=io.BytesIO(json.dumps({'records':[{**ROW,'unmapped':'never-return-me'}]}).encode()).read
        result=_probe(config,M,{1})
        assert result['ok'] and result['validation']['ready'] and result['validation']['observations']==2
        assert 'never-return-me' not in str(result)
