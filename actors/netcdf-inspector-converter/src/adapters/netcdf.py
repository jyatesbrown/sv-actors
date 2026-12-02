from __future__ import annotations

import os

import h5py
import netCDF4
import xarray as xr

from sv_core.errors import ActorError

from ..errors import NOT_NETCDF, OPENDAP_FAILED, UNSUPPORTED_STRUCTURE
from .base import OPEN_KWARGS, DimInfo, FormatAdapter, OpenedSource

HDF5_MAGIC = b"\x89HDF\r\n\x1a\n"
FORMAT_NAMES = {
    "NETCDF3_CLASSIC": ("NetCDF3", "classic"),
    "NETCDF3_64BIT_OFFSET": ("NetCDF3", "64-bit offset"),
    "NETCDF3_64BIT_DATA": ("NetCDF3", "64-bit data (CDF-5)"),
    "NETCDF4_CLASSIC": ("NetCDF4", "classic model (HDF5)"),
    "NETCDF4": ("NetCDF4", "enhanced model (HDF5)"),
}


def _signature(path: str) -> bytes:
    with open(path, "rb") as fh:
        return fh.read(8)


def _walk_groups(ds: netCDF4.Dataset, prefix: str = "/"):
    yield prefix, ds
    for name, grp in ds.groups.items():
        yield from _walk_groups(grp, prefix.rstrip("/") + "/" + name)


def _dims(nc: netCDF4.Dataset) -> list[DimInfo]:
    out = []
    for gpath, grp in _walk_groups(nc):
        for name, dim in grp.dimensions.items():
            out.append(DimInfo(name=name, group=gpath, size=len(dim), unlimited=dim.isunlimited()))
    return out


INHERITED = "inherited_from_group"


def _ancestors(gpath: str) -> list[str]:
    """Group paths from ``gpath`` up to the root, nearest first."""
    parts = gpath.strip("/").split("/") if gpath != "/" else []
    return ["/" + "/".join(parts[:i]) if i else "/" for i in range(len(parts), -1, -1)]


def _misresolved_dimensions(path: str, group_dims: dict[str, set[str]]) -> list[str]:
    """Variables whose dimension is an ancestor's although a nearer group defines one of the same name.

    netCDF4-python and xarray resolve dimensions by name (nearest group first), so such a variable would be read
    with the wrong length and the wrong coordinates. Only possible when a group redefines an ancestor's dimension.
    """
    shadowing = {
        g
        for g, dims in group_dims.items()
        if g != "/" and any(d in group_dims.get(a, ()) for d in dims for a in _ancestors(g)[1:])
    }
    if not shadowing:
        return []
    bad: list[str] = []
    with h5py.File(path, "r") as f:
        for gpath in group_dims:
            if not any(gpath == s or gpath.startswith(s.rstrip("/") + "/") for s in shadowing):
                continue
            for name, obj in f["/" if gpath == "/" else gpath].items():
                if not isinstance(obj, h5py.Dataset) or "DIMENSION_LIST" not in obj.attrs:
                    continue
                for i in range(obj.ndim):
                    scales = [sc.name for sc in obj.dims[i].values()]
                    if not scales:
                        continue
                    dgroup, _, dname = scales[0].rpartition("/")
                    dgroup = dgroup or "/"
                    nearest = next((a for a in _ancestors(gpath) if dname in group_dims.get(a, ())), None)
                    if nearest is not None and nearest != dgroup:
                        bad.append(gpath.rstrip("/") + "/" + name)
                        break
    return bad


class NetCDFAdapter(FormatAdapter):
    """NetCDF3 classic/64-bit and NetCDF4 (HDF5) files on local disk."""

    name = "netcdf"

    @staticmethod
    def probe(path: str) -> bool:
        sig = _signature(path)
        if sig[:3] == b"CDF" and sig[3:4] in (b"\x01", b"\x02", b"\x05"):
            return True
        if sig == HDF5_MAGIC:
            return True
        # HDF5 allows a user block; the superblock may sit at 512, 1024, 2048 ... bytes.
        size = os.path.getsize(path)
        with open(path, "rb") as fh:
            offset = 512
            while offset + 8 <= min(size, 1 << 20):
                fh.seek(offset)
                if fh.read(8) == HDF5_MAGIC:
                    return True
                offset *= 2
        return False

    def open(self, path_or_url: str) -> OpenedSource:
        try:
            nc = netCDF4.Dataset(path_or_url, "r")
        except OSError as exc:
            raise ActorError(
                NOT_NETCDF,
                "The file could not be opened as NetCDF ("
                + str(exc).split(":", 1)[-1].split("'")[0].strip(" :")
                + "). It may be truncated, corrupt, or another format.",
                "Check that the file is complete NetCDF3 or NetCDF4. Generic HDF5 and GRIB2 are not supported in v1.",
            ) from exc
        try:
            fmt, version = FORMAT_NAMES.get(nc.data_model, (nc.data_model, None))
            dims = _dims(nc)
            group_dims = {g: set(grp.dimensions) for g, grp in _walk_groups(nc)}
            group_paths = list(group_dims)
            disk_format = getattr(nc, "disk_format", None)
        finally:
            nc.close()
        if fmt == "NetCDF4" and len(group_paths) > 1:
            bad = _misresolved_dimensions(path_or_url, group_dims)
            if bad:
                raise ActorError(
                    UNSUPPORTED_STRUCTURE,
                    "Variable " + ", ".join(bad[:3]) + " uses a parent group's dimension although its own group "
                    "defines a dimension with the same name. It cannot be read with the right length and coordinates.",
                    "Rename the dimension in the child group, or move the variable to the group that defines its "
                    "dimension.",
                    variables=bad[:20],
                )
        groups: dict[str, xr.Dataset] = {}
        for gpath in group_paths:
            ds = xr.open_dataset(path_or_url, engine="netcdf4", group=None if gpath == "/" else gpath, **OPEN_KWARGS)
            groups[gpath] = _inherit_coordinates(ds, gpath, groups, group_dims)
        return OpenedSource(
            format_name=fmt,
            format_version=version,
            groups=groups,
            dimensions=dims,
            size_bytes=os.path.getsize(path_or_url),
            extra={"diskFormat": disk_format, "dataModel": fmt},
        )


def _inherit_coordinates(
    ds: xr.Dataset, gpath: str, opened: dict[str, xr.Dataset], group_dims: dict[str, set[str]]
) -> xr.Dataset:
    """Add the coordinate variable of each dimension defined in an ancestor group, as NetCDF4 scoping does.

    The coordinate is the nearest ancestor variable named like the dimension, searching no farther than the group
    that defines it; a dimension defined in this group (shadowing a parent's) never takes the parent's coordinate.
    """
    if gpath == "/":
        return ds
    parts = gpath.strip("/").split("/")
    ancestors = ["/" + "/".join(parts[:i]) if i else "/" for i in range(len(parts) - 1, -1, -1)]
    add = {}
    for d in ds.dims:
        if d in ds.variables or d in group_dims.get(gpath, ()):
            continue
        # Nearest coordinate variable first (CF search by proximity), up to the group that defines the dimension.
        for a in ancestors:
            parent = opened.get(a)
            if parent is not None and d in parent.variables and parent[d].dims == (d,):
                var = parent.variables[d].copy()
                var.encoding = {**var.encoding, INHERITED: var.encoding.get(INHERITED, a)}
                add[d] = var
                break
            if d in group_dims.get(a, ()):
                break
    return ds.assign_coords(add) if add else ds


class OPeNDAPAdapter(FormatAdapter):
    """OPeNDAP (DAP2) endpoints, read through pydap with an SSRF-guarded HTTP session.

    Only the requested slices are transferred; the full dataset is never downloaded.
    """

    name = "opendap"

    @staticmethod
    def probe(path: str) -> bool:  # pragma: no cover - URLs are classified in source.py
        return False

    def __init__(self, session=None) -> None:
        self.session = session

    def open(self, path_or_url: str) -> OpenedSource:
        from sv_core.fetch import guarded_requests_session

        session = self.session or guarded_requests_session()
        try:
            ds = xr.open_dataset(path_or_url, engine="pydap", session=session, **_pydap_kwargs())
        except ActorError:
            raise
        except Exception as exc:  # noqa: BLE001
            raise ActorError(
                OPENDAP_FAILED,
                f"The OPeNDAP endpoint could not be opened: {type(exc).__name__}: {str(exc)[:300]}",
                "Check the URL in a browser by adding .dds to it. Use the dataset URL without .html or query.",
            ) from exc
        dims = [DimInfo(name=str(k), group="/", size=int(v), unlimited=False) for k, v in ds.sizes.items()]
        unlimited = ds.encoding.get("unlimited_dims") or set()
        for d in dims:
            d.unlimited = d.name in unlimited
        return OpenedSource(
            format_name="OPeNDAP",
            format_version="DAP2",
            groups={"/": ds},
            dimensions=dims,
            size_bytes=None,
            remote=True,
            extra={"protocol": "DAP2"},
            _closers=[session.close],
        )


def _pydap_kwargs() -> dict:
    kw = dict(OPEN_KWARGS)
    kw.pop("decode_coords", None)
    kw["decode_coords"] = False
    return kw
