"""Weekly health check: run fixed cases, compare with stored golden results, retry once, open an issue on failure."""

from __future__ import annotations

import hmac
import json
import os
from collections.abc import Awaitable, Callable
from typing import Any

from . import fetch
from .billing import Ledger
from .errors import ActorError
from .testing import compare


async def _no_charge(event_name, count):
    return None


async def run_health_check(
    spec: dict,
    process: Callable[[dict, Ledger], Awaitable[Any]],
    store_name: str,
    actor_name: str,
    ignore: frozenset[str],
    key_env: str | None = None,
) -> dict:
    """With ``key_env``, the run must pass ``healthCheck.key`` equal to that secret env var (maintainers only)."""
    from apify import Actor

    if key_env:
        expected = os.environ.get(key_env) or ""
        if not expected or not hmac.compare_digest(str(spec.get("key") or ""), expected):
            raise ActorError(
                "INVALID_INPUT",
                "healthCheck is reserved for the Actor's maintainers.",
                "Remove healthCheck from the input.",
            )

    cases = spec.get("cases") or []
    if not cases:
        raise ActorError("INVALID_INPUT", "healthCheck.cases is empty.", "Provide cases with input and goldenKey.")

    async def once(case: dict) -> list[str]:
        if case.get("goldenUrl"):
            # Signed record URL: limited-permission run tokens cannot open the owner's named store.
            body, _ = await fetch.fetch_bytes(case["goldenUrl"], 5_000_000)
            golden = json.loads(body)
        else:
            store = await Actor.open_key_value_store(name=store_name)
            golden = await store.get_value(case["goldenKey"])
        if golden is None:
            return [f"golden record {case['goldenKey']!r} missing in store {store_name}"]
        actual = await process(case["input"], Ledger(charge_fn=_no_charge))
        return compare(json.loads(json.dumps(actual, default=str)), golden, ignore=ignore)

    failures = {}
    for c in cases:
        diffs = await once(c)
        if diffs:
            Actor.log.warning(f"Health check {c['goldenKey']} failed, retrying once: {diffs[:5]}")
            diffs = await once(c)
        if diffs:
            failures[c["goldenKey"]] = diffs[:50]
    result = {"type": "health-check", "passed": not failures, "failures": failures}
    if failures:
        opened = await _open_issue(actor_name, failures, Actor.log)
        raise ActorError(
            "HEALTH_CHECK_FAILED",
            f"{len(failures)} case(s) differ from golden output.",
            "See the run log and the opened GitHub issue." if opened else "See the run log for the differences.",
            failures=failures,
        )
    return result


async def _open_issue(actor_name: str, failures: dict, log) -> bool:
    token, repo = os.environ.get("GITHUB_TOKEN"), os.environ.get("GITHUB_REPO", "jyatesbrown/sv-actors")
    if not token:
        log.warning("GITHUB_TOKEN not set; no issue opened.")
        return False
    import httpx

    body = "Weekly health check failed twice.\n\n```\n" + json.dumps(failures, indent=2)[:60000] + "\n```"
    async with httpx.AsyncClient(timeout=30) as client:
        resp = await client.post(
            f"https://api.github.com/repos/{repo}/issues",
            headers={"Authorization": f"Bearer {token}", "Accept": "application/vnd.github+json"},
            json={"title": f"{actor_name} health check failed", "body": body, "labels": ["health-check"]},
        )
    if not resp.is_success:
        log.warning(f"GitHub issue not opened: HTTP {resp.status_code}")
    return resp.is_success
