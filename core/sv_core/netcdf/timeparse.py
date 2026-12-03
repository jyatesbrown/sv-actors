"""ISO 8601 parsing for time constraints, including dates that only exist in non-standard calendars."""

from __future__ import annotations

import re
from datetime import UTC, datetime

from sv_core.errors import INVALID_INPUT, ActorError


def bad(message: str, fix: str) -> ActorError:
    return ActorError(INVALID_INPUT, message, fix)


_ISO_RE = re.compile(r"^\d{4}-\d{2}(-\d{2})?([T ]\d{2}(:\d{2}(:\d{2}(\.\d+)?)?)?)?(Z|[+-]\d{2}:?\d{2})?$")


def parse_iso(text: str) -> datetime:
    s = str(text).strip()
    if not _ISO_RE.match(s):
        raise bad(
            f"{text!r} is not an ISO 8601 date or date-time.", "Use a value like 2024-01-31 or 2024-01-31T12:00:00Z."
        )
    if re.match(r"^\d{4}-\d{2}$", s):
        s += "-01"
    s = s.replace(" ", "T")
    if s.endswith("Z"):
        s = s[:-1] + "+00:00"
    try:
        dt = datetime.fromisoformat(s)
    except ValueError as exc:
        # 360_day calendars have 30 February; parse fields manually and let the calendar validate.
        m = re.match(r"^(\d{4})-(\d{2})-(\d{2})(?:T(\d{2})(?::(\d{2})(?::(\d{2}))?)?)?", s)
        if not m:
            raise bad(f"{text!r} is not a valid date.", "Use a value like 2024-01-31T12:00:00Z.") from exc
        y, mo, d, h, mi, se = (int(g) if g else 0 for g in m.groups())
        if not (1 <= mo <= 12 and 1 <= d <= 31):
            raise bad(f"{text!r} is not a valid date.", "Use a value like 2024-01-31T12:00:00Z.") from exc
        return _LooseDate(y, mo, d, h, mi, se)
    # Naive UTC throughout, so date-only and offset-qualified bounds compare.
    return dt.astimezone(UTC).replace(tzinfo=None) if dt.tzinfo is not None else dt


class _LooseDate(datetime):
    """Placeholder for dates such as 30 February that only exist in non-standard calendars."""

    def __new__(cls, y, mo, d, h=0, mi=0, s=0):
        obj = datetime.__new__(cls, y, mo, min(d, 28), h, mi, s)
        obj._true_day = d
        return obj

    @property
    def day(self):  # type: ignore[override]
        return self._true_day
