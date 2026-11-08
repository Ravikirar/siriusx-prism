"""The bridge the user interface calls. Every method returns plain JSON
and never raises: failures come back as {"error": {code, message}}."""
import os
import re
import sys
import threading
import webbrowser
from dataclasses import asdict
from datetime import date
from functools import wraps
from pathlib import Path

from . import DISPLAY_VERSION, __version__, documents, legacy, models, updates
from .errors import Code, PrismError

KEY_PATTERN = re.compile(r"[\x21-\x7e]{16,256}")
SAFE_LINKS = {
    "gemini_keys": "https://aistudio.google.com/apikey",
    "gemini_pricing": "https://ai.google.dev/gemini-api/docs/pricing",
    "inception_keys": "https://platform.inceptionlabs.ai/",
    "inception_docs": "https://docs.inceptionlabs.ai/",
    "homepage": "https://siriusxai.com/prism",
    "privacy": "https://siriusxai.com/prism/privacy",
}


def safe(method):
    @wraps(method)
    def wrapper(self, *args, **kwargs):
        try:
            return method(self, *args, **kwargs)
        except PrismError as error:
            return {"error": error.to_dict()}
        except Exception:  # noqa: BLE001 - never leak content through exceptions
            return {"error": PrismError(Code.INTERNAL).to_dict()}
    return wrapper


class Api:
    def __init__(self, engine, *, data_root: Path, worker_state=None):
        self._engine = engine
        self._data_root = data_root
        self._cancel = threading.Event()
        self._window = None
        self._worker_state = worker_state or {"ready": False, "warming": False}

    def attach(self, window):
        self._window = window

    # ----- state ---------------------------------------------------------
    def _key_status(self):
        keys = self._engine.keys
        return {provider: {"saved": keys.has(provider), "masked": keys.mask(keys.get(provider))}
                for provider in models.PROVIDERS}

    @safe
    def bootstrap(self):
        settings = self._engine.settings_store.load()
        today = date.today()
        catalog = []
        for profile in models.CATALOG:
            effective = models.with_override(profile, settings.price_overrides.get(
                f"{profile.provider}/{profile.model_id}"))
            item = models.describe(effective, today)
            item["custom_price"] = effective is not profile
            item["paused"] = f"{profile.provider}/{profile.model_id}" in settings.optimization_paused_models
            catalog.append(item)
        committed = self._engine.ledger.committed()
        config = updates.release_config()
        return {
            "version": __version__, "display_version": DISPLAY_VERSION,
            "settings": asdict(settings), "providers": models.PROVIDERS, "catalog": catalog,
            "prices_checked": models.PRICES_CHECKED,
            "keys": self._key_status(), "can_remember_keys": self._engine.keys.can_remember,
            "spend": {k: str(v) for k, v in committed.items()},
            "worker": dict(self._worker_state),
            "breakers": {p: b.seconds_left for p, b in self._engine.breakers.items()},
            "data_folder": str(self._data_root),
            "updates_configured": updates.configured(config),
            "platform": sys.platform,
        }

    @safe
    def save_settings(self, changes):
        if type(changes) is not dict:
            raise PrismError(Code.INVALID_REQUEST)
        changes = {k: v for k, v in changes.items() if k != "optimization_paused_models"}
        return {"settings": asdict(self._engine.settings_store.update(changes))}

    @safe
    def resume_optimization(self, provider, model_id):
        settings = self._engine.settings_store.load()
        name = f"{provider}/{model_id}"
        remaining = [m for m in settings.optimization_paused_models if m != name]
        settings = self._engine.settings_store.update({"optimization_paused_models": remaining})
        return {"settings": asdict(settings)}

    @safe
    def reset_breaker(self, provider):
        if provider not in self._engine.breakers:
            raise PrismError(Code.INVALID_REQUEST)
        self._engine.breakers[provider].reset()
        return {"ok": True}

    # ----- keys ----------------------------------------------------------
    @safe
    def set_key(self, provider, key, remember=True, test=True):
        if provider not in models.PROVIDERS or type(key) is not str:
            raise PrismError(Code.INVALID_REQUEST)
        key = key.strip()
        if not KEY_PATTERN.fullmatch(key):
            raise PrismError(Code.KEY_REJECTED)
        tested = None
        if test:
            tested = self._engine.test_key(provider, key)
        remembered = self._engine.keys.set(provider, key, remember=bool(remember))
        return {"ok": True, "remembered": remembered, "tested": tested, "keys": self._key_status()}

    @safe
    def delete_key(self, provider):
        if provider not in models.PROVIDERS:
            raise PrismError(Code.INVALID_REQUEST)
        self._engine.keys.delete(provider)
        return {"keys": self._key_status()}

    # ----- requests ------------------------------------------------------
    @safe
    def send(self, payload):
        self._cancel = threading.Event()
        result = self._engine.send(payload, self._cancel)
        result["spend"] = {k: str(v) for k, v in self._engine.ledger.committed().items()}
        return {"result": result}

    @safe
    def preview(self, payload):
        self._cancel = threading.Event()
        return {"preview": self._engine.preview(payload, self._cancel)}

    @safe
    def cancel(self):
        self._cancel.set()
        return {"ok": True}

    @safe
    def pick_documents(self):
        if self._window is None:
            return {"documents": [], "skipped": []}
        import webview  # noqa: PLC0415
        paths = self._window.create_file_dialog(webview.FileDialog.OPEN, allow_multiple=True,
            file_types=("Documents (*.txt;*.md;*.pdf;*.docx;*.csv;*.json;*.log;*.html;*.xml)",
                        "All files (*.*)"))
        return self._read_paths(paths or [])

    @safe
    def read_dropped(self, paths):
        if type(paths) is not list or len(paths) > 64:
            raise PrismError(Code.INVALID_REQUEST)
        return self._read_paths(paths)

    def _read_paths(self, paths):
        found, skipped = [], []
        for path in list(paths)[:64]:
            try:
                found.append(documents.read(path))
            except Exception:  # noqa: BLE001 - report only the file name
                skipped.append(Path(str(path)).name)
        return {"documents": found, "skipped": skipped}

    # ----- history -------------------------------------------------------
    @safe
    def history(self, limit=200, offset=0):
        return {"items": self._engine.ledger.history(int(limit), int(offset))}

    @safe
    def transcript(self, request_id):
        if type(request_id) is not str or len(request_id) > 64:
            raise PrismError(Code.INVALID_REQUEST)
        return {"transcript": self._engine.ledger.transcript(request_id)}

    @safe
    def summary(self, days=30):
        days = max(7, min(int(days), 365))
        value = self._engine.ledger.summary(days)
        value["spend"] = {k: str(v) for k, v in self._engine.ledger.committed().items()}
        return value

    @safe
    def export_csv(self):
        text = self._engine.ledger.export_csv()
        if self._window is None:
            return {"csv": text}
        import webview  # noqa: PLC0415
        target = self._window.create_file_dialog(webview.FileDialog.SAVE,
            save_filename=f"siriusx-prism-history-{date.today().isoformat()}.csv",
            file_types=("CSV file (*.csv)",))
        if not target:
            return {"saved": False}
        path = target if isinstance(target, str) else target[0]
        Path(path).write_text(text, encoding="utf-8", newline="")
        return {"saved": True}

    @safe
    def delete_transcripts(self):
        self._engine.ledger.delete_transcripts()
        return {"ok": True}

    @safe
    def delete_everything(self):
        self._engine.ledger.delete_everything()
        return {"ok": True}

    # ----- earlier beta spending -------------------------------------------
    def _legacy_summary(self, path):
        info = legacy.read(path)
        return info, {"path": str(path), "total_usd": str(info["total"]), "dispatches": info["dispatches"],
                      "imported": self._engine.ledger.legacy_imported(info["sha256"])}

    @safe
    def legacy_status(self):
        found = legacy.default_location()
        result = {"found": None, "carried_usd": str(self._engine.ledger.committed()["carried_usd"])}
        if found is not None:
            try:
                result["found"] = self._legacy_summary(found)[1]
            except PrismError:
                result["found"] = None
        return result

    @safe
    def import_legacy(self, use_found=True):
        if use_found:
            path = legacy.default_location()
        elif self._window is None:
            path = None
        else:
            import webview  # noqa: PLC0415
            chosen = self._window.create_file_dialog(webview.FileDialog.OPEN, allow_multiple=False,
                file_types=("SiriusX Prism beta ledger (spend.sqlite3)", "All files (*.*)"))
            path = (chosen[0] if isinstance(chosen, (list, tuple)) else chosen) if chosen else None
        if not path:
            return {"imported": False}
        info, summary = self._legacy_summary(path)
        added = self._engine.ledger.import_legacy(info["rows"], baseline=info["baseline"], sha256=info["sha256"])
        return {"imported": True, "file": summary, "added_usd": str(added["added_usd"]),
                "carried_usd": str(added["carried_usd"]),
                "spend": {k: str(v) for k, v in self._engine.ledger.committed().items()}}

    # ----- misc ----------------------------------------------------------
    @safe
    def check_updates(self):
        return updates.check(self._engine.session)

    @safe
    def open_link(self, name):
        url = SAFE_LINKS.get(name)
        if url is None and type(name) is str and updates.is_download_link(name):
            url = name
        if url is None:
            raise PrismError(Code.INVALID_REQUEST)
        webbrowser.open(url)
        return {"ok": True}

    @safe
    def open_data_folder(self):
        if sys.platform == "win32":
            os.startfile(self._data_root)  # noqa: S606 - user-requested local folder
        else:
            webbrowser.open(self._data_root.as_uri())
        return {"ok": True}

    @safe
    def worker_status(self):
        return {"worker": dict(self._worker_state)}
