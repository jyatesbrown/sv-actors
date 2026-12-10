import pytest

from src.fema import clean, date, haversine_m, number, risk_level, zone_record


def test_sentinels():
    assert clean("Null") is None and clean("-9999") is None and clean(-9999) is None and clean("9/9/9999") is None
    assert clean(" AE ") == "AE"
    assert number("8") == 8.0 and number("-9999") is None and number("abc") is None


def test_dates():
    assert date("9/11/2009") == "2009-09-11"
    assert date(1252627200000) == "2009-09-11"
    assert date("1252627200000") == "2009-09-11"
    assert date("9/9/9999") is None and date("Null") is None and date("soon") is None


@pytest.mark.parametrize(
    "zone, sub, sfha, want",
    [
        ("AE", None, True, "high"),
        ("VE", "COASTAL FLOODPLAIN", True, "high"),
        ("X", "0.2 PCT ANNUAL CHANCE FLOOD HAZARD", False, "moderate"),
        ("X", "0.2 PCT ANNUAL CHANCE FLOOD HAZARD IN COASTAL ZONE", False, "moderate"),
        ("X", "0.2PCT ANNUAL CHANCE FLOOD HAZARD IN COASTAL ZONE", False, "moderate"),
        ("X", "AREA WITH REDUCED FLOOD RISK DUE TO LEVEE", False, "moderate"),
        ("B", None, False, "moderate"),
        ("X", "AREA OF MINIMAL FLOOD HAZARD", False, "minimal"),
        ("C", None, False, "minimal"),
        ("D", None, False, "undetermined"),
        ("OPEN WATER", None, False, "open water"),
        ("AREA NOT INCLUDED", None, False, "not mapped"),
    ],
)
def test_risk_level(zone, sub, sfha, want):
    assert risk_level(zone, sub, sfha) == want


def test_zone_record_flags():
    r = zone_record({"FLD_ZONE": "VE", "ZONE_SUBTY": "Null", "SFHA_TF": "T", "STATIC_BFE": "12", "V_DATUM": "NAVD88"})
    assert r["coastalHighHazard"] and r["sfha"] and r["baseFloodElevation"] == 12 and not r["floodway"]
    r = zone_record({"FLD_ZONE": "AE", "ZONE_SUBTY": "FLOODWAY", "SFHA_TF": "T"})
    assert r["floodway"] and not r["coastalHighHazard"]


def test_haversine():
    assert abs(haversine_m(0, 0, 0, 1) - 111_195) < 5
