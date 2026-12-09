import pytest
from app.integrations.api_mapping import DraftMapping, validate_mapping

BASE=dict(config_revision='2026-12-09T00:00:00+00:00',record_path='$.records[*]',date_path='$.records[*].date',date_format='%Y-%m-%d',shed_path='$.records[*].shed',shed_map={'H1':1},metrics={'feed_kg':{'path':'$.records[*].measurements.feed','unit':'g'}})

def test_valid(): validate_mapping(DraftMapping(**BASE),{1})

@pytest.mark.parametrize('override',[
 {'record_path':'$.records[*].nested[*]'}, {'date_path':'$.outside.date'}, {'shed_path':'$.records[*].password'}, {'shed_map':{'H1':2}}, {'shed_map':{}}, {'metrics':{}}, {'metrics':{'feed_kg':{'path':'$.records[*].feed','unit':'lbs'}}}, {'metrics':{'silo_stock_kg':{'path':'$.records[*].feed','unit':'kg'}}}, {'metrics':{'feed_kg':{'path':'$.records[*].nested[*].feed','unit':'kg'}}}, {'date_path':'$.records[*].shed'}, {'date_format':'%Y'}, {'metrics':{'feed_kg':{'path':'$.records[*].date','unit':'kg'}}},
])
def test_reject(override):
    with pytest.raises(ValueError): validate_mapping(DraftMapping(**{**BASE,**override}),{1})
