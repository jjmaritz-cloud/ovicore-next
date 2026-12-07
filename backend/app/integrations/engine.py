"""Bounded, vendor-neutral daily observation normalization. No live writes."""
import csv
import io
import math
import zipfile
from datetime import date, datetime
from openpyxl import load_workbook

MAX_BYTES = 5 * 1024 * 1024
MAX_ROWS = 5000
# canonical metric: accepted units and multiplier to canonical unit
METRICS = {
    'feed_kg': {'kg': 1, 't': 1000, 'g': .001},
    'water_litres': {'L': 1, 'm3': 1000, 'mL': .001},
    'bodyweight_kg': {'kg': 1, 'g': .001},
    'mortality_birds': {'birds': 1}, 'cull_birds': {'birds': 1},
    'egg_count': {'eggs': 1}, 'temperature_c': {'C': 1},
    'humidity_pct': {'%': 1}, 'co2_ppm': {'ppm': 1},
    'ammonia_ppm': {'ppm': 1}, 'lighting_hours': {'h': 1},
    'silo_stock_kg': {'kg': 1, 't': 1000},
}

def read_rows(filename, content):
    if not content or len(content) > MAX_BYTES:
        raise ValueError('File must be between 1 byte and 5 MB')
    if filename.lower().endswith('.csv'):
        stream = csv.reader(io.StringIO(content.decode('utf-8-sig'), newline=''))
        return collect(stream)
    if filename.lower().endswith('.xlsx'):
        with zipfile.ZipFile(io.BytesIO(content)) as z:
            if sum(i.file_size for i in z.infolist()) > 40 * 1024 * 1024:
                raise ValueError('Expanded workbook is too large')
        wb = load_workbook(io.BytesIO(content), read_only=True, data_only=True, keep_links=False)
        try:
            return collect(wb.worksheets[0].iter_rows(values_only=True))
        finally:
            wb.close()
    raise ValueError('Use CSV or XLSX')

def collect(stream):
    it = iter(stream)
    header = [str(v).strip() if v is not None else '' for v in next(it, [])]
    if not header or len(header) > 100 or any(not h or len(h)>160 for h in header) or len(set(header)) != len(header):
        raise ValueError('First row must contain 1–100 unique nonblank column names')
    rows = []
    for number, row in enumerate(it, 2):
        if number > MAX_ROWS + 1:
            raise ValueError('Maximum 5000 data rows per file')
        if not any(v is not None and str(v).strip() for v in row):
            continue
        if len(row) > len(header):
            raise ValueError(f'Row {number}: more values than headers')
        vals = [v.date().isoformat() if isinstance(v, datetime) and v.time() == datetime.min.time() else v.isoformat() if isinstance(v, (date, datetime)) else str(v) if v is not None else '' for v in row]
        if any(len(v)>2000 for v in vals):
            raise ValueError(f'Row {number}: cell too long')
        rows.append((number, dict(zip(header, vals))))
    return header, rows

def normalize_day(raw, fmt):
    return datetime.strptime(raw.strip(), fmt).date()

def normalize_value(metric, unit, raw):
    value = float(raw) * METRICS[metric][unit]
    if not math.isfinite(value) or abs(value)>1e12:
        raise ValueError('nonfinite or out-of-range measurement')
    if metric != 'temperature_c' and value < 0:
        raise ValueError('negative measurement')
    if metric in {'mortality_birds','cull_birds','egg_count'} and not value.is_integer():
        raise ValueError('bird/egg counts must be integers')
    if metric == 'humidity_pct' and value > 100 or metric == 'lighting_hours' and value > 24:
        raise ValueError('measurement outside valid range')
    return value
