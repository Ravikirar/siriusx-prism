"""Fixed operational events. Never format messages, arguments, paths, or tracebacks."""
from datetime import datetime, timezone
import json
import logging


class MetadataFormatter(logging.Formatter):
    def format(self, record):
        return json.dumps({"timestamp_bucket": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:00Z"),
            "component": "siriusx", "level": record.levelname if record.levelname in
            {"DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"} else "INFO", "event": "PROCESS_STATUS"}, separators=(",", ":"))


def configure_logging(level="INFO"):
    handler = logging.StreamHandler()
    handler.setFormatter(MetadataFormatter())
    root = logging.getLogger()
    root.handlers[:] = [handler]
    root.setLevel(level)
    for name in ("uvicorn", "uvicorn.error"):
        logger = logging.getLogger(name)
        logger.handlers.clear()
        logger.propagate = True
    logging.getLogger("uvicorn.access").disabled = True
