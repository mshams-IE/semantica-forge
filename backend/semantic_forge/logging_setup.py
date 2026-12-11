"""Structured (JSON lines) logging with secret scrubbing."""
from __future__ import annotations

import json
import logging
import sys
from datetime import UTC, datetime

from semantic_forge.security.redaction import scrub_text


class JsonFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        out = {"ts": datetime.now(UTC).isoformat(timespec="milliseconds"), "level": record.levelname,
               "logger": record.name, "msg": scrub_text(record.getMessage(), _env_secrets())}
        if record.exc_info:
            out["exc"] = scrub_text(self.formatException(record.exc_info), _env_secrets())
        return json.dumps(out, ensure_ascii=False)


def _env_secrets() -> set[str]:
    try:
        from helios_cortex.settings import environment_secret_values
        return environment_secret_values()
    except Exception:  # noqa: BLE001
        return set()


def configure_logging(level: str = "INFO") -> None:
    root = logging.getLogger()
    if any(isinstance(h.formatter, JsonFormatter) for h in root.handlers):
        return
    handler = logging.StreamHandler(sys.stderr)   # stdout stays clean for CLI output (JSON)
    handler.setFormatter(JsonFormatter())
    root.handlers[:] = [handler]
    root.setLevel(level)
    logging.getLogger("uvicorn.access").setLevel(logging.WARNING)
