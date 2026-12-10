"""Actor entry point: resolve addresses or lat/lon points to FEMA flood zones (NFHL), one row per location."""

from __future__ import annotations

import asyncio
import math
from collections import Counter

from apify import Actor

from sv_core import runtime
from sv_core.billing import Ledger

from .config import CONCURRENCY, EVENT_LOCATION, HARD_LIMITS
from .http import Http, make_client
from .inputs import Location, Request, parse_input
from .resolve import BILLABLE, base_record, now, resolve_location

SKIPPED_TIMEOUT = "SKIPPED_TIMEOUT"
SKIPPED_CHARGE_LIMIT = "SKIPPED_CHARGE_LIMIT"


def charge_budget() -> int | None:
    """Billable locations that fit in the run's maximum charge; None when unlimited or not pay-per-event."""
    try:
        n = Actor.get_charging_manager().calculate_max_event_charge_count_within_limit(EVENT_LOCATION)
    except Exception:  # noqa: BLE001 - local runs without pricing info
        return None
    if n is None or (isinstance(n, float) and math.isinf(n)):
        return None
    return int(n)


def skipped(loc: Location, status: str, message: str) -> dict:
    rec = base_record(loc)
    rec.update(status=status, message=message, retrievedAt=now())
    return rec


async def resolve_all(http: Http, req: Request, deadline, budget: int | None) -> list[dict]:
    sem = asyncio.Semaphore(CONCURRENCY)
    reserved = 0  # billable results so far plus locations in flight (single event loop, no lock needed)

    async def one(loc: Location) -> dict:
        nonlocal reserved
        async with sem:
            if deadline.expired():
                return skipped(loc, SKIPPED_TIMEOUT, "The run's time limit was reached first. Not charged.")
            if budget is not None and reserved >= budget:
                return skipped(loc, SKIPPED_CHARGE_LIMIT, "The run's maximum charge was reached first. Not charged.")
            reserved += 1
            rec = await resolve_location(http, loc, req)
            if rec["status"] not in BILLABLE:
                reserved -= 1
            return rec

    return list(await asyncio.gather(*(one(loc) for loc in req.locations)))


async def process(raw: dict, ledger: Ledger, client=None) -> dict:
    req = parse_input(raw)
    if req.health_check:
        from .healthcheck import run_health_check

        result = await run_health_check(req.health_check)
        await Actor.set_value("OUTPUT", result)
        await Actor.push_data(result)
        return result
    deadline = runtime.run_deadline(HARD_LIMITS)
    budget = charge_budget()
    own = client is None
    client = client or make_client()
    http = Http(client)
    try:
        rows = await resolve_all(http, req, deadline, budget)
    finally:
        if own:
            await client.aclose()
    statuses = Counter(r["status"] for r in rows)
    billable = sum(1 for r in rows if r["status"] in BILLABLE)
    zones = Counter(r["floodZone"] for r in rows if r["status"] in BILLABLE)
    summary = {
        "type": "summary",
        "locations": len(rows),
        "billableLocations": billable,
        "statuses": dict(sorted(statuses.items())),
        "floodZones": dict(sorted(zones.items(), key=lambda kv: str(kv[0]))),
        "inSfha": sum(1 for r in rows if r["status"] in BILLABLE and r["sfha"]),
        "requests": http.requests,
        "retries": http.retries,
        "finishedAt": now(),
    }
    await Actor.push_data(rows)
    await Actor.set_value("OUTPUT", summary)
    Actor.log.info(
        f"{len(rows)} locations, {billable} resolved (billable), statuses {summary['statuses']}, "
        f"{http.requests} requests ({http.retries} retries)"
    )
    ledger.add(EVENT_LOCATION, billable)
    return {**summary, "rows": rows}


async def main() -> None:
    await runtime.run_actor(process)
