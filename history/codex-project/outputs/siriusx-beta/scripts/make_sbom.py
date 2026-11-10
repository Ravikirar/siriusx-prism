"""Merge pip-audit's runtime CycloneDX with dependency-free dashboard/OS inventory."""
import json
from pathlib import Path
import subprocess

root = Path(__file__).resolve().parents[1]
dist = root / "dist"
manifest = json.loads((dist / "RELEASE_MANIFEST.json").read_text())
sbom = json.loads((dist / "SBOM.runtime.cdx.json").read_text())
components = sbom.setdefault("components", [])
components.append({"type": "application", "name": "siriusx-optimizer", "version": manifest["version"],
    "bom-ref": "siriusx-optimizer", "purl": "pkg:pypi/siriusx-optimizer@" + manifest["version"].replace("-rc.", "rc")})
components.append({"type": "application", "name": "siriusx-developer-dashboard", "version": manifest["version"],
    "bom-ref": "siriusx-dashboard", "properties": [{"name": "siriusx:third-party-dependencies", "value": "0"}]})
inventory = subprocess.check_output(["docker", "run", "--rm", "--entrypoint", "dpkg-query", manifest["image_tag"],
    "-W", "-f=${Package}\t${Version}\n"], text=True)
for line in inventory.splitlines():
    name, version = line.split("\t", 1)
    components.append({"type": "library", "name": name, "version": version,
        "bom-ref": "os:" + name, "purl": "pkg:deb/debian/" + name + "@" + version})
(dist / "SBOM.cdx.json").write_text(json.dumps(sbom, sort_keys=True, indent=2) + "\n")
print(json.dumps({"sbom_format": sbom["bomFormat"], "python_components": len(components) - len(inventory.splitlines()) - 2,
    "frontend_dependencies": 0, "os_packages": len(inventory.splitlines()), "components": len(components)}))
