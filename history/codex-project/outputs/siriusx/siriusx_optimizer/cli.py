"""Lightweight console bootstrap, safe to re-import in a spawned worker.

Keep ASGI imports inside main: multiprocessing replays the console script before
entering the isolated worker, even though it does not call the script's main.
"""


def main():
    from .runtime import main as serve
    serve()
