"""Input parsing and validation. Every problem becomes an INVALID_INPUT error with a concrete fix."""

from __future__ import annotations

import math
import re
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any

from sv_core.errors import INVALID_INPUT, ActorError

from .config import DEFAULT_MAX_ROWS, HARD_LIMITS

MODES = ("inspect", "convert")
LAYOUTS = ("long", "wide")
FORMATS = ("csv", "parquet", "json", "ndjson")
AXIS_ALIASES = {
    "lon": "longitude",
    "longitude": "longitude",
    "x": "longitude",
    "lat": "latitude",
    "latitude": "latitude",
    "y": "latitude",
    "time": "time",
    "t": "time",
    "vertical": "vertical",
    "z": "vertical",
    "depth": "vertical",
    "level": "vertical",
    "pressure": "vertical",
}


def bad(message: str, fix: str, **details: Any) -> ActorError:
    return ActorError(INVALID_INPUT, message, fix, **details)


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


@dataclass
class Request:
    mode: str = "inspect"
    file_url: str | None = None
    file: str | None = None
    variables: list[str] | None = None
    bbox: tuple[float, float, float, float] | None = None
    time_range: tuple[str | None, str | None] | None = None
    vertical_range: tuple[float | None, float | None] | None = None
    stride: dict[str, int] = field(default_factory=dict)
    layout: str = "long"
    output_format: str = "csv"
    gzip: bool = False
    include_stats: bool = False
    max_rows: int = DEFAULT_MAX_ROWS
    drop_missing: bool = False
    health_check: dict | None = None

    @property
    def source(self) -> str:
        return self.file_url or self.file or ""


def _num(value: Any, what: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
        raise bad(f"{what} must be a finite number, got {value!r}.", f"Provide a number for {what}.")
    return float(value)


def _range(raw: Any, what: str, example: str) -> tuple[Any, Any]:
    if isinstance(raw, str) and "/" in raw:
        raw = raw.split("/", 1)
    if isinstance(raw, dict):
        raw = [raw.get("start", raw.get("min")), raw.get("end", raw.get("max"))]
    if not isinstance(raw, (list, tuple)) or len(raw) != 2:
        raise bad(f"{what} must be a list of two values.", f"Use for example {example}.")
    return raw[0] if raw[0] not in ("", "..") else None, raw[1] if raw[1] not in ("", "..") else None


def parse_input(raw: dict[str, Any] | None) -> Request:
    raw = dict(raw or {})
    req = Request()
    mode = raw.get("mode") or "inspect"
    if mode not in MODES:
        raise bad(f"mode must be one of {', '.join(MODES)}, got {mode!r}.", "Set mode to inspect or convert.")
    req.mode = mode
    req.file_url = (raw.get("fileUrl") or "").strip() or None
    req.file = (raw.get("file") or "").strip() or None
    req.health_check = raw.get("healthCheck") or None
    if not req.file_url and not req.file and not req.health_check:
        raise bad("No file given.", "Set fileUrl to an http(s) or OPeNDAP URL, or upload a file in the file field.")
    if req.file_url and req.file:
        raise bad("Both fileUrl and file are set.", "Set only one of fileUrl or file.")

    variables = raw.get("variables")
    if isinstance(variables, str):
        variables = [v.strip() for v in variables.split(",") if v.strip()]
    if variables:
        if not isinstance(variables, list) or not all(isinstance(v, str) and v for v in variables):
            raise bad("variables must be a list of variable names.", 'Use for example ["sst", "ice"].')
        req.variables = list(dict.fromkeys(variables))

    if raw.get("bbox") not in (None, []):
        b = raw["bbox"]
        if not isinstance(b, (list, tuple)) or len(b) != 4:
            raise bad("bbox must be [minLon, minLat, maxLon, maxLat].", "Use for example [-80, 20, -60, 40].")
        min_lon, min_lat, max_lon, max_lat = (_num(v, "bbox value") for v in b)
        if not (-180 <= min_lon <= 180 and -180 <= max_lon <= 180):
            raise bad(
                "bbox longitudes must be in -180..180.",
                "Give longitudes in -180..180; files stored in 0..360 are converted automatically. "
                "For a box crossing the antimeridian use minLon > maxLon, e.g. [170, -10, -170, 10].",
            )
        if not (-90 <= min_lat <= max_lat <= 90):
            raise bad("bbox latitudes must satisfy -90 <= minLat <= maxLat <= 90.", "Swap or fix the latitude values.")
        req.bbox = (min_lon, min_lat, max_lon, max_lat)

    if raw.get("timeRange") not in (None, [], ""):
        start, end = _range(raw["timeRange"], "timeRange", '["2024-01-01", "2024-01-31T23:59:59Z"]')
        for t in (start, end):
            if t is not None:
                parse_iso(t)
        if start is None and end is None:
            raise bad("timeRange has no start or end.", "Give at least one ISO 8601 date.")
        if start is not None and end is not None and parse_iso(start) > parse_iso(end):
            raise bad("timeRange start is after its end.", "Swap the two dates.")
        req.time_range = (start, end)

    if raw.get("verticalRange") not in (None, []):
        lo, hi = _range(raw["verticalRange"], "verticalRange", "[0, 100]")
        lo = None if lo is None else _num(lo, "verticalRange min")
        hi = None if hi is None else _num(hi, "verticalRange max")
        if lo is not None and hi is not None and lo > hi:
            lo, hi = hi, lo
        req.vertical_range = (lo, hi)

    stride = raw.get("stride") or {}
    if not isinstance(stride, dict):
        raise bad("stride must be an object of dimension name to step.", 'Use for example {"lat": 4, "lon": 4}.')
    for k, v in stride.items():
        if isinstance(v, bool) or not isinstance(v, int) or v < 1:
            raise bad(f"stride for {k!r} must be a positive integer.", 'Use for example {"lat": 4, "lon": 4}.')
        if v > 1:
            req.stride[str(k)] = v

    layout = raw.get("layout") or "long"
    if layout not in LAYOUTS:
        raise bad(f"layout must be long or wide, got {layout!r}.", "Set layout to long or wide.")
    req.layout = layout
    fmt = (raw.get("outputFormat") or "csv").lower()
    if fmt not in FORMATS:
        raise bad(
            f"outputFormat must be one of {', '.join(FORMATS)}.", "Set outputFormat to csv, parquet, json or ndjson."
        )
    req.output_format = fmt
    req.gzip = bool(raw.get("gzip", False))
    req.include_stats = bool(raw.get("includeStats", False))
    req.drop_missing = bool(raw.get("dropMissing", False))

    max_rows = raw.get("maxRows", DEFAULT_MAX_ROWS)
    if max_rows in (None, 0):
        max_rows = DEFAULT_MAX_ROWS
    if isinstance(max_rows, bool) or not isinstance(max_rows, int) or max_rows < 1:
        raise bad("maxRows must be a positive integer.", f"Use a value up to {HARD_LIMITS.max_output_rows:,}.")
    if max_rows > HARD_LIMITS.max_output_rows:
        raise bad(
            f"maxRows {max_rows:,} is above the hard limit of {HARD_LIMITS.max_output_rows:,}.",
            f"Use maxRows up to {HARD_LIMITS.max_output_rows:,} and narrow the subset.",
        )
    req.max_rows = max_rows
    return req
