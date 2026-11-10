"""Local build only; derives all image identity arguments from release manifest."""
import json
from pathlib import Path
import subprocess

root = Path(__file__).resolve().parents[1]
manifest_path = root / "dist/RELEASE_MANIFEST.json"
manifest = json.loads(manifest_path.read_text())
tag = "siriusx-optimizer:" + manifest["version"]
command = ["docker", "build", "--tag", tag, "--tag", "siriusx-optimizer:rc1"]
for key, value in {"RELEASE_VERSION": manifest["version"], "BUILD_ID": manifest["build_id"],
        "SOURCE_COMMIT": manifest["commit"] or "unversioned", "BUILD_TIMESTAMP": manifest["build_timestamp"]}.items():
    command += ["--build-arg", key + "=" + value]
subprocess.run(command + ["."], cwd=root, check=True)
image = json.loads(subprocess.check_output(["docker", "image", "inspect", tag]))[0]
manifest.update(container_image_digest=image["Id"], container_digest_kind="local_image_configuration",
    image_tag=tag, image_size_bytes=image["Size"])
manifest_path.write_text(json.dumps(manifest, sort_keys=True, indent=2) + "\n")
print(json.dumps({"image_tag": tag, "image_id": image["Id"], "size_bytes": image["Size"]}))
