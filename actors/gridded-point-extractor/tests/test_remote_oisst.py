"""Live fixture: NOAA OISST v2.1 via ERDDAP. Every extracted value must equal ERDDAP's own CSV for the same cell."""

import asyncio
import csv
import io
import math

import httpx
import pytest

from src.extract import extract
from src.inputs import parse_input
from src.source import open_dataset
from sv_core.limits import Deadline

pytestmark = pytest.mark.remote
BASE = "https://coastwatch.pfeg.noaa.gov/erddap/griddap/ncdcOisst21Agg_LonPM180"
DAY = "2024-01-15"
POINTS = [
    {"id": "monterey", "lat": 36.6, "lon": -122.1},
    {"id": "hawaii", "lat": 21.3, "lon": -157.9},
    {"id": "gulf-stream", "lat": 38.0, "lon": -70.0},
    {"id": "biscay", "lat": 45.5, "lon": -5.2},
    {"id": "tasman", "lat": -40.1, "lon": 160.3},
    {"id": "indian", "lat": -10.0, "lon": 80.0},
    {"id": "antimeridian", "lat": -5.0, "lon": 179.95},
    {"id": "drake", "lat": -58.6, "lon": -64.4},
    {"id": "arctic", "lat": 75.2, "lon": 10.1},
    {"id": "land-kansas", "lat": 38.5, "lon": -98.0},
]


def erddap_csv(lat: float, lon: float) -> tuple[float, float, float | None]:
    q = f"sst[({DAY}T12:00:00Z)][(0.0)][({lat})][({lon})]"
    r = httpx.get(f"{BASE}.csv?{q}", timeout=60)
    r.raise_for_status()
    row = list(csv.reader(io.StringIO(r.text)))[2]
    value = None if row[4] == "NaN" else float(row[4])
    return float(row[2]), float(row[3]), value


def test_ten_points_match_erddap_csv():
    req = parse_input({"sourceUrl": BASE, "variable": "sst", "points": POINTS, "timestamps": [DAY]})
    dset = asyncio.run(open_dataset(req.source_url))
    try:
        rows, summary = asyncio.run(extract(dset, req, Deadline(300)))
    finally:
        dset.close()
    assert len(rows) == 10 and summary["flags"]["OK"] == 9
    assert dset.stats["values"] < 100  # subset only, never the 15,315 x 720 x 1440 grid
    for r in rows:
        lat, lon, value = erddap_csv(r["gridLatitude"], r["gridLongitude"])
        assert (r["gridLatitude"], r["gridLongitude"]) == (lat, lon), r
        assert r["time"] == f"{DAY}T12:00:00Z"
        if value is None:
            assert r["value"] is None and r["flag"] == "FILL", r
        else:
            assert r["flag"] == "OK" and math.isclose(r["value"], value, abs_tol=1e-6), (r, value)
    assert {r["pointId"] for r in rows if r["flag"] == "FILL"} == {"land-kansas"}
