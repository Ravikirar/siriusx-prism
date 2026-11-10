"""Build from an explicit clean allowlist; normalize archive ownership and time.

Run after the production dashboard build with pinned build requirements installed.
SOURCE_DATE_EPOCH fixes release identity and archive timestamps across repeated builds.
"""
import argparse
from datetime import datetime, timezone
import gzip
import hashlib
import io
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile
import zipfile

ROOT = Path(__file__).resolve().parents[1]
FILES = ("pyproject.toml", "README.md", "MANIFEST.in", "SECURITY.md", "PRIVACY.md", "Dockerfile",
    ".dockerignore", "docker-compose.yml", "docker-compose.telemetry.yml", ".env.example", "RELEASE_NOTES_0.1.0-rc.1.md")
TREES = {"siriusx_optimizer": {".py", ".json", ".html", ".css", ".mjs"},
    "requirements": {".lock", ".in"}, "config": {".json"}}
FRONTEND = ("index.html", "styles.css", "app.mjs", "metrics.mjs", "fixtures.mjs", "build.mjs", "package.json", "package-lock.json")


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def selected_files():
    for name in FILES:
        if (ROOT / name).is_file():
            yield ROOT / name
    for tree, extensions in TREES.items():
        for path in sorted((ROOT / tree).rglob("*")):
            if path.is_file() and path.suffix in extensions and "__pycache__" not in path.parts and path.name != "build_info.json":
                yield path
    for name in FRONTEND:
        yield ROOT / "dashboard" / name
    for name in ("build_release.py", "build_container.py", "healthcheck.py", "minimize_runtime.py", "verify_runtime_security.py"):
        yield ROOT / "scripts" / name


def normalize_tar(path, epoch):
    with tarfile.open(path, "r:gz") as original:
        entries = [(member, original.extractfile(member).read() if member.isfile() else None) for member in original]
    with path.open("wb") as output, gzip.GzipFile(filename="", mode="wb", fileobj=output, mtime=epoch) as compressed:
        with tarfile.open(fileobj=compressed, mode="w", format=tarfile.PAX_FORMAT) as archive:
            for member, content in sorted(entries, key=lambda pair: pair[0].name):
                member.uid = member.gid = 0
                member.uname = member.gname = "root"
                member.mtime = epoch
                member.mode = 0o755 if member.isdir() else 0o644
                member.pax_headers = {}
                archive.addfile(member, io.BytesIO(content) if content is not None else None)


def inspect_artifacts(paths):
    for path in paths:
        if path.suffix == ".whl":
            with zipfile.ZipFile(path) as archive:
                names = archive.namelist()
                blobs = [archive.read(name) for name in names if not name.endswith("/")]
        else:
            with tarfile.open(path) as archive:
                names = archive.getnames()
                blobs = [archive.extractfile(member).read() for member in archive if member.isfile()]
        for name in names:
            parts = Path(name).parts
            if any(part in {".git", "tests", "__pycache__", ".pytest_cache", ".env", "work", "node_modules"} for part in parts) or name.endswith((".pyc", ".map")):
                raise RuntimeError("RELEASE_ARCHIVE_REJECTED")
        for blob in blobs:
            if re.search(rb"(?:[A-Z]:[/\\]Users[/\\]|/mnt/[a-z]/Users/)[A-Za-z0-9]", blob) or any(
                    marker in blob for marker in (b"AUDIT_" + b"CUSTOMER_", b"AUDIT_" + b"TEST_DATA_FAKE_KEY")):
                raise RuntimeError("RELEASE_LOCAL_DATA_REJECTED")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", default="dist")
    parser.add_argument("--epoch", type=int, default=int(os.environ.get("SOURCE_DATE_EPOCH", "0")))
    args = parser.parse_args()
    if args.epoch < 315532800:
        parser.error("Set SOURCE_DATE_EPOCH to the fixed release timestamp (1980 or later)")
    output = Path(args.out).resolve()
    output.mkdir(parents=True, exist_ok=True)
    version = re.search(r'^__version__ = "([^"]+)"$', (ROOT / "siriusx_optimizer/version.py").read_text(), re.M)[1]
    commit = None
    dirty = True
    try:
        commit = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, stderr=subprocess.DEVNULL, text=True).strip()
        dirty = bool(subprocess.check_output(["git", "status", "--porcelain"], cwd=ROOT, text=True))
    except (OSError, subprocess.CalledProcessError):
        pass
    timestamp = datetime.fromtimestamp(args.epoch, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    selected = list(selected_files())
    fingerprint = hashlib.sha256()
    for path in sorted(selected):
        fingerprint.update(path.relative_to(ROOT).as_posix().encode() + b"\0" + path.read_bytes() + b"\0")
    source_hash = fingerprint.hexdigest()
    info = {"version": version, "commit": commit, "build_timestamp": timestamp, "dirty_tree": dirty,
        "build_id": f"{version}+{(commit or source_hash)[:12]}.{args.epoch}.{'dirty' if dirty else 'clean'}"}
    with tempfile.TemporaryDirectory(prefix="siriusx-release-") as temporary:
        stage = Path(temporary)
        for path in selected:
            target = stage / path.relative_to(ROOT)
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(path, target)
        (stage / "siriusx_optimizer/build_info.json").write_text(json.dumps(info, sort_keys=True) + "\n", encoding="utf-8")
        env = os.environ.copy() | {"SOURCE_DATE_EPOCH": str(args.epoch), "PYTHONDONTWRITEBYTECODE": "1"}
        subprocess.run([sys.executable, "-m", "build", "--no-isolation", "--outdir", str(output)], cwd=stage, env=env, check=True)
    wheels = sorted(output.glob("*.whl"))
    sdists = sorted(output.glob("*.tar.gz"))
    # Build backends may move files with restrictive staging ACLs on Windows.
    # Copy bytes into a new output-directory file so public artifacts inherit
    # that directory's permissions rather than the private temporary ACL.
    for path in wheels + sdists:
        public_copy = path.with_name("." + path.name + ".copy")
        public_copy.write_bytes(path.read_bytes())
        public_copy.chmod(0o644)
        public_copy.replace(path)
    for path in sdists:
        normalize_tar(path, args.epoch)
    dashboard = output / f"siriusx-dashboard-{version}.tar.gz"
    with tarfile.open(dashboard, "w:gz") as archive:
        for path in sorted((ROOT / "siriusx_optimizer/static/dashboard").iterdir()):
            archive.add(path, arcname=path.name)
    normalize_tar(dashboard, args.epoch)
    inspect_artifacts(wheels + sdists + [dashboard])
    files = {path.name: {"sha256": sha(path), "size_bytes": path.stat().st_size} for path in wheels + sdists + [dashboard]}
    manifest = info | {"python_version": sys.version.split()[0],
        "node_version": subprocess.check_output(["node", "--version"], text=True).strip(),
        "source_sha256": source_hash, "source_date_epoch": args.epoch,
        "dependency_lock_hashes": {p.relative_to(ROOT).as_posix(): sha(p) for p in sorted((ROOT / "requirements").glob("*.lock"))} |
            {"dashboard/package-lock.json": sha(ROOT / "dashboard/package-lock.json")},
        "artifacts": files, "container_image_digest": None, "test_totals": {}, "platform_verification": {}}
    (output / "RELEASE_MANIFEST.json").write_text(json.dumps(manifest, sort_keys=True, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"build_id": info["build_id"], "artifacts": files}, sort_keys=True))


if __name__ == "__main__":
    main()
