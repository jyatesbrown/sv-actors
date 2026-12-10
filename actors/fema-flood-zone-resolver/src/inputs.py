"""Input parsing and validation. Bad or over-limit input fails here, before any request and with no charge."""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Any

from sv_core.errors import INVALID_INPUT, ActorError

from .config import LOMA_RADIUS_DEFAULT_M, LOMA_RADIUS_MAX_M, MAX_LOCATIONS
from .errors import LIMIT_EXCEEDED


def bad(message: str, fix: str, **details: Any) -> ActorError:
    return ActorError(INVALID_INPUT, message, fix, **details)


@dataclass
class Location:
    id: str
    address: str | None = None
    lat: float | None = None
    lon: float | None = None


@dataclass
class Request:
    locations: list[Location] = field(default_factory=list)
    include_lomas: bool = True
    loma_radius_m: int = LOMA_RADIUS_DEFAULT_M
    include_nearest_sfha: bool = True
    health_check: dict | None = None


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
        if k in d and d[k] not in (None, ""):
            return d[k]
    return None


def _bool(raw: dict, key: str, default: bool) -> bool:
    v = raw.get(key)
    if v is None:
        return default
    if isinstance(v, bool):
        return v
    raise bad(f"{key} must be true or false, got {v!r}.", f"Set {key} to true or false.")


def parse_locations(raw: Any) -> list[Location]:
    if isinstance(raw, str):
        raw = [line for line in raw.splitlines() if line.strip()]
    if not isinstance(raw, list) or not raw:
        raise bad(
            "locations must be a non-empty list.",
            'Give addresses or points, like ["1700 Convention Center Dr, Miami Beach, FL 33139", '
            '{"id": "lot-7", "lat": 27.4467, "lon": -80.3256}].',
        )
    if len(raw) > MAX_LOCATIONS:
        raise ActorError(
            LIMIT_EXCEEDED,
            f"{len(raw)} locations were given; the limit is {MAX_LOCATIONS} per run.",
            f"Split the list into runs of at most {MAX_LOCATIONS}. Nothing was charged.",
            locations=len(raw),
            maxLocations=MAX_LOCATIONS,
        )
    out: list[Location] = []
    seen: set[str] = set()
    for i, item in enumerate(raw):
        where = f"locations[{i}]"
        if isinstance(item, str):
            item = {"address": item}
        elif isinstance(item, list | tuple) and len(item) == 2:
            item = {"lat": item[0], "lon": item[1]}
        if not isinstance(item, dict):
            raise bad(f"{where} must be an address string or an object.", 'Use "123 Main St, Town, ST 12345".')
        pid = _first(item, "id", "name")
        pid = str(pid) if pid is not None else f"loc{i + 1}"
        if pid in seen:
            raise bad(f"Location id {pid!r} is used twice.", "Give every location a unique id.")
        seen.add(pid)
        lat, lon = _first(item, "lat", "latitude"), _first(item, "lon", "lng", "longitude")
        address = _first(item, "address", "oneLineAddress")
        if lat is not None or lon is not None:
            if lat is None or lon is None:
                raise bad(f"{where} has only one of lat and lon.", "Give both lat and lon, or an address.")
            lat, lon = _num(lat, f"{where}.lat"), _num(lon, f"{where}.lon")
            if not -90 <= lat <= 90:
                raise bad(f"{where}.lat is {lat}; latitude must be between -90 and 90.", "Check lat/lon order.")
            if not -180 <= lon <= 180:
                raise bad(f"{where}.lon is {lon}; longitude must be between -180 and 180.", "Check lat/lon order.")
            out.append(Location(pid, str(address).strip() if address else None, lat, lon))
        elif address is not None:
            text = str(address).strip()
            if len(text) < 5 or len(text) > 300:
                raise bad(f"{where}.address must be 5-300 characters.", "Give street, city, state and ZIP.")
            out.append(Location(pid, text))
        else:
            raise bad(f"{where} needs an address or lat and lon.", 'Use {"address": "..."} or {"lat": .., "lon": ..}.')
    return out


def parse_input(raw: dict[str, Any] | None) -> Request:
    raw = raw or {}
    if raw.get("healthCheck"):
        return Request(health_check=raw["healthCheck"])
    req = Request(locations=parse_locations(raw.get("locations")))
    req.include_lomas = _bool(raw, "includeLomas", True)
    req.include_nearest_sfha = _bool(raw, "includeNearestSfha", True)
    radius = raw.get("lomaRadiusMeters")
    if radius is not None:
        r = _num(radius, "lomaRadiusMeters")
        if not 0 < r <= LOMA_RADIUS_MAX_M:
            raise bad(
                f"lomaRadiusMeters is {radius}; it must be between 1 and {LOMA_RADIUS_MAX_M}.",
                f"Use {LOMA_RADIUS_DEFAULT_M} (default) for the lot itself, more to see neighbouring lots.",
            )
        req.loma_radius_m = int(round(r))
    return req
