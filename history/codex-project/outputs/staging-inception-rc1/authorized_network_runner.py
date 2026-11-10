"""Same user-approved manual run, on an outbound-network-permitted host path.

The sandbox-blocked dispatch is archived; its reservation is never released.
No HTTP retry loop or credentials in arguments/files/environment are introduced.
"""
from pathlib import Path
import sys
import checkpoint_investigation as c
import staging as s

ROOT = s.ROOT / "run/checkpoint-network-permitted"


def prepare(source=c.STREAM_CONTINUATION, destination=ROOT):
    destination = Path(destination)
    if (destination / "checkpoint.json").exists():
        return c.load(destination)
    checkpoint, failed_state = c.load(source)
    if failed_state["status"] != "STOPPED" or failed_state["stop_reason"] != "NETWORK_ERROR" or failed_state["next_step"] != 10:
        raise s.StagingStop("HARNESS_FAILED")
    failed = c.Observation(**failed_state["observations"][-1])
    if (failed.case, failed.route, failed.stream, failed.http_status, failed.error) != ("A", "DIRECT", True, None, "NETWORK_ERROR"):
        raise s.StagingStop("HARNESS_FAILED")
    if any(r["error"] != "NONE" for r in failed_state["observations"][:-1]):
        raise s.StagingStop("HARNESS_FAILED")
    state = dict(failed_state, status="READY", next_step=9, stop_reason="NONE",
                 observations=failed_state["observations"][:-1])
    c.atomic_json(destination / "checkpoint.json", checkpoint)
    c.atomic_json(destination / "state.json", state)
    return c.load(destination)


if __name__ == "__main__":
    if "--prepare" in sys.argv:
        try:
            prepare()
        except Exception:
            print("NETWORK_PATH_PREPARATION_STOPPED")
            raise SystemExit(2) from None
        sys.argv.remove("--prepare")
        sys.argv.append("--check")
    # Reuse the exact tested hidden-prompt CLI, lock, caps and no-retry runner.
    c.STREAM_CONTINUATION = ROOT
    sys.argv.append("--stream-continuation")
    raise SystemExit(c.main())
