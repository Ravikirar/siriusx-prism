import gzip
import hashlib
import json
from pathlib import Path
import shutil
import sys
import tarfile

dist = Path(sys.argv[1])
manifest = json.loads((dist / "RELEASE_MANIFEST.json").read_text())
markers = [b"ARTIFACT_" + b"SYNTHETIC_KEY", b"CONTAINER_TEST_" + b"ONLY_KEY",
    b"AUDIT_" + b"CUSTOMER_", b"C:" + b"\\Users\\Admin", b"/mnt/c/Users/" + b"Admin"]
stdlib_bytecode = 0
count = 0
with tarfile.open("/var/tmp/siriusx-rc1/candidate-rootfs.tar") as archive:
    for member in archive:
        if not member.isfile():
            continue
        count += 1
        parts = Path(member.name).parts
        if any(p in {".git", ".env", ".codex", "node_modules", ".pytest_cache", ".ruff_cache"} for p in parts):
            raise RuntimeError("FORBIDDEN_IMAGE_FILE")
        if member.name.endswith(".pyc"):
            if not member.name.startswith("usr/local/lib/python3.12/") or "/site-packages/" in member.name:
                raise RuntimeError("APPLICATION_BYTECODE_IN_IMAGE")
            stdlib_bytecode += 1
        if any(marker in archive.extractfile(member).read() for marker in markers):
            raise RuntimeError("SENSITIVE_IMAGE_BYTES")

destination = dist / ("siriusx-image-" + manifest["version"] + ".tar.gz")
with open("/var/tmp/siriusx-rc1/candidate-image.tar", "rb") as source, destination.open("wb") as output:
    with gzip.GzipFile(filename="", mode="wb", fileobj=output, mtime=0) as compressed:
        shutil.copyfileobj(source, compressed)
record = {"files_inspected": count, "application_bytecode_files": 0,
    "pinned_interpreter_stdlib_bytecode_files": stdlib_bytecode,
    "forbidden_files_or_secret_markers": 0, "image_digest": manifest["container_image_digest"],
    "image_archive": destination.name, "sha256": hashlib.sha256(destination.read_bytes()).hexdigest(),
    "size_bytes": destination.stat().st_size, "status": "passed"}
(dist / "IMAGE_CONTENT_INSPECTION.json").write_text(json.dumps(record, indent=2) + "\n")
print(json.dumps(record))
