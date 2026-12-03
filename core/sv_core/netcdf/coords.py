"""CF-aware detection of longitude, latitude, time and vertical coordinates, and CF time decoding."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import UTC, datetime

import cftime
import numpy as np
import xarray as xr

LON, LAT, TIME, VERT = "longitude", "latitude", "time", "vertical"
AXES = (TIME, LAT, LON, VERT)

_LON_UNITS = {"degrees_east", "degree_east", "degree_e", "degrees_e", "degreee", "degreese"}
_LAT_UNITS = {"degrees_north", "degree_north", "degree_n", "degrees_n", "degreen", "degreesn"}
_PRESSURE_UNITS = {"pa", "hpa", "kpa", "mbar", "millibar", "bar", "dbar", "decibar", "atm"}
_VERT_STD = {
    "depth",
    "height",
    "altitude",
    "air_pressure",
    "sea_water_pressure",
    "model_level_number",
    "atmosphere_sigma_coordinate",
    "atmosphere_hybrid_sigma_pressure_coordinate",
    "ocean_sigma_coordinate",
    "ocean_s_coordinate",
    "ocean_s_coordinate_g1",
    "ocean_s_coordinate_g2",
    "depth_below_geoid",
    "height_above_mean_sea_level",
}
_VERT_NAMES = {
    "depth",
    "lev",
    "level",
    "levels",
    "z",
    "plev",
    "pressure",
    "pres",
    "altitude",
    "height",
    "zlev",
    "deptht",
}
_LON_NAMES = {"lon", "longitude", "long", "nav_lon", "xlon", "lons", "glamt"}
_LAT_NAMES = {"lat", "latitude", "nav_lat", "xlat", "lats", "gphit"}
_TIME_RE = re.compile(r"^\s*(\w+)\s+since\s+(.+)$", re.I)
CALENDAR_ALIASES = {"gregorian": "standard", "": "standard", "none": "standard"}


def _attr(var: xr.DataArray, name: str) -> str:
    value = var.attrs.get(name)
    return str(value).strip() if value is not None else ""


def _norm_units(u: str) -> str:
    return u.lower().replace(" ", "").replace("-", "")


def classify(var: xr.DataArray, name: str) -> str | None:
    """Return LON, LAT, TIME, VERT or None for a (coordinate) variable."""
    std = _attr(var, "standard_name").lower()
    axis = _attr(var, "axis").upper()
    units = _norm_units(_attr(var, "units"))
    short = name.rsplit("/", 1)[-1].lower()
    if std == "longitude" or units in _LON_UNITS:
        return LON
    if std == "latitude" or units in _LAT_UNITS:
        return LAT
    if std == "time" or (axis == "T" and _TIME_RE.match(_attr(var, "units"))):
        return TIME
    if _TIME_RE.match(_attr(var, "units")) and short in {"time", "t", "juld", "date", "times"}:
        return TIME
    if std in _VERT_STD or axis == "Z" or _attr(var, "positive").lower() in {"up", "down"}:
        return VERT
    if axis == "X" and "degree" in units:
        return LON
    if axis == "Y" and "degree" in units:
        return LAT
    if short in _LON_NAMES and ("degree" in units or not units):
        return LON
    if short in _LAT_NAMES and ("degree" in units or not units):
        return LAT
    if short in _VERT_NAMES and (units in _PRESSURE_UNITS or units in {"m", "meters", "metres", "km", "level", ""}):
        return VERT
    return None


@dataclass
class CoordRef:
    """A coordinate for one variable: a variable name, its axis, and the dims it spans."""

    name: str
    axis: str | None
    dims: tuple[str, ...]
    is_dim_coord: bool


@dataclass
class VarCoords:
    """Coordinates that apply to one data variable."""

    variable: str
    dims: tuple[str, ...]
    by_axis: dict[str, CoordRef] = field(default_factory=dict)
    dim_coords: dict[str, CoordRef] = field(default_factory=dict)
    aux: list[CoordRef] = field(default_factory=list)


def coordinate_names(ds: xr.Dataset) -> tuple[set[str], set[str]]:
    """(dimension coordinate names, auxiliary coordinate names) in a dataset."""
    dim_coords = {d for d in ds.dims if d in ds.variables and ds[d].dims == (d,)}
    aux: set[str] = set()
    for v in ds.variables.values():
        for c in _attr(v, "coordinates").split():
            if c in ds.variables:
                aux.add(c)
        for key in ("bounds", "climatology"):
            b = _attr(v, key)
            if b in ds.variables:
                aux.add(b)
    # Argo and similar files have no ``coordinates`` attribute: 1D variables along a dimension
    # with a recognisable lat/lon/time axis act as auxiliary coordinates.
    for name, v in ds.variables.items():
        if name in dim_coords:
            continue
        axis = classify(v, str(name))
        if axis in (LON, LAT, TIME) and v.ndim >= 1 and np.issubdtype(v.dtype, np.number):
            aux.add(str(name))
        elif axis == VERT and _attr(v, "axis").upper() == "Z" and v.ndim >= 1:
            aux.add(str(name))
    return {str(d) for d in dim_coords}, aux - {str(d) for d in dim_coords}


def grid_key(ds: xr.Dataset, varname: str) -> tuple:
    """Dimensions and coordinates of ``varname``; variables with equal keys can share one conversion plan.

    An auxiliary coordinate counts itself, so e.g. PRES_ADJUSTED has the same key as TEMP, whose coordinates include it.
    """
    vc = coords_for(ds, varname)
    axes = tuple(sorted((a, c.name) for a, c in vc.by_axis.items()))
    own = {varname} if varname in coordinate_names(ds)[1] else set()
    aux = tuple(sorted({c.name for c in vc.aux} | own))
    return tuple(str(d) for d in ds[varname].dims), axes, aux


def coords_for(ds: xr.Dataset, varname: str) -> VarCoords:
    var = ds[varname]
    dims = tuple(str(d) for d in var.dims)
    vc = VarCoords(variable=varname, dims=dims)
    dim_coords, aux = coordinate_names(ds)
    for d in dims:
        if d in dim_coords:
            ref = CoordRef(d, classify(ds[d], d), (d,), True)
            vc.dim_coords[d] = ref
            if ref.axis and ref.axis not in vc.by_axis:
                vc.by_axis[ref.axis] = ref
    explicit = [c for c in _attr(var, "coordinates").split() if c in ds.variables]
    candidates = explicit + sorted(a for a in aux if a not in explicit)
    for c in candidates:
        cv = ds[c]
        cdims = tuple(str(x) for x in cv.dims)
        if c == varname or not set(cdims) <= set(dims):
            continue
        if c in vc.dim_coords:
            continue
        axis = classify(cv, c)
        if axis is None and c not in explicit:
            continue
        if axis is not None and axis in vc.by_axis:
            # Prefer dimension coordinates; keep the auxiliary one as an extra column.
            vc.aux.append(CoordRef(c, None, cdims, False))
            continue
        ref = CoordRef(c, axis, cdims, False)
        if axis:
            vc.by_axis[axis] = ref
        if cdims:
            vc.aux.append(ref)
    # Scalar coordinates (e.g. height = 2 m) are reported but not columns.
    return vc


# ---------------------------------------------------------------- time


@dataclass
class TimeEncoding:
    units: str
    calendar: str

    @property
    def is_real_calendar(self) -> bool:
        return self.calendar in ("standard", "proleptic_gregorian", "julian")


def time_encoding(var: xr.DataArray) -> TimeEncoding | None:
    units = _attr(var, "units")
    if not _TIME_RE.match(units):
        return None
    cal = _attr(var, "calendar").lower()
    cal = CALENDAR_ALIASES.get(cal, cal)
    return TimeEncoding(units=_clean_time_units(units), calendar=cal or "standard")


def _clean_time_units(units: str) -> str:
    # "days since 1950-01-01 00:00:00 UTC" -> cftime accepts "UTC"; strip trailing "Z" variants it rejects.
    u = units.strip()
    u = re.sub(r"(\d)T(\d)", r"\1 \2", u)
    u = re.sub(r"Z$", "", u)
    return u


def decode_times(values: np.ndarray, enc: TimeEncoding) -> np.ndarray:
    """Numeric CF times -> array of cftime/datetime objects (NaN -> None)."""
    flat = np.asarray(values, dtype="float64").ravel()
    out = np.empty(flat.shape, dtype=object)
    ok = np.isfinite(flat)
    if ok.any():
        out[ok] = np.asarray(
            cftime.num2date(flat[ok], enc.units, calendar=enc.calendar, only_use_cftime_datetimes=True), dtype=object
        )
    out[~ok] = None
    return out.reshape(np.shape(values))


def iso(dt) -> str | None:
    if dt is None:
        return None
    s = f"{dt.year:04d}-{dt.month:02d}-{dt.day:02d}T{dt.hour:02d}:{dt.minute:02d}:{dt.second:02d}"
    if getattr(dt, "microsecond", 0):
        s += f".{dt.microsecond:06d}".rstrip("0")
    return s + "Z"


def iso_times(values: np.ndarray, enc: TimeEncoding) -> np.ndarray:
    decoded = decode_times(values, enc)
    return np.vectorize(iso, otypes=[object])(decoded) if decoded.size else decoded.astype(object)


def parse_iso_to_num(text: str, enc: TimeEncoding) -> float:
    """ISO 8601 string -> numeric value in the variable's units and calendar."""
    from .timeparse import parse_iso

    dt = parse_iso(text)
    if dt.tzinfo is not None:
        dt = dt.astimezone(UTC).replace(tzinfo=None)
    try:
        cdt = cftime.datetime(
            dt.year, dt.month, dt.day, dt.hour, dt.minute, dt.second, dt.microsecond, calendar=enc.calendar
        )
    except ValueError:
        # e.g. 31 Jan in a 360_day calendar -> clamp to day 30
        cdt = cftime.datetime(dt.year, dt.month, min(dt.day, 30), dt.hour, dt.minute, dt.second, calendar=enc.calendar)
    return float(cftime.date2num(cdt, enc.units, calendar=enc.calendar))


def duration_text(seconds: float) -> str:
    """Seconds -> ISO 8601 duration (P1D, PT3H, PT30M ...)."""
    s = round(seconds)
    if s <= 0:
        return "PT0S"
    days, rem = divmod(s, 86400)
    hours, rem = divmod(rem, 3600)
    minutes, secs = divmod(rem, 60)
    out = "P" + (f"{days}D" if days else "")
    if hours or minutes or secs:
        out += "T" + (f"{hours}H" if hours else "") + (f"{minutes}M" if minutes else "") + (f"{secs}S" if secs else "")
    return out


def time_step(decoded: np.ndarray) -> dict:
    vals = [d for d in decoded.ravel() if d is not None]
    if len(vals) < 2:
        return {"step": None, "regular": None}
    months = [(d.year * 12 + d.month) for d in vals]
    mdiff = np.diff(months)
    same_day = len({(d.day, d.hour, d.minute) for d in vals}) == 1
    if same_day and len(set(mdiff.tolist())) == 1 and mdiff[0] > 0:
        n = int(mdiff[0])
        return {"step": f"P{n // 12}Y" if n % 12 == 0 else f"P{n}M", "regular": True}
    secs = np.array([(b - a).total_seconds() for a, b in zip(vals[:-1], vals[1:], strict=False)])
    regular = bool(np.allclose(secs, secs[0], rtol=1e-6, atol=1))
    median = float(np.median(secs))
    return {"step": duration_text(median), "regular": regular, **({} if regular else {"medianStep": True})}


def now_iso() -> str:
    return datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
