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

    from . import APP_NAME, DISPLAY_VERSION
    from .api import Api
    from .engine import Engine
    from .keys import KeyStore
    from .ledger import Ledger
    from .optimizer import ReadyOnlySupervisor
    from .paths import data_root, ensure_writable, ui_root
    from .settings import SettingsStore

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


def _fatal(message):
    try:
        import ctypes
        ctypes.windll.user32.MessageBoxW(None, message, "SiriusX Prism", 0x10)
    except Exception:  # noqa: BLE001 - not on Windows
        print(message, file=sys.stderr)
    return 1


def main():
    sys.exit(run())


if __name__ == "__main__":
    main()
