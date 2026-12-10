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
TIMEOUT_MESSAGE = "The run's time limit was reached before this location finished. Not charged."
PUSH_BATCH = 25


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


async def resolve_all(http: Http, req: Request, deadline, budget: int | None, on_row=None) -> list[dict]:
    """Resolve every location, at most CONCURRENCY at a time, within the deadline and the charge budget.

    Each finished row is passed to ``on_row`` at once, so completed rows survive a hard stop. A location that is
    still running at the deadline is cancelled and reported as SKIPPED_TIMEOUT. A location waits while lookups in
    flight could still use up the budget, and is skipped only once completed billable rows have used it up.
    """
    sem = asyncio.Semaphore(CONCURRENCY)
    cond = asyncio.Condition()
    billed = 0  # completed billable rows
    in_flight = 0

    async def emit(i: int, rec: dict) -> dict:
        if on_row is not None:
            await on_row(i, rec)
        return rec

    async def admit() -> bool:
        nonlocal in_flight
        if budget is None:
            in_flight += 1
            return True
        async with cond:
            while billed < budget and billed + in_flight >= budget:
                await cond.wait()
            if billed >= budget:
                return False
            in_flight += 1
            return True

    async def release(billable: bool) -> None:
        nonlocal billed, in_flight
        async with cond:
            in_flight -= 1
            billed += int(billable)
            cond.notify_all()

    async def one(i: int, loc: Location) -> dict:
        async with sem:
            if deadline.expired():
                return await emit(i, skipped(loc, SKIPPED_TIMEOUT, TIMEOUT_MESSAGE))
            if not await admit():
                return await emit(
                    i, skipped(loc, SKIPPED_CHARGE_LIMIT, "The run's maximum charge was reached first. Not charged.")
                )
            rec = None
            try:
                rec = await asyncio.wait_for(resolve_location(http, loc, req), timeout=max(0.0, deadline.remaining()))
            except TimeoutError:
                rec = skipped(loc, SKIPPED_TIMEOUT, TIMEOUT_MESSAGE)
            finally:
                await release(rec is not None and rec["status"] in BILLABLE)
            return await emit(i, rec)

    return list(await asyncio.gather(*(one(i, loc) for i, loc in enumerate(req.locations))))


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
    done: dict[int, dict] = {}
    pending: list[dict] = []
    next_i = 0

    async def flush() -> None:
        if pending:
            batch = pending[:]
            pending.clear()
            await Actor.push_data(batch)

    async def on_row(i: int, rec: dict) -> None:
        # Rows are pushed in input order as soon as every earlier row is done, so a hard stop keeps what was
        # already resolved (and charges nothing).
        nonlocal next_i
        done[i] = rec
        while next_i in done:
            pending.append(done.pop(next_i))
            next_i += 1
        if len(pending) >= PUSH_BATCH:
            await flush()

    try:
        rows = await resolve_all(http, req, deadline, budget, on_row)
        await flush()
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
    await Actor.set_value("OUTPUT", summary)
    Actor.log.info(
        f"{len(rows)} locations, {billable} resolved (billable), statuses {summary['statuses']}, "
        f"{http.requests} requests ({http.retries} retries)"
    )
    ledger.add(EVENT_LOCATION, billable)
    return {**summary, "rows": rows}


async def main() -> None:
    await runtime.run_actor(process)
