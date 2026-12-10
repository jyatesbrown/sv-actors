"""JSON GET with retries. FEMA's public server sometimes resets connections or answers with an empty body."""

from __future__ import annotations

import asyncio
import json
from typing import Any
from urllib.parse import urlencode

import httpx

from sv_core.errors import ActorError
from sv_core.fetch import USER_AGENT

from .config import MAX_RESPONSE_BYTES, REQUEST_TIMEOUT_S, RETRY_PAUSES_S
from .errors import SOURCE_UNAVAILABLE

RETRY_STATUS = {429, 500, 502, 503, 504}


def full_url(url: str, params: dict[str, Any]) -> str:
    return f"{url}?{urlencode(params)}"


def make_client() -> httpx.AsyncClient:
    # Fixed public hosts only (FEMA, Census); no user-supplied URLs are fetched.
    return httpx.AsyncClient(
        timeout=httpx.Timeout(REQUEST_TIMEOUT_S, connect=15.0),
        headers={"User-Agent": USER_AGENT, "Accept": "application/json"},
        follow_redirects=True,
    )


class Http:
    def __init__(self, client: httpx.AsyncClient, pauses: tuple[float, ...] = RETRY_PAUSES_S, sleep=asyncio.sleep):
        self.client = client
        self.pauses = pauses
        self.sleep = sleep
        self.requests = 0
        self.retries = 0

    async def get_json(self, url: str, params: dict[str, Any], what: str) -> dict:
        last = ""
        for attempt in range(len(self.pauses) + 1):
            if attempt:
                self.retries += 1
                await self.sleep(self.pauses[attempt - 1])
            self.requests += 1
            try:
                resp = await self.client.get(url, params=params)
            except httpx.HTTPError as exc:
                last = f"{type(exc).__name__}: {exc}"[:200]
                continue
            if resp.status_code in RETRY_STATUS:
                last = f"HTTP {resp.status_code}"
                continue
            if resp.status_code >= 400:
                raise ActorError(
                    SOURCE_UNAVAILABLE,
                    f"{what} returned HTTP {resp.status_code}.",
                    "Retry later; the public service may be changing.",
                    url=full_url(url, params),
                )
            body = resp.content
            if len(body) > MAX_RESPONSE_BYTES:
                raise ActorError(SOURCE_UNAVAILABLE, f"{what} answer was too large.", "Retry with fewer options.")
            if not body.strip():
                last = "empty response"
                continue
            try:
                data = json.loads(body)
            except ValueError:
                last = "response was not JSON"
                continue
            if isinstance(data, dict) and "error" in data and len(data) == 1:
                last = f"service error {str(data['error'])[:150]}"
                continue
            return data
        raise ActorError(
            SOURCE_UNAVAILABLE,
            f"{what} did not answer after {len(self.pauses) + 1} tries ({last}).",
            "Retry the run later. Locations that failed were not charged.",
        )
