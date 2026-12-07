import pytest
from io import BytesIO
from datetime import datetime
from openpyxl import Workbook
from app.integrations.engine import read_rows, normalize_value, normalize_day

def test_csv():
    h,r=read_rows('file.csv',b'Date,House,Feed\n2026-12-01,A,1.5\n')
    assert h==['Date','House','Feed']
    assert normalize_value('feed_kg','t',r[0][1]['Feed'])==1500
    assert normalize_day(r[0][1]['Date'],'%Y-%m-%d').day==1

def test_excel():
    wb=Workbook();wb.active.append(['Date','House','Water']);wb.active.append([datetime(2026,12,1),'A',2]);f=BytesIO();wb.save(f)
    _,r=read_rows('x.xlsx',f.getvalue());assert r[0][1]['Date']=='2026-12-01'
    assert normalize_value('water_litres','m3',r[0][1]['Water'])==2000

@pytest.mark.parametrize('metric,unit,value',[('feed_kg','kg','nan'),('feed_kg','kg','-1'),('mortality_birds','birds','1.5'),('humidity_pct','%','101'),('lighting_hours','h','25')])
def test_invalid(metric,unit,value):
    with pytest.raises(ValueError): normalize_value(metric,unit,value)

def test_duplicate_headers():
    with pytest.raises(ValueError): read_rows('x.csv',b'A,A\n1,2')
