"""Error codes and per-row statuses of this Actor (shared codes live in sv_core.errors)."""

LIMIT_EXCEEDED = "LIMIT_EXCEEDED"

# Row statuses. Only OK rows are charged.
OK = "OK"
KEY_MISSING = "KEY_MISSING"
KEY_INVALID = "KEY_INVALID"
QUOTA_EXCEEDED = "QUOTA_EXCEEDED"
ENGINE_ERROR = "ENGINE_ERROR"
SKIPPED_TIMEOUT = "SKIPPED_TIMEOUT"
SKIPPED_CHARGE_LIMIT = "SKIPPED_CHARGE_LIMIT"


class EngineError(Exception):
    """A failed engine call. ``status`` is a row status; ``fatal`` stops further calls with the same key."""

    def __init__(self, status: str, message: str, fatal: bool = False) -> None:
        super().__init__(message)
        self.status = status
        self.message = message
        self.fatal = fatal
