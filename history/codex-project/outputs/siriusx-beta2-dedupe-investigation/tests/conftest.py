from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[3]
sys.path[:0] = [str(ROOT/'outputs/siriusx-beta2-dedupe-investigation'),
               str(ROOT/'outputs/siriusx-beta2-remediation'), str(ROOT/'outputs/siriusx-beta2'),
               str(ROOT/'outputs/siriusx-beta')]
