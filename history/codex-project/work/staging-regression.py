"""Run frozen source regression tests in a disposable Linux checkout."""
from pathlib import Path
import shutil
import subprocess
import xml.etree.ElementTree as ET
import json
import sys

SOURCE = Path('/mnt/c/Users/Admin/Documents/Codex/2026-09-26/https-chatgpt-com-share-6ab730e7-0e6c/outputs/siriusx')
DEST = Path('/var/tmp/siriusx-staging-regression-20260926')
shutil.copytree(SOURCE, DEST, dirs_exist_ok=True, ignore=shutil.ignore_patterns(
    '__pycache__', '.pytest_cache', '.ruff_cache', '.mypy_cache', '.venv', 'node_modules'))
log = Path('/mnt/c/Users/Admin/Documents/Codex/2026-09-26/https-chatgpt-com-share-6ab730e7-0e6c/work/staging-regression.log')
result_file = Path('/mnt/c/Users/Admin/Documents/Codex/2026-09-26/https-chatgpt-com-share-6ab730e7-0e6c/outputs/staging-rc1/REGRESSION_RESULTS.json')
with log.open('w') as file:
    result = subprocess.run([sys.executable, '-m', 'pytest', '-q', '--junitxml=/var/tmp/staging-regression.xml'], cwd=DEST, stdout=file, stderr=subprocess.STDOUT)
root = ET.parse('/var/tmp/staging-regression.xml').getroot()
counts = {field: sum(int(suite.get(field, '0')) for suite in root.findall('testsuite')) for field in ('tests', 'failures', 'errors', 'skipped')}
counts['passed'] = counts['tests'] - counts['failures'] - counts['errors'] - counts['skipped']
counts['scope'] = 'Full RC1 source suite in disposable Linux checkout; immutable originals unchanged'
counts['exit_code'] = result.returncode
result_file.write_text(json.dumps(counts, indent=2) + '\n')
print(json.dumps(counts), flush=True)
raise SystemExit(result.returncode)
