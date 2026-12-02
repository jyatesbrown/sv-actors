"""Size, row and time guards shared by Actors."""

from __future__ import annotations

import time
from dataclasses import dataclass
from typing import Any

from .errors import FILE_TOO_LARGE, OUTPUT_TOO_LARGE, TIMEOUT, ActorError

GB = 1024**3
MB = 1024**2


@dataclass(frozen=True)
class Limits:
    max_input_bytes: int = 2 * GB
    max_output_rows: int = 5_000_000
    run_timeout_s: int = 900
    # Stop this many seconds before the platform timeout so a structured error can still be written.
    timeout_margin_s: int = 60
    small_result_rows: int = 10_000


def human_bytes(n: int | float | None) -> str:
    if n is None:
        return "unknown size"
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if abs(n) < 1024 or unit == "TB":
            return f"{n:.0f} {unit}" if unit == "B" else f"{n:.1f} {unit}"
        n /= 1024
    return f"{n} B"


def check_input_size(size: int | None, limit: int, fix: str = "") -> None:
    if size is not None and size > limit:
        raise ActorError(
            FILE_TOO_LARGE,
            f"The input is {human_bytes(size)}; the limit is {human_bytes(limit)}.",
            fix or "Use a smaller file, or an OPeNDAP URL so only the requested subset is downloaded.",
            sizeBytes=size,
            limitBytes=limit,
        )


def check_rows(estimate: int, limit: int, suggestion: dict[str, Any] | None = None, fix: str = "") -> None:
    if estimate > limit:
        details: dict[str, Any] = {"estimatedRows": estimate, "limitRows": limit}
        if suggestion is not None:
            details["suggestedInput"] = suggestion
        raise ActorError(
            OUTPUT_TOO_LARGE,
            f"The request would produce about {estimate:,} rows; the limit is {limit:,}.",
            fix or f"Narrow the request; estimated {estimate:,} rows, limit {limit:,}.",
            **details,
        )


class Deadline:
    """Wall-clock budget for a run. ``check()`` raises TIMEOUT once the budget is spent."""

    def __init__(self, seconds: float, clock=time.monotonic) -> None:
        self._clock = clock
        self._end = clock() + seconds
        self.seconds = seconds

    def remaining(self) -> float:
        return self._end - self._clock()

    def expired(self) -> bool:
        return self.remaining() <= 0

    def check(self, what: str = "the request") -> None:
        if self.expired():
            raise ActorError(
                TIMEOUT,
                f"Processing {what} did not finish within {self.seconds:.0f} seconds.",
                "Narrow the request (fewer variables, a bbox, a shorter time range or a stride).",
            )
