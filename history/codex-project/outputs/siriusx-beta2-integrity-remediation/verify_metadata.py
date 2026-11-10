"""Read-only evidence privacy checks; failure messages contain no payload."""
import json
from pathlib import Path

from siriusx_beta2 import fixtures as f

HERE = Path(__file__).resolve().parent
FORBIDDEN = frozenset(('prompt', 'messages', 'content', 'authorization', 'api_key',
    'secret', 'embedding', 'output', 'response_body', 'transformed_request',
    'original_request', 'snapshot', 'original_binding', 'unit_bytes'))


def inspect(value):
    if isinstance(value, dict):
        for key, child in value.items():
            if key.casefold() in FORBIDDEN:
                raise AssertionError('EVIDENCE_METADATA_REJECTED')
            inspect(child)
    elif isinstance(value, list):
        for child in value:
            inspect(child)


def main():
    files = 0
    for path in HERE.rglob('*.json'):
        value = json.loads(path.read_text(encoding='utf-8'))
        inspect(value)
        encoded = json.dumps(value, ensure_ascii=False)
        if f.SYSTEM in encoded or 'SYNTHETIC_UNICODE_秘密_गुप्त_🔐' in encoded:
            raise AssertionError('EVIDENCE_METADATA_REJECTED')
        files += 1
    result = {'json_files_checked': files, 'nested_sensitive_fields': 0,
        'synthetic_content_canaries_found': 0, 'live_calls': 0}
    (HERE / 'metadata-privacy-verification.json').write_text(
        json.dumps(result, indent=2), encoding='utf-8')
    print(json.dumps(result))


if __name__ == '__main__':
    main()
