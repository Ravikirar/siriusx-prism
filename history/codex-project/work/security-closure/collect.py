"""Read-only forensic evidence collection against pinned local RC1."""
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from html.parser import HTMLParser
import json
from pathlib import Path
import shutil
import subprocess
import urllib.request

ROOT = Path('/mnt/c/Users/Admin/Documents/Codex/2026-09-26/https-chatgpt-com-share-6ab730e7-0e6c')
OUT = ROOT / 'work/security-closure'
DIST = ROOT / 'outputs/siriusx/dist'
BASE = 'python:3.12-slim-bookworm'
IMAGE = 'sha256:c7335d17fbb7fd56d64a6afa9789ae8eac4b8758a28429b5e709c8d625c65455'

def run(args, name, timeout=180, input=None):
    p = subprocess.run(args, input=input, text=True, capture_output=True, timeout=timeout)
    (OUT / (name + '.json')).write_text(json.dumps({'command': args, 'exit_code': p.returncode, 'stdout': p.stdout, 'stderr': p.stderr}, indent=2))
    print(name, p.returncode, flush=True)
    return p

for name in ('IMAGE_DEPENDENCY_AUDIT.json', 'RELEASE_MANIFEST.json', 'SBOM.cdx.json', 'SECURITY_GATE.json', 'CONTAINER_VERIFICATION.json'):
    shutil.copyfile(DIST / name, OUT / ('original-' + name))
report = json.loads((DIST / 'IMAGE_DEPENDENCY_AUDIT.json').read_text())
findings = [v for r in report['Results'] for v in r.get('Vulnerabilities', []) if v['Severity'] in ('HIGH', 'CRITICAL')]
(OUT / 'original-findings.json').write_text(json.dumps(findings, indent=2))

class Text(HTMLParser):
    def __init__(self): super().__init__(); self.parts=[]
    def handle_data(self, data): self.parts.append(data)

def vendor(cve):
    url = 'https://security-tracker.debian.org/tracker/' + cve
    try:
        with urllib.request.urlopen(url, timeout=45) as response: raw=response.read()
        (OUT / (cve + '.html')).write_bytes(raw)
        parser=Text(); parser.feed(raw.decode())
        result={'url':url, 'retrieved_at':datetime.now(timezone.utc).isoformat(), 'text':'\n'.join(p.strip() for p in parser.parts if p.strip())}
    except Exception as exc: result={'url':url,'error':type(exc).__name__}
    return cve,result

with ThreadPoolExecutor(max_workers=6) as pool:
    vendors=dict(pool.map(vendor, sorted({v['VulnerabilityID'] for v in findings})))
(OUT / 'vendor-evidence.json').write_text(json.dumps(vendors, indent=2))
print('vendor_pages', len(vendors), 'errors', sum('error' in v for v in vendors.values()), flush=True)
run(['docker','image','inspect',IMAGE], 'original-image-inspect')
run(['docker','history','--no-trunc','--format','{{json .}}',IMAGE], 'original-image-history')
run(['docker','manifest','inspect','--verbose',BASE], 'current-official-base-manifest')
run(['docker','pull',BASE], 'current-official-base-pull', timeout=300)
run(['docker','image','inspect',BASE], 'current-official-base-inspect')
script = (OUT / 'inspect_runtime.py').read_text()
run(['docker','run','--rm','--read-only','--cap-drop=ALL','--security-opt=no-new-privileges','--entrypoint','python','-i',IMAGE,'-'], 'original-runtime', input=script)
run(['docker','run','--rm','--user','0','--entrypoint','sh',BASE,'-c','apt-get update && apt-cache policy libsqlite3-0 perl-base util-linux gzip libacl1 ncurses-bin libsystemd0 zlib1g'], 'bookworm-current-package-policy', timeout=300)
