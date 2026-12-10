import json
import sys
from pathlib import Path
from types import SimpleNamespace

import httpx
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT.parents[1] / "core"))
FIX = Path(__file__).parent / "fixtures"


def load(name: str) -> dict:
    return json.loads((FIX / name).read_text())


HOST_FIXTURE = {
    "api.openai.com": "openai.json",
    "api.perplexity.ai": "perplexity.json",
    "generativelanguage.googleapis.com": "gemini.json",
    "api.dataforseo.com": "dataforseo.json",
}


def engine_client(overrides: dict | None = None, log: list | None = None) -> httpx.AsyncClient:
    """Answers each provider host from a fixture. overrides: {host: (status, body)} or {host: callable(request)}."""
    overrides = overrides or {}

    async def handler(request: httpx.Request) -> httpx.Response:
        host = request.url.host
        if log is not None:
            log.append(request)
        if host == "vertexaisearch.cloud.google.com":
            code = request.url.path.rsplit("/", 1)[-1]
            target = {
                "AAA": "https://www.pcmag.com/picks/pm",
                "BBB": "https://monday.com/blog/pm",
                "CCC": "https://asana.com/uses/small-teams",
            }[code]
            return httpx.Response(302, headers={"location": target})
        if host in overrides:
            o = overrides[host]
            if callable(o):
                return o(request)
            status, body = o
            return httpx.Response(status, json=body)
        return httpx.Response(200, json=load(HOST_FIXTURE[host]))

    return httpx.AsyncClient(transport=httpx.MockTransport(handler))


class FakeCharging:
    def __init__(self, max_usd=None, prices=None):
        self.max_usd = max_usd
        self.prices = prices or {}
        self.total = 0.0

    def get_pricing_info(self):
        if self.max_usd is None:
            return None
        return SimpleNamespace(is_pay_per_event=True, max_total_charge_usd=self.max_usd, per_event_prices=self.prices)

    def calculate_total_charged_amount(self):
        return self.total


class FakeActor:
    def __init__(self, max_usd=None, prices=None):
        self.records, self.pushed, self.charges = {}, [], []
        self.charging = FakeCharging(max_usd, prices)
        self.log = SimpleNamespace(info=lambda *a, **k: None, warning=lambda *a, **k: None)

    def get_charging_manager(self):
        return self.charging

    async def push_data(self, data):
        self.pushed += data if isinstance(data, list) else [data]

    async def charge(self, event_name, count=1):
        self.charges.append(event_name)
        self.charging.total += self.charging.prices.get(event_name, 0) * count

    async def set_value(self, key, value):
        self.records[key] = value


@pytest.fixture
def fake_actor(monkeypatch):
    from src import main

    fake = FakeActor()
    monkeypatch.setattr(main, "Actor", fake)
    return fake
