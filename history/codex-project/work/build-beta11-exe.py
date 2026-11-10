"""Build a separate owner economic-test executable without live calls."""
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / 'outputs/siriusx-beta11'
RELEASE = ROOT / 'outputs/releases/v0.1.0-beta.11'
BUILD = ROOT / 'work/beta11-pyi-build'
PACKAGES = [ROOT / 'work/exe-build-deps', ROOT / 'work/gateway-deps',
    ROOT / 'work/beta2-crypto-deps',
    *(ROOT / f'outputs/siriusx-beta{number}' for number in range(11, 1, -1)),
    ROOT / 'outputs/siriusx']
ENV = dict(os.environ)
ENV['PYTHONPATH'] = os.pathsep.join(map(str, PACKAGES))
DATA = RELEASE / 'bundle-data'
args = [sys.executable, '-m', 'PyInstaller', '--noconfirm', '--onedir',
    '--windowed', '--name', 'SiriusXPrismEconomics', '--distpath', str(RELEASE / 'app'),
    '--workpath', str(BUILD), '--specpath', str(SOURCE),
    '--hidden-import', 'siriusx_beta3.worker']
for path in PACKAGES[1:]:
    args += ['--paths', str(path)]
for name in ('seed-state', 'owner-state-locator.json', 'STAGING_BUDGET_LEDGER.json'):
    destination = name if name == 'seed-state' else '.'
    args += ['--add-data', f'{DATA / name}{os.pathsep}{destination}']
dashboard_data = (f'{ROOT / "outputs/siriusx-beta5/siriusx_beta5/dashboard"}'
                  f'{os.pathsep}siriusx_beta5/dashboard')
pin_data = (f'{ROOT / "outputs/siriusx-beta2/siriusx_beta2/PARENT_LEDGER_PIN.json"}'
            f'{os.pathsep}siriusx_beta2')
args += ['--add-data', dashboard_data, '--add-data', pin_data]
args += [str(SOURCE / 'desktop.py')]
raise SystemExit(subprocess.call(args, cwd=ROOT, env=ENV))

