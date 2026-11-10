"""Vendor the Stage 7 qualified source into the Beta.2 wheel for offline hardening."""
from pathlib import Path
import re

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / 'outputs'
DEST = OUT / 'siriusx-beta2/siriusx_beta2_stage7'
SOURCES = {
    'accounting': 'siriusx-beta2-gemini38-economics-correction',
    'beta_tranche': 'siriusx-optimized-beta-preflight',
    'calibration': 'siriusx-beta2-gemini38-profile',
    'cohort': 'siriusx-beta2-gemini38-profile',
    'count_only': 'siriusx-beta2-final-preflight',
    'economics_correction': 'siriusx-beta2-gemini38-economics-correction',
    'high_duplicate_cohort': 'siriusx-beta2-final-preflight',
    'integrity_snapshot': 'siriusx-beta2-integrity-remediation',
    'live_policy': 'siriusx-optimized-beta-preflight',
    'live_worker': 'siriusx-optimized-beta-preflight',
    'mini_policy': 'siriusx-optimized-mini-tranche',
    'mini_worker': 'siriusx-optimized-mini-tranche',
    'native_protocol': 'siriusx-beta2-gemini38-profile',
    'prism_gemini38_profile': 'siriusx-beta2-gemini38-profile',
}


def main():
    DEST.mkdir(exist_ok=True)
    (DEST / '__init__.py').write_text('"""Qualified fixed Stage 7 components for the Beta.2 gateway."""\n')
    for name, folder in SOURCES.items():
        source = (OUT / folder / (name + '.py')).read_text(encoding='utf-8')
        for dependency in SOURCES:
            source = re.sub(r'^import ' + dependency + r'( as \w+)?$',
                            lambda match: 'from . import ' + dependency + (match.group(1) or ''),
                            source, flags=re.MULTILINE)
            source = re.sub(r'^from ' + dependency + r' import ',
                            'from .' + dependency + ' import ', source, flags=re.MULTILINE)
        source = source.replace("__import__('count_only')", 'count_only')
        (DEST / (name + '.py')).write_text(source, encoding='utf-8')


if __name__ == '__main__':
    main()
