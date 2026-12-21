from __future__ import annotations

import json
import logging
import re
from typing import Any

_CONTROL_CHAR_RE = re.compile(r"[\r\n\x00-\x1f\x7f]")
_SENSITIVE_KEY_RE = re.compile(
    r"(password|passcode|token|secret|authorization|cookie|set-cookie|csrf|_hash$|^hash$|dsn|api_key)",
    re.IGNORECASE,
)
_URL_CREDENTIAL_RE = re.compile(r"(://[^:/@\s]+:)[^@\s]+(@)")


def sanitize_log_text(value: str | None, *, max_length: int = 256) -> str | None:
    """Strip CR/LF and terminal control characters from untrusted values to prevent log injection."""
    if value is None:
        return None
    cleaned = _CONTROL_CHAR_RE.sub(" ", value).strip()
    cleaned = _URL_CREDENTIAL_RE.sub(r"\1***\2", cleaned)
    if len(cleaned) > max_length:
        return cleaned[:max_length]
    return cleaned


def redact_mapping(data: dict[str, Any] | None) -> dict[str, Any]:
    """Recursively mask sensitive keys and URL credentials before logging or persisting metadata."""
    if not data:
        return {}
    redacted: dict[str, Any] = {}
    for key, val in data.items():
        clean_key = sanitize_log_text(str(key), max_length=64) or "key"
        if _SENSITIVE_KEY_RE.search(clean_key):
            redacted[clean_key] = "[REDACTED]"
        elif isinstance(val, dict):
            redacted[clean_key] = redact_mapping(val)
        elif isinstance(val, str):
            redacted[clean_key] = sanitize_log_text(val, max_length=256)
        elif isinstance(val, (list, tuple)):
            redacted[clean_key] = [
                redact_mapping(x) if isinstance(x, dict) else (sanitize_log_text(x) if isinstance(x, str) else x)
                for x in val[:20]
            ]
        else:
            redacted[clean_key] = val
    return redacted


class StructuredJsonFormatter(logging.Formatter):
    """Sanitized single-line JSON log formatter safe for security audit streams."""

    def format(self, record: logging.LogRecord) -> str:
        payload: dict[str, Any] = {
            "ts": self.formatTime(record, datefmt="%Y-%m-%dT%H:%M:%SZ"),
            "level": record.levelname,
            "logger": record.name,
            "message": sanitize_log_text(record.getMessage(), max_length=512),
        }
        extra_fields = getattr(record, "security_fields", None)
        if isinstance(extra_fields, dict):
            payload["fields"] = redact_mapping(extra_fields)
        return json.dumps(payload, separators=(",", ":"), ensure_ascii=True)


def get_security_logger() -> logging.Logger:
    logger = logging.getLogger("siriusos.security")
    if not logger.handlers:
        handler = logging.StreamHandler()
        handler.setFormatter(StructuredJsonFormatter())
        logger.addHandler(handler)
        logger.setLevel(logging.INFO)
        logger.propagate = False
    return logger


def get_api_logger() -> logging.Logger:
    logger = logging.getLogger("siriusos.api")
    if not logger.handlers:
        handler = logging.StreamHandler()
        handler.setFormatter(StructuredJsonFormatter())
        logger.addHandler(handler)
        logger.setLevel(logging.INFO)
        logger.propagate = False
    return logger
