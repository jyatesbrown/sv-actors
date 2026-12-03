"""Weekly health check: convert a fixed fixture and compare with a stored golden result (shared sv_core runner)."""

from __future__ import annotations

from sv_core import healthcheck

from .inputs import parse_input

STORE = "netcdf-inspector-health"
IGNORE = frozenset({"fileUrl", "source", "url", "notes", "fileSizeBytes"})


async def run_health_check(spec: dict) -> dict:
    from .main import process

    for c in spec.get("cases") or []:
        parse_input(c["input"])
    return await healthcheck.run_health_check(spec, process, STORE, "netcdf-inspector-converter", IGNORE)
