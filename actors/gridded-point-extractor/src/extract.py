"""Plan the subset requests for all points and timestamps, fetch them, and build one row per point per time."""

from __future__ import annotations

import asyncio
from dataclasses import dataclass, field

import numpy as np

from sv_core.errors import FETCH_FAILED, ActorError
from sv_core.limits import Deadline
from sv_core.netcdf.coords import LAT, LON, TIME, VERT, coords_for, time_encoding
from sv_core.netcdf.errors import UNSUPPORTED_STRUCTURE
from sv_core.netcdf.model import resolve_variables
from sv_core.netcdf.values import OUT_OF_VALID_RANGE, VALID

from .config import (
    CONCURRENCY,
    MAX_FETCH_ELEMENTS,
    MAX_GAP_STEPS,
    MAX_TIMESTAMPS,
    MERGE_ELEMENTS,
    REQUEST_VALUES,
    RETRY_PAUSES_S,
    TILES,
)
from .errors import LIMIT_EXCEEDED, NOT_GRIDDED
from .grid import Axis, TimeAxis, haversine_km, like_request, lon_axis, to_convention
from .inputs import Point, Request, bad
from .source import Dataset, read

OK, FILL_FLAG, INVALID_FLAG, PARTIAL, OOB = "OK", "FILL", "OUT_OF_VALID_RANGE", "PARTIAL_FILL", "OUT_OF_BOUNDS"
COLUMNS = [
    "pointId",
    "requestedLatitude",
    "requestedLongitude",
    "requestedDepth",
    "gridLatitude",
    "gridLongitude",
    "gridDepth",
    "distanceKm",
    "requestedTime",
    "time",
    "variable",
    "value",
    "units",
    "flag",
    "method",
    "cellsUsed",
]


def as_number(x, dtype) -> float | None:
    """Plain float; float32 data gets its shortest decimal form (17.09, not 17.090000152587891)."""
    if x is None or not np.isfinite(x):
        return None
    if np.dtype(dtype) == np.float32:
        return float(np.format_float_positional(np.float32(x), unique=True, trim="-"))
    return float(x)


@dataclass
class Placed:
    point: Point
    z: int | None = None
    cells: list[tuple[int, int, float]] = field(default_factory=list)  # (lat index, lon index, weight)
    nearest: tuple[int, int] | None = None
    reason: str | None = None


@dataclass
class Group:
    z: int | None
    cells: set = field(default_factory=set)
    store: dict = field(default_factory=dict)  # time index -> (values 2D, status 2D) over the bbox

    @property
    def bbox(self) -> tuple[int, int, int, int]:
        la = [c[0] for c in self.cells]
        lo = [c[1] for c in self.cells]
        return min(la), max(la), min(lo), max(lo)


def retryable(exc: ActorError) -> bool:
    """Timeouts and busy-server responses (public ERDDAP servers answer 503 when overloaded)."""
    status = (exc.details or {}).get("httpStatus")
    return exc.code == FETCH_FAILED or status in (429, 500, 502, 503, 504)


def time_runs(indices: list[int], per_step: int) -> list[tuple[int, int]]:
    runs: list[list[int]] = []
    for i in indices:
        gap = i - runs[-1][1] - 1 if runs else 0
        if runs and gap <= MAX_GAP_STEPS and gap * per_step <= MERGE_ELEMENTS:
            runs[-1][1] = i
        else:
            runs.append([i, i])
    return [(a, b) for a, b in runs]


def axis_dim(ds, ref, var_dims) -> str | None:
    """Dimension a 1D lat or lon coordinate runs along: its own name, or e.g. lat(y) on a rectilinear grid."""
    if ref is None:
        return None
    if ref.is_dim_coord:
        return ref.name
    c = ds[ref.name]
    return str(c.dims[0]) if c.ndim == 1 and str(c.dims[0]) in var_dims else None


def plan(placed: list[Placed], t_needed: list[int], has_time: bool):
    """Pick the tile size with the lowest cost: one request counts as REQUEST_VALUES fetched values.

    Points whose cells share a tile share one request per run of time steps. Small tiles waste requests on clustered
    points; big tiles fetch cells nobody asked for. Per-request latency dominates on ERDDAP and THREDDS.
    """
    best = None
    for tile in TILES:
        groups: dict[tuple, Group] = {}
        for pl in placed:
            for i, j, _ in pl.cells:
                groups.setdefault((pl.z, i // tile, j // tile), Group(pl.z)).cells.add((i, j))
        jobs, total = [], 0
        for key, g in groups.items():
            la0, la1, lo0, lo1 = g.bbox
            per_step = (la1 - la0 + 1) * (lo1 - lo0 + 1)
            for run in time_runs(t_needed, per_step) if has_time else [None]:
                total += per_step * ((run[1] - run[0] + 1) if run else 1)
                jobs.append((key, run))
        cost = len(jobs) * REQUEST_VALUES + total
        if best is None or (total <= MAX_FETCH_ELEMENTS and (cost < best[0] or best[4] > MAX_FETCH_ELEMENTS)):
            best = (cost, tile, groups, jobs, total)
    return best[1:]


async def extract(dset: Dataset, req: Request, deadline: Deadline) -> tuple[list[dict], dict]:
    src = dset.resolved.source
    ref = resolve_variables(src, [req.variable])[0]
    ds = src.groups[ref.group]
    dset.ds = ds
    var = ref.name
    da = ds[var]
    vc = coords_for(ds, var)
    lat_ref, lon_ref = vc.by_axis.get(LAT), vc.by_axis.get(LON)
    lat_dim, lon_dim = axis_dim(ds, lat_ref, vc.dims), axis_dim(ds, lon_ref, vc.dims)
    t_ref, z_ref = vc.by_axis.get(TIME), vc.by_axis.get(VERT)
    t_dim = t_ref.name if t_ref and t_ref.is_dim_coord else None
    z_dim = z_ref.name if z_ref and z_ref.is_dim_coord else None
    if not (lat_dim and lon_dim) or len({lat_dim, lon_dim, t_dim, z_dim} - {None}) < 2 + bool(t_dim) + bool(z_dim):
        raise ActorError(
            NOT_GRIDDED,
            f"Variable {var!r} has no 1D latitude and longitude dimensions (dims: {', '.join(vc.dims)}).",
            "v1 supports regular and rectilinear lat/lon grids. Curvilinear (2D lat/lon) grids are not supported yet.",
        )
    for d in vc.dims:
        if d not in (lat_dim, lon_dim, t_dim, z_dim) and ds.sizes[d] > 1:
            raise ActorError(
                UNSUPPORTED_STRUCTURE,
                f"Variable {var!r} has an extra dimension {d!r} of size {ds.sizes[d]}.",
                "Only time, depth/level, latitude and longitude dimensions can vary; others must have size 1.",
            )
    notes: list[str] = []
    units = da.attrs.get("units")
    units = str(units) if units is not None else None

    # time selection: list of (requested label, time index or None)
    times: list[tuple[str | None, int | None]]
    taxis = None
    if t_dim:
        enc = time_encoding(ds[t_dim])
        if enc is None:
            raise bad(f"Time axis {t_dim!r} has no CF units (… since …).", "This dataset's time cannot be decoded.")
        taxis = TimeAxis(ds[t_dim].values, enc)
        if req.timestamps:
            times = [(t, taxis.match(t)) for t in req.timestamps]
        elif req.time_range:
            idx = taxis.in_range(*req.time_range)
            if len(idx) > MAX_TIMESTAMPS:
                raise ActorError(
                    LIMIT_EXCEEDED,
                    f"timeRange covers {len(idx)} time steps; the limit is {MAX_TIMESTAMPS} per run.",
                    f"Shorten timeRange to at most {MAX_TIMESTAMPS} steps ({taxis.iso[idx[0]]} to "
                    f"{taxis.iso[idx[MAX_TIMESTAMPS - 1]]}) and run the rest separately. Nothing was charged.",
                    timeSteps=len(idx),
                    maxTimestamps=MAX_TIMESTAMPS,
                )
            label = f"{req.time_range[0]}/{req.time_range[1]}"
            times = [(label, i) for i in idx] or [(label, None)]
        elif taxis.axis.n == 1:
            times = [(None, 0)]
        else:
            raise bad(
                f"The dataset has {taxis.axis.n} time steps ({taxis.iso[0]} to {taxis.iso[-1]}).",
                "Give timestamps or timeRange.",
            )
    else:
        if req.timestamps or req.time_range:
            notes.append(f"Variable {var!r} has no time dimension; timestamps/timeRange were ignored.")
        times = [(None, None)]

    lat_ax = Axis(ds[lat_ref.name].values)
    lon_ax, convention = lon_axis(ds[lon_ref.name].values)
    z_ax = Axis(ds[z_dim].values) if z_dim else None
    lat_vals, lon_vals = ds[lat_ref.name].values, ds[lon_ref.name].values
    z_vals = ds[z_dim].values if z_dim else None

    placed: list[Placed] = []
    for p in req.points:
        pl = Placed(p)
        placed.append(pl)
        if z_ax is not None:
            if p.depth is None:
                if z_ax.n > 1:
                    raise bad(
                        f"Variable {var!r} has {z_ax.n} levels on {z_dim!r} ({z_ax.sorted[0]:g} to "
                        f"{z_ax.sorted[-1]:g} {ds[z_dim].attrs.get('units', '')}); point {p.id!r} has no depth.",
                        "Give depth for every point, in the dataset's vertical units.",
                    )
                pl.z = 0
            else:
                loc = z_ax.locate(p.depth)
                if loc is None:
                    pl.reason = "depth"
                    continue
                pl.z = loc.nearest
        elif p.depth is not None and "depth-ignored" not in notes:
            notes.append("depth-ignored")
        la = lat_ax.locate(p.lat)
        lon_c = to_convention(p.lon, convention)
        # a regional grid can reach past its convention's seam (for example 170 to 190 in -180..180)
        lo = next((x for x in (lon_ax.locate(c) for c in (lon_c, lon_c - 360.0, lon_c + 360.0)) if x), None)
        if la is None or lo is None:
            pl.reason = "latitude" if la is None else "longitude"
            continue
        pl.nearest = (la.nearest, lo.nearest)
        if req.method == "nearest":
            pl.cells = [(la.nearest, lo.nearest, 1.0)]
        else:
            w: dict[tuple[int, int], float] = {}
            for i, wy in ((la.i0, 1 - la.w), (la.i1, la.w)):
                for j, wx in ((lo.i0, 1 - lo.w), (lo.i1, lo.w)):
                    w[(i, j)] = w.get((i, j), 0.0) + wy * wx
            pl.cells = [(i, j, ww) for (i, j), ww in w.items() if ww > 1e-12]
    if "depth-ignored" in notes:
        notes[notes.index("depth-ignored")] = f"Variable {var!r} has no vertical dimension; point depths were ignored."

    t_needed = sorted({i for _, i in times if i is not None})
    tile, groups, jobs, total = plan(placed, t_needed, bool(t_dim))
    if total > MAX_FETCH_ELEMENTS:
        raise ActorError(
            LIMIT_EXCEEDED,
            f"The points and times need {total:,} grid values, over the {MAX_FETCH_ELEMENTS:,} limit per run.",
            "Use fewer points or timestamps per run, or split the run. Nothing was charged.",
        )
    dims = tuple(str(d) for d in da.dims)
    sem = asyncio.Semaphore(CONCURRENCY)

    async def fetch_job(key, run):
        g = groups[key]
        la0, la1, lo0, lo1 = g.bbox
        sel = {lat_dim: (la0, la1), lon_dim: (lo0, lo1)}
        if t_dim:
            sel[t_dim] = run
        if z_dim:
            sel[z_dim] = (g.z, g.z)
        async with sem:
            deadline.check("fetching the subset")
            for pause in (*RETRY_PAUSES_S, None):
                try:
                    values, status = await read(dset, var, sel)
                    break
                except ActorError as exc:
                    if pause is None or not retryable(exc):
                        raise
                    dset.stats["retries"] = dset.stats.get("retries", 0) + 1
                    deadline.check("retrying a subset request")
                    await asyncio.sleep(pause)
        order = [dims.index(t_dim)] if t_dim else []
        order += [dims.index(lat_dim), dims.index(lon_dim)]
        order += [k for k in range(len(dims)) if k not in order]
        values = np.transpose(values, order).reshape(((run[1] - run[0] + 1) if run else 1, la1 - la0 + 1, -1))
        status = np.transpose(status, order).reshape(values.shape)
        if run:
            for k, t in enumerate(range(run[0], run[1] + 1)):
                g.store[t] = (values[k], status[k])
        else:
            g.store[None] = (values[0], status[0])

    await asyncio.gather(*(fetch_job(k, r) for k, r in jobs))

    rows: list[dict] = []
    dtype = da.encoding.get("dtype", da.dtype)
    lat_dtype, lon_dtype = lat_vals.dtype, lon_vals.dtype
    flags: dict[str, int] = {}
    for pl in placed:
        p = pl.point
        base = {
            "pointId": p.id,
            "requestedLatitude": p.lat,
            "requestedLongitude": p.lon,
            "requestedDepth": p.depth,
            "gridLatitude": None,
            "gridLongitude": None,
            "gridDepth": as_number(z_vals[pl.z], z_vals.dtype) if z_vals is not None and pl.z is not None else None,
            "distanceKm": None,
        }
        if pl.nearest:
            glat = float(lat_vals[pl.nearest[0]])
            glon = float(lon_vals[pl.nearest[1]])
            base["gridLatitude"] = as_number(glat, lat_dtype)
            base["gridLongitude"] = as_number(like_request(glon, p.lon), lon_dtype)
            base["distanceKm"] = round(haversine_km(p.lat, p.lon, glat, glon), 3)
        for label, ti in times:
            row = {
                **base,
                "requestedTime": label,
                "time": taxis.iso[ti] if (taxis is not None and ti is not None) else None,
                "variable": var,
                "value": None,
                "units": units,
                "flag": OK,
                "method": req.method,
                "cellsUsed": 0,
            }
            if pl.reason or (t_dim and ti is None):
                row["flag"] = OOB
            else:
                acc = wsum = wmiss = 0.0
                worst = VALID
                for i, j, w in pl.cells:
                    g = groups[(pl.z, i // tile, j // tile)]
                    la0, _, lo0, _ = g.bbox
                    vals, st = g.store[ti]
                    v, s = vals[i - la0, j - lo0], int(st[i - la0, j - lo0])
                    if s == VALID and np.isfinite(v):
                        acc += w * float(v)
                        wsum += w
                        row["cellsUsed"] += 1
                    else:
                        wmiss += w
                        worst = max(worst, s)
                if wsum > 0:
                    row["value"] = as_number(acc / wsum, dtype)
                    row["flag"] = PARTIAL if wmiss > 0 else OK
                else:
                    row["flag"] = INVALID_FLAG if worst == OUT_OF_VALID_RANGE else FILL_FLAG
            flags[row["flag"]] = flags.get(row["flag"], 0) + 1
            rows.append(row)
    lat_order = "descending" if lat_vals[0] > lat_vals[-1] else "ascending"
    calendar = taxis.enc.calendar if taxis else None
    z_units = ds[z_dim].attrs.get("units") if z_dim else None
    summary = {
        "variable": var,
        "units": units,
        "method": req.method,
        "points": len(req.points),
        "timeSteps": len(times),
        "rows": len(rows),
        "flags": flags,
        "grid": {
            "latitude": {"name": lat_ref.name, "size": lat_ax.n, "order": lat_order},
            "longitude": {"name": lon_ref.name, "size": lon_ax.n, "convention": convention, "global": lon_ax.periodic},
            "time": {"name": t_dim, "size": taxis.axis.n if taxis else 0, "calendar": calendar},
            "vertical": {"name": z_dim, "size": z_ax.n if z_ax else 0, "units": z_units},
        },
        "notes": notes,
    }
    return rows, summary
