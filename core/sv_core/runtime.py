"""Apify run helpers shared by the Actors: deadline, result-file upload, the success-only billing main loop."""

from __future__ import annotations

import os
from collections.abc import Awaitable, Callable
from datetime import UTC, datetime
from typing import Any

from .billing import Ledger
from .errors import ActorError, internal_error
from .limits import Deadline, Limits
from .logging import log_event


def run_deadline(limits: Limits) -> Deadline:
    budget = limits.run_timeout_s
    timeout_at = os.environ.get("ACTOR_TIMEOUT_AT") or os.environ.get("APIFY_TIMEOUT_AT")
    if timeout_at:
        try:
            end = datetime.fromisoformat(timeout_at.replace("Z", "+00:00"))
            budget = min(budget, (end - datetime.now(UTC)).total_seconds())
        except ValueError:
            pass
    return Deadline(max(30.0, budget - limits.timeout_margin_s))


async def store_file(actor: Any, key: str, path: str, content_type: str) -> str:
    """Write a result file to the default key-value store and return its URL."""
    store = await actor.open_key_value_store()
    store_id = os.environ.get("ACTOR_DEFAULT_KEY_VALUE_STORE_ID")
    token = os.environ.get("APIFY_TOKEN")
    if actor.is_at_home() and store_id and token:
        import httpx

        # The internal API base URL keeps the upload off billed external data transfer.
        base = str(actor.configuration.api_base_url or "https://api.apify.com").rstrip("/")
        actor.log.info(f"Uploading result file via {base.split('//')[-1].split('/')[0]}")
        url = f"{base}/v2/key-value-stores/{store_id}/records/{key}"

        async def body():
            with open(path, "rb") as fh:
                while chunk := fh.read(1 << 20):
                    yield chunk

        async with httpx.AsyncClient(timeout=httpx.Timeout(300.0)) as client:
            resp = await client.put(
                url, content=body(), headers={"Content-Type": content_type, "Authorization": f"Bearer {token}"}
            )
            resp.raise_for_status()
    else:
        with open(path, "rb") as fh:
            await store.set_value(key, fh.read(), content_type=content_type)
    return await store.get_public_url(key)


async def run_actor(process: Callable[[dict, Ledger], Awaitable[Any]]) -> None:
    """Run ``process`` inside the Actor; charge collected events only if it succeeds, else push a structured error."""
    from apify import Actor

    async with Actor:
        raw = await Actor.get_input() or {}
        ledger = Ledger()
        try:
            await process(raw, ledger)
        except Exception as exc:  # noqa: BLE001
            ledger.discard()
            err = exc if isinstance(exc, ActorError) else internal_error(exc)
            if not isinstance(exc, ActorError):
                Actor.log.exception("Unexpected error")
            record = err.to_record()
            log_event(Actor.log, "error", **record)
            await Actor.push_data({"type": "error", **record})
            await Actor.set_value("OUTPUT", record)
            await Actor.fail(status_message=err.status_message())
            return
        await ledger.commit()
