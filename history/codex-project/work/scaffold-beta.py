from pathlib import Path
import hashlib, json, shutil

root = Path(__file__).resolve().parent.parent
source = root / 'outputs/siriusx'
beta = root / 'outputs/siriusx-beta'
if beta.exists():
    raise SystemExit('BETA_ALREADY_EXISTS')
beta.mkdir()
inventory = {}
for directory in ('siriusx_optimizer', 'tests', 'dashboard', 'requirements'):
    for path in (source / directory).rglob('*'):
        if not path.is_file() or any(p in {'__pycache__', '.pytest_cache', '.mypy_cache', '.ruff_cache', 'node_modules'} for p in path.parts):
            continue
        relative = path.relative_to(source)
        target = beta / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(path, target)
        inventory[str(relative).replace('\\', '/')] = hashlib.sha256(path.read_bytes()).hexdigest()
for name in ('pyproject.toml', 'PRIVACY.md', 'SECURITY.md', 'AUDIT.md'):
    shutil.copyfile(source / name, beta / name)
    inventory[name] = hashlib.sha256((source / name).read_bytes()).hexdigest()
(beta / 'FROZEN_BASELINE.json').write_text(json.dumps({'core_version':'0.1.0-rc.1',
    'beta_version':'0.1.0-beta.1', 'core_image':'sha256:08ec96dae5e18e03722d23f4df570f79f4055f3d3f701bafb38802700fb2a0fe',
    'files':inventory}, indent=2), encoding='utf-8')
package = beta / 'siriusx_beta'
package.mkdir()
(package / '__init__.py').write_text('__version__ = "0.1.0-beta.1"\n', encoding='utf-8')
fixture = (root / 'outputs/staging-gemini-dedup-rc1/dedup_corpus.py').read_text(encoding='utf-8')
fixture = fixture.replace('import sys\n', '').replace('from pathlib import Path\n', '')
fixture = fixture.replace("sys.path.insert(0, str(Path(__file__).resolve().parent.parent / 'staging-gemini-economics-rc1'))\nimport gemini_protocol as p", 'from . import protocol as p')
(package / 'fixtures.py').write_text(fixture, encoding='utf-8')
protocol = (root / 'outputs/staging-gemini-economics-rc1/gemini_protocol.py').read_text(encoding='utf-8')
start = protocol.index('def integer(')
(package / 'protocol.py').write_text('"""Reviewed native Gemini parser, inherited from successful calibration. No persistence."""\nimport json, re\nMODEL = "gemini-3.1-flash-lite"\nclass Stop(ValueError):\n    def __init__(self, code):\n        super().__init__("PROVIDER_PROTOCOL_INVALID")\ndef encode(value):\n    return json.dumps(value, ensure_ascii=False, separators=(",", ":"), allow_nan=False).encode()\n\n' + protocol[start:], encoding='utf-8')
print(json.dumps({'beta': str(beta), 'copied_files':len(inventory), 'provider_calls':0}))
