"""Optional update check. One anonymous GET for a small JSON manifest on
siriusxai.com; no user data, keys, prompts or identifiers are sent."""
import json
import re
from pathlib import Path

from . import __version__, http
from .errors import PrismError
from .paths import bundle_root

DOWNLOAD_PREFIX = "https://siriusxai.com/"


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


def configured(config: dict | None = None) -> bool:
    url = (config if config is not None else release_config()).get("update_manifest", "")
    return type(url) is str and url.startswith(DOWNLOAD_PREFIX)


def is_download_link(url: str) -> bool:
    return (type(url) is str and url.startswith(DOWNLOAD_PREFIX) and len(url) < 300
            and re.fullmatch(r"https://siriusxai\.com/[A-Za-z0-9/._~%-]*", url) is not None)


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
    config = release_config()
    if not configured(config):
        return {"configured": False}
    try:
        value = http.get_json(session, config["update_manifest"], {"accept": "application/json"})
    except PrismError as error:
        return {"configured": True, "error": error.to_dict()}
    latest = value.get("version", "") if type(value) is dict else ""
    url = value.get("download", "") if type(value) is dict else ""
    if type(latest) is not str or _parse(latest) is None:
        return {"configured": True, "error": {"code": "RESPONSE_INVALID", "message": "Update information was unreadable."}}
    if not is_download_link(url):
        url = config.get("homepage", DOWNLOAD_PREFIX + "prism")
    return {"configured": True, "latest": latest, "current": __version__, "update": newer(latest), "url": url}
