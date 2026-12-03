"""Weekly health check: extract fixed OISST points and compare with a stored golden result (shared sv_core runner)."""

from __future__ import annotations

from sv_core import healthcheck

STORE = "gridded-point-extractor-health"
IGNORE = frozenset({"fileUrl", "url", "notes", "bytesFetched"})


async def run_health_check(spec: dict) -> dict:
    from .main import process

    return await healthcheck.run_health_check(
        spec, process, STORE, "gridded-point-extractor", IGNORE, key_env="HEALTH_CHECK_KEY"
    )
