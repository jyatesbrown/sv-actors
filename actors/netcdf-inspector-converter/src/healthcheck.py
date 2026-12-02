"""Weekly health check: convert a fixed fixture and compare with a stored golden result."""

from __future__ import annotations

import json
import os

from apify import Actor

from sv_core import fetch
from sv_core.errors import ActorError
from sv_core.testing import compare

from .inputs import parse_input

STORE = "netcdf-inspector-health"


async def _once(case: dict) -> list[str]:
    from sv_core.billing import Ledger

    from .main import process

    if case.get("goldenUrl"):
        # Signed record URL: limited-permission run tokens cannot open the owner's named store.
        body, _ = await fetch.fetch_bytes(case["goldenUrl"], 5_000_000)
        golden = json.loads(body)
    else:
        store = await Actor.open_key_value_store(name=STORE)
        golden = await store.get_value(case["goldenKey"])
    if golden is None:
        return [f"golden record {case['goldenKey']!r} missing in store {STORE}"]
    actual = await process(case["input"], Ledger(charge_fn=_no_charge))
    return compare(
        json.loads(json.dumps(actual, default=str)),
        golden,
        ignore=frozenset({"fileUrl", "source", "url", "notes", "fileSizeBytes"}),
    )


async def _no_charge(event_name, count):
    return None


async def run_health_check(spec: dict) -> dict:
    cases = spec.get("cases") or []
    if not cases:
        raise ActorError("INVALID_INPUT", "healthCheck.cases is empty.", "Provide cases with input and goldenKey.")
    for c in cases:
        parse_input(c["input"])
    failures = {}
    for c in cases:
        diffs = await _once(c)
        if diffs:
            Actor.log.warning(f"Health check {c['goldenKey']} failed, retrying once: {diffs[:5]}")
            diffs = await _once(c)
        if diffs:
            failures[c["goldenKey"]] = diffs[:50]
    result = {"type": "health-check", "passed": not failures, "failures": failures}
    if failures:
        opened = await _open_issue(failures)
        raise ActorError(
            "HEALTH_CHECK_FAILED",
            f"{len(failures)} case(s) differ from golden output.",
            "See the run log and the opened GitHub issue." if opened else "See the run log for the differences.",
            failures=failures,
        )
    return result


async def _open_issue(failures: dict) -> bool:
    token, repo = os.environ.get("GITHUB_TOKEN"), os.environ.get("GITHUB_REPO", "jyatesbrown/sv-actors")
    if not token:
        Actor.log.warning("GITHUB_TOKEN not set; no issue opened.")
        return False
    import httpx

    body = "Weekly health check failed twice.\n\n```\n" + json.dumps(failures, indent=2)[:60000] + "\n```"
    async with httpx.AsyncClient(timeout=30) as client:
        resp = await client.post(
            f"https://api.github.com/repos/{repo}/issues",
            headers={"Authorization": f"Bearer {token}", "Accept": "application/vnd.github+json"},
            json={"title": "netcdf-inspector-converter health check failed", "body": body, "labels": ["health-check"]},
        )
    if not resp.is_success:
        Actor.log.warning(f"GitHub issue not opened: HTTP {resp.status_code}")
    return resp.is_success
