from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[3]
for path in ('outputs/siriusx-beta', 'outputs/siriusx-beta2', 'outputs/siriusx',
             'outputs/siriusx-beta2-gemini38-profile', 'outputs/siriusx-beta2-gemini38-economics-correction',
             'outputs/siriusx-beta2-final-preflight'):
    sys.path.insert(0, str(ROOT/path))
