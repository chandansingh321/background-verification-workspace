"""Application logging with automatic PII and credential redaction."""

import logging
import re
from typing import Any

_AADHAAR_PATTERN = re.compile(r"\b(\d{4})[\s-]?(\d{4})[\s-]?(\d{4})\b")
_PAN_PATTERN = re.compile(r"\b([A-Za-z]{5})(\d{4})([A-Za-z])\b")
_DB_URL_CREDS_PATTERN = re.compile(r"(postgresql(?:\+\w+)?://[^:]+:)[^@]+(@)")
_SENSITIVE_KEYS = {
    "password",
    "password_hash",
    "token",
    "access_token",
    "secret",
    "api_key",
    "jwt_secret_key",
    "document_encryption_key",
    "aadhaar",
    "aadhaar_number",
    "pan",
    "pan_number",
}


def mask_sensitive_text(text: str) -> str:
    """Redact Aadhaar, PAN, and database credentials from log messages."""
    masked = _DB_URL_CREDS_PATTERN.sub(r"\1***\2", text)
    masked = _AADHAAR_PATTERN.sub(r"XXXX-XXXX-\3", masked)
    masked = _PAN_PATTERN.sub(lambda m: f"XXXXX****{m.group(3).upper()}", masked)
    return masked


def mask_identifier(value: str | None, visible_suffix: int = 4) -> str | None:
    """Mask an identifier, keeping only the trailing characters visible."""
    if not value:
        return value
    cleaned = value.strip()
    if len(cleaned) <= visible_suffix:
        return "*" * len(cleaned)
    return ("X" * (len(cleaned) - visible_suffix)) + cleaned[-visible_suffix:]


def sanitize_mapping(payload: Any) -> Any:
    """Recursively mask sensitive keys and PII strings inside structured payloads."""
    if isinstance(payload, dict):
        sanitized: dict[str, Any] = {}
        for key, value in payload.items():
            key_lower = str(key).lower()
            if key_lower in _SENSITIVE_KEYS:
                if isinstance(value, str) and ("aadhaar" in key_lower or "pan" in key_lower):
                    sanitized[key] = mask_identifier(value)
                else:
                    sanitized[key] = "***REDACTED***"
            else:
                sanitized[key] = sanitize_mapping(value)
        return sanitized
    if isinstance(payload, list):
        return [sanitize_mapping(item) for item in payload]
    if isinstance(payload, tuple):
        return tuple(sanitize_mapping(item) for item in payload)
    if isinstance(payload, str):
        return mask_sensitive_text(payload)
    return payload


class PIIRedactionFilter(logging.Filter):
    """Logging filter that strips sensitive identifiers from log records."""

    def filter(self, record: logging.LogRecord) -> bool:
        if isinstance(record.msg, str):
            record.msg = mask_sensitive_text(record.msg)
        if record.args:
            if isinstance(record.args, tuple):
                record.args = tuple(sanitize_mapping(arg) for arg in record.args)
            elif isinstance(record.args, dict):
                record.args = sanitize_mapping(record.args)
        return True


def configure_logging(level: str = "INFO") -> logging.Logger:
    """Configure application logger and attach PII redaction filter."""
    redaction_filter = PIIRedactionFilter()
    root_logger = logging.getLogger("bgv_agent")
    root_logger.setLevel(getattr(logging, level.upper(), logging.INFO))
    if not root_logger.handlers:
        handler = logging.StreamHandler()
        formatter = logging.Formatter(
            "%(asctime)s | %(levelname)s | %(name)s | %(message)s"
        )
        handler.setFormatter(formatter)
        handler.addFilter(redaction_filter)
        root_logger.addHandler(handler)

    for logger_name in ("uvicorn.error", "uvicorn.access", "sqlalchemy.engine"):
        ext_logger = logging.getLogger(logger_name)
        if not any(isinstance(f, PIIRedactionFilter) for f in ext_logger.filters):
            ext_logger.addFilter(redaction_filter)

    return root_logger
