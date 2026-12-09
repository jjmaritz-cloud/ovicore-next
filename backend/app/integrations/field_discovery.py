"""Bounded, sample-based JSON schema discovery. No scalar values are returned."""
import re

MAX_FIELDS = 100
MAX_DEPTH = 8
MAX_ARRAY_SAMPLE = 25
MAX_NODES = 2500
# Only conventional identifier keys. Dynamic IDs and unusual keys are omitted.
KEY = re.compile(r'[A-Za-z_][A-Za-z0-9_-]{0,63}\Z')
SENSITIVE = re.compile(r'password|secret|token|credential|authorization|api[_-]?key|cookie', re.I)


def discover_fields(data):
    fields = {}
    visited = 0
    truncated = False
    omitted = 0

    def walk(value, path, depth):
        nonlocal visited, truncated, omitted
        if visited >= MAX_NODES or depth > MAX_DEPTH:
            truncated = True
            return
        visited += 1
        kind = ('null' if value is None else 'boolean' if isinstance(value, bool)
                else 'integer' if isinstance(value, int) else 'number' if isinstance(value, float)
                else 'string' if isinstance(value, str) else 'object' if isinstance(value, dict) else 'array')
        if path != '$':
            if path not in fields and len(fields) >= MAX_FIELDS:
                truncated = True
                return
            fields.setdefault(path, set()).add(kind)
        if isinstance(value, dict):
            for key, child in value.items():
                if visited >= MAX_NODES:
                    truncated = True
                    break
                if not KEY.fullmatch(key) or SENSITIVE.search(key):
                    omitted += 1
                    continue
                walk(child, path + '.' + key, depth + 1)
        elif isinstance(value, list):
            if len(value) > MAX_ARRAY_SAMPLE:
                truncated = True
            for child in value[:MAX_ARRAY_SAMPLE]:
                if visited >= MAX_NODES:
                    truncated = True
                    break
                walk(child, path + '[*]', depth + 1)

    walk(data, '$', 0)
    return {'fields': [{'path': path, 'types': sorted(types)} for path, types in sorted(fields.items())],
            'sample_limited': truncated, 'omitted_keys': omitted}
