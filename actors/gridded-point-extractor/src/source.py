"""Open the dataset with the shared NetCDF engine and read only the needed hyperslabs.

ERDDAP griddap: metadata over DAP2, data as ERDDAP index constraints (``var[a:1:b][..]`` in a .nc response).
OPeNDAP: DAP2 slicing through xarray/pydap. Direct NetCDF: one download (size-checked), then local reads.
A THREDDS fileServer URL is read through its OPeNDAP (dodsC) endpoint when the server offers one.
"""

from __future__ import annotations

import asyncio
import os
import re
import tempfile
from dataclasses import dataclass, field
from urllib.parse import quote, urlsplit

import numpy as np
import xarray as xr

from sv_core import fetch
from sv_core.errors import FETCH_FAILED, ActorError
from sv_core.netcdf import source as engine
from sv_core.netcdf.adapters.base import OPEN_KWARGS
from sv_core.netcdf.values import mask

from .config import HARD_LIMITS, MAX_RESPONSE_BYTES
from .errors import NOT_GRIDDED

_GRIDDAP = re.compile(r"^(?P<base>.*/griddap/[^/?#]+?)(?:\.[A-Za-z0-9]+)?(?:[?#].*)?$")


@dataclass
class Dataset:
    kind: str  # erddap-griddap | opendap | netcdf
    url: str
    ds: xr.Dataset
    resolved: engine.Resolved
    erddap_base: str | None = None
    stats: dict = field(default_factory=lambda: {"requests": 0, "bytes": 0, "values": 0})

    def close(self) -> None:
        self.resolved.close()


def erddap_base(url: str) -> str | None:
    path = urlsplit(url).path
    if "/tabledap/" in path:
        raise ActorError(
            NOT_GRIDDED,
            "This is an ERDDAP tabledap URL (station or track data), not a gridded dataset.",
            "Use a griddap dataset URL, for example https://coastwatch.pfeg.noaa.gov/erddap/griddap/ncdcOisst21Agg_LonPM180.",
        )
    m = _GRIDDAP.match(url)
    return m.group("base") if m else None


def _fileserver_to_dods(url: str) -> str | None:
    return url.replace("/thredds/fileServer/", "/thredds/dodsC/", 1) if "/thredds/fileServer/" in url else None


async def open_dataset(url: str) -> Dataset:
    fetch.validate_url(url) if url.lower().startswith("http") else None
    base = erddap_base(url)
    if base:
        res = await engine.resolve(base, None, HARD_LIMITS.max_input_bytes)
        return Dataset("erddap-griddap", url, res.source.groups["/"], res, erddap_base=base)
    if engine.looks_like_opendap(url) or url.lower().startswith(("dap2://", "dap4://")):
        res = await engine.resolve(url, None, HARD_LIMITS.max_input_bytes)
        return Dataset("opendap", url, res.source.groups["/"], res)
    dods = _fileserver_to_dods(url)
    if dods:
        try:
            res = await engine.resolve(dods, None, HARD_LIMITS.max_input_bytes)
            return Dataset("opendap", url, res.source.groups["/"], res)
        except ActorError:
            pass
    res = await engine.resolve(url, None, HARD_LIMITS.max_input_bytes)
    return Dataset("netcdf", url, res.source.groups["/"], res)


def _slices(sel: dict[str, tuple[int, int]], dims: tuple[str, ...]) -> list[tuple[int, int]]:
    return [sel.get(d, (0, 0)) for d in dims]


async def read(dset: Dataset, var: str, sel: dict[str, tuple[int, int]]) -> tuple[np.ndarray, np.ndarray]:
    """Values and mask status of ``var`` for inclusive index ranges ``sel`` (dims not listed: index 0)."""
    dims = tuple(str(d) for d in dset.ds[var].dims)
    ranges = _slices(sel, dims)
    if dset.erddap_base:
        q = quote(var + "".join(f"[{a}:1:{b}]" for a, b in ranges), safe="")
        body, _ = await fetch.fetch_bytes(f"{dset.erddap_base}.nc?{q}", MAX_RESPONSE_BYTES)
        dset.stats["bytes"] += len(body)

        if not body.startswith((b"CDF", b"\x89HDF")):
            raise ActorError(
                FETCH_FAILED,
                "ERDDAP did not return NetCDF for the subset request: " + body[:300].decode("utf-8", "replace"),
                "Check the dataset ID and variable name on the ERDDAP server's dataset page.",
            )

        def decode():
            fd, tmp = tempfile.mkstemp(suffix=".nc")
            try:
                with os.fdopen(fd, "wb") as fh:
                    fh.write(body)
                with xr.open_dataset(tmp, engine="netcdf4", **OPEN_KWARGS) as sub:
                    da = sub[var]
                    return mask(da.values, da)
            finally:
                os.unlink(tmp)

        values, status = await asyncio.to_thread(decode)
    else:
        da = dset.ds[var]
        isel = {d: slice(a, b + 1) for d, (a, b) in zip(dims, ranges, strict=True)}
        raw = await asyncio.to_thread(lambda: da.isel(isel).values)
        values, status = mask(raw, da)
    dset.stats["requests"] += 1
    dset.stats["values"] += int(values.size)
    want = tuple(b - a + 1 for a, b in ranges)
    if values.shape != want:
        values, status = values.reshape(want), status.reshape(want)
    return values, status
