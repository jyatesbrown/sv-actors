import pytest

from src.inputs import parse_input
from sv_core.errors import ActorError


def test_defaults():
    r = parse_input({"fileUrl": "https://example.com/a.nc"})
    assert (r.mode, r.layout, r.output_format, r.max_rows) == ("inspect", "long", "csv", 1_000_000)


@pytest.mark.parametrize(
    "raw",
    [
        {},
        {"fileUrl": "https://e.com/a.nc", "file": "k"},
        {"fileUrl": "https://e.com/a.nc", "mode": "export"},
        {"fileUrl": "https://e.com/a.nc", "bbox": [1, 2, 3]},
        {"fileUrl": "https://e.com/a.nc", "bbox": [0, 50, 10, 40]},
        {"fileUrl": "https://e.com/a.nc", "bbox": [0, -95, 10, 40]},
        {"fileUrl": "https://e.com/a.nc", "timeRange": ["2020-13-01", None]},
        {"fileUrl": "https://e.com/a.nc", "timeRange": ["2021-01-01", "2020-01-01"]},
        {"fileUrl": "https://e.com/a.nc", "stride": {"lat": 0}},
        {"fileUrl": "https://e.com/a.nc", "maxRows": 6_000_000},
        {"fileUrl": "https://e.com/a.nc", "outputFormat": "xlsx"},
    ],
)
def test_invalid(raw):
    with pytest.raises(ActorError) as ei:
        parse_input(raw)
    assert ei.value.code == "INVALID_INPUT"
    assert ei.value.fix


def test_ranges_accept_strings_and_objects():
    r = parse_input(
        {
            "fileUrl": "https://e.com/a.nc",
            "timeRange": "2020-01-01/2020-02-01",
            "verticalRange": {"min": 0, "max": 100},
            "bbox": [170, -10, -170, 10],
        }
    )
    assert r.time_range[0].startswith("2020-01-01")
    assert r.vertical_range == (0.0, 100.0)
    assert r.bbox == (170.0, -10.0, -170.0, 10.0)


def test_time_range_mixes_date_and_utc_timestamp():
    req = parse_input({"fileUrl": "https://e.org/x.nc", "timeRange": ["2024-01-01", "2024-01-31T23:59:59Z"]})
    assert req.time_range == ("2024-01-01", "2024-01-31T23:59:59Z")
    with pytest.raises(ActorError):
        parse_input({"fileUrl": "https://e.org/x.nc", "timeRange": ["2024-02-01T00:00:00+02:00", "2024-01-31"]})
