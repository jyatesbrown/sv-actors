"""Structured errors an agent can act on: a stable code, a message and a concrete fix."""

from __future__ import annotations

from typing import Any

# Codes shared across Actors. Actors may add their own codes; keep them UPPER_SNAKE_CASE.
INVALID_INPUT = "INVALID_INPUT"
URL_NOT_ALLOWED = "URL_NOT_ALLOWED"
FETCH_FAILED = "FETCH_FAILED"
HTTP_ERROR = "HTTP_ERROR"
FILE_TOO_LARGE = "FILE_TOO_LARGE"
OUTPUT_TOO_LARGE = "OUTPUT_TOO_LARGE"
TIMEOUT = "TIMEOUT"
INTERNAL_ERROR = "INTERNAL_ERROR"


class ActorError(Exception):
    """An error with a machine-readable code, a human message and a suggested fix."""

    def __init__(self, code: str, message: str, fix: str, **details: Any) -> None:
        super().__init__(f"{code}: {message}")
        self.code = code
        self.message = message
        self.fix = fix
        self.details = details

    def to_record(self) -> dict[str, Any]:
        record: dict[str, Any] = {"error": self.code, "message": self.message, "fix": self.fix}
        if self.details:
            record["details"] = self.details
        return record

    def status_message(self, limit: int = 900) -> str:
        text = f"{self.code}: {self.message} Fix: {self.fix}"
        return text if len(text) <= limit else text[: limit - 3] + "..."


def internal_error(exc: BaseException) -> ActorError:
    return ActorError(
        INTERNAL_ERROR,
        f"Unexpected {type(exc).__name__}: {str(exc)[:300]}",
        "Retry once. If it fails again, report the input and this message to the Actor author.",
    )
