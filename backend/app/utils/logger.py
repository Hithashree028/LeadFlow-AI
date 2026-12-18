"""Structured logging configuration with automatic PII redaction."""

import json
import logging
from datetime import datetime, timezone

from app.config import get_settings
from app.utils.masking import mask_pii_in_text


class PIISafeFormatter(logging.Formatter):
    """JSON-lines log formatter that masks emails and phone numbers."""

    def format(self, record: logging.LogRecord) -> str:
        message = mask_pii_in_text(record.getMessage())
        payload = {
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "level": record.levelname,
            "logger": record.name,
            "message": message,
        }
        if hasattr(record, "extra_data") and isinstance(record.extra_data, dict):
            safe_extra = {
                k: mask_pii_in_text(str(v)) if isinstance(v, str) else v
                for k, v in record.extra_data.items()
            }
            payload["context"] = safe_extra
        if record.exc_info:
            payload["exception"] = mask_pii_in_text(self.formatException(record.exc_info))
        return json.dumps(payload, ensure_ascii=False)


def get_logger(name: str) -> logging.Logger:
    """Return a configured logger with PII-safe formatting."""
    logger = logging.getLogger(name)
    if not logger.handlers:
        handler = logging.StreamHandler()
        handler.setFormatter(PIISafeFormatter())
        logger.addHandler(handler)
        logger.propagate = False
    level_name = get_settings().LOG_LEVEL.upper()
    logger.setLevel(getattr(logging, level_name, logging.INFO))
    return logger
