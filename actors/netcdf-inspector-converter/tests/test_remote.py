"""Live OPeNDAP checks against HYCOM. Skipped when the server is unreachable (run with -m remote)."""

import pytest

from conftest import MANIFEST
from src.convert_mode import convert
from src.inputs import parse_input
from src.inspect_mode import inspect
from src.source import resolve
from sv_core.errors import ActorError
from sv_core.limits import Deadline
from sv_core.testing import FixtureUnavailable, resolve_fixture

pytestmark = pytest.mark.remote
URL = MANIFEST["hycom"].source_url


@pytest.fixture(scope="module")
def hycom_available():
    try:
        resolve_fixture(MANIFEST["hycom"], timeout=30)
    except FixtureUnavailable as exc:
        pytest.skip(f"HYCOM OPeNDAP unavailable: {exc}")


async def test_hycom_inspect_and_subset(hycom_available, tmp_path):
    r = await resolve(parse_input({"fileUrl": URL}))
    try:
        report = inspect(r.source, r.info)
        wt = next(v for v in report["variables"] if v["name"] == "water_temp")
        assert wt["dtype"] == "int16" and wt["scaleFactor"] == 0.001 and wt["addOffset"] == 20.0
        assert report["coordinates"]["vertical"]["positive"] == "down"
        req = parse_input(
            {
                "fileUrl": URL,
                "mode": "convert",
                "variables": ["water_temp"],
                "bbox": [-70.1, 40, -70, 40.1],
                "timeRange": ["2024-01-01T00:00:00Z", "2024-01-01T00:00:00Z"],
                "verticalRange": [0, 10],
            }
        )
        res = convert(r.source, req, Deadline(300), str(tmp_path / "o.csv"))
        assert 0 < res.rows <= 200
        with pytest.raises(ActorError) as ei:
            convert(
                r.source,
                parse_input({"fileUrl": URL, "mode": "convert", "variables": ["water_temp"]}),
                Deadline(60),
                str(tmp_path / "big.csv"),
            )
        assert ei.value.code == "OUTPUT_TOO_LARGE" and ei.value.details["estimatedRows"] > 10**12
    finally:
        r.close()


ERDDAP = MANIFEST["erddap_chla"].source_url


async def test_erddap_griddap_matches_erddap_csv(tmp_path):
    import csv
    import urllib.parse
    import urllib.request

    try:
        resolve_fixture(MANIFEST["erddap_chla"], timeout=30)
    except FixtureUnavailable as exc:
        pytest.skip(f"ERDDAP unavailable: {exc}")
    r = await resolve(parse_input({"fileUrl": ERDDAP}))
    try:
        report = inspect(r.source, r.info)
        assert report["format"]["name"] == "OPeNDAP"
        assert report["coordinates"]["latitude"]["order"] == "descending"
        req = parse_input(
            {
                "fileUrl": ERDDAP,
                "mode": "convert",
                "variables": ["chlorophyll"],
                "bbox": [-122.5, 36.5, -122.3, 36.7],
                "timeRange": ["2020-01-01", "2020-01-08"],
            }
        )
        res = convert(r.source, req, Deadline(300), str(tmp_path / "o.csv"))
    finally:
        r.close()
    with open(tmp_path / "o.csv", newline="") as fh:
        ours = {(x["time"], float(x["latitude"]), float(x["longitude"])): float(x["value"]) for x in csv.DictReader(fh)}
    assert res.rows == len(ours) == 25
    q = urllib.parse.quote("chlorophyll[(2020-01-05T00:00:00Z)][(36.7):(36.5)][(-122.5):(-122.3)]", safe="")
    with urllib.request.urlopen(ERDDAP + ".csv?" + q, timeout=60) as resp:
        lines = resp.read().decode().splitlines()[2:]
    theirs = {}
    for line in lines:
        t, lat, lon, v = line.split(",")
        theirs[(t, round(float(lat), 4), round(float(lon), 4))] = float(v)
    for (t, lat, lon), v in ours.items():
        assert theirs[(t, round(lat, 4), round(lon, 4))] == pytest.approx(v, rel=1e-6)
