"""Public, path-free build identity. Source checkouts identify themselves as unbuilt."""
import json
import platform
from importlib.resources import files
from .version import __version__


def release_identity() -> dict:
    identity = {"version": __version__, "build_id": "source-unbuilt", "commit": None,
        "build_timestamp": None, "dirty_tree": True}
    path = files("siriusx_optimizer").joinpath("build_info.json")
    if path.is_file():
        data = json.loads(path.read_text(encoding="utf-8"))
        if set(data) != set(identity) or data["version"] != __version__:
            raise ValueError("BUILD_IDENTITY_INVALID")
        identity = data
    return identity | {"runtime_version": platform.python_version()}
