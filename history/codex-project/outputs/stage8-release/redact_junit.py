"""Remove synthetic credential-shaped fixture strings from final JUnit reports."""
from __future__ import annotations

from pathlib import Path

from secret_scan import PATTERNS

ROOT = Path(__file__).resolve().parent / 'final-gate-20260929-final'


def main() -> None:
    files = 0
    fields = 0
    for name in ('siriusx.xml', 'siriusx-beta.xml'):
        path = ROOT / name
        data = path.read_bytes()
        count = 0
        for pattern in PATTERNS:
            data, replaced = pattern.subn(b'REDACTED_TEST_DATA', data)
            count += replaced
        if count:
            path.write_bytes(data)
            files += 1
            fields += count
    print(f'JUNIT_REPORTS_REDACTED {files} FIELDS {fields}')


if __name__ == '__main__':
    main()
