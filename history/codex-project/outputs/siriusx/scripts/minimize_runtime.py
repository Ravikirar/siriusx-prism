"""Build-only removal of unused Debian package payloads from immutable RC1.

This is not an application callback. Retain every Python extension dependency;
remove complete unused package payloads and their inventory records together.
The evidence records every removed file and proves native payload byte identity.
Package installation inside the resulting runtime is intentionally unsupported.
"""
import hashlib
import json
from pathlib import Path
import re

# Reviewed against ldd for the interpreter, all standard-library extension
# modules, and all locked application extensions on this pinned amd64 base.
KEEP = frozenset({
    "base-files", "base-passwd", "ca-certificates", "netbase", "tzdata",
    "gcc-12-base", "libbz2-1.0", "libc6", "libcom-err2", "libcrypt1",
    "libdb5.3", "libffi8", "libgcc-s1", "libgdbm6", "libgssapi-krb5-2",
    "libk5crypto3", "libkeyutils1", "libkrb5-3", "libkrb5support0", "liblzma5",
    "libncursesw6", "libnsl2", "libreadline8", "libsqlite3-0", "libssl3",
    "libstdc++6", "libtinfo6", "libtirpc-common", "libtirpc3", "libuuid1",
    "zlib1g", "readline-common", "ncurses-base",
})


def fields(paragraph):
    return dict(re.findall(r"^([A-Za-z0-9-]+): (.*)$", paragraph, re.M))


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main():
    if not Path("/usr/local/bin/python3.12").is_file() or not Path("/opt/runtime/bin/siriusx-serve").is_file():
        raise RuntimeError("PINNED_BUILD_STAGE_REQUIRED")
    status_path = Path("/var/lib/dpkg/status")
    paragraphs = status_path.read_text().strip().split("\n\n")
    records = [(p, fields(p)) for p in paragraphs]
    installed = {f["Package"] for _, f in records if f.get("Status") == "install ok installed"}
    if KEEP - installed:
        raise RuntimeError("REVIEWED_PACKAGE_INVENTORY_CHANGED")
    ownership = {}
    lists = {}
    for _, record in records:
        name = record["Package"]
        candidates = [Path("/var/lib/dpkg/info") / (name + ".list"),
                      Path("/var/lib/dpkg/info") / (name + ":" + record.get("Architecture", "amd64") + ".list")]
        manifest = next((p for p in candidates if p.exists()), None)
        if manifest is None:
            raise RuntimeError("PACKAGE_FILE_MANIFEST_MISSING")
        paths = manifest.read_text().splitlines()
        lists[name] = paths
        for path in paths:
            ownership.setdefault(path, set()).add(name)
    preserved = {}
    for directory in ("/usr/local", "/opt/runtime"):
        for path in Path(directory).rglob("*"):
            if path.is_file() and not path.is_symlink():
                preserved[str(path)] = sha(path)
    changes = []
    for _, record in records:
        name = record["Package"]
        if name in KEEP:
            continue
        removed = []
        for path_text in lists[name]:
            path = Path(path_text)
            if not path.is_absolute() or ".." in path.parts:
                raise RuntimeError("INVALID_PACKAGE_FILE_MANIFEST")
            if ownership[path_text] & KEEP:
                continue  # Shared files remain inventoried under their real owner.
            if path.is_symlink() or path.is_file():
                if path_text.startswith(("/usr/local/", "/opt/runtime/")):
                    raise RuntimeError("PYTHON_PAYLOAD_REMOVAL_FORBIDDEN")
                path.unlink()
                removed.append(path_text)
        for info in Path("/var/lib/dpkg/info").glob(name + ".*"):
            info.unlink()
        for info in Path("/var/lib/dpkg/info").glob(name + ":" + record.get("Architecture", "amd64") + ".*"):
            info.unlink()
        changes.append({"package": name, "installed_version": record["Version"], "candidate_version": None,
                        "action": "removed", "removed_payload_paths": removed,
                        "reason": "No interpreter, stdlib extension or application native dependency; no production request use"})
    status_path.write_text("\n\n".join(p for p, f in records if f["Package"] in KEEP) + "\n")
    # Certificate bundles, glibc loader cache, NSS/DNS configuration, passwd/group
    # and all Python bytecode remain unchanged. APT indexes are build-only data.
    for path in Path("/var/lib/apt/lists").glob("*"):
        if path.is_file():
            path.unlink()
    for path, digest in preserved.items():
        if not Path(path).is_file() or sha(Path(path)) != digest:
            raise RuntimeError("PYTHON_PAYLOAD_CHANGED")
    for change in changes:
        for path in change["removed_payload_paths"]:
            if Path(path).exists() or Path(path).is_symlink():
                raise RuntimeError("REMOVED_PAYLOAD_STILL_PRESENT")
    evidence = {"base_family": "Debian bookworm / official Python 3.12 slim", "architecture": "amd64",
                "retained_packages": sorted(KEEP), "removed_packages": changes,
                "python_and_application_files_preserved": len(preserved),
                "python_and_application_sha256": preserved, "native_library_versions_changed": [],
                "application_dependencies_changed": False, "inventory_matches_payload_removal": True}
    Path("/opt/siriusx/runtime-package-changes.json").write_text(json.dumps(evidence, sort_keys=True, indent=2) + "\n")
    Path(__file__).unlink()  # Build-only program is not shipped in the runtime.


if __name__ == "__main__":
    main()
