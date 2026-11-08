"""One invocation per spawned worker. IPC only; sanitized fixed replies."""
import faulthandler
import importlib
import logging
import os
import sys
from .codec import encode, decode

ACTIVE_CONNECTION = None  # Worker-local invocation pipe; never set in the parent.


def worker_main(connection):
    global ACTIVE_CONNECTION
    # Suppress Python and native stdout/stderr before importing extension code.
    # The OS null device stores no bytes; no payload/crash files are generated.
    with open(os.devnull, "w", encoding="utf-8") as null:
        os.dup2(null.fileno(), 1); os.dup2(null.fileno(), 2)
        sys.stdout = null; sys.stderr = null
        logging.disable(logging.CRITICAL)
        faulthandler.disable()
        sys.dont_write_bytecode = True
        if sys.platform != "win32":
            os.setsid()
            try:
                import resource
                resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
            except (ImportError, OSError, ValueError):
                pass
        try:
            ACTIVE_CONNECTION = connection
            connection.send_bytes(b'READY')
            envelope = decode(connection.recv_bytes(64 * 1024 * 1024))
            function = importlib.import_module(envelope["module"])
            for part in envelope["function"].split("."):
                function = getattr(function, part)
            if not callable(function):
                raise ValueError("Invalid plugin handler")
            connection.send_bytes(b'STARTED')
            value = function(envelope["value"])
            # JSON refuses arbitrary Python objects, nonfinite numbers, and
            # cyclic containers. No pickle result or plugin exception crosses IPC.
            try:
                encoded = encode({"ok": True, "value": value})
            except Exception:
                connection.send_bytes(b'{"ok":false,"code":"PLUGIN_INVALID_RESULT"}')
                return
            if len(encoded) > envelope["max_result_bytes"]:
                connection.send_bytes(b'{"ok":false,"code":"PLUGIN_INVALID_RESULT"}')
            else:
                connection.send_bytes(encoded)
        except BaseException:
            try:
                connection.send_bytes(b'{"ok":false,"code":"PLUGIN_WORKER_FAILED"}')
            except BaseException:
                pass
        finally:
            ACTIVE_CONNECTION = None
            connection.close()
