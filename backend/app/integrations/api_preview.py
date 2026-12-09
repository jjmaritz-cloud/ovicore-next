"""Bounded, read-only normalization of a saved API mapping. No operational writes."""
from .api_mapping import validate_mapping
from .engine import normalize_day, normalize_value

MAX_RECORDS = 5000
MAX_SAMPLE = 25
MAX_ERRORS = 100


def lookup(obj, suffix):
    for name in suffix.lstrip('.').split('.') if suffix else []:
        if not isinstance(obj, dict) or name not in obj:
            return None
        obj = obj[name]
    return obj


def preview_mapping(data, mapping, valid_sheds):
    validate_mapping(mapping, valid_sheds)
    root = mapping.record_path
    array = root.endswith('[*]')
    collection = lookup(data, root[1:-3] if array else root[1:])
    records = collection if array else [collection]
    if not isinstance(records, list) or not records or len(records) > MAX_RECORDS:
        return {'rows':0, 'valid_rows':0, 'observations':0, 'error_count':1, 'errors':[{'row':0,'reason':'Missing, empty or oversized record collection'}], 'sample':[], 'ready':False}
    errors = []
    error_count = 0
    valid_rows = 0
    seen = set()
    sample = []
    observations = 0
    def read(row, path):
        return lookup(row, path[len(root):])
    for index, row in enumerate(records, 1):
        try:
            if not isinstance(row, dict):
                raise ValueError('Record is not an object')
            raw_date = read(row, mapping.date_path)
            if not isinstance(raw_date, str) or len(raw_date) > 32:
                raise ValueError('Missing or invalid production date')
            try:
                day = normalize_day(raw_date, mapping.date_format)
                if day.strftime(mapping.date_format) != raw_date:
                    raise ValueError()
            except ValueError:
                raise ValueError('Missing or invalid production date') from None
            raw_shed = read(row, mapping.shed_path)
            if type(raw_shed) not in (str, int) or len(str(raw_shed)) > 160:
                raise ValueError('Missing or invalid external shed identifier')
            shed = mapping.shed_map.get(str(raw_shed))
            if shed not in valid_sheds:
                raise ValueError('Unmapped or unavailable company shed')
            pending = []
            for metric, spec in mapping.metrics.items():
                raw = read(row, spec.path)
                if type(raw) not in (str, int, float) or len(str(raw)) > 100:
                    raise ValueError(f'{metric}: missing or invalid measurement')
                try:
                    value = normalize_value(metric, spec.unit, raw)
                except (ValueError, OverflowError, TypeError):
                    raise ValueError(f'{metric}: invalid or out-of-range measurement') from None
                key = (shed, day, metric)
                if key in seen:
                    raise ValueError('Duplicate shed/date/metric in response')
                pending.append((key, value))
            # Atomic per row: invalid rows contribute no observations.
            valid_rows += 1
            for key, value in pending:
                seen.add(key)
                observations += 1
                if len(sample) < MAX_SAMPLE:
                    sample.append({'shed_id':key[0], 'date':str(key[1]), 'metric':key[2], 'value':value})
        except (ValueError, OverflowError) as exc:
            error_count += 1
            if len(errors) < MAX_ERRORS:
                errors.append({'row':index, 'reason':str(exc)})
    return {'rows':len(records), 'valid_rows':valid_rows, 'observations':observations, 'error_count':error_count, 'errors':errors, 'sample':sample, 'ready':error_count==0 and observations>0}
