"""Address to lat/lon with the US Census Bureau geocoder (public, no key)."""

from __future__ import annotations

from dataclasses import dataclass

from .config import GEOCODER, GEOCODER_BENCHMARK
from .http import Http, full_url


@dataclass
class Geocode:
    lat: float
    lon: float
    matched_address: str


async def geocode(http: Http, address: str) -> tuple[Geocode | None, str]:
    """Best match (or None) and the query URL, which is cited either way."""
    params = {"address": address, "benchmark": GEOCODER_BENCHMARK, "format": "json"}
    url = full_url(GEOCODER, params)
    data = await http.get_json(GEOCODER, params, "The US Census geocoder")
    matches = ((data.get("result") or {}).get("addressMatches")) or []
    if not matches:
        return None, url
    best = matches[0]
    c = best.get("coordinates") or {}
    if c.get("x") is None or c.get("y") is None:
        return None, url
    return Geocode(float(c["y"]), float(c["x"]), str(best.get("matchedAddress") or "")), url
