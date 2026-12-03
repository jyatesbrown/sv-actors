"""Turn a request (bbox, time, vertical range, stride) into index selections, masks and a row estimate.

Nothing here reads data variables. Only coordinate variables are loaded (1D, or 2D aux coordinates
up to MAX_AUX_ELEMENTS) so the row count is known before extraction.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from itertools import product

import numpy as np
import xarray as xr

from sv_core.errors import ActorError
from sv_core.netcdf.coords import AXES, LAT, LON, TIME, VERT, VarCoords, coords_for, parse_iso_to_num, time_encoding

from .config import MAX_AUX_ELEMENTS
from .errors import COORDINATE_NOT_FOUND, EMPTY_SELECTION
from .inputs import AXIS_ALIASES, Request


def lon180(values: np.ndarray) -> np.ndarray:
    v = np.asarray(values, dtype="float64")
    out = np.where(v > 180.0, v - 360.0, v)
    return np.where(out < -180.0, out + 360.0, out)


def lon_in_bbox(lon_values: np.ndarray, min_lon: float, max_lon: float) -> np.ndarray:
    v = lon180(lon_values)
    # -180 and +180 are the same meridian: test both spellings so edge cells match either bbox edge.
    alt = np.where(v == 180.0, -180.0, np.where(v == -180.0, 180.0, v))

    def inside(x: np.ndarray) -> np.ndarray:
        if min_lon <= max_lon:
            return (x >= min_lon) & (x <= max_lon)
        return (x >= min_lon) | (x <= max_lon)

    return inside(v) | inside(alt)


def to_segments(indices: np.ndarray) -> list[slice]:
    """Split an ordered index array into maximal arithmetic runs, each as a slice."""
    idx = np.asarray(indices, dtype=np.int64)
    if idx.size == 0:
        return []
    segs: list[slice] = []
    start = 0
    n = idx.size
    while start < n:
        if start == n - 1:
            segs.append(slice(int(idx[start]), int(idx[start]) + 1, 1))
            break
        step = int(idx[start + 1] - idx[start])
        if step <= 0:
            segs.append(slice(int(idx[start]), int(idx[start]) + 1, 1))
            start += 1
            continue
        end = start + 1
        while end + 1 < n and idx[end + 1] - idx[end] == step:
            end += 1
        segs.append(slice(int(idx[start]), int(idx[end]) + 1, step))
        start = end + 1
    return segs


def seg_len(s: slice) -> int:
    return len(range(s.start, s.stop, s.step))


@dataclass
class Mask:
    dims: tuple[str, ...]
    values: np.ndarray  # boolean over the full extent of ``dims``
    reason: str


@dataclass
class Plan:
    """Selection for one variable (or several variables sharing dims, for wide layout)."""

    group: str
    variables: list[str]
    coords: VarCoords
    dims: tuple[str, ...]
    indices: dict[str, np.ndarray]
    masks: list[Mask] = field(default_factory=list)
    estimated_rows: int = 0
    estimate_exact: bool = True
    notes: list[str] = field(default_factory=list)

    def segments(self) -> dict[str, list[slice]]:
        return {d: to_segments(self.indices[d]) for d in self.dims}

    def combos(self):
        segs = self.segments()
        for combo in product(*(segs[d] for d in self.dims)):
            yield dict(zip(self.dims, combo, strict=True))

    @property
    def points(self) -> int:
        return math.prod(len(self.indices[d]) for d in self.dims) if self.dims else 1


def _load(var: xr.DataArray) -> np.ndarray:
    if var.size > MAX_AUX_ELEMENTS:
        raise ActorError(
            "OUTPUT_TOO_LARGE",
            f"Coordinate {var.name!r} has {var.size:,} elements, too many to filter on.",
            "Remove the bbox/timeRange/verticalRange filter on this coordinate and use stride instead.",
        )
    return np.asarray(var.values)


def _apply_constraint(
    keep: dict[str, np.ndarray], masks: list[Mask], cref, values: np.ndarray, ok: np.ndarray, reason: str
) -> None:
    ok = np.asarray(ok, dtype=bool) & ~_nan_mask(values)
    if len(cref.dims) == 1:
        keep[cref.dims[0]] &= ok
    else:
        masks.append(Mask(cref.dims, ok, reason))
        for i, d in enumerate(cref.dims):
            other = tuple(j for j in range(ok.ndim) if j != i)
            keep[d] &= ok.any(axis=other)


def _nan_mask(values: np.ndarray) -> np.ndarray:
    v = np.asarray(values)
    if np.issubdtype(v.dtype, np.floating):
        return np.isnan(v)
    return np.zeros(v.shape, dtype=bool)


def resolve_stride(req_stride: dict[str, int], vc: VarCoords) -> tuple[dict[str, int], list[str]]:
    out: dict[str, int] = {}
    unknown = []
    for key, step in req_stride.items():
        if key in vc.dims:
            out[key] = step
            continue
        axis = AXIS_ALIASES.get(key.lower())
        ref = vc.by_axis.get(axis) if axis else None
        if ref and len(ref.dims) == 1:
            out[ref.dims[0]] = step
        elif ref and len(ref.dims) == 2 and axis in (LAT, LON):
            # Curvilinear: lat -> first dim, lon -> second dim of the 2D coordinate.
            out[ref.dims[0] if axis == LAT else ref.dims[-1]] = step
        else:
            unknown.append(key)
    return out, unknown


def plan_for(ds: xr.Dataset, group: str, variables: list[str], req: Request) -> Plan:
    vc = coords_for(ds, variables[0])
    dims = vc.dims
    keep = {d: np.ones(int(ds.sizes[d]), dtype=bool) for d in dims}
    masks: list[Mask] = []
    notes: list[str] = []

    if req.bbox:
        min_lon, min_lat, max_lon, max_lat = req.bbox
        lon_ref, lat_ref = vc.by_axis.get(LON), vc.by_axis.get(LAT)
        if not lon_ref or not lat_ref:
            raise ActorError(
                COORDINATE_NOT_FOUND,
                f"bbox was given but no latitude/longitude coordinates were found for {variables[0]!r}.",
                "Remove bbox, or use stride and the dimension indices shown by mode=inspect.",
            )
        lon_vals = _load(ds[lon_ref.name])
        _apply_constraint(keep, masks, lon_ref, lon_vals, lon_in_bbox(lon_vals, min_lon, max_lon), "bbox longitude")
        lat_vals = np.asarray(_load(ds[lat_ref.name]), dtype="float64")
        _apply_constraint(
            keep, masks, lat_ref, lat_vals, (lat_vals >= min_lat) & (lat_vals <= max_lat), "bbox latitude"
        )

    if req.time_range:
        t_ref = vc.by_axis.get(TIME)
        enc = time_encoding(ds[t_ref.name]) if t_ref else None
        if not t_ref or not enc or not t_ref.dims:
            raise ActorError(
                COORDINATE_NOT_FOUND,
                f"timeRange was given but no CF time coordinate was found for {variables[0]!r}.",
                "Remove timeRange. Run mode=inspect to see the variable's coordinates.",
            )
        tv = np.asarray(_load(ds[t_ref.name]), dtype="float64")
        ok = np.ones(tv.shape, dtype=bool)
        start, end = req.time_range
        if start is not None:
            ok &= tv >= parse_iso_to_num(start, enc) - 1e-9
        if end is not None:
            ok &= tv <= parse_iso_to_num(end, enc) + 1e-9
        _apply_constraint(keep, masks, t_ref, tv, ok, "timeRange")

    if req.vertical_range:
        z_ref = vc.by_axis.get(VERT)
        if not z_ref or not z_ref.dims:
            raise ActorError(
                COORDINATE_NOT_FOUND,
                f"verticalRange was given but no vertical coordinate was found for {variables[0]!r}.",
                "Remove verticalRange. Run mode=inspect to see the variable's coordinates.",
            )
        zv = np.asarray(_load(ds[z_ref.name]), dtype="float64")
        lo, hi = req.vertical_range
        ok = np.ones(zv.shape, dtype=bool)
        if lo is not None:
            ok &= zv >= lo
        if hi is not None:
            ok &= zv <= hi
        _apply_constraint(keep, masks, z_ref, zv, ok, "verticalRange")

    stride, unknown = resolve_stride(req.stride, vc)
    if unknown:
        notes.append(f"stride keys not matching any dimension of {variables[0]} were ignored: {', '.join(unknown)}")

    indices: dict[str, np.ndarray] = {}
    for d in dims:
        idx = np.flatnonzero(keep[d])
        lon_ref = vc.by_axis.get(LON)
        if req.bbox and lon_ref and lon_ref.is_dim_coord and lon_ref.name == d and idx.size:
            # Order longitudes eastward from minLon so antimeridian and 0..360 boxes stay contiguous.
            v = lon180(np.asarray(ds[d].values)[idx])
            idx = idx[np.argsort((v - req.bbox[0]) % 360.0, kind="stable")]
        if d in stride:
            idx = idx[:: stride[d]]
        indices[d] = idx

    plan = Plan(group=group, variables=variables, coords=vc, dims=dims, indices=indices, masks=masks, notes=notes)
    _estimate(plan)
    if plan.estimated_rows == 0 and (req.bbox or req.time_range or req.vertical_range):
        empty = [d for d in dims if len(indices[d]) == 0]
        raise ActorError(
            EMPTY_SELECTION,
            f"The subset of {variables[0]!r} is empty"
            + (f" (no values along {', '.join(empty)})." if empty else " (no points inside the bbox)."),
            "Widen bbox, timeRange or verticalRange. mode=inspect shows the coordinate ranges of the file.",
        )
    return plan


def _estimate(plan: Plan) -> None:
    rows = plan.points
    exact = True
    if plan.masks:
        merged: dict[tuple[str, ...], np.ndarray] = {}
        for m in plan.masks:
            merged[m.dims] = merged[m.dims] & m.values if m.dims in merged else m.values.copy()
        if len(merged) == 1:
            ((mdims, mvals),) = merged.items()
            sub = mvals[np.ix_(*(plan.indices[d] for d in mdims))]
            rest = math.prod(len(plan.indices[d]) for d in plan.dims if d not in mdims)
            rows = int(sub.sum()) * rest
        else:
            exact = False
    plan.estimated_rows = rows
    plan.estimate_exact = exact


def axis_summary(plan: Plan) -> dict[str, str]:
    return {a: plan.coords.by_axis[a].name for a in AXES if a in plan.coords.by_axis}
