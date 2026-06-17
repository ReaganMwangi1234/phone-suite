"""Structured (JSON-line) logging configuration (PLAN.md §P8).

`logger.info("call placed", extra={"call_id": 5, "e164": "+1..."})` emits one
JSON object per line — easy to grep in dev and to ship to a log pipeline later.
"""

from __future__ import annotations

import json
import logging
import sys
from typing import Any

# LogRecord attributes that are not user-supplied "extra" fields.
_STANDARD = set(
    logging.makeLogRecord({}).__dict__.keys()
) | {"message", "asctime", "taskName"}


class JsonFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        payload: dict[str, Any] = {
            "ts": self.formatTime(record),
            "level": record.levelname,
            "logger": record.name,
            "msg": record.getMessage(),
        }
        for key, value in record.__dict__.items():
            if key not in _STANDARD and not key.startswith("_"):
                payload[key] = value
        if record.exc_info:
            payload["exc"] = self.formatException(record.exc_info)
        return json.dumps(payload, default=str)


def configure_logging(level: str = "INFO") -> None:
    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(JsonFormatter())
    root = logging.getLogger()
    root.handlers = [handler]
    root.setLevel(level.upper())
    # Uvicorn's access log is noisy alongside structured logs; keep warnings+.
    logging.getLogger("uvicorn.access").setLevel(logging.WARNING)
