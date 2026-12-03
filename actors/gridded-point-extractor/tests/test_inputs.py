import pytest

from src.inputs import parse_input
from sv_core.errors import ActorError

BASE = {"sourceUrl": "https://coastwatch.pfeg.noaa.gov/erddap/griddap/ncdcOisst21Agg_LonPM180", "variable": "sst"}


def err(raw):
    with pytest.raises(ActorError) as e:
        parse_input({**BASE, **raw})
    return e.value


def test_point_limit():
    e = err({"points": [{"lat": 0, "lon": 0}] * 501, "timestamps": ["2024-01-01"]})
    assert e.code == "LIMIT_EXCEEDED" and "500" in e.message and "Nothing was charged" in e.fix


def test_timestamp_limit():
    e = err({"points": [{"lat": 0, "lon": 0}], "timestamps": ["2024-01-01"] * 1001})
    assert e.code == "LIMIT_EXCEEDED" and "1000" in e.message


def test_at_limits_ok():
    req = parse_input({**BASE, "points": [[0, i / 10] for i in range(500)], "timestamps": ["2024-01-01"] * 1000})
    assert (
        len(req.points) == 500 and req.points[0].id == "p1" and req.method == "nearest" and req.output_format == "json"
    )


@pytest.mark.parametrize(
    "raw",
    [
        {"points": [{"lat": 91, "lon": 0}]},
        {"points": [{"lat": 0}]},
        {"points": [{"id": "a", "lat": 0, "lon": 0}, {"id": "a", "lat": 1, "lon": 1}]},
        {"points": [{"lat": 0, "lon": 0}], "timestamps": ["2024-13-45"]},
        {"points": [{"lat": 0, "lon": 0}], "timeRange": ["2024-02-01", "2024-01-01"]},
        {"points": [{"lat": 0, "lon": 0}], "timestamps": ["2024-01-01"], "timeRange": ["2024-01-01", "2024-01-02"]},
        {"points": [{"lat": 0, "lon": 0}], "method": "cubic"},
        {"points": [{"lat": 0, "lon": 0}], "outputFormat": "xlsx"},
        {"points": []},
    ],
)
def test_invalid(raw):
    assert err(raw).code == "INVALID_INPUT"


def test_same_day_range_with_afternoon_start_ok():
    req = parse_input({**BASE, "points": [{"lat": 0, "lon": 0}], "timeRange": ["2024-01-15T15:00:00Z", "2024-01-15"]})
    assert req.time_range == ("2024-01-15T15:00:00Z", "2024-01-15")
