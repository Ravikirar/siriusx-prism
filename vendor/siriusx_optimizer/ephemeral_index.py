"""Temporary equality indexes. Never persist keys or use them as fingerprints."""
import json


def unit_key(value):
    # Retains complete in-memory values, not digests. Sorted mapping keys make
    # insertion order irrelevant. Differences in numeric spelling conservatively
    # miss duplicates rather than deleting distinct units.
    return json.dumps(value, ensure_ascii=False, sort_keys=True, allow_nan=False, separators=(",", ":"))
