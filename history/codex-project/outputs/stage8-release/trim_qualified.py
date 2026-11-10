"""Retain byte-identical qualified definitions, omitting staging-only runners."""
import ast
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / 'outputs'
DEST = OUT / 'siriusx-beta2/siriusx_beta2_stage7'

EXTRACT = {
    'beta_tranche': ('siriusx-optimized-beta-preflight',
        ('provider_unavailable', 'ProviderCircuitBreaker', 'candidate', 'qualify_exact'),
        '''from collections import deque
from decimal import Decimal
MAX_PAIRS = 25
PROVIDER_ERROR_STATUSES = frozenset({429, *range(500, 600)})
'''),
    'count_only': ('siriusx-beta2-final-preflight',
        ('record_receipt', 'qualify'),
        '''from decimal import Decimal
from hashlib import sha256
from . import economics_correction as economics
from . import native_protocol as p
from . import prism_gemini38_profile as profile
'''),
    'mini_policy': ('siriusx-optimized-mini-tranche',
        ('ReadyOnlySupervisor', 'proof'),
        '''from time import monotonic
from siriusx_optimizer.plugins import PluginSupervisor, PluginSpec
from siriusx_optimizer.plugins.models import PluginCode, PluginLimits, failure
from . import count_only
'''),
}


def main():
    for name, (folder, selected, imports) in EXTRACT.items():
        source = (OUT / folder / (name + '.py')).read_text(encoding='utf-8')
        tree = ast.parse(source)
        definitions = []
        for node in tree.body:
            if isinstance(node, (ast.FunctionDef, ast.ClassDef)) and node.name in selected:
                definitions.append(ast.get_source_segment(source, node))
        assert len(definitions) == len(selected), name
        (DEST / (name + '.py')).write_text(
            '"""Qualified Stage 7 definitions; staging-only runners omitted."""\n'
            + imports + '\n\n' + '\n\n\n'.join(definitions) + '\n', encoding='utf-8')
    (DEST / 'calibration.py').write_text(
        '"""Fixed Stage 7 refusal code for the qualified gateway."""\n'
        'class Stop(ValueError):\n'
        '    def __init__(self, code):\n'
        '        self.code = code\n'
        '        super().__init__(code)\n', encoding='utf-8')
    (DEST / 'mini_worker.py').unlink(missing_ok=True)


if __name__ == '__main__':
    main()
