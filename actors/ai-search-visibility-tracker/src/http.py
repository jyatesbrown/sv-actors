"""JSON POST with retries and key redaction. Only fixed provider hosts are called; no user-supplied URLs."""

from __future__ import annotations

import asyncio
import json
import re
from typing import Any

import httpx

from sv_core.fetch import USER_AGENT

from .config import MAX_RESPONSE_BYTES, REQUEST_TIMEOUT_S, RETRY_PAUSES_S
from .errors import ENGINE_ERROR, KEY_INVALID, QUOTA_EXCEEDED, EngineError

RETRY_STATUS = {408, 409, 425, 429, 500, 502, 503, 504, 529}
SECRET_RE = re.compile(r"(sk-[A-Za-z0-9_\-*]{6,}|pplx-[A-Za-z0-9_\-*]{6,}|AIza[0-9A-Za-z_\-]{10,})")


def make_client() -> httpx.AsyncClient:
    return httpx.AsyncClient(
        timeout=httpx.Timeout(REQUEST_TIMEOUT_S, connect=15.0),
        headers={"User-Agent": USER_AGENT},
        follow_redirects=False,
    )


def redact(text: str, secrets: tuple[str, ...] = ()) -> str:
    for s in secrets:
        if s and len(s) >= 6:
            text = text.replace(s, "[redacted]")
    return SECRET_RE.sub("[redacted]", text)


def provider_message(resp: httpx.Response) -> str:
    try:
        data = resp.json()
    except ValueError:
        return resp.text[:200]
    if isinstance(data, dict):
        err = data.get("error", data)
        if isinstance(err, dict):
            return str(err.get("message") or err.get("status") or err)[:300]
        if isinstance(err, list) and err:
            return str(err[0])[:300]
        return str(err)[:300]
    return str(data)[:300]


class Http:
    def __init__(self, client: httpx.AsyncClient, pauses: tuple[float, ...] = RETRY_PAUSES_S, sleep=asyncio.sleep):
        self.client = client
        self.pauses = pauses
        self.sleep = sleep
        self.requests = 0
        self.retries = 0

    async def post_json(
        self, url: str, body: Any, headers: dict[str, str], what: str, secrets: tuple[str, ...] = (), auth=None
    ) -> Any:
        last = ""
        quota = False
        for attempt in range(len(self.pauses) + 1):
            if attempt:
                self.retries += 1
                await self.sleep(self.pauses[attempt - 1])
            self.requests += 1
            try:
                resp = await self.client.post(url, json=body, headers=headers, auth=auth)
            except httpx.HTTPError as exc:
                last = f"{type(exc).__name__}"
                continue
            if resp.status_code in (401, 403):
                raise EngineError(
                    KEY_INVALID,
                    redact(f"{what} refused the API key (HTTP {resp.status_code}): {provider_message(resp)}", secrets),
                    fatal=True,
                )
            if resp.status_code == 402:
                raise EngineError(
                    QUOTA_EXCEEDED, redact(f"{what}: payment required: {provider_message(resp)}", secrets), fatal=True
                )
            if resp.status_code in RETRY_STATUS:
                msg = provider_message(resp)
                last = f"HTTP {resp.status_code}: {msg}"
                quota = resp.status_code == 429 and any(
                    w in msg.lower() for w in ("quota", "billing", "insufficient", "exceeded your", "credit")
                )
                if quota:
                    break
                continue
            if resp.status_code >= 400:
                raise EngineError(
                    ENGINE_ERROR, redact(f"{what} returned HTTP {resp.status_code}: {provider_message(resp)}", secrets)
                )
            if len(resp.content) > MAX_RESPONSE_BYTES:
                raise EngineError(ENGINE_ERROR, f"{what} answer was larger than {MAX_RESPONSE_BYTES} bytes.")
            try:
                return json.loads(resp.content)
            except ValueError:
                last = "response was not JSON"
                continue
        if quota:
            raise EngineError(QUOTA_EXCEEDED, redact(f"{what} quota or credit used up ({last}).", secrets), fatal=True)
        raise EngineError(
            ENGINE_ERROR, redact(f"{what} did not answer after {len(self.pauses) + 1} tries ({last}).", secrets)
        )

    async def resolve_redirect(self, url: str) -> str | None:
        """Target of one redirect hop (used for Gemini's grounding links), or None."""
        try:
            self.requests += 1
            resp = await self.client.get(url, timeout=15.0)
        except httpx.HTTPError:
            return None
        loc = resp.headers.get("location")
        return loc if resp.status_code in (301, 302, 303, 307, 308) and loc and loc.startswith("http") else None
