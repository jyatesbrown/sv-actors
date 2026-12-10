"""Billing and output in src.main with the Apify SDK faked and FEMA/Census answers replayed."""

import asyncio
from types import SimpleNamespace

import pytest

from conftest import replay_client
from src import main
from sv_core.billing import Ledger
from sv_core.errors import ActorError

LOCS = [
    "1700 Convention Center Dr, Miami Beach, FL 33139",
    {"id": "orlando", "lat": 28.5383, "lon": -81.3792},
    "999999 Nowhere Rd, Faketown, ZZ 00000",
    {"id": "london", "lat": 51.5, "lon": -0.12},
]


class FakeCharging:
    def __init__(self, budget):
        self.budget = budget

    def calculate_max_event_charge_count_within_limit(self, event):
        return self.budget


class FakeActor:
    def __init__(self, budget=None):
        self.records, self.pushed = {}, []
        self.charging = FakeCharging(budget)
        self.log = SimpleNamespace(info=lambda *a, **k: None, warning=lambda *a, **k: None)

    def get_charging_manager(self):
        return self.charging

    async def push_data(self, data):
        self.pushed += data if isinstance(data, list) else [data]

    async def set_value(self, key, value):
        self.records[key] = value


@pytest.fixture
def actor(monkeypatch):
    fake = FakeActor()
    monkeypatch.setattr(main, "Actor", fake)
    return fake


def run(raw, responses, **kw):
    charged = []

    async def charge(event_name, count):
        charged.append((event_name, count))

    ledger = Ledger(charge_fn=charge)

    async def go():
        async with replay_client(responses, **kw) as client:
            try:
                await main.process(raw, ledger, client=client)
            except ActorError:
                ledger.discard()
                raise
        await ledger.commit()

    asyncio.run(go())
    return charged


def test_rows_summary_and_charge(actor, fixtures):
    charged = run({"locations": LOCS}, fixtures["responses"])
    assert [r["status"] for r in actor.pushed] == ["OK", "OK", "ADDRESS_NOT_FOUND", "NO_DIGITAL_MAP"]
    assert charged == [("location-resolved", 2)]
    out = actor.records["OUTPUT"]
    assert out["billableLocations"] == 2 and out["inSfha"] == 1 and out["floodZones"] == {"AE": 1, "X": 1}
    assert out["statuses"] == {"ADDRESS_NOT_FOUND": 1, "NO_DIGITAL_MAP": 1, "OK": 2}


def test_nothing_billable_charges_nothing(actor, fixtures):
    assert run({"locations": LOCS[2:]}, fixtures["responses"]) == []


def test_bad_input_fails_before_any_request(actor, fixtures):
    with pytest.raises(ActorError):
        run({"locations": [[0, 0]] * 1001}, fixtures["responses"], always_fail=True)
    assert actor.pushed == []


def test_charge_limit(monkeypatch, fixtures):
    fake = FakeActor(budget=1)
    monkeypatch.setattr(main, "Actor", fake)
    charged = run({"locations": LOCS[:2]}, fixtures["responses"])
    assert charged == [("location-resolved", 1)]
    assert sorted(r["status"] for r in fake.pushed) == ["OK", "SKIPPED_CHARGE_LIMIT"]


def test_health_check_needs_key(actor, monkeypatch):
    monkeypatch.delenv("HEALTH_CHECK_KEY", raising=False)
    with pytest.raises(ActorError) as e:
        asyncio.run(main.process({"healthCheck": {"cases": [{"input": {}, "goldenKey": "x"}]}}, Ledger()))
    assert "maintainers" in e.value.message


def test_rows_pushed_in_input_order_as_they_finish(actor, fixtures, monkeypatch):
    monkeypatch.setattr(main, "PUSH_BATCH", 1)
    run({"locations": LOCS}, fixtures["responses"], delays={"geocoder": 0.1})
    assert [r["id"] for r in actor.pushed] == ["loc1", "orlando", "loc3", "london"]
