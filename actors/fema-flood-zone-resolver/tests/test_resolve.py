import asyncio

from conftest import replay_client
from src.http import Http
from src.inputs import parse_input
from src.main import SKIPPED_CHARGE_LIMIT, resolve_all
from sv_core.limits import Deadline

VOLATILE = {"retrievedAt"}


def strip(rows):
    return [{k: v for k, v in r.items() if k not in VOLATILE} for r in rows]


def inputs_of(expected):
    out = []
    for r in expected:
        if r["inputAddress"] and r["inputLatitude"] is None:
            out.append({"id": r["id"], "address": r["inputAddress"]})
        else:
            out.append({"id": r["id"], "lat": r["inputLatitude"], "lon": r["inputLongitude"]})
    return out


async def no_sleep(_):
    return None


def run(responses, locations, budget=None, seconds=60, **kw):
    async def go():
        async with replay_client(responses, **kw) as c:
            h = Http(c, sleep=no_sleep)
            rows = await resolve_all(h, parse_input({"locations": locations}), Deadline(seconds), budget)
            return rows, h

    return asyncio.run(go())


def test_replay_matches_recorded_output(fixtures):
    rows, _ = run(fixtures["responses"], inputs_of(fixtures["expected"]))
    assert strip(rows) == strip(fixtures["expected"])


def test_recorded_cases(fixtures):
    by_id = {r["id"]: r for r in fixtures["expected"]}
    mb = by_id["loc1"]
    assert (mb["status"], mb["floodZone"], mb["sfha"], mb["riskLevel"]) == ("OK", "AE", True, "high")
    assert (mb["baseFloodElevation"], mb["verticalDatum"], mb["lengthUnit"]) == (8.0, "NGVD29", "Feet")
    assert (mb["firmPanel"], mb["panelEffectiveDate"], mb["communityId"]) == ("12086C0317L", "2009-09-11", "120651")
    assert mb["matchedAddress"].startswith("1700 CONVENTION CENTER DR") and mb["nearestSfha"] == "inside"
    assert mb["sources"][0].startswith("https://geocoding.geo.census.gov/") and "identify" in mb["sources"][1]
    assert by_id["orlando"]["riskLevel"] == "minimal" and by_id["orlando"]["nearestSfha"] == "250-500 m"
    assert by_id["mb-beach"]["riskLevel"] == "moderate" and by_id["mb-beach"]["nearestSfha"] == "0-100 m"
    loma = by_id["fort-pierce-loma"]["lomasNearby"]
    assert loma and loma[0]["caseNumber"] == "22-04-3710A" and loma[0]["distanceMeters"] <= 5
    assert by_id["lomr-vero"]["lomrs"] == [
        {"caseNumber": "19-04-6224P", "effectiveDate": "2020-10-09", "status": "Effective"}
    ]
    assert by_id["loc4"]["status"] == "ADDRESS_NOT_FOUND" and by_id["loc4"]["sources"]
    assert by_id["london"]["status"] == "NO_DIGITAL_MAP" and by_id["london"]["femaMapServiceCenterUrl"]


def test_retries_empty_bodies(fixtures):
    rows, h = run(fixtures["responses"], [{"id": "orlando", "lat": 28.5383, "lon": -81.3792}], fail_first=3)
    assert rows[0]["status"] == "OK" and h.retries == 3


def test_source_down_is_reported_per_location(fixtures):
    rows, h = run(fixtures["responses"], [{"id": "orlando", "lat": 28.5383, "lon": -81.3792}], always_fail=True)
    assert rows[0]["status"] == "SOURCE_UNAVAILABLE" and "did not answer" in rows[0]["message"]
    assert h.requests == 5


def test_charge_budget_skips_extra_locations(fixtures):
    locs = [
        {"id": "orlando", "lat": 28.5383, "lon": -81.3792},
        {"id": "mb-beach", "lat": 25.7907, "lon": -80.1280},
        {"id": "london", "lat": 51.5, "lon": -0.12},
    ]
    rows, _ = run(fixtures["responses"], locs, budget=1)
    statuses = [r["status"] for r in rows]
    assert statuses.count("OK") == 1 and SKIPPED_CHARGE_LIMIT in statuses


def test_options_off_skip_queries(fixtures):
    async def go():
        async with replay_client(fixtures["responses"]) as c:
            h = Http(c, sleep=no_sleep)
            req = parse_input(
                {
                    "locations": [{"id": "orlando", "lat": 28.5383, "lon": -81.3792}],
                    "includeLomas": False,
                    "includeNearestSfha": False,
                }
            )
            return await resolve_all(h, req, Deadline(60), None), h

    rows, h = asyncio.run(go())
    assert rows[0]["status"] == "OK" and rows[0]["nearestSfha"] is None and rows[0]["lomaRadiusMeters"] is None
    assert h.requests == 1


def test_budget_slot_freed_by_unbillable_lookup_is_reused(fixtures):
    # A slow unmatched address holds the only budget slot; the mapped point must wait for it, not be skipped.
    locs = ["999999 Nowhere Rd, Faketown, ZZ 00000", {"id": "mb-beach", "lat": 25.7907, "lon": -80.1280}]
    rows, _ = run(fixtures["responses"], locs, budget=1, delays={"geocoder": 0.2})
    assert [r["status"] for r in rows] == ["ADDRESS_NOT_FOUND", "OK"]


def test_deadline_cancels_running_lookup_and_keeps_finished_rows(fixtures):
    locs = [{"id": "orlando", "lat": 28.5383, "lon": -81.3792}, "1700 Convention Center Dr, Miami Beach, FL 33139"]
    rows, _ = run(fixtures["responses"], locs, seconds=0.5, delays={"geocoder": 5})
    assert [r["status"] for r in rows] == ["OK", "SKIPPED_TIMEOUT"]
