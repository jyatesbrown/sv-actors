"""Dataset-level helpers: variable lookup across groups, data-variable selection, structure detection."""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import xarray as xr

from sv_core.errors import ActorError

from .adapters import OpenedSource
from .coords import LAT, LON, coordinate_names, coords_for
from .errors import VARIABLE_NOT_FOUND

NC_FILL_DOUBLE = 9.969209968386869e36
DSG_TYPES = {"point", "timeseries", "trajectory", "profile", "timeseriesprofile", "trajectoryprofile"}


def valid_float(values) -> np.ndarray:
    """Finite values, also dropping the netCDF default fill (files without _FillValue keep it unmasked)."""
    v = np.asarray(values, dtype="float64").ravel()
    return v[np.isfinite(v) & (np.abs(v) < 9.9e36)]


def mask_default_fill(values) -> np.ndarray:
    """Float array with netCDF default fill values (used when no _FillValue is set) replaced by NaN."""
    v = np.asarray(values)
    if np.issubdtype(v.dtype, np.integer):
        info = np.iinfo(v.dtype)
        out = v.astype("float64")
        fills = {np.dtype("int8"): -127, np.dtype("int16"): -32767, np.dtype("int32"): -2147483647}
        fill = fills.get(v.dtype, info.max if info.min == 0 else None)
        if fill is not None:
            out[v == fill] = np.nan
        return out
    out = np.asarray(v, dtype="float64").copy()
    out[np.abs(out) >= 9.9e36] = np.nan
    return out


def join_path(group: str, name: str) -> str:
    return name if group == "/" else f"{group.rstrip('/')}/{name}"


@dataclass(frozen=True)
class VarRef:
    group: str
    name: str

    @property
    def path(self) -> str:
        return join_path(self.group, self.name)


def own_variables(ds: xr.Dataset) -> list[str]:
    """Variables defined in this group, without coordinates inherited from an ancestor group."""
    return [str(n) for n, v in ds.variables.items() if "inherited_from_group" not in v.encoding]


def all_variables(src: OpenedSource) -> list[VarRef]:
    return [VarRef(g, n) for g, ds in src.groups.items() for n in own_variables(ds)]


def is_numeric(var: xr.DataArray) -> bool:
    return np.issubdtype(var.dtype, np.number) or np.issubdtype(var.dtype, np.bool_)


def role_of(ds: xr.Dataset, name: str) -> str:
    dim_coords, aux = coordinate_names(ds)
    var = ds[name]
    if name in dim_coords:
        return "coordinate"
    if name in aux:
        return "auxiliaryCoordinate"
    for v in ds.variables.values():
        if v.attrs.get("bounds") == name or v.attrs.get("climatology") == name:
            return "bounds"
    if var.ndim == 0:
        return "scalar"
    if "grid_mapping_name" in var.attrs:
        return "gridMapping"
    if not is_numeric(var):
        return "text"
    return "data"


def qc_companion(ds: xr.Dataset, name: str) -> str | None:
    """Quality-flag variable for ``name``: a CF ancillary variable with flags, or ``<name>_QC`` (Argo)."""
    var = ds[name]
    for a in str(var.attrs.get("ancillary_variables", "")).split():
        if a in ds.variables and ds[a].dims == var.dims:
            av = ds[a].attrs
            if "flag_values" in av or "flag_meanings" in av or a.upper().endswith("_QC"):
                return a
    qc = f"{name}_QC"
    return qc if qc in ds.variables and ds[qc].dims == var.dims else None


def data_variables(src: OpenedSource) -> list[VarRef]:
    out = []
    for g, ds in src.groups.items():
        for n in own_variables(ds):
            if role_of(ds, str(n)) == "data":
                out.append(VarRef(g, str(n)))
    return out


def resolve_variables(src: OpenedSource, names: list[str]) -> list[VarRef]:
    refs = all_variables(src)
    by_path = {r.path.lstrip("/"): r for r in refs}
    out = []
    for raw in names:
        key = raw.strip().lstrip("/")
        if key in by_path:
            out.append(by_path[key])
            continue
        matches = [r for r in refs if r.name == key]
        if len(matches) == 1:
            out.append(matches[0])
            continue
        if len(matches) > 1:
            raise ActorError(
                VARIABLE_NOT_FOUND,
                f"Variable name {raw!r} exists in several groups.",
                "Use the full path, one of: " + ", ".join(m.path for m in matches[:10]),
            )
        available = [r.path for r in data_variables(src)] or [r.path for r in refs]
        close = [p for p in available if key.lower() in p.lower()][:5]
        raise ActorError(
            VARIABLE_NOT_FOUND,
            f"Variable {raw!r} is not in the file.",
            ("Did you mean: " + ", ".join(close) + ". " if close else "")
            + "Run mode=inspect to list variables. Data variables: "
            + ", ".join(available[:30])
            + (" ..." if len(available) > 30 else ""),
            availableVariables=available[:200],
        )
    return out


def ragged_variables(src: OpenedSource) -> list[str]:
    out = []
    for g, ds in src.groups.items():
        for n, v in ds.variables.items():
            if "sample_dimension" in v.attrs or "instance_dimension" in v.attrs:
                out.append(join_path(g, str(n)))
    return out


def feature_type(src: OpenedSource) -> str | None:
    for ds in src.groups.values():
        for key in ("featureType", "featuretype", "cdm_data_type"):
            ft = ds.attrs.get(key)
            if ft and str(ft).strip().lower() in DSG_TYPES:
                return str(ft).strip()
    return None


def structure(src: OpenedSource, primary: list[VarRef]) -> dict:
    ragged = ragged_variables(src)
    ft = feature_type(src)
    if ragged:
        return {
            "type": "discreteSamplingGeometry",
            "featureType": ft,
            "representation": "ragged array",
            "gridded": False,
            "convertSupported": False,
            "note": "Contiguous or indexed ragged arrays (variables with sample_dimension or instance_dimension: "
            + ", ".join(ragged[:5])
            + ") are detected but not converted in this version.",
        }
    if ft:
        return {
            "type": "discreteSamplingGeometry",
            "featureType": ft,
            "representation": "multidimensional array",
            "gridded": False,
            "convertSupported": True,
            "note": "Not a gridded file. Convert writes one row per element of the variable's dimensions "
            "(for profiles: one row per profile and level), with the profile's time, latitude and longitude.",
        }
    if primary:
        ref = primary[0]
        vc = coords_for(src.groups[ref.group], ref.name)
        lon, lat = vc.by_axis.get(LON), vc.by_axis.get(LAT)
        if lon and lat and lon.is_dim_coord and lat.is_dim_coord:
            return {"type": "grid", "gridded": True, "convertSupported": True}
        if lon and lat and len(lon.dims) == 2:
            return {
                "type": "curvilinearGrid",
                "gridded": True,
                "convertSupported": True,
                "note": "Latitude and longitude are 2D. A bbox is applied point by point.",
            }
    return {
        "type": "other",
        "gridded": False,
        "convertSupported": True,
        "note": "No latitude/longitude grid was recognised. Convert writes one row per element, keyed by "
        "dimension values or indices; bbox cannot be applied.",
    }
