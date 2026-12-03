"""Fill, missing and valid-range masking that works the same for every backend (netCDF4, pydap, ERDDAP .nc).

xarray's own masking is skipped by some backends (pydap returns ERDDAP's float32 _FillValue unmasked), so values are
masked again here from the variable's encoding and attributes. Raw fill numbers never reach the output.
"""

from __future__ import annotations

import numpy as np
import xarray as xr

from .model import mask_default_fill

VALID, FILL, OUT_OF_VALID_RANGE = 0, 1, 2


def _numbers(value) -> list[float]:
    if value is None:
        return []
    arr = np.atleast_1d(np.asarray(value, dtype="float64")).ravel()
    return [float(v) for v in arr if np.isfinite(v)]


def _packing(var: xr.DataArray) -> tuple[float, float, bool]:
    enc, attrs = var.encoding, var.attrs
    scale = enc.get("scale_factor", attrs.get("scale_factor"))
    offset = enc.get("add_offset", attrs.get("add_offset"))
    packed = scale is not None or offset is not None
    return float(scale if scale is not None else 1.0), float(offset if offset is not None else 0.0), packed


def fill_values(var: xr.DataArray) -> list[float]:
    """Fill and missing values of ``var`` in decoded (scaled) units."""
    scale, offset, packed = _packing(var)
    raw = []
    for key in ("_FillValue", "missing_value"):
        raw += _numbers(var.encoding.get(key))
        raw += _numbers(var.attrs.get(key))
    return sorted({v * scale + offset if packed else v for v in raw})


def valid_bounds(var: xr.DataArray) -> tuple[float, float]:
    """CF valid_range / valid_min / valid_max in decoded units (packed integer bounds are unpacked)."""
    scale, offset, packed = _packing(var)
    lo, hi = -np.inf, np.inf
    rng = var.attrs.get("valid_range", var.encoding.get("valid_range"))
    vmin = var.attrs.get("valid_min", var.encoding.get("valid_min"))
    vmax = var.attrs.get("valid_max", var.encoding.get("valid_max"))
    if rng is not None and len(_numbers(rng)) == 2:
        lo, hi = _numbers(rng)
        ref = rng
    else:
        lo = _numbers(vmin)[0] if _numbers(vmin) else lo
        hi = _numbers(vmax)[0] if _numbers(vmax) else hi
        ref = vmin if vmin is not None else vmax
    if packed and ref is not None and np.issubdtype(np.asarray(ref).dtype, np.integer):
        lo, hi = sorted((lo * scale + offset, hi * scale + offset))
    return lo, hi


def mask(values, var: xr.DataArray) -> tuple[np.ndarray, np.ndarray]:
    """Decoded values -> (float64 values with NaN for masked cells, status array of VALID/FILL/OUT_OF_VALID_RANGE)."""
    out = mask_default_fill(values)
    status = np.zeros(out.shape, dtype="int8")
    for f in fill_values(var):
        hit = np.isclose(out, f, rtol=2.5e-7, atol=0.0)  # float32 rounding of the sentinel only if f != 0 else out == 0
        out[hit] = np.nan
    status[~np.isfinite(out)] = FILL
    lo, hi = valid_bounds(var)
    tol = 1e-6 * max(abs(lo) if np.isfinite(lo) else 0.0, abs(hi) if np.isfinite(hi) else 0.0)
    bad = np.isfinite(out) & ((out < lo - tol) | (out > hi + tol))
    out[bad] = np.nan
    status[bad] = OUT_OF_VALID_RANGE
    return out, status
