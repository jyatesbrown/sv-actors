"""Input parsing and validation. Over-limit input fails here, before any request and with no charge."""

from __future__ import annotations

import math
import re
from dataclasses import dataclass, field
from typing import Any

from sv_core.errors import INVALID_INPUT, ActorError
from sv_core.netcdf.timeparse import parse_iso

from .config import FORMATS, MAX_POINTS, MAX_TIMESTAMPS, METHODS
from .errors import LIMIT_EXCEEDED


def bad(message: str, fix: str, **details: Any) -> ActorError:
    return ActorError(INVALID_INPUT, message, fix, **details)


@dataclass
class Point:
    id: str
    lat: float
    lon: float
    depth: float | None = None


@dataclass
class Request:
    source_url: str
    variable: str
    points: list[Point]
    timestamps: list[str] | None = None
    time_range: tuple[str, str] | None = None
    method: str = "nearest"
    output_format: str = "json"
    health_check: dict | None = None
    extra: dict = field(default_factory=dict)


def _num(value: Any, what: str) -> float:
    try:
        x = float(value)
    except (TypeError, ValueError):
        raise bad(f"{what} must be a number, got {value!r}.", f"Give {what} in decimal degrees.") from None
    if not math.isfinite(x):
        raise bad(f"{what} must be finite, got {value!r}.", f"Give {what} as a finite number.")
    return x


def _first(d: dict, *keys: str) -> Any:
    for k in keys:
        if k in d and d[k] is not None:
            return d[k]
    return None


def parse_points(raw: Any) -> list[Point]:
    if not isinstance(raw, list) or not raw:
        raise bad(
            "points must be a non-empty list.", 'Give points like [{"id": "buoy-1", "lat": 36.8, "lon": -122.0}].'
        )
    if len(raw) > MAX_POINTS:
        raise ActorError(
            LIMIT_EXCEEDED,
            f"{len(raw)} points were given; the limit is {MAX_POINTS} points per run.",
            f"Split the points into runs of at most {MAX_POINTS}. Nothing was charged.",
            points=len(raw),
            maxPoints=MAX_POINTS,
        )
    out, seen = [], set()
    for i, p in enumerate(raw):
        where = f"points[{i}]"
        if isinstance(p, list | tuple) and len(p) in (2, 3):
            p = {"lat": p[0], "lon": p[1], **({"depth": p[2]} if len(p) == 3 else {})}
        if not isinstance(p, dict):
            raise bad(f"{where} must be an object with lat and lon.", 'Use {"lat": 36.8, "lon": -122.0}.')
        lat, lon = _first(p, "lat", "latitude"), _first(p, "lon", "lng", "longitude")
        if lat is None or lon is None:
            raise bad(f"{where} needs lat and lon.", 'Use {"id": "a", "lat": 36.8, "lon": -122.0}.')
        lat, lon = _num(lat, f"{where}.lat"), _num(lon, f"{where}.lon")
        if not -90 <= lat <= 90:
            raise bad(f"{where}.lat is {lat}; latitude must be between -90 and 90.", "Check lat/lon order.")
        if not -180 <= lon <= 360:
            raise bad(f"{where}.lon is {lon}; longitude must be between -180 and 360.", "Check lat/lon order.")
        depth = _first(p, "depth", "z", "level")
        pid = str(_first(p, "id", "name") if _first(p, "id", "name") is not None else f"p{i + 1}")
        if pid in seen:
            raise bad(f"Point id {pid!r} is used twice.", "Give every point a unique id.")
        seen.add(pid)
        out.append(Point(pid, lat, lon, None if depth is None else _num(depth, f"{where}.depth")))
    return out


def parse_input(raw: dict[str, Any] | None) -> Request:
    raw = raw or {}
    if raw.get("healthCheck"):
        return Request("", "", [], health_check=raw["healthCheck"])
    url = str(raw.get("sourceUrl") or raw.get("url") or "").strip()
    if not url:
        raise bad(
            "sourceUrl is required.",
            "Give an ERDDAP griddap URL, an OPeNDAP URL or a direct NetCDF file URL, for example "
            "https://coastwatch.pfeg.noaa.gov/erddap/griddap/ncdcOisst21Agg_LonPM180.",
        )
    if not re.match(r"^(https?|dap2|dap4)://", url, re.I):
        raise bad(f"sourceUrl {url!r} is not an http(s) URL.", "Give a full https:// URL.")
    variable = str(raw.get("variable") or "").strip()
    if not variable:
        raise bad("variable is required.", "Give the variable name, for example sst (see the dataset's metadata).")
    points = parse_points(raw.get("points"))
    stamps, rng = raw.get("timestamps"), raw.get("timeRange")
    if stamps and rng:
        raise bad("Give timestamps or timeRange, not both.", "Remove one of them.")
    req = Request(url, variable, points)
    if stamps:
        if not isinstance(stamps, list):
            raise bad("timestamps must be a list of ISO 8601 strings.", 'Use ["2024-01-01", "2024-01-15"].')
        if len(stamps) > MAX_TIMESTAMPS:
            raise ActorError(
                LIMIT_EXCEEDED,
                f"{len(stamps)} timestamps were given; the limit is {MAX_TIMESTAMPS} per run.",
                f"Split the timestamps into runs of at most {MAX_TIMESTAMPS}. Nothing was charged.",
                timestamps=len(stamps),
                maxTimestamps=MAX_TIMESTAMPS,
            )
        for t in stamps:
            parse_iso(str(t))
        req.timestamps = [str(t).strip() for t in stamps]
    elif rng:
        if isinstance(rng, dict):
            rng = [rng.get("start"), rng.get("end")]
        if not isinstance(rng, list) or len(rng) != 2 or not all(rng):
            raise bad("timeRange must be [start, end].", 'Use ["2024-01-01", "2024-01-31"] (both ends inclusive).')
        for t in rng:
            parse_iso(str(t))
        end = str(rng[1]).strip()
        date_end = re.match(r"^\d{4}-\d{2}(-\d{2})?$", end)
        if (str(rng[0]).strip()[: len(end)] > end) if date_end else parse_iso(str(rng[0])) > parse_iso(end):
            raise bad("timeRange start is after its end.", "Swap the two dates.")
        req.time_range = (str(rng[0]).strip(), str(rng[1]).strip())
    method = str(raw.get("method") or "nearest").lower()
    if method not in METHODS:
        raise bad(f"method {method!r} is not supported.", "Use nearest (default) or bilinear.")
    fmt = str(raw.get("outputFormat") or "json").lower()
    if fmt not in FORMATS:
        raise bad(f"outputFormat {fmt!r} is not supported.", "Use json (default, dataset rows) or csv.")
    req.method, req.output_format = method, fmt
    return req
