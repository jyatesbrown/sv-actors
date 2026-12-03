"""Resolve this Actor's input (fileUrl, uploaded file or OPeNDAP URL) with the shared NetCDF engine."""

from __future__ import annotations

from sv_core.netcdf import source as _engine
from sv_core.netcdf.source import Resolved, _apify_headers, looks_like_opendap, sniff_type, strip_dap_suffix

from .config import HARD_LIMITS
from .inputs import Request


async def resolve(req: Request) -> Resolved:
    return await _engine.resolve(req.file_url, req.file, HARD_LIMITS.max_input_bytes)


__all__ = ["Resolved", "_apify_headers", "looks_like_opendap", "resolve", "sniff_type", "strip_dap_suffix"]
