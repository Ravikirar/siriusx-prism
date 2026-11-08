"""Optional update check against the project's GitHub releases.
Sends no user data: one anonymous GET to api.github.com when asked."""
import json
import re
from pathlib import Path

from . import __version__, http
from .errors import PrismError
from .paths import bundle_root


def release_config() -> dict:
    for base in (bundle_root(), Path(__file__).resolve().parent):
        path = base / "release.json"
        if path.is_file():
            try:
                value = json.loads(path.read_text(encoding="utf-8"))
                if type(value) is dict:
                    return value
            except ValueError:
                pass
    return {}


def _parse(version: str):
    match = re.fullmatch(r"v?(\d+)\.(\d+)\.(\d+)(?:[-.]?(a|b|rc)\.?(\d+))?", version.strip())
    if not match:
        return None
    major, minor, patch, tag, number = match.groups()
    order = {"a": 0, "b": 1, "rc": 2, None: 3}[tag]
    return int(major), int(minor), int(patch), order, int(number or 0)


def newer(latest: str, current: str = __version__) -> bool:
    a, b = _parse(latest), _parse(current)
    return bool(a and b and a > b)


def check(session) -> dict:
    repository = release_config().get("repository", "")
    if not re.fullmatch(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+", repository or ""):
        return {"configured": False}
    try:
        value = http.get_json(session, f"https://api.github.com/repos/{repository}/releases/latest",
                              {"accept": "application/vnd.github+json"})
    except PrismError as error:
        return {"configured": True, "error": error.to_dict()}
    tag = value.get("tag_name", "") if type(value) is dict else ""
    url = value.get("html_url", "") if type(value) is dict else ""
    if not url.startswith(f"https://github.com/{repository}/"):
        url = f"https://github.com/{repository}/releases"
    return {"configured": True, "latest": tag, "current": __version__, "update": newer(tag), "url": url}
