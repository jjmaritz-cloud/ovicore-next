"""Connection-scoped draft API mappings; never execute a mapping or import records."""
import re
from pydantic import BaseModel, ConfigDict, Field
from .engine import METRICS
from .field_discovery import SENSITIVE

PATH = re.compile(r'\$(?:\.[A-Za-z_][A-Za-z0-9_-]{0,63}|\[\*\]){0,8}\Z')

class MetricPath(BaseModel):
    model_config = ConfigDict(extra='forbid')
    path: str = Field(max_length=512)
    unit: str = Field(max_length=20)

class DraftMapping(BaseModel):
    model_config = ConfigDict(extra='forbid')
    config_revision: str = Field(min_length=1,max_length=80)
    record_path: str = Field(max_length=512)
    date_path: str = Field(max_length=512)
    date_format: str = Field(max_length=20)
    shed_path: str = Field(max_length=512)
    shed_map: dict[str,int] = Field(max_length=1000)
    metrics: dict[str,MetricPath] = Field(max_length=12)


def validate_mapping(m, valid_sheds):
    def safe(p):
        return bool(PATH.fullmatch(p)) and not SENSITIVE.search(p)
    # One record collection, nested objects supported, no nested repeated arrays.
    root = m.record_path
    if not safe(root) or root.count('[*]') > 1 or ('[*]' in root and not root.endswith('[*]')):
        raise ValueError('Select a supported record collection')
    def leaf(p):
        return safe(p) and p.startswith(root + '.') and '[*]' not in p[len(root):]
    if not leaf(m.date_path) or not leaf(m.shed_path) or m.date_path == m.shed_path:
        raise ValueError('Select distinct date and shed fields within the record collection')
    if m.date_format not in {'%Y-%m-%d','%d/%m/%Y','%d-%m-%Y'}:
        raise ValueError('Unsupported date format')
    if not m.shed_map or any(not k or k != k.strip() or len(k)>160 or v not in valid_sheds for k,v in m.shed_map.items()):
        raise ValueError('Provide exact external shed codes and valid company sheds')
    if not m.metrics or any(k == 'silo_stock_kg' or k not in METRICS or v.unit not in METRICS[k] or not leaf(v.path) for k,v in m.metrics.items()):
        raise ValueError('Provide valid metric fields and units within the record collection')
    paths=[m.date_path,m.shed_path]+[v.path for v in m.metrics.values()]
    if len(set(paths)) != len(paths):
        raise ValueError('Each destination must use a distinct source field')
