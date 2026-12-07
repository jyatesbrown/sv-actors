"""Billing and output in src.main with the Apify SDK and the dataset faked."""

import asyncio
from pathlib import Path
from types import SimpleNamespace

import pytest

from src import main
from sv_core.billing import Ledger
from sv_core.errors import ActorError

FIX = Path(__file__).parent / "fixtures"


class FakeStore:
    def __init__(self):
        self.records = {}

    async def set_value(self, key, value, content_type=None):
        self.records[key] = value

    async def get_public_url(self, key):
        return f"https://example.com/{key}"


class FakeActor:
    def __init__(self):
        self.store, self.pushed = FakeStore(), []
        self.log = SimpleNamespace(info=lambda *a, **k: None)

    def is_at_home(self):
        return False

    async def open_key_value_store(self):
        return self.store

    async def push_data(self, data):
        self.pushed += data if isinstance(data, list) else [data]

    async def set_value(self, key, value):
        self.store.records[key] = value


@pytest.fixture
def actor(monkeypatch):
    from src.source import Dataset
    from sv_core.netcdf.adapters import NetCDFAdapter
    from sv_core.netcdf.source import Resolved

    fake = FakeActor()
    monkeypatch.setattr(main, "Actor", fake)

    async def open_dataset(url):
        if "fail" in url:
            raise ActorError("FETCH_FAILED", "down", "retry")
        src = NetCDFAdapter().open(str(FIX / "lon0360.nc"))
        return Dataset("netcdf", url, src.groups["/"], Resolved(src, {}))

    monkeypatch.setattr(main, "open_dataset", open_dataset)
    return fake


def run(raw, url="https://example.com/x.nc"):
    charged = []

    async def charge(event_name, count):
        charged.append((event_name, count))

    ledger = Ledger(charge_fn=charge)

    async def go():
        try:
            await main.process({"sourceUrl": url, "variable": "temp", **raw}, ledger)
        except ActorError:
            ledger.discard()
            raise
        await ledger.commit()

    asyncio.run(go())
    return charged


PTS = [{"id": str(i), "lat": i, "lon": i} for i in range(7)] + [{"id": "far", "lat": 0, "lon": 0}]


def test_json_rows_and_charges(actor):
    charged = run({"points": PTS, "timestamps": ["2020-01-01", "2020-01-02", "1999-01-01"]})
    assert len(actor.pushed) == 24 and all(r["method"] == "nearest" for r in actor.pushed)
    # 16 values read (8 points x 2 in-range days); the 1999 rows are OUT_OF_BOUNDS and not billed
    assert charged == [("points-extracted", 2), ("run-completed", 1)]
    assert actor.store.records["OUTPUT"]["billableValues"] == 16


def test_one_point_charges_one_unit(actor):
    assert run({"points": [{"lat": 1, "lon": 1}], "timestamps": ["2020-01-01"]}) == [
        ("points-extracted", 1),
        ("run-completed", 1),
    ]


def test_csv_output(actor):
    run({"points": PTS[:2], "timestamps": ["2020-01-01"], "outputFormat": "csv"})
    csv_text = actor.store.records["output.csv"].decode()
    assert csv_text.splitlines()[0].startswith("pointId,requestedLatitude")
    assert actor.pushed == [
        {"type": "result-file", "fileUrl": "https://example.com/output.csv", "fileKey": "output.csv", "rows": 2}
    ]


def test_failures_charge_nothing(actor):
    for raw, url in [
        ({"points": [{"lat": 0, "lon": 0}] * 501, "timestamps": ["2020-01-01"]}, "https://example.com/x.nc"),
        ({"points": [{"lat": 0, "lon": 0}], "timestamps": ["2020-01-01"] * 1001}, "https://example.com/x.nc"),
        ({"points": [{"lat": 0, "lon": 0}], "timestamps": ["2020-01-01"]}, "https://example.com/fail.nc"),
    ]:
        with pytest.raises(ActorError):
            run(raw, url)
    assert actor.pushed == []


def test_csv_formula_text_escaped():
    assert (
        main.csv_cell("=HYPERLINK(1)") == "'=HYPERLINK(1)" and main.csv_cell(-4.5) == -4.5 and main.csv_cell(None) == ""
    )


def test_health_check_needs_key(actor, monkeypatch):
    monkeypatch.delenv("HEALTH_CHECK_KEY", raising=False)
    with pytest.raises(ActorError) as e:
        asyncio.run(main.process({"healthCheck": {"cases": [{"input": {}, "goldenKey": "x"}]}}, Ledger()))
    assert "maintainers" in e.value.message


def test_health_check_ignores_growing_time_axis():
    from src.healthcheck import IGNORE
    from sv_core.testing import compare

    golden = {"grid": {"time": {"name": "time", "size": 15315}}, "rows": 10}
    assert compare({"grid": {"time": {"name": "time", "size": 15318}}, "rows": 10}, golden, ignore=IGNORE) == []
    assert compare({"grid": {"time": {"name": "t", "size": 15318}}, "rows": 10}, golden, ignore=IGNORE)
