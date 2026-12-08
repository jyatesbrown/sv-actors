"""Billing and result-file handling in src.main, with the Apify SDK and source resolution faked."""

import asyncio
import gzip
from pathlib import Path
from types import SimpleNamespace

import pytest

from src import main

FIXTURE = str(Path(__file__).parent / "fixtures" / "netcdf3_classic.nc")
OISST = str(Path(__file__).parent / "fixtures" / "oisst.nc")
STRIDED_OISST = {"fileUrl": "https://example.com/oisst.nc", "variables": ["sst"], "stride": {"lat": 10, "lon": 10}}


class FakeStore:
    def __init__(self):
        self.records = {}

    async def set_value(self, key, value, content_type=None):
        self.records[key] = (value, content_type)

    async def get_public_url(self, key):
        return f"https://example.com/{key}"


class FakeActor:
    def __init__(self):
        self.store = FakeStore()
        self.pushed = []
        self.log = SimpleNamespace(info=lambda *a, **k: None)
        self.max_total = "inf"
        self.priced = True

    def get_charging_manager(self):
        return FakeChargingManager(self.max_total, self.priced)

    def is_at_home(self):
        return False

    async def open_key_value_store(self):
        return self.store

    async def push_data(self, data):
        self.pushed.append(data)

    async def set_value(self, key, value):
        self.store.records[key] = (value, None)


class FakeChargingManager:
    def __init__(self, max_total, priced=True):
        self.max_total = max_total
        self.priced = priced

    def get_pricing_info(self):
        from decimal import Decimal

        prices = {
            "file-converted": Decimal("0.003"),
            "rows-converted": Decimal("0.0005"),
            "dataset-rows-written": Decimal("0.015"),
            "stats-computed": Decimal("0.002"),
        }
        if not self.priced:
            del prices["dataset-rows-written"]
        return SimpleNamespace(
            is_pay_per_event=True, max_total_charge_usd=Decimal(self.max_total), per_event_prices=prices
        )


class FakeLedger:
    def __init__(self):
        self.events = []

    def add(self, event, count=1):
        self.events.append((event, count))


@pytest.fixture
def actor(monkeypatch):
    from sv_core.netcdf.adapters import NetCDFAdapter

    fake = FakeActor()
    monkeypatch.setattr(main, "Actor", fake)

    async def resolve(req):
        src = NetCDFAdapter().open(OISST if req.file_url.endswith("oisst.nc") else FIXTURE)
        return SimpleNamespace(source=src, info={"source": "x"}, close=src.close)

    monkeypatch.setattr(main, "resolve", resolve)
    return fake


def process(raw):
    ledger = FakeLedger()
    out = asyncio.run(main.process({"fileUrl": "https://example.com/x.nc", **raw}, ledger))
    return out, ledger.events


def test_inspect_charges_one_event(actor):
    _, events = process({"mode": "inspect"})
    assert events == [("file-inspected", 1)]


def test_convert_charges_flat_event_and_rows(actor):
    out, events = process({"mode": "convert", "variables": ["tas"], "bbox": [80, -5, 180, 15]})
    assert out["rowCount"] == 8
    assert events == [("file-converted", 1), ("rows-converted", 1)]
    _, events = process({"mode": "convert", "includeStats": True})
    assert events == [("file-converted", 1), ("rows-converted", 1), ("stats-computed", 1)]


def test_gzip_result_file(actor):
    out, _ = process({"mode": "convert", "gzip": True})
    assert out["fileKey"] == "output.csv.gz" and out["gzip"] is True
    body, ctype = actor.store.records["output.csv.gz"]
    assert ctype == "application/gzip" and gzip.decompress(body).startswith(b'"time",')
    out, _ = process({"mode": "convert"})
    assert out["fileKey"] == "output.csv" and out["gzip"] is False
    assert actor.store.records["output.csv"][1].startswith("text/csv")


def items(pushed):
    return [r for batch in pushed for r in (batch if isinstance(batch, list) else [batch])]


def test_default_writes_preview_and_file_item(actor):
    out, events = process({"mode": "convert", **STRIDED_OISST})
    rows = items(actor.pushed)
    assert out["rowCount"] > 100 and out["rowsInDataset"] == 100 and out["datasetPreview"] is True
    assert len(rows) == 101 and "type" not in rows[99]
    assert rows[-1]["type"] == "result-file" and rows[-1]["fileUrl"] == out["fileUrl"]
    assert rows[-1]["rowsInDataset"] == 100
    assert events == [("file-converted", 1), ("rows-converted", 11)]


def test_small_result_is_complete_in_dataset(actor):
    out, _ = process({"mode": "convert", "variables": ["tas"], "bbox": [80, -5, 180, 15]})
    rows = items(actor.pushed)
    assert out["rowsInDataset"] == 8 and out["datasetPreview"] is False
    assert len(rows) == 9 and rows[-1]["type"] == "result-file"


def test_write_all_rows_charges_dataset_event(actor):
    out, events = process({"mode": "convert", **STRIDED_OISST, "writeAllRowsToDataset": True})
    rows = items(actor.pushed)
    assert len(rows) == out["rowCount"] == out["rowsInDataset"] and out["datasetPreview"] is False
    assert all("type" not in r for r in rows)
    n = 11  # 10,368 rows, rounded up per 1,000
    assert events == [("file-converted", 1), ("rows-converted", n), ("dataset-rows-written", n)]


def test_row_budget_from_max_charge(actor):
    req = main.parse_input({"fileUrl": "https://example.com/x.nc", "mode": "convert", "writeAllRowsToDataset": True})
    actor.max_total = "0.0355"  # 0.003 + 2 x (0.0005 + 0.015)
    assert main.row_budget(req) == 2_000
    actor.max_total = "inf"
    assert main.row_budget(req) is None
    req.write_all_rows_to_dataset = False
    actor.max_total = "0.01"
    assert main.row_budget(req) is None


def test_write_all_refused_while_event_unpriced(actor):
    from sv_core.errors import ActorError

    actor.priced = False
    with pytest.raises(ActorError) as ei:
        process({"mode": "convert", **STRIDED_OISST, "writeAllRowsToDataset": True})
    assert ei.value.code == "INVALID_INPUT" and not actor.pushed
