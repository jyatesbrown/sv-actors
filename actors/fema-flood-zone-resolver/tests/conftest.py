import asyncio
import json
import sys
from pathlib import Path
from urllib.parse import parse_qsl

import httpx
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT.parents[1] / "core"))
FIX = Path(__file__).parent / "fixtures"


def load(name: str) -> dict:
    return json.loads((FIX / name).read_text())


def replay_client(
    responses: dict, fail_first: int = 0, always_fail: bool = False, delays: dict | None = None
) -> httpx.AsyncClient:
    """An httpx client that answers from recorded responses keyed by path and sorted query params.

    fail_first: the first N requests get an empty 200 body (FEMA's server does this under load).
    delays: {substring of the URL: seconds} to hold matching requests before answering.
    """
    state = {"n": 0}

    async def handler(request: httpx.Request) -> httpx.Response:
        for part, seconds in (delays or {}).items():
            if part in str(request.url):
                await asyncio.sleep(seconds)
        state["n"] += 1
        if always_fail or state["n"] <= fail_first:
            return httpx.Response(200, content=b"")
        params = dict(parse_qsl(request.url.query.decode(), keep_blank_values=True))
        key = request.url.path + "?" + "&".join(f"{k}={params[k]}" for k in sorted(params))
        if key not in responses:
            return httpx.Response(404, json={"missing": key})
        return httpx.Response(200, json=responses[key])

    return httpx.AsyncClient(transport=httpx.MockTransport(handler))


def pytest_configure(config):
    config.addinivalue_line("markers", "remote: needs network access to FEMA and the Census geocoder")


@pytest.fixture
def fixtures():
    a, b = load("florida.json"), load("extra.json")
    return {"responses": {**a["responses"], **b["responses"]}, "expected": a["expected"] + b["expected"]}
