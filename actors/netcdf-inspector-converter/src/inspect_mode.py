"""Inspect mode: describe a file so an agent can build a convert call from the output alone."""

from __future__ import annotations

import math
from collections import Counter
from typing import Any

import numpy as np

from sv_core.netcdf.adapters import OpenedSource
from sv_core.netcdf.coords import (
    LAT,
    LON,
    TIME,
    VERT,
    classify,
    coords_for,
    decode_times,
    grid_key,
    iso,
    time_encoding,
    time_step,
)
from sv_core.netcdf.model import (
    VarRef,
    data_variables,
    join_path,
    mask_default_fill,
    own_variables,
    role_of,
    structure,
    valid_float,
)

from .config import DEFAULT_MAX_ROWS, HARD_LIMITS, MAX_ATTR_CHARS, MAX_GLOBAL_ATTRS, SUGGEST_TARGET_ROWS

CF_STANDARD_HINT = {"degree", "degrees", "deg"}


def safe_str(value: Any, limit: int = MAX_ATTR_CHARS) -> Any:
    """Attributes are untrusted: convert to plain JSON types and cap their length."""
    if isinstance(value, (bytes, np.bytes_)):
        value = value.decode("utf-8", "replace")
    if isinstance(value, np.ndarray):
        value = value.tolist()
    if isinstance(value, np.generic):
        value = value.item()
    if isinstance(value, float) and not math.isfinite(value):
        return str(value)
    if isinstance(value, (int, float, bool)) or value is None:
        return value
    if isinstance(value, (list, tuple)):
        items = [safe_str(v, 100) for v in value[:20]]
        return items + (["..."] if len(value) > 20 else [])
    s = str(value).replace("\x00", "")
    return s if len(s) <= limit else s[: limit - 3] + "..."


def _num(v: Any) -> Any:
    if v is None:
        return None
    if isinstance(v, (bytes, np.bytes_, str)):
        return safe_str(v, 100)
    if isinstance(v, np.ndarray):
        if v.dtype == np.float32:
            v = np.array([float(str(x)) for x in v.ravel()])
        v = v.tolist() if v.size > 1 else v.reshape(-1)[0].item()
    if isinstance(v, np.float32):
        v = float(str(v))
    if isinstance(v, np.generic):
        v = v.item()
    if isinstance(v, float) and not math.isfinite(v):
        return str(v)
    return v


def _variable_entry(ds, group: str, name: str) -> dict[str, Any]:
    var = ds[name]
    enc = var.encoding
    attrs = var.attrs
    dt = np.dtype(enc.get("dtype", var.dtype))
    packed_dtype = dt.name if dt.kind in "biuf" else str(dt)
    entry = {
        "name": join_path(group, name),
        "group": group,
        "dimensions": [str(d) for d in var.dims],
        "shape": [int(s) for s in var.shape],
        "dtype": packed_dtype,
        "decodedDtype": str(var.dtype),
        "units": safe_str(attrs.get("units")),
        "longName": safe_str(attrs.get("long_name")),
        "standardName": safe_str(attrs.get("standard_name")),
        "fillValue": _num(enc.get("_FillValue", attrs.get("_FillValue"))),
        "missingValue": _num(enc.get("missing_value", attrs.get("missing_value"))),
        "scaleFactor": _num(enc.get("scale_factor", attrs.get("scale_factor"))),
        "addOffset": _num(enc.get("add_offset", attrs.get("add_offset"))),
        "role": role_of(ds, name),
        "isCoordinate": False,
        "axis": classify(var, name),
        "estimatedRows": int(math.prod(var.shape)) if var.ndim else 1,
    }
    entry["isCoordinate"] = entry["role"] in ("coordinate", "auxiliaryCoordinate")
    return {k: v for k, v in entry.items() if v is not None or k in ("units", "fillValue", "axis")}


def _cf_hints(src: OpenedSource, variables: list[dict]) -> list[str]:
    hints = []
    conventions = None
    for ds in src.groups.values():
        conventions = conventions or ds.attrs.get("Conventions") or ds.attrs.get("conventions")
    if not conventions:
        hints.append("No Conventions global attribute; the file does not declare CF compliance.")
    for v in variables:
        if v["role"] not in ("data", "coordinate", "auxiliaryCoordinate"):
            continue
        if v.get("units") in (None, ""):
            if v["role"] == "data" or v["axis"] in (LON, LAT, TIME, VERT) or v["role"] == "coordinate":
                hints.append(f"{v['name']}: no units attribute.")
        elif v["axis"] in (LON, LAT) and str(v["units"]).lower() in CF_STANDARD_HINT:
            hints.append(f"{v['name']}: units {v['units']!r}; CF expects degrees_east / degrees_north.")
        if v["role"] == "data" and v.get("fillValue") is None and v.get("missingValue") is None and "int" in v["dtype"]:
            hints.append(f"{v['name']}: integer data without _FillValue or missing_value; no values are masked.")
        if v["role"] == "data" and not v.get("standardName"):
            hints.append(f"{v['name']}: no standard_name.")
    try:
        import cf_units  # noqa: F401  # optional, not installed by default
    except ImportError:
        pass
    return hints


def _lon_summary(vals: np.ndarray, name: str, units: Any) -> dict:
    v = valid_float(vals)
    if not v.size:
        return {"variable": name, "units": units, "min": None, "max": None, "status": "allMissing"}
    lo, hi = float(v.min()), float(v.max())
    convention = "0..360" if hi > 180 else "-180..180"
    out = {"variable": name, "units": units, "min": lo, "max": hi, "convention": convention}
    if np.ndim(vals) == 1 and np.unique(v).size > 1:
        out["resolution"] = float(np.round(np.median(np.abs(np.diff(np.sort(np.unique(v))))), 6))
    out["globalCoverage"] = bool(hi - lo >= 359)
    return out


def _coordinate_summary(src: OpenedSource, ref: VarRef | None) -> dict:
    if ref is None:
        return {}
    ds = src.groups[ref.group]
    vc = coords_for(ds, ref.name)
    out: dict[str, Any] = {}
    for axis, cref in vc.by_axis.items():
        var = ds[cref.name]
        if var.size > 50_000_000:
            out[axis] = {"variable": cref.name, "status": "notRead", "reason": "coordinate too large to summarise"}
            continue
        vals = np.asarray(var.values)
        units = safe_str(var.attrs.get("units"))
        if axis == LON:
            out[axis] = _lon_summary(vals, cref.name, units)
        elif axis == LAT:
            v = np.asarray(vals, dtype="float64")
            fin = valid_float(v)
            entry = {"variable": cref.name, "units": units}
            if fin.size:
                entry.update(min=float(fin.min()), max=float(fin.max()))
                if v.ndim == 1 and v.size > 1:
                    entry["order"] = "descending" if v[0] > v[-1] else "ascending"
            out[axis] = entry
        elif axis == TIME:
            enc = time_encoding(var)
            if not enc:
                out[axis] = {
                    "variable": cref.name,
                    "units": units,
                    "status": "undecodable",
                    "reason": "units not 'X since DATE'",
                }
                continue
            try:
                decoded = decode_times(mask_default_fill(vals), enc)
            except Exception as exc:  # noqa: BLE001
                out[axis] = {
                    "variable": cref.name,
                    "units": units,
                    "status": "undecodable",
                    "reason": safe_str(exc, 200),
                }
                continue
            valid = [d for d in decoded.ravel() if d is not None]
            entry = {"variable": cref.name, "units": units, "calendar": enc.calendar, "count": int(vals.size)}
            if valid:
                entry.update(start=iso(min(valid)), end=iso(max(valid)))
                if vals.ndim == 1:
                    entry.update(time_step(decoded))
            else:
                entry["status"] = "allMissing"
            out[axis] = entry
        elif axis == VERT:
            v = np.asarray(vals, dtype="float64") if np.issubdtype(vals.dtype, np.number) else None
            entry = {"variable": cref.name, "units": units, "positive": safe_str(var.attrs.get("positive"))}
            fin = valid_float(v) if v is not None else np.array([])
            if fin.size:
                entry.update(min=float(fin.min()), max=float(fin.max()), count=int(v.size))
            out[axis] = entry
    return out


def dominant_group(src: OpenedSource, data_vars: list[VarRef]) -> list[VarRef]:
    """Data variables sharing the most common (group, grid) with the most points; convert can plan them together."""
    if not data_vars:
        return []
    keyed = {}
    for r in data_vars:
        keyed.setdefault((r.group, grid_key(src.groups[r.group], r.name)), []).append(r)
    counts = Counter({k: len(v) for k, v in keyed.items()})

    def score(k):
        dims = k[1][0]
        has_coords = 0
        if keyed[k]:
            vc = coords_for(src.groups[k[0]], keyed[k][0].name)
            has_coords = len(vc.by_axis)
        return (has_coords, len(dims), counts[k], math.prod(src.groups[k[0]].sizes[d] for d in dims))

    best = max(keyed, key=score)
    refs = keyed[best]
    ds = src.groups[best[0]]
    return sorted(refs, key=lambda r: (not ds[r.name].attrs.get("standard_name"), refs.index(r)))


def suggest_convert(src: OpenedSource, source_input: dict, primary: list[VarRef], struct: dict) -> dict | None:
    if not primary or not struct.get("convertSupported"):
        return None
    ref = primary[0]
    ds = src.groups[ref.group]
    vc = coords_for(ds, ref.name)
    dims = vc.dims
    sizes = {d: int(ds.sizes[d]) for d in dims}
    chosen = primary[:5]
    suggestion: dict[str, Any] = {"mode": "convert", **source_input, "variables": [r.path for r in chosen]}
    suggestion["layout"] = "wide" if len(chosen) > 1 else "long"
    selected = dict(sizes)

    t_ref = vc.by_axis.get(TIME)
    if t_ref and t_ref.is_dim_coord and sizes[t_ref.name] > 1:
        enc = time_encoding(ds[t_ref.name])
        if enc:
            first = decode_times(np.asarray(ds[t_ref.name].values[:1]), enc)[0]
            if first is not None:
                suggestion["timeRange"] = [iso(first), iso(first)]
                selected[t_ref.name] = 1
    z_ref = vc.by_axis.get(VERT)
    if z_ref and z_ref.is_dim_coord and sizes[z_ref.name] > 1:
        z0 = float(np.asarray(ds[z_ref.name].values[0]))
        if math.isfinite(z0):
            suggestion["verticalRange"] = [z0, z0]
            selected[z_ref.name] = 1

    rows = math.prod(selected.values()) if selected else 1
    target = min(SUGGEST_TARGET_ROWS, DEFAULT_MAX_ROWS)
    if rows > target:
        # Decimate the largest remaining dimensions evenly.
        big = sorted((d for d in selected if selected[d] > 1), key=lambda d: -selected[d])[:2]
        factor = math.ceil((rows / target) ** (1 / max(1, len(big))))
        stride = {}
        for d in big:
            stride[d] = factor
            selected[d] = math.ceil(selected[d] / factor)
        rows = math.prod(selected.values())
        suggestion["stride"] = stride
    suggestion["outputFormat"] = "csv"
    suggestion["_estimatedRows"] = rows
    return suggestion


def inspect(src: OpenedSource, source_info: dict) -> dict:
    variables = []
    for g, ds in src.groups.items():
        for n in own_variables(ds):
            variables.append(_variable_entry(ds, g, n))
    data_vars = data_variables(src)
    primary = dominant_group(src, data_vars)
    struct = structure(src, primary)
    root = src.groups.get("/")
    gattrs = {}
    if root is not None:
        for i, (k, v) in enumerate(root.attrs.items()):
            if i >= MAX_GLOBAL_ATTRS:
                gattrs["_truncated"] = f"{len(root.attrs) - MAX_GLOBAL_ATTRS} more attributes not shown"
                break
            gattrs[safe_str(k, 100)] = safe_str(v)
    suggestion = suggest_convert(src, source_info.get("input", {}), primary, struct)
    est_rows = None
    if suggestion:
        est_rows = suggestion.pop("_estimatedRows")
    report = {
        "mode": "inspect",
        "source": source_info.get("source"),
        "format": {"name": src.format_name, "version": src.format_version, **src.extra},
        "fileSizeBytes": src.size_bytes,
        "groups": list(src.groups),
        "dimensions": [
            {"name": d.name, "group": d.group, "size": d.size, "unlimited": d.unlimited} for d in src.dimensions
        ],
        "variables": variables,
        "dataVariables": [r.path for r in data_vars],
        "structure": struct,
        "coordinates": _coordinate_summary(src, primary[0] if primary else None),
        "coordinatesFor": [r.path for r in primary],
        "globalAttributes": gattrs,
        "cfHints": _cf_hints(src, variables),
        "estimatedRows": {
            "perVariable": {v["name"]: v["estimatedRows"] for v in variables if v["role"] == "data"},
            "totalLongLayout": sum(v["estimatedRows"] for v in variables if v["role"] == "data"),
        },
        "limits": {
            "defaultMaxRows": DEFAULT_MAX_ROWS,
            "hardMaxRows": HARD_LIMITS.max_output_rows,
            "datasetRowsInline": HARD_LIMITS.small_result_rows,
            "maxInputBytes": HARD_LIMITS.max_input_bytes,
        },
        "suggestedConvertInput": suggestion,
        "suggestedConvertEstimatedRows": est_rows,
    }
    if not struct.get("convertSupported"):
        report["suggestedConvertInput"] = None
        report["suggestedConvertNote"] = "Convert is not available for this structure in this version."
    return report
