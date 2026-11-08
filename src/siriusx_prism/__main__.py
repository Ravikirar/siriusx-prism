"""Entry point: python -m siriusx_prism [--self-test | --version]."""
import sys
import threading


def run():
    from multiprocessing import freeze_support
    freeze_support()
    if "--version" in sys.argv:
        from . import DISPLAY_VERSION
        print("SiriusX Prism", DISPLAY_VERSION)
        return 0
    if "--self-test" in sys.argv:
        from .selftest import main as self_test
        return self_test()
    return launch()


def launch():
    import webview

    from . import APP_NAME
    from .api import Api
    from .engine import Engine
    from .keys import KeyStore
    from .ledger import Ledger
    from .optimizer import ReadyOnlySupervisor
    from .paths import data_root, ensure_writable, ui_root
    from .settings import SettingsStore

    if not _single_instance():
        return _fatal(f"{APP_NAME} is already open. Switch to the open window, or close it first.", icon=0x40)
    root = data_root()
    try:
        ensure_writable(root)
    except OSError:
        return _fatal(f"{APP_NAME} can't write to its data folder:\n\n{root}\n\n"
                      "Check that the folder isn't read-only or blocked by security software, "
                      "or put a file named portable.txt next to SiriusXPrism.exe to keep data beside the app.")
    supervisor = ReadyOnlySupervisor()
    state = {"ready": False, "warming": True}

    def warm():
        state["ready"] = supervisor.warm()
        state["warming"] = False

    threading.Thread(target=warm, name="prism-warmup", daemon=True).start()
    engine = Engine(settings_store=SettingsStore(root), keys=KeyStore(), ledger=Ledger(root),
                    supervisor=supervisor)
    api = Api(engine, data_root=root, worker_state=state)
    window = webview.create_window(f"{APP_NAME}", url=str(ui_root() / "index.html"), js_api=api,
                                   width=1240, height=820, min_size=(940, 640),
                                   background_color="#F6F4FB", text_select=True)
    api.attach(window)
    try:
        webview.start(private_mode=True, debug="--debug" in sys.argv)
    finally:
        engine.close()
    return 0


MUTEX_NAME = "Local\\SiriusXPrismSingleInstance"
_mutex = None


def _single_instance() -> bool:
    """One window per user, so two copies never race on the same spending ledger."""
    global _mutex
    if sys.platform != "win32":
        return True
    try:
        import ctypes
        kernel32 = ctypes.windll.kernel32
        _mutex = kernel32.CreateMutexW(None, False, MUTEX_NAME)
        return kernel32.GetLastError() != 183  # ERROR_ALREADY_EXISTS
    except Exception:  # noqa: BLE001 - never block startup on the guard itself
        return True


def _fatal(message, icon=0x10):
    try:
        import ctypes
        ctypes.windll.user32.MessageBoxW(None, message, "SiriusX Prism", icon)
    except Exception:  # noqa: BLE001 - not on Windows
        print(message, file=sys.stderr)
    return 1


def main():
    sys.exit(run())


if __name__ == "__main__":
    main()
