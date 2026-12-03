"""Format adapters. Each adapter opens a source and returns groups of lazily loaded xarray Datasets.

Inspect and convert work only on the ``OpenedSource`` interface, so a new format (GRIB2 via cfgrib,
for example) is added by writing one adapter and registering it in ``ADAPTERS``.
"""

from __future__ import annotations

from .base import FormatAdapter, OpenedSource
from .netcdf import NetCDFAdapter, OPeNDAPAdapter

ADAPTERS: list[type[FormatAdapter]] = [NetCDFAdapter]


def adapter_for_file(path: str) -> FormatAdapter | None:
    for cls in ADAPTERS:
        if cls.probe(path):
            return cls()
    return None


__all__ = ["ADAPTERS", "FormatAdapter", "NetCDFAdapter", "OPeNDAPAdapter", "OpenedSource", "adapter_for_file"]
