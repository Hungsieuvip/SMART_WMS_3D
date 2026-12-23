"""Structured JSON and Console Logging configuration with secret redaction."""

from __future__ import annotations

import json
import logging
import re
import sys
from datetime import UTC, datetime
from typing import Any

_BEARER_RE = re.compile(r"(Bearer\s+)[A-Za-z0-9\-._~+/]+=*", re.IGNORECASE)
_URL_TOKEN_RE = re.compile(
    r"([?&](?:token|reset_token|access_token|refresh_token|ticket)=)([^&\s\"'#]+)",
    re.IGNORECASE,
)
_SECRET_KV_RE = re.compile(
    r"""(["']?(?:password|passwd|secret|token|jwt|api_key|reset_token|access_token|refresh_token)["']?\s*[=:]\s*["']?)([^\s,;\"'&}]+)""",
    re.IGNORECASE,
)


_SENSITIVE_KEY_RE = re.compile(r"(password|passwd|secret|token|jwt|api_key|authorization)", re.IGNORECASE)


def _redact_text(text: str) -> str:
    msg = _BEARER_RE.sub(r"\1[REDACTED]", text)
    msg = _URL_TOKEN_RE.sub(r"\1[REDACTED]", msg)
    return _SECRET_KV_RE.sub(r"\1[REDACTED]", msg)


def _redact_value(value: Any) -> Any:
    if isinstance(value, str):
        return _redact_text(value)
    if isinstance(value, dict):
        return {
            k: ("[REDACTED]" if isinstance(k, str) and _SENSITIVE_KEY_RE.search(k) else _redact_value(v))
            for k, v in value.items()
        }
    if isinstance(value, tuple):
        return tuple(_redact_value(item) for item in value)
    if isinstance(value, list):
        return [_redact_value(item) for item in value]
    return value


class SensitiveDataFilter(logging.Filter):
    """Redact credentials, JWT tokens, and passwords in formatted message and exception text."""

    def filter(self, record: logging.LogRecord) -> bool:
        try:
            rendered = record.getMessage()
        except Exception:
            rendered = str(record.msg)
        record.msg = _redact_text(rendered)
        record.args = None
        if record.exc_text:
            record.exc_text = _redact_text(record.exc_text)
        return True


class JsonLogFormatter(logging.Formatter):
    """Single-line structured JSON formatter for production containers."""

    def format(self, record: logging.LogRecord) -> str:
        payload: dict[str, Any] = {
            "timestamp": datetime.now(UTC).isoformat().replace("+00:00", "Z"),
            "level": record.levelname,
            "logger": record.name,
            "message": _redact_text(record.getMessage()),
        }
        for key in ("request_id", "method", "path", "status_code", "duration_ms", "client_ip"):
            val = getattr(record, key, None)
            if val is not None:
                payload[key] = val
        if record.exc_info:
            payload["exception"] = _redact_text(self.formatException(record.exc_info))
        return json.dumps(payload, ensure_ascii=False)


class ConsoleLogFormatter(logging.Formatter):
    """Human-readable formatter for local development."""

    def format(self, record: logging.LogRecord) -> str:
        req_id = getattr(record, "request_id", None)
        prefix = f"[{req_id}] " if req_id else ""
        base = f"{self.formatTime(record, '%Y-%m-%d %H:%M:%S')} | {record.levelname:<7s} | {record.name} | {prefix}{_redact_text(record.getMessage())}"
        if record.exc_info:
            base += "\n" + _redact_text(self.formatException(record.exc_info))
        return base


def setup_logging(level: str = "INFO", log_format: str = "json") -> None:
    """Configure application, Uvicorn, and SQLAlchemy logging cleanly."""
    normalized_level = getattr(logging, level.upper(), logging.INFO)
    handler = logging.StreamHandler(sys.stdout)
    handler.setLevel(normalized_level)
    handler.addFilter(SensitiveDataFilter())
    if log_format.strip().lower() == "console":
        handler.setFormatter(ConsoleLogFormatter())
    else:
        handler.setFormatter(JsonLogFormatter())

    root_logger = logging.getLogger()
    root_logger.handlers.clear()
    root_logger.setLevel(normalized_level)
    root_logger.addHandler(handler)

    for logger_name in ("uvicorn", "uvicorn.error", "wms.access"):
        lgr = logging.getLogger(logger_name)
        lgr.handlers.clear()
        lgr.setLevel(normalized_level)
        lgr.propagate = True

    # Prevent duplicate default uvicorn.access lines since HTTP middleware emits access records.
    uvicorn_access = logging.getLogger("uvicorn.access")
    uvicorn_access.handlers.clear()
    uvicorn_access.propagate = False
    uvicorn_access.setLevel(logging.WARNING)

    logging.getLogger("sqlalchemy.engine").setLevel(
        logging.INFO if normalized_level == logging.DEBUG else logging.WARNING
    )

