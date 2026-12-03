"""Grid geometry: locate points on 1D lat/lon/vertical axes (any order, 0–360 or -180–180) and match times."""

from __future__ import annotations

import math
import re
from dataclasses import dataclass

import numpy as np

from sv_core.netcdf.coords import TimeEncoding, decode_times, iso, parse_iso_to_num

EARTH_RADIUS_KM = 6371.0088


def haversine_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp, dl = p2 - p1, math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * EARTH_RADIUS_KM * math.asin(min(1.0, math.sqrt(a)))


def wrap180(lon: float) -> float:
    x = ((lon + 180.0) % 360.0) - 180.0
    return 180.0 if x == -180.0 and lon > 0 else x


@dataclass
class Located:
    nearest: int
    i0: int
    i1: int
    w: float  # weight of i1 for linear interpolation (0 -> all on i0)


def storage_eps(values) -> float:
    dt = np.asarray(values).dtype
    return float(np.finfo(dt if dt.kind == "f" else np.float64).eps)


class Axis:
    """A monotonic 1D coordinate axis, ascending or descending, optionally periodic (global longitude)."""

    def __init__(self, values, periodic: bool = False, eps: float | None = None) -> None:
        """``eps`` is the storage precision when ``values`` were widened from float32 by the caller."""
        self.eps = storage_eps(values) if eps is None else eps
        v = np.asarray(values, dtype="float64").ravel()
        self.values = v
        self.order = np.argsort(v, kind="stable")
        self.sorted = v[self.order]
        self.n = len(v)
        diffs = np.diff(self.sorted)
        self.step = float(np.median(diffs)) if len(diffs) else 0.0
        self.periodic = periodic

    @property
    def lo_edge(self) -> float:
        return self.sorted[0] - (self.sorted[1] - self.sorted[0]) / 2 if self.n > 1 else self.sorted[0]

    @property
    def hi_edge(self) -> float:
        return self.sorted[-1] + (self.sorted[-1] - self.sorted[-2]) / 2 if self.n > 1 else self.sorted[-1]

    def locate(self, x: float) -> Located | None:
        s, n = self.sorted, self.n
        if self.periodic:
            x = s[0] + ((x - s[0]) % 360.0)
            p = int(np.searchsorted(s, x))
            lo, hi = p - 1, p % n
            lo_val = s[lo] if lo >= 0 else s[-1] - 360.0
            hi_val = s[p] if p < n else s[0] + 360.0
            lo = lo % n
        else:
            # storage rounding (0.1 in float32 is 0.10000000149) plus float64 arithmetic such as longitude wrapping
            tol = max(4 * self.eps, 1e-12) * max(1.0, abs(x))
            if n == 1:
                return (
                    Located(int(self.order[0]), int(self.order[0]), int(self.order[0]), 0.0)
                    if (abs(x - s[0]) <= tol)
                    else None
                )
            if x < self.lo_edge - tol or x > self.hi_edge + tol:
                return None
            p = int(np.searchsorted(s, x))
            if p == 0 or p == n:
                edge = 0 if p == 0 else n - 1
                i = int(self.order[edge])
                return Located(i, i, i, 0.0)
            lo, hi, lo_val, hi_val = p - 1, p, s[p - 1], s[p]
        w = 0.0 if hi_val == lo_val else (x - lo_val) / (hi_val - lo_val)
        nearest = hi if w > 0.5 else lo
        return Located(int(self.order[nearest]), int(self.order[lo]), int(self.order[hi]), float(w))


def lon_axis(values) -> tuple[Axis, str]:
    """Longitude axis and its convention ("0-360" or "-180-180"); global grids wrap around."""
    v = np.asarray(values, dtype="float64")
    convention = "0-360" if np.nanmax(v) > 180.0 else "-180-180"
    ax = Axis(v, eps=storage_eps(values))
    if ax.n > 2:
        wrap_gap = 360.0 - (ax.sorted[-1] - ax.sorted[0])
        ax.periodic = bool(0 < wrap_gap <= float(np.max(np.diff(ax.sorted))) * (1 + 1e-6))
    return ax, convention


def to_convention(lon: float, convention: str) -> float:
    return lon % 360.0 if convention == "0-360" else wrap180(lon)


def like_request(grid_lon: float, requested: float) -> float:
    """Grid-cell longitude in the convention the point was given in (-180–180 unless the input was > 180)."""
    return grid_lon % 360.0 if requested > 180.0 else wrap180(grid_lon)


# ---------------------------------------------------------------- time

_DAY = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_MONTH = re.compile(r"^\d{4}-\d{2}$")


class TimeAxis:
    def __init__(self, values, enc: TimeEncoding) -> None:
        self.num = np.asarray(values, dtype="float64").ravel()
        self.enc = enc
        self.decoded = decode_times(self.num, enc)
        self.iso = [iso(d) for d in self.decoded]
        self.axis = Axis(self.num, eps=storage_eps(values))
        self.day = parse_iso_to_num("2000-01-02", enc) - parse_iso_to_num("2000-01-01", enc)

    def match(self, text: str) -> int | None:
        """Index of the time step for one requested timestamp, or None when it is outside the axis.

        A date (2024-01-15) matches the step on that UTC date and a month (2024-01) the step in that month, so
        daily data stamped at 12:00 and monthly data stamped mid-month match the date as written. Date-times match
        the nearest step within half a time step.
        """
        s = text.strip()
        if _DAY.match(s) or _MONTH.match(s):
            prefix = s
            hits = [i for i, t in enumerate(self.iso) if t and t.startswith(prefix)]
            if hits:
                return hits[0]
        x = parse_iso_to_num(s, self.enc)
        loc = self.axis.locate(x)
        if loc is None:
            return None
        if (_DAY.match(s) or _MONTH.match(s)) and self.axis.step <= self.day:
            return None  # sub-daily or daily data with no step on that date
        # in a gap (interval over 1.5 median steps, e.g. a missing day) only a step under half a step away counts;
        # regular intervals such as 28 to 31 day months always match their nearest step
        gap = abs(self.num[loc.i1] - self.num[loc.i0]) > 1.5 * self.axis.step
        if gap and abs(self.num[loc.nearest] - x) >= self.axis.step / 2 and not (_DAY.match(s) or _MONTH.match(s)):
            return None
        return loc.nearest

    def in_range(self, start: str, end: str) -> list[int]:
        """Steps in [start, end], ascending in time; a date or month as end includes that whole day or month."""
        lo = parse_iso_to_num(start, self.enc)
        e = end.strip()
        if _DAY.match(e) or _MONTH.match(e):
            hits = [i for i, t in enumerate(self.iso) if t and t.startswith(e)]
            hi_from_prefix = max((self.num[i] for i in hits), default=None)
            hi = parse_iso_to_num(e, self.enc)
            if hi_from_prefix is not None:
                hi = max(hi, hi_from_prefix)
        else:
            hi = parse_iso_to_num(e, self.enc)
        tol = 1e-9 * max(1.0, abs(lo), abs(hi))
        idx = np.nonzero((self.num >= lo - tol) & (self.num <= hi + tol))[0]
        return [int(i) for i in idx[np.argsort(self.num[idx], kind="stable")]]
