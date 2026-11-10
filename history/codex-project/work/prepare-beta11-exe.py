"""Create key-free, ledger-preserving inputs for the economic test EXE."""
import json
import shutil
import sqlite3
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RELEASE = ROOT / 'outputs/releases/v0.1.0-beta.11'
DATA = RELEASE / 'bundle-data'
SOURCE = ROOT / 'outputs/stage9-owner-live-beta5/state'


def main():
    DATA.mkdir(parents=True, exist_ok=True)
    seed = DATA / 'seed-state'
    seed.mkdir(exist_ok=True)
    source_db = sqlite3.connect(SOURCE / 'spend.sqlite3')
    target_db = sqlite3.connect(seed / 'spend.sqlite3')
    try:
        source_db.backup(target_db)
    finally:
        target_db.close()
        source_db.close()
    auth = json.loads((SOURCE / 'auth-verifiers.json').read_text(encoding='utf-8'))
    assert 1 <= len(auth) <= 5
    (seed / 'auth-verifiers.json').write_text(json.dumps(auth, sort_keys=True), encoding='utf-8')
    controls = json.loads((SOURCE / 'controls.json').read_text(encoding='utf-8'))
    assert controls['privacy_allowed'] and controls['route_allowed'] and not controls['shutdown']
    controls['live_approved'] = False
    (seed / 'controls.json').write_text(json.dumps(controls, sort_keys=True), encoding='utf-8')
    (DATA / 'owner-state-locator.json').write_text(json.dumps({'path': str(SOURCE)}), encoding='utf-8')
    shutil.copyfile(ROOT / 'outputs/STAGING_BUDGET_LEDGER.json',
                    DATA / 'STAGING_BUDGET_LEDGER.json')
    print('BETA11_EXE_INPUTS_READY', flush=True)


if __name__ == '__main__':
    main()

