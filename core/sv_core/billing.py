"""Pay-per-event helpers. Charge only for work that succeeded, never twice for the same work."""

from __future__ import annotations

import math
from typing import Any

from .logging import get_logger, log_event


def units(count: int, per: int) -> int:
    """Number of billable units for ``count`` items priced per ``per`` items (rounded up)."""
    if count <= 0:
        return 0
    return math.ceil(count / per)


class Ledger:
    """Collects billable events during a run and charges them once the work has succeeded.

    Usage: ``ledger.add("rows-converted", n)`` while working, then ``await ledger.commit()`` after
    the output has been written. If the run fails before ``commit``, nothing is charged.
    """

    def __init__(self, charge_fn=None) -> None:
        self._pending: dict[str, int] = {}
        self._charged: dict[str, int] = {}
        self._charge_fn = charge_fn

    def add(self, event: str, count: int = 1) -> None:
        if count > 0:
            self._pending[event] = self._pending.get(event, 0) + count

    @property
    def pending(self) -> dict[str, int]:
        return dict(self._pending)

    @property
    def charged(self) -> dict[str, int]:
        return dict(self._charged)

    async def commit(self) -> dict[str, Any]:
        charge = self._charge_fn
        if charge is None:
            from apify import Actor

            charge = Actor.charge
        logger = get_logger()
        results: dict[str, Any] = {}
        for event, count in list(self._pending.items()):
            result = await charge(event_name=event, count=count)
            self._charged[event] = self._charged.get(event, 0) + count
            del self._pending[event]
            limit_reached = bool(getattr(result, "event_charge_limit_reached", False))
            results[event] = {"count": count, "chargeLimitReached": limit_reached}
            log_event(logger, "charged", event=event, count=count, limit_reached=limit_reached)
        return results

    def discard(self) -> None:
        self._pending.clear()
