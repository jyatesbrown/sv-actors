"""Billing and result-file handling in src.main, with the Apify SDK and source resolution faked."""

import asyncio
import gzip
from pathlib import Path
from types import SimpleNamespace

import pytest

from src import main

FIXTURE = str(Path(__file__).parent / "fixtures" / "netcdf3_classic.nc")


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

    def is_at_home(self):
        return False

    async def open_key_value_store(self):
        return self.store

    async def push_data(self, data):
        self.pushed.append(data)

    async def set_value(self, key, value):
        self.store.records[key] = (value, None)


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
        src = NetCDFAdapter().open(FIXTURE)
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
