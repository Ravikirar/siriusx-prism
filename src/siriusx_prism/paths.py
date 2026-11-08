"""Per-user data location. Separate from the owner-only beta's state folder."""
import os
import sys
from pathlib import Path

FOLDER = "SiriusX Prism"


def bundle_root() -> Path:
    frozen = getattr(sys, "_MEIPASS", None)
    return Path(frozen) if frozen else Path(__file__).resolve().parent


def ui_root() -> Path:
    return bundle_root() / "ui" if getattr(sys, "_MEIPASS", None) else Path(__file__).resolve().parent / "ui"


def _portable_root() -> Path | None:
    """A file named portable.txt beside the executable keeps data beside it."""
    if getattr(sys, "frozen", False):
        exe_dir = Path(sys.executable).resolve().parent
        if (exe_dir / "portable.txt").is_file():
            return exe_dir / "data"
    return None


def data_root(override: str | os.PathLike | None = None) -> Path:
    if override:
        return Path(override)
    env = os.environ.get("SIRIUSX_PRISM_HOME")
    if env:
        return Path(env)
    portable = _portable_root()
    if portable:
        return portable
    if sys.platform == "win32":
        base = os.environ.get("LOCALAPPDATA") or str(Path.home() / "AppData" / "Local")
        return Path(base) / FOLDER
    if sys.platform == "darwin":
        return Path.home() / "Library" / "Application Support" / FOLDER
    return Path(os.environ.get("XDG_DATA_HOME", Path.home() / ".local" / "share")) / "siriusx-prism"


def ensure_writable(root: Path) -> Path:
    """Create the folder and prove it is writable, or raise OSError."""
    root.mkdir(parents=True, exist_ok=True)
    probe = root / ".write-test"
    probe.write_text("ok", encoding="utf-8")
    probe.unlink()
    return root
