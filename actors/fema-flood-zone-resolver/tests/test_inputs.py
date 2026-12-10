import pytest

from src.inputs import parse_input
from sv_core.errors import ActorError


def test_mixed_locations():
    req = parse_input(
        {
            "locations": [
                "1700 Convention Center Dr, Miami Beach, FL 33139",
                {"id": "lot-7", "lat": "27.4467", "lon": -80.3256},
                [28.5, -81.3],
                {"name": "with-both", "address": "1 Main St, Stuart, FL", "latitude": 27.2, "lng": -80.2},
            ]
        }
    )
    ids = [loc.id for loc in req.locations]
    assert ids == ["loc1", "lot-7", "loc3", "with-both"]
    assert req.locations[0].address.startswith("1700") and req.locations[0].lat is None
    assert (req.locations[1].lat, req.locations[1].lon) == (27.4467, -80.3256)
    assert req.locations[3].address and req.locations[3].lat == 27.2
    assert req.include_lomas and req.include_nearest_sfha and req.loma_radius_m == 100


def test_newline_text_is_split():
    req = parse_input({"locations": "1 A St, Town, FL\n\n2 B St, Town, FL\n"})
    assert [loc.address for loc in req.locations] == ["1 A St, Town, FL", "2 B St, Town, FL"]


@pytest.mark.parametrize(
    "raw, code",
    [
        ({}, "INVALID_INPUT"),
        ({"locations": []}, "INVALID_INPUT"),
        ({"locations": [{"lat": 27}]}, "INVALID_INPUT"),
        ({"locations": [{"lat": 127, "lon": 0}]}, "INVALID_INPUT"),
        ({"locations": [{"lat": 27, "lon": 200}]}, "INVALID_INPUT"),
        ({"locations": [{"lat": "x", "lon": 0}]}, "INVALID_INPUT"),
        ({"locations": ["abc"]}, "INVALID_INPUT"),
        ({"locations": [{"id": "a", "lat": 1, "lon": 1}, {"id": "a", "lat": 2, "lon": 2}]}, "INVALID_INPUT"),
        ({"locations": [42]}, "INVALID_INPUT"),
        ({"locations": ["1 A St, Town, FL"], "lomaRadiusMeters": 0}, "INVALID_INPUT"),
        ({"locations": ["1 A St, Town, FL"], "lomaRadiusMeters": 5000}, "INVALID_INPUT"),
        ({"locations": ["1 A St, Town, FL"], "includeLomas": "yes"}, "INVALID_INPUT"),
        ({"locations": [[1, 1]] * 1001}, "LIMIT_EXCEEDED"),
    ],
)
def test_bad_input(raw, code):
    with pytest.raises(ActorError) as e:
        parse_input(raw)
    assert e.value.code == code


def test_options():
    req = parse_input(
        {"locations": [[1, 1]], "includeLomas": False, "includeNearestSfha": False, "lomaRadiusMeters": 250.4}
    )
    assert not req.include_lomas and not req.include_nearest_sfha and req.loma_radius_m == 250


def test_health_check_passthrough():
    assert parse_input({"healthCheck": {"cases": []}}).health_check == {"cases": []}
