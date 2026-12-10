"""Weekly health check: resolve fixed locations and compare with a stored golden result (shared sv_core runner)."""

from __future__ import annotations

from sv_core import healthcheck

STORE = "fema-flood-zone-resolver-health"
# Volatile per run; LOMA lists also grow as FEMA issues new letters.
IGNORE = frozenset({"retrievedAt", "finishedAt", "requests", "retries", "sources", "lomasNearby"})


async def run_health_check(spec: dict) -> dict:
    from .main import process

    return await healthcheck.run_health_check(
        spec, process, STORE, "fema-flood-zone-resolver", IGNORE, key_env="HEALTH_CHECK_KEY"
    )
