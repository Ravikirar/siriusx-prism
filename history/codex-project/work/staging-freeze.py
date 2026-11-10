"""Copy and verify the RC1 release without changing its files."""
import hashlib
import json
import shutil
from datetime import datetime, timezone
from pathlib import Path

BASE = Path(__file__).resolve().parents[1]
SOURCE = BASE / "outputs" / "siriusx"
DEST = BASE / "outputs" / "releases" / "v0.1.0-rc.1"
manifest = json.loads((SOURCE / "dist/RELEASE_MANIFEST.json").read_text())
assert manifest["container_image_digest"] == "sha256:08ec96dae5e18e03722d23f4df570f79f4055f3d3f701bafb38802700fb2a0fe"

def sha(path):
    return hashlib.file_digest(path.open("rb"), "sha256").hexdigest()

files = {"dist/" + name: spec["sha256"] for name, spec in manifest["artifacts"].items()}
files.update({"dist/" + name: digest for name, digest in manifest["report_sha256"].items()})
files.update(manifest["dependency_lock_hashes"])
for name in ("dist/RELEASE_MANIFEST.json", "AUDIT.md", "SECURITY.md", "Dockerfile", "pyproject.toml"):
    files[name] = sha(SOURCE / name)
for path in (SOURCE / "siriusx_optimizer").rglob("*.py"):
    files[path.relative_to(SOURCE).as_posix()] = sha(path)
for name, digest in files.items():
    if sha(SOURCE / name) != digest:
        raise SystemExit("RC1_ARTIFACT_INTEGRITY_FAILED")
for name, spec in manifest["artifacts"].items():
    assert (SOURCE / "dist" / name).stat().st_size == spec["size_bytes"]

DEST.mkdir(parents=True, exist_ok=True)
for name, digest in files.items():
    target = DEST / name
    target.parent.mkdir(parents=True, exist_ok=True)
    if target.exists():
        assert sha(target) == digest, "FROZEN_SNAPSHOT_MISMATCH"
    else:
        shutil.copyfile(SOURCE / name, target)
    assert sha(target) == digest
identity = DEST / "RELEASE_IDENTITY.json"
record = dict(release_identifier="v0.1.0-rc.1", git_tag_created=False,
    git_status="No Git repository available; immutable hash inventory is the release identifier",
    frozen_at_utc=datetime.now(timezone.utc).isoformat(),
    container_image_digest=manifest["container_image_digest"],
    image_digest_kind=manifest["container_digest_kind"], files_sha256=files,
    policy="Do not replace or rebuild frozen files. Source changes require 0.1.0-rc.2.")
if not identity.exists():
    identity.write_text(json.dumps(record, indent=2, sort_keys=True) + "\n", encoding="utf-8")
else:
    assert json.loads(identity.read_text())["files_sha256"] == files
print(json.dumps({"release_identifier": "v0.1.0-rc.1", "verified_files": len(files),
    "source_python_files": len(list((SOURCE / "siriusx_optimizer").rglob("*.py"))),
    "artifact_integrity": "PASSED", "snapshot_integrity": "PASSED"}))
