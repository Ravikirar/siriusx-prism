from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[3]
for folder in ('siriusx-beta', 'siriusx-beta2', 'siriusx', 'siriusx-beta2-integrity-remediation',
               'siriusx-beta2-gemini38-profile', 'siriusx-beta2-gemini38-economics-correction',
               'siriusx-beta2-final-preflight', 'siriusx-optimized-mini-tranche', 'siriusx-optimized-mini-tranche-resume'):
    sys.path.insert(0, str(ROOT/'outputs'/folder))
sys.path.append(str(ROOT/'outputs/siriusx-optimized-mini-tranche/tests'))
