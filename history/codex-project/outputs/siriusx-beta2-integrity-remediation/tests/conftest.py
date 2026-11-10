from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[3]
for name in ('siriusx','siriusx-beta','siriusx-beta2','siriusx-beta2-remediation',
             'siriusx-beta2-dedupe-investigation','siriusx-beta2-integrity-remediation'):
    sys.path.insert(0,str(ROOT/'outputs'/name))
