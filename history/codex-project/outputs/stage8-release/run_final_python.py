"""Run each historical Python project once in an isolated pytest process."""
from __future__ import annotations

import json
import os
import re
import subprocess
import sys
from pathlib import Path
from xml.etree import ElementTree

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / 'outputs'
GATE = OUT / 'stage8-release/final-gate-20260929-final'
PROJECTS = (
    'siriusx',
    'siriusx-beta',
    'siriusx-beta2',
    'siriusx-beta2-cache-eligibility',
    'siriusx-beta2-dedupe-investigation',
    'siriusx-beta2-final-preflight',
    'siriusx-beta2-gemini38-economics-correction',
    'siriusx-beta2-gemini38-profile',
    'siriusx-beta2-integrity-remediation',
    'siriusx-optimized-beta-preflight',
    'siriusx-optimized-mini-tranche',
    'siriusx-optimized-mini-tranche-resume',
    'staging-gemini-dedup-rc1',
    'staging-gemini-economics-rc1',
    'staging-inception-rc1',
    'staging-openai-economics-rc1',
    'staging-rc1',
)


def counts(path: Path) -> dict[str, int]:
    root = ElementTree.parse(path).getroot()
    suites = list(root.iter('testsuite'))
    if len(suites) != 1:
        raise ValueError('TEST_REPORT_INVALID')
    data = suites[0].attrib
    tests = int(data['tests'])
    failed = int(data['failures']) + int(data['errors'])
    skipped = int(data['skipped'])
    return {'tests': tests, 'passed': tests - failed - skipped,
            'failed': failed, 'skipped': skipped}


def main() -> int:
    if GATE.exists():
        raise ValueError('FINAL_GATE_ALREADY_EXISTS')
    GATE.mkdir(parents=True)
    (GATE / 'temp').mkdir()
    env = os.environ.copy()
    for name in tuple(env):
        if ('API_KEY' in name.upper() or 'ACCESS_TOKEN' in name.upper()
                or 'AUTHORIZATION' in name.upper()):
            env.pop(name, None)
    results: dict[str, dict[str, int]] = {}
    for project in PROJECTS:
        directory = OUT / project
        report = GATE / f'{project}.xml'
        tests = 'tests/beta' if project == 'siriusx-beta' else 'tests'
        command = [sys.executable, '-m', 'pytest', '-q', '-p', 'no:cacheprovider',
                   '--basetemp', str(GATE / 'temp' / project),
                   '--junitxml', str(report), tests]
        env['PYTHONPATH'] = os.pathsep.join((str(directory),
            str(directory / 'tests'), str(OUT / 'siriusx'),
            str(OUT / 'siriusx-beta2'),
            str(OUT / 'siriusx-beta2-dedupe-investigation'),
            str(ROOT / 'work/beta2-crypto-deps')))
        try:
            completed = subprocess.run(command, cwd=directory, env=env,
                capture_output=True, text=True, timeout=900, check=False)
            log = completed.stdout + completed.stderr
            (GATE / f'{project}.log').write_text(log, encoding='utf-8')
            result = counts(report) if report.exists() else {
                'tests': 0, 'passed': 0, 'failed': 1, 'skipped': 0}
            match = re.search(r'(\d+) warnings?\b', log)
            result['warnings'] = (int(match.group(1)) if match else
                len(re.findall(r'(?m)^\s+[^\r\n]+Warning:', log)))
            result['exit_code'] = completed.returncode
        except subprocess.TimeoutExpired:
            result = {'tests': 0, 'passed': 0, 'failed': 1, 'skipped': 0,
                      'warnings': 0, 'exit_code': 124}
        results[project] = result
        print(json.dumps({'project': project, **result}), flush=True)
    totals = {name: sum(result[name] for result in results.values())
              for name in ('tests', 'passed', 'failed', 'skipped', 'warnings')}
    summary = {'projects': results, 'totals': totals}
    (GATE / 'PYTHON_GATE.json').write_text(
        json.dumps(summary, indent=2, sort_keys=True) + '\n', encoding='utf-8')
    print(json.dumps({'TOTAL': totals}), flush=True)
    return 0 if totals['failed'] == 0 and all(result['exit_code'] == 0
                                               for result in results.values()) else 1


if __name__ == '__main__':
    raise SystemExit(main())
