"""Unit suffixes for CSV column names (sst + Celsius -> sst_degC)."""

from __future__ import annotations

import re

_MAP = {
    "degc": "degC",
    "celsius": "degC",
    "degree_celsius": "degC",
    "degrees_celsius": "degC",
    "deg_c": "degC",
    "degrees_c": "degC",
    "degree_c": "degC",
    "°c": "degC",
    "k": "K",
    "kelvin": "K",
    "degk": "K",
    "m": "m",
    "meter": "m",
    "meters": "m",
    "metre": "m",
    "metres": "m",
    "dbar": "dbar",
    "decibar": "dbar",
    "decibars": "dbar",
    "%": "pct",
    "percent": "pct",
    "m s-1": "m_s-1",
    "m/s": "m_s-1",
    "psu": "psu",
    "pa": "Pa",
    "hpa": "hPa",
}
_NO_SUFFIX = {"", "1", "none", "dimensionless", "-", "unitless"}


def unit_suffix(units: str | None) -> str:
    if units is None:
        return ""
    u = str(units).strip()
    if u.lower() in _NO_SUFFIX:
        return ""
    if u.lower() in _MAP:
        return _MAP[u.lower()]
    s = u.replace("/", "_per_").replace(" ", "_").replace("**", "").replace("^", "")
    s = re.sub(r"[^A-Za-z0-9_.\-]", "", s)
    return s[:24]


def with_units(name: str, units: str | None) -> str:
    suffix = unit_suffix(units)
    return f"{name}_{suffix}" if suffix else name
