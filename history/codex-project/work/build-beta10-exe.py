"""Build the owner-only Windows executable without secrets or provider calls."""
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / 'outputs/siriusx-beta10'
RELEASE = ROOT / 'outputs/releases/v0.1.0-beta.10'
BUILD = ROOT / 'work/beta10-pyi-build'
PACKAGES = [ROOT / 'work/exe-build-deps', ROOT / 'work/gateway-deps',
    ROOT / 'work/beta2-crypto-deps',
    *(ROOT / f'outputs/siriusx-beta{number}' for number in range(10, 1, -1)),
    ROOT / 'outputs/siriusx']
ENV = dict(os.environ)
ENV['PYTHONPATH'] = os.pathsep.join(map(str, PACKAGES))
DATA = RELEASE / 'bundle-data'
args = [sys.executable, '-m', 'PyInstaller', '--noconfirm', '--onedir',
    '--windowed', '--name', 'SiriusXPrism', '--distpath', str(RELEASE / 'app'),
    '--workpath', str(BUILD), '--specpath', str(SOURCE)]
for path in PACKAGES[1:]:
    args += ['--paths', str(path)]
for name in ('seed-state', 'owner-state-locator.json', 'STAGING_BUDGET_LEDGER.json'):
    destination = name if name == 'seed-state' else '.'
    args += ['--add-data', f'{DATA / name}{os.pathsep}{destination}']
args += ['--add-data', f'{ROOT / "outputs/siriusx-beta5/siriusx_beta5/dashboard"}'
                     f'{os.pathsep}siriusx_beta5/dashboard']
args += ['--add-data', f'{ROOT / "outputs/siriusx-beta2/siriusx_beta2/PARENT_LEDGER_PIN.json"}'
                     f'{os.pathsep}siriusx_beta2']
args += [str(SOURCE / 'desktop.py')]
raise SystemExit(subprocess.call(args, cwd=ROOT, env=ENV))
