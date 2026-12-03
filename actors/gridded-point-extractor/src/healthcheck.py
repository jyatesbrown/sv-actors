"""Weekly health check: extract fixed OISST points and compare with a stored golden result (shared sv_core runner)."""

from __future__ import annotations

from sv_core import healthcheck

from .inputs import parse_input

STORE = "gridded-point-extractor-health"
IGNORE = frozenset({"fileUrl", "url", "notes", "bytesFetched"})


async def run_health_check(spec: dict) -> dict:
    from .main import process

    for c in spec.get("cases") or []:
        parse_input(c["input"])
    return await healthcheck.run_health_check(spec, process, STORE, "gridded-point-extractor", IGNORE)
