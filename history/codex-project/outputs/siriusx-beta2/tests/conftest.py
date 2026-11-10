"""New beta tests import its overlay and the unchanged frozen core."""
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / 'outputs/siriusx-beta'))
sys.path.insert(0, str(ROOT / 'outputs/siriusx-beta2'))

