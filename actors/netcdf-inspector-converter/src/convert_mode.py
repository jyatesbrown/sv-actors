"""Convert mode: stream a subset of one or more variables into a table, block by block."""

from __future__ import annotations

import math
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

import numpy as np
import pyarrow as pa

from sv_core.errors import OUTPUT_TOO_LARGE, ActorError
from sv_core.limits import Deadline
from sv_core.netcdf.adapters import OpenedSource
from sv_core.netcdf.coords import LAT, LON, TIME, VERT, grid_key, iso_times, time_encoding
from sv_core.netcdf.model import (
    VarRef,
    data_variables,
    is_numeric,
    mask_default_fill,
    qc_companion,
    ragged_variables,
    resolve_variables,
)

from .config import BLOCK_ELEMENTS, DATASET_PUSH_ROWS, HARD_LIMITS, MAX_AUX_ELEMENTS, PREVIEW_ROWS
from .errors import CHARGE_LIMIT_TOO_LOW, EMPTY_SELECTION, INCOMPATIBLE_DIMENSIONS, UNSUPPORTED_STRUCTURE
from .inputs import Request, bad
from .subset import Plan, lon180, plan_for
from .units import with_units
from .writers import TableWriter


@dataclass
class Col:
    name: str
    kind: str  # time | lat | lon | vertical | dim | aux | qc
    source: str | None
    dims: tuple[str, ...]
    units: str | None
    pa_type: pa.DataType


@dataclass
class Stats:
    count: int = 0
    missing: int = 0
    total: float = 0.0
    min: float = math.inf
    max: float = -math.inf

    def update(self, v: np.ndarray) -> None:
        ok = np.isfinite(v)
        n = int(ok.sum())
        self.missing += int(v.size - n)
        if n:
            vals = v[ok].astype("float64")
            self.count += n
            self.total += float(vals.sum())
            self.min = min(self.min, float(vals.min()))
            self.max = max(self.max, float(vals.max()))

    def to_dict(self) -> dict:
        return {
            "count": self.count,
            "missing": self.missing,
            "min": self.min if self.count else None,
            "max": self.max if self.count else None,
            "mean": self.total / self.count if self.count else None,
        }


@dataclass
class ConvertResult:
    rows: int
    columns: list[str]
    units: dict[str, str]
    path: str
    preview: list[dict]
    stats: dict[str, dict] = field(default_factory=dict)
    estimated_rows: int = 0
    notes: list[str] = field(default_factory=list)
    variables: list[str] = field(default_factory=list)
    subset: dict[str, Any] = field(default_factory=dict)


def _units(ds, name: str | None) -> str | None:
    if not name:
        return None
    u = ds[name].attrs.get("units")
    return str(u) if u is not None and str(u).strip() else None


def _columns_for(ds, plan: Plan) -> list[Col]:
    vc = plan.coords
    cols: list[Col] = []
    covered: set[str] = set()
    t = vc.by_axis.get(TIME)
    if t and t.dims and time_encoding(ds[t.name]):
        cols.append(Col("time", "time", t.name, t.dims, "ISO 8601 UTC", pa.string()))
        covered.add(t.name)
    for axis, kind, cname in ((LAT, "lat", "latitude"), (LON, "lon", "longitude")):
        ref = vc.by_axis.get(axis)
        if ref and ref.dims:
            units = "degrees_east" if axis == LON else "degrees_north"
            cols.append(Col(cname, kind, ref.name, ref.dims, units, pa.float64()))
            covered.add(ref.name)
    z = vc.by_axis.get(VERT)
    if z and z.dims and is_numeric(ds[z.name]):
        cols.append(Col(z.name.rsplit("/", 1)[-1], "vertical", z.name, z.dims, _units(ds, z.name), pa.float64()))
        covered.add(z.name)
    for d in plan.dims:
        if d in covered:
            continue
        if d in ds.variables and ds[d].dims == (d,):
            typ = pa.float64() if is_numeric(ds[d]) else pa.string()
            cols.append(Col(d, "dim", d, (d,), _units(ds, d), typ))
        else:
            cols.append(Col(d, "dim", None, (d,), None, pa.int64()))
    for ref in vc.aux:
        if ref.name in covered or not ref.dims:
            continue
        typ = pa.float64() if is_numeric(ds[ref.name]) else pa.string()
        if ds[ref.name].size <= MAX_AUX_ELEMENTS:
            cols.append(Col(ref.name, "aux", ref.name, ref.dims, _units(ds, ref.name), typ))
            covered.add(ref.name)
    for c in list(cols):
        if c.source is None:
            continue
        qcs = [qc_companion(ds, c.source)]
        if c.kind in ("lat", "lon") and "POSITION_QC" in ds.variables and ds["POSITION_QC"].dims == c.dims:
            qcs.append("POSITION_QC")
        for qc in qcs:
            if qc and qc not in covered and qc not in plan.variables:
                cols.append(Col(qc, "qc", qc, c.dims, None, pa.string()))
                covered.add(qc)
    used: set[str] = set()
    for c in cols:
        # e.g. a 2D coordinate shown as "latitude" next to an index-only dimension named "latitude".
        while c.name in used:
            c.name += "_index" if c.source is None else f"_{c.kind}"
        used.add(c.name)
    return cols


def _block_slices(combo: dict[str, slice], dims: tuple[str, ...]):
    """Split one segment combination into blocks of at most BLOCK_ELEMENTS elements."""
    lens = [len(range(combo[d].start, combo[d].stop, combo[d].step)) for d in dims]
    if not dims:
        yield {}
        return
    chunk = list(lens)
    budget = BLOCK_ELEMENTS
    for i in range(len(dims) - 1, -1, -1):
        if lens[i] <= budget:
            budget //= max(1, lens[i])
            budget = max(budget, 1)
        else:
            chunk[i] = max(1, budget)
            for j in range(i):
                chunk[j] = 1
            break
    ranges = []
    for d, n, c in zip(dims, lens, chunk, strict=True):
        s = combo[d]
        r = range(s.start, s.stop, s.step)
        ranges.append([slice(r[k], r[min(k + c, n) - 1] + 1, s.step) for k in range(0, n, c)])
    from itertools import product

    for parts in product(*ranges):
        yield dict(zip(dims, parts, strict=True))


def _bcast(arr: np.ndarray, cdims: tuple[str, ...], dims: tuple[str, ...], shape: tuple[int, ...]) -> np.ndarray:
    order = sorted(range(len(cdims)), key=lambda i: dims.index(cdims[i]))
    arr = np.transpose(arr, order) if len(cdims) > 1 else arr
    sorted_dims = [cdims[i] for i in order]
    view_shape = [shape[k] if d in sorted_dims else 1 for k, d in enumerate(dims)]
    return np.broadcast_to(arr.reshape(view_shape), shape).ravel()


class _CoordCache:
    def __init__(self, ds) -> None:
        self.ds = ds
        self._full: dict[str, np.ndarray] = {}

    def full(self, name: str, kind: str) -> np.ndarray:
        key = f"{kind}:{name}"
        if key not in self._full:
            var = self.ds[name]
            self._full[key] = _coord_values(var, np.asarray(var.values), kind)
        return self._full[key]

    def block(self, c: Col, sl: dict[str, slice], idx: dict[str, np.ndarray]) -> np.ndarray:
        """Coordinate values for one block: 1D coordinates are cached; larger ones are read per block."""
        if len(c.dims) <= 1:
            full = self.full(c.source, c.kind)
            return full[np.ix_(*(idx[d] for d in c.dims))] if c.dims else full
        var = self.ds[c.source]
        return _coord_values(var, np.asarray(var.isel({d: sl[d] for d in c.dims}).values), c.kind)


def _coord_values(var, vals: np.ndarray, kind: str) -> np.ndarray:
    if kind == "qc":
        if np.issubdtype(vals.dtype, np.number):
            vals = mask_default_fill(vals)
            return np.array([str(int(x)) if np.isfinite(x) else None for x in vals.ravel()], dtype=object).reshape(
                vals.shape
            )
        return np.array([_text(x) for x in vals.ravel()], dtype=object).reshape(vals.shape)
    if vals.dtype == np.float32:
        # Time offsets are decoded unrounded, matching the timeRange filter in plan_for.
        vals = vals.astype("float64") if kind == "time" else f32_to_f64(vals)
    if kind == "time":
        return iso_times(mask_default_fill(vals), time_encoding(var))
    if kind == "lon":
        return lon180(mask_default_fill(vals))
    if kind in ("lat", "vertical") or (np.issubdtype(vals.dtype, np.number) and kind != "dim"):
        return mask_default_fill(vals)
    if not np.issubdtype(vals.dtype, np.number):
        return np.array([_text(x) for x in vals.ravel()], dtype=object).reshape(vals.shape)
    return vals


def _text(x) -> str | None:
    if x is None or (isinstance(x, float) and math.isnan(x)):
        return None
    if isinstance(x, bytes):
        x = x.decode("utf-8", "replace")
    s = str(x).strip()
    return s or None


def f32_to_f64(v: np.ndarray) -> np.ndarray:
    """float32 -> float64 rounded to 7 significant digits (float32 precision): 28.94, not 28.939998626708984."""
    if v.dtype != np.float32:
        return v
    out = v.astype("float64")
    finite = np.isfinite(out) & (out != 0)
    if finite.any():
        exp = np.zeros(out.shape, dtype="int64")
        exp[finite] = np.floor(np.log10(np.abs(out[finite]))).astype("int64")
        for e in np.unique(exp[finite]):
            m = finite & (exp == e)
            out[m] = np.round(out[m], int(6 - e))
    return out


def _data_block(var, sl: dict[str, slice]) -> np.ndarray:
    raw = np.asarray(var.isel({d: sl[d] for d in var.dims}).values)
    if np.issubdtype(raw.dtype, np.integer) or np.issubdtype(raw.dtype, np.bool_):
        if "_FillValue" in var.encoding or "missing_value" in var.encoding:
            return raw.astype("float64")
        return mask_default_fill(raw)
    if np.issubdtype(raw.dtype, np.floating):
        if "_FillValue" not in var.encoding and "missing_value" not in var.encoding:
            raw = np.where(np.abs(raw) >= 9.9e36, np.nan, raw)
        return f32_to_f64(raw)
    return np.array([_text(x) for x in raw.ravel()], dtype=object).reshape(raw.shape)


def _flags(var, sl: dict[str, slice]) -> np.ndarray:
    """Quality flags as text: Argo char flags as-is, numeric flags as integers ("1", not "1.0")."""
    v = _data_block(var, sl).ravel()
    if v.dtype == object:
        return v
    return np.array([None if not np.isfinite(x) else str(int(x)) for x in v], dtype=object)


def _pick_variables(src: OpenedSource, req: Request) -> list[VarRef]:
    if req.variables:
        refs = resolve_variables(src, req.variables)
    else:
        refs = data_variables(src)
        if not refs:
            raise bad("The file has no data variables to convert.", "Name variables explicitly; see mode=inspect.")
    if req.layout == "wide":
        chosen = {(r.group, r.name) for r in refs}
        for r in list(refs):
            qc = qc_companion(src.groups[r.group], r.name)
            if qc and (r.group, qc) not in chosen:
                refs.append(VarRef(r.group, qc))
                chosen.add((r.group, qc))
    for r in refs:
        var = src.groups[r.group][r.name]
        if var.ndim == 0:
            raise bad(f"{r.path} is a scalar.", "Choose variables with at least one dimension.")
        if req.layout == "long" and not is_numeric(var):
            raise bad(
                f"{r.path} is a text variable; long layout needs numeric values.", "Use layout=wide for text variables."
            )
    return refs


def _suggest(req: Request, plan_rows: list[tuple[Plan, int]], limit: int) -> dict:
    total = sum(r for _, r in plan_rows)
    plan = max(plan_rows, key=lambda x: x[1])[0]
    factor = total / max(1, limit)
    s: dict[str, Any] = {"mode": "convert"}
    vc = plan.coords
    t = vc.by_axis.get(TIME)
    stride = dict(req.stride)
    if t and t.is_dim_coord and len(plan.indices[t.name]) > 1 and len(plan.indices[t.name]) >= factor:
        keep = max(1, int(len(plan.indices[t.name]) / factor))
        s["hint"] = f"Keep about {keep} of {len(plan.indices[t.name])} time steps with a shorter timeRange."
    big = [d for d in plan.dims if len(plan.indices[d]) > 1 and not (t and d == t.name)]
    big = sorted(big, key=lambda d: -len(plan.indices[d]))[:2]
    if big:
        f = math.ceil(factor ** (1 / len(big))) if not s.get("hint") else 1
        if f > 1:
            for d in big:
                stride[d] = stride.get(d, 1) * f
            s["stride"] = stride
    if not s.get("hint") and not s.get("stride"):
        s["hint"] = "Request fewer variables or a smaller bbox."
    return s


def convert(
    src: OpenedSource,
    req: Request,
    deadline: Deadline,
    out_path: str,
    sink: Callable[[list[dict]], None] | None = None,
    row_budget: int | None = None,
) -> ConvertResult:
    """``sink`` gets every row in chunks (writeAllRowsToDataset); ``row_budget`` caps rows by the max charge."""
    ragged = ragged_variables(src)
    if ragged:
        raise ActorError(
            UNSUPPORTED_STRUCTURE,
            "This file stores discrete sampling geometry features as ragged arrays (" + ", ".join(ragged[:3]) + ").",
            "Ragged-array conversion is planned for v2. mode=inspect still describes the file.",
        )
    refs = _pick_variables(src, req)
    chosen = {(r.group, r.name) for r in refs}
    # Quality-flag variables are written on the grid of the value they flag, not on their own coordinates.
    flag_of: dict[tuple[str, str], str] = {}
    for r in refs:
        qc = qc_companion(src.groups[r.group], r.name)
        if qc and (r.group, qc) in chosen and (r.group, r.name) not in flag_of:
            flag_of.setdefault((r.group, qc), r.name)
    groups: dict[tuple, list[VarRef]] = {}
    for r in refs:
        # Same dimensions are not enough: each plan uses one set of coordinates for all its variables.
        base = r.name
        while (r.group, base) in flag_of:
            base = flag_of[(r.group, base)]
        groups.setdefault((r.group, grid_key(src.groups[r.group], base)), []).append(r)
    if req.layout == "wide" and len(groups) > 1:
        raise ActorError(
            INCOMPATIBLE_DIMENSIONS,
            "layout=wide needs variables with the same dimensions and coordinates; the selection has several sets.",
            "Use layout=long, or pick variables from one set: "
            + "; ".join(f"{list(k[1])}: {', '.join(r.path for r in v[:6])}" for k, v in groups.items()),
        )
    plans: list[tuple[Plan, list[VarRef]]] = []
    empty: ActorError | None = None
    skipped: list[str] = []
    for (group, _grid), members in groups.items():
        try:
            names = sorted((m.name for m in members), key=lambda n: (group, n) in flag_of)
            plan = plan_for(src.groups[group], group, names, req)
        except ActorError as exc:
            # In long layout a grid outside the filters is skipped; the run fails only if every grid is empty.
            if exc.code != EMPTY_SELECTION or len(groups) == 1:
                raise
            empty = empty or exc
            skipped.append(f"{', '.join(m.path for m in members)}: no values inside the filters; skipped.")
            continue
        plans.append((plan, members))
    if not plans:
        raise empty
    per_plan = [(p, p.estimated_rows * (len(m) if req.layout == "long" else 1)) for p, m in plans]
    estimate = sum(r for _, r in per_plan)
    limit = min(req.max_rows, HARD_LIMITS.max_output_rows)
    if estimate > limit:
        raise ActorError(
            OUTPUT_TOO_LARGE,
            f"The request would produce about {estimate:,} rows; the limit for this run is {limit:,}.",
            f"Add a bbox, timeRange, verticalRange or stride; estimated {estimate:,} rows, limit {limit:,}.",
            estimatedRows=estimate,
            limitRows=limit,
            suggestedInput=_suggest(req, per_plan, limit),
        )
    if row_budget is not None and estimate > row_budget:
        raise ActorError(
            CHARGE_LIMIT_TOO_LOW,
            f"Writing about {estimate:,} rows to the dataset would cost more than this run's maximum charge "
            f"(covers {row_budget:,} rows).",
            "Raise the run's maximum cost, narrow the subset, or turn off writeAllRowsToDataset.",
            estimatedRows=estimate,
            limitRows=row_budget,
        )

    csv = req.output_format == "csv"
    union: dict[str, Col] = {}
    plan_cols: list[list[Col]] = []
    for plan, _ in plans:
        cols = _columns_for(src.groups[plan.group], plan)
        plan_cols.append(cols)
        for c in cols:
            while c.name in union and (union[c.name].kind, union[c.name].pa_type) != (c.kind, c.pa_type):
                c.name += f"_{c.kind}"
            union.setdefault(c.name, c)

    def out_name(name: str, units: str | None, kind: str) -> str:
        return with_units(name, units) if csv and kind not in ("time", "lat", "lon", "dim") else name

    units_map: dict[str, str] = {}
    fields: list[pa.Field] = []
    for c in union.values():
        n = out_name(c.name, c.units, c.kind)
        fields.append(pa.field(n, c.pa_type, metadata={"units": c.units or ""}))
        if c.units:
            units_map[n] = c.units
    var_names: dict[str, str] = {}
    qc_of = {m.path: qc_companion(src.groups[p.group], m.name) for p, ms in plans for m in ms}
    if req.layout == "long":
        fields += [pa.field("variable", pa.string()), pa.field("value", pa.float64()), pa.field("units", pa.string())]
        if any(qc_of.values()):
            fields.append(pa.field("qc", pa.string(), metadata={"description": "quality flag of value"}))
    else:
        plan, members = plans[0]
        ds = src.groups[plan.group]
        taken = {f.name for f in fields}
        for m in members:
            u = _units(ds, m.name)
            n = out_name(m.path.lstrip("/"), u, "data")
            while n in taken:
                n += "_value"
            taken.add(n)
            var_names[m.path] = n
            typ = pa.float64() if is_numeric(ds[m.name]) else pa.string()
            meta = {"units": u or "", "long_name": str(ds[m.name].attrs.get("long_name", ""))[:200]}
            fields.append(pa.field(n, typ, metadata=meta))
            if u:
                units_map[n] = u
    schema = pa.schema(fields, metadata={"source": "netcdf-inspector-converter", "layout": req.layout})
    writer = TableWriter(out_path, req.output_format, schema, gzip=req.gzip)
    stats: dict[str, Stats] = {}
    preview: list[dict] = []
    notes = [n for p, _ in plans for n in p.notes] + skipped
    if req.gzip and req.output_format == "parquet":
        notes.append("gzip was not applied: Parquet files are already compressed (zstd).")
    if any(not p.estimate_exact for p, _ in plans) or req.drop_missing:
        notes.append("estimatedRows is an upper bound.")

    inside = False
    try:
        for (plan, members), cols in zip(plans, plan_cols, strict=True):
            ds = src.groups[plan.group]
            cache = _CoordCache(ds)
            units_by_var = {m.path: _units(ds, m.name) for m in members}
            for combo in plan.combos():
                for sl in _block_slices(combo, plan.dims):
                    deadline.check("the conversion")
                    idx = {d: np.arange(s.start, s.stop, s.step) for d, s in sl.items()}
                    shape = tuple(len(idx[d]) for d in plan.dims)
                    n = math.prod(shape) if shape else 1
                    keep = np.ones(n, dtype=bool)
                    for m in plan.masks:
                        sub = m.values[np.ix_(*(idx[d] for d in m.dims))]
                        keep &= _bcast(sub, m.dims, plan.dims, shape)
                    inside = inside or bool(keep.any())
                    coord_arrays: dict[str, Any] = {}
                    for c in cols:
                        if c.source is None:
                            coord_arrays[c.name] = _bcast(idx[c.dims[0]], c.dims, plan.dims, shape)
                        else:
                            coord_arrays[c.name] = _bcast(cache.block(c, sl, idx), c.dims, plan.dims, shape)
                    values = {m.path: _data_block(ds[m.name], sl).ravel() for m in members}
                    if req.include_stats:
                        for p, v in values.items():
                            if v.dtype != object:
                                stats.setdefault(p, Stats()).update(v[keep])
                    if req.layout == "long":
                        for m in members:
                            v = values[m.path]
                            rk = keep & np.isfinite(v) if req.drop_missing else keep
                            table = _table(schema, union, cols, coord_arrays, rk, out_name)
                            k = int(rk.sum())
                            table = table.append_column("variable", pa.array([m.path] * k, pa.string()))
                            table = table.append_column("value", pa.array(v[rk], pa.float64(), from_pandas=True))
                            table = table.append_column("units", pa.array([units_by_var[m.path]] * k, pa.string()))
                            if "qc" in schema.names:
                                qc = qc_of[m.path]
                                flags = _flags(ds[qc], sl)[rk] if qc else [None] * k
                                table = table.append_column("qc", pa.array(flags, pa.string(), from_pandas=True))
                            _emit(writer, table, preview, sink)
                    else:
                        rk = keep
                        if req.drop_missing:
                            anyv = np.zeros(n, dtype=bool)
                            for m in members:
                                if (m.group, m.name) in flag_of:
                                    continue  # a flag alone does not make a row worth keeping
                                v = values[m.path]
                                anyv |= np.isfinite(v) if v.dtype != object else np.array([x is not None for x in v])
                            rk = keep & anyv
                        table = _table(schema, union, cols, coord_arrays, rk, out_name)
                        for m in members:
                            v = values[m.path][rk]
                            typ = schema.field(var_names[m.path]).type
                            table = table.append_column(var_names[m.path], pa.array(v, typ, from_pandas=True))
                        _emit(writer, table, preview, sink)
    finally:
        writer.close()
    if not inside:
        # estimatedRows can be an upper bound when masks on different dimensions never overlap.
        raise ActorError(
            EMPTY_SELECTION,
            "No points of the selected variables lie inside all the filters at once.",
            "Widen bbox, timeRange or verticalRange. mode=inspect shows the coordinate ranges of the file.",
        )
    return ConvertResult(
        rows=writer.rows,
        columns=schema.names,
        units=units_map,
        path=out_path,
        preview=preview,
        stats={k: v.to_dict() for k, v in stats.items()},
        estimated_rows=estimate,
        notes=notes,
        variables=[r.path for r in refs],
    )


def _table(schema, union, cols, coord_arrays, keep, out_name) -> pa.Table:
    present = {c.name for c in cols}
    arrays, names = [], []
    k = int(keep.sum())
    for c in union.values():
        n = out_name(c.name, c.units, c.kind)
        typ = schema.field(n).type
        if c.name in present:
            arr = coord_arrays[c.name][keep]
            arrays.append(pa.array(arr, typ, from_pandas=True))
        else:
            arrays.append(pa.nulls(k, typ))
        names.append(n)
    return pa.Table.from_arrays(arrays, names=names) if names else pa.table({"_": pa.nulls(k)}).drop(["_"])


def _emit(writer: TableWriter, table: pa.Table, preview: list[dict], sink) -> None:
    writer.write(table)
    if len(preview) < PREVIEW_ROWS:
        preview.extend(table.slice(0, PREVIEW_ROWS - len(preview)).to_pylist())
    if sink is not None:
        for start in range(0, table.num_rows, DATASET_PUSH_ROWS):
            sink(table.slice(start, DATASET_PUSH_ROWS).to_pylist())
