"""Structured log lines that work with or without the Apify SDK."""

from __future__ import annotations

import json
import logging
from typing import Any


def get_logger(name: str = "sv") -> logging.Logger:
    try:
        from apify import Actor

        return Actor.log
    except Exception:  # pragma: no cover - apify not installed
        logger = logging.getLogger(name)
        if not logger.handlers:
            logging.basicConfig(level=logging.INFO)
        return logger


def log_event(logger: logging.Logger, name: str, **fields: Any) -> None:
    """Log one event as ``event {json}`` so runs can be grepped and parsed later."""
    logger.info("%s %s", name, json.dumps(fields, default=str, sort_keys=True))
