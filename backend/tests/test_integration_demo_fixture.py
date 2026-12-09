"""Exercise the exact simulator fixture with the existing read-only preview engine."""
import json
from pathlib import Path
import pytest
from app.integrations.api_mapping import DraftMapping
from app.integrations.api_preview import preview_mapping
from app.integrations.field_discovery import discover_fields

FIXTURE = Path(__file__).resolve().parents[2] / 'frontend/src/app/integration-demo/poultry/fixtures.json'
DATA = json.loads(FIXTURE.read_text(encoding='utf-8'))
FIELDS = {'feed_kg':('feed_t','t'), 'water_litres':('water_ml','mL'), 'bodyweight_kg':('weight_g','g'), 'mortality_birds':('dead','birds'), 'cull_birds':('culls','birds'), 'egg_count':('eggs','eggs'), 'temperature_c':('temp_c','C'), 'humidity_pct':('humidity','%'), 'co2_ppm':('co2','ppm'), 'ammonia_ppm':('ammonia','ppm'), 'lighting_hours':('light_h','h')}
M = DraftMapping(config_revision='2026-12-09T00:00:00+00:00',record_path='$.records[*]',date_path='$.records[*].date',date_format='%Y-%m-%d',shed_path='$.records[*].shed',shed_map={'HOUSE-1':3},metrics={k:{'path':'$.records[*].'+v[0],'unit':v[1]} for k,v in FIELDS.items()})

def test_demo_discovery():
    result = discover_fields(DATA['valid'])
    paths = {f['path'] for f in result['fields']}
    assert {'$.records[*]', M.date_path, M.shed_path, *(m.path for m in M.metrics.values())} <= paths
    assert not result['sample_limited']

def test_demo_valid_preview():
    r = preview_mapping(DATA['valid'],M,{3})
    assert r['ready'] and (r['rows'],r['valid_rows'],r['observations'],r['error_count']) == (2,2,22,0)
    sample = {s['metric']:s['value'] for s in r['sample'] if s['date']=='2026-12-08'}
    assert sample['feed_kg']==2450 and sample['water_litres']==4820 and sample['bodyweight_kg']==pytest.approx(1.85)
    assert sample['mortality_birds']==12

def test_demo_mixed_preview():
    r = preview_mapping(DATA['mixed'],M,{3})
    assert not r['ready'] and (r['rows'],r['valid_rows'],r['observations'],r['error_count']) == (7,2,22,5)
    assert [e['row'] for e in r['errors']]==[3,4,5,6,7]
    for error, expected in zip(r['errors'], ['Duplicate','Unmapped','production date','mortality_birds','bodyweight_kg']):
        assert expected in error['reason']

def test_demo_company_shed_validation():
    with pytest.raises(ValueError): preview_mapping(DATA['valid'],M,{4})
