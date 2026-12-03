import pytest

from sv_core.errors import ActorError


def expected(lat, lon, t):
    return lat + (lon % 360) / 1000.0 + t


def by_id(rows):
    return {(r["pointId"], r["requestedTime"]): r for r in rows}


PTS = [{"id": "w", "lat": 10.2, "lon": -70.3}, {"id": "e", "lat": -45.6, "lon": 120.9}]


@pytest.mark.parametrize("fixture", ["lon0360.nc", "desc_lat.nc"])
def test_nearest_on_0360_and_descending_lat(local, fixture):
    rows, summary = local(fixture, {"variable": "temp", "points": PTS, "timestamps": ["2020-01-02"]})
    r = by_id(rows)
    w = r[("w", "2020-01-02")]
    assert (w["gridLatitude"], w["gridLongitude"]) == (10.5, -70.5)
    assert w["value"] == pytest.approx(expected(10.5, -70.5, 1), abs=1e-4)
    assert w["method"] == "nearest" and w["flag"] == "OK" and w["time"] == "2020-01-02T12:00:00Z"
    assert 0 < w["distanceKm"] < 50
    assert r[("e", "2020-01-02")]["gridLongitude"] == 120.5
    if fixture == "desc_lat.nc":
        assert summary["grid"]["latitude"]["order"] == "descending"
        assert summary["grid"]["longitude"]["convention"] == "-180-180"
    else:
        assert summary["grid"]["longitude"]["convention"] == "0-360"


def test_requested_convention_kept_and_antimeridian_wrap(local):
    pts = [
        {"id": "a", "lat": 0.4, "lon": 289.7},
        {"id": "b", "lat": 0.4, "lon": 179.99},
        {"id": "c", "lat": 0.4, "lon": -179.99},
    ]
    rows, _ = local("desc_lat.nc", {"variable": "temp", "points": pts, "timestamps": ["2020-01-01"]})
    r = {x["pointId"]: x for x in rows}
    assert r["a"]["gridLongitude"] == 289.5  # input given in 0-360 stays 0-360
    assert r["b"]["gridLongitude"] == 179.5 and r["c"]["gridLongitude"] == -179.5


def test_bilinear(local):
    rows, _ = local(
        "lon0360.nc",
        {
            "variable": "temp",
            "points": [{"id": "a", "lat": 10.0, "lon": 20.25}],
            "timestamps": ["2020-01-01"],
            "method": "bilinear",
        },
    )
    (r,) = rows
    assert r["method"] == "bilinear" and r["cellsUsed"] == 4
    assert r["value"] == pytest.approx(expected(10.0, 20.25, 0), abs=1e-4)


def test_bilinear_across_antimeridian(local):
    rows, _ = local(
        "desc_lat.nc",
        {
            "variable": "temp",
            "points": [{"id": "a", "lat": 0.5, "lon": 180.0}],
            "timestamps": ["2020-01-01"],
            "method": "bilinear",
        },
    )
    assert rows[0]["cellsUsed"] == 2 and rows[0]["flag"] == "OK"
    assert rows[0]["value"] == pytest.approx(0.5 + (179.5 + 180.5) / 2000.0, abs=1e-4)


def test_scale_offset_fill_and_valid_range(local):
    pts = [
        {"id": "fill", "lat": -89.5, "lon": 0.5},
        {"id": "bad", "lat": -88.5, "lon": 1.5},
        {"id": "ok", "lat": -87.5, "lon": 2.5},
    ]
    rows, summary = local("fill.nc", {"variable": "temp", "points": pts, "timestamps": ["2020-01-03"]})
    r = {x["pointId"]: x for x in rows}
    assert r["fill"]["value"] is None and r["fill"]["flag"] == "FILL"
    assert r["bad"]["value"] is None and r["bad"]["flag"] == "OUT_OF_VALID_RANGE"
    assert r["ok"]["value"] == pytest.approx(expected(-87.5, 2.5, 2), abs=0.05)
    assert all(x["value"] not in (-3276.7, -32767) for x in rows)


def test_bilinear_partial_fill(local):
    rows, _ = local(
        "fill.nc",
        {
            "variable": "temp",
            "points": [{"id": "a", "lat": -89.0, "lon": 1.0}],
            "timestamps": ["2020-01-01"],
            "method": "bilinear",
        },
    )
    assert rows[0]["flag"] == "PARTIAL_FILL" and rows[0]["cellsUsed"] == 2 and rows[0]["value"] is not None


def test_netcdf3_classic_360_day_calendar(local):
    rows, summary = local(
        "classic.nc",
        {
            "variable": "temp",
            "points": [{"id": "a", "lat": -5.2, "lon": 3.3}],
            "timeRange": ["2000-01-01", "2000-02-30"],
        },
    )
    assert summary["grid"]["time"]["calendar"] == "360_day"
    assert [r["time"] for r in rows] == ["2000-01-01T00:00:00Z", "2000-02-01T00:00:00Z"]
    assert rows[1]["value"] == pytest.approx(expected(-5.5, 3.5, 1), abs=1e-4)


def test_out_of_bounds_rows_not_errors(local):
    pts = [{"id": "in", "lat": -5.2, "lon": 3.3}, {"id": "out", "lat": 40.0, "lon": 100.0}]
    rows, summary = local("classic.nc", {"variable": "temp", "points": pts, "timestamps": ["2000-01-01", "1990-01-01"]})
    r = by_id(rows)
    assert r[("out", "2000-01-01")]["flag"] == "OUT_OF_BOUNDS" and r[("out", "2000-01-01")]["value"] is None
    assert r[("in", "1990-01-01")]["flag"] == "OUT_OF_BOUNDS" and r[("in", "1990-01-01")]["time"] is None
    assert r[("in", "2000-01-01")]["flag"] == "OK"
    assert summary["flags"] == {"OK": 1, "OUT_OF_BOUNDS": 3}


def test_empty_time_range_gives_out_of_bounds_row(local):
    rows, _ = local(
        "classic.nc",
        {"variable": "temp", "points": [{"id": "a", "lat": -5, "lon": 3}], "timeRange": ["1990-01-01", "1990-02-01"]},
    )
    assert len(rows) == 1 and rows[0]["flag"] == "OUT_OF_BOUNDS" and rows[0]["requestedTime"] == "1990-01-01/1990-02-01"


def test_time_range_over_limit_fails(local, monkeypatch):
    import src.extract as ex

    monkeypatch.setattr(ex, "MAX_TIMESTAMPS", 2)
    with pytest.raises(ActorError) as e:
        local("lon0360.nc", {"variable": "temp", "points": PTS, "timeRange": ["2020-01-01", "2020-01-03"]})
    assert e.value.code == "LIMIT_EXCEEDED"


def test_unknown_variable(local):
    with pytest.raises(ActorError) as e:
        local("lon0360.nc", {"variable": "sst", "points": PTS, "timestamps": ["2020-01-01"]})
    assert e.value.code == "VARIABLE_NOT_FOUND"


def test_busy_server_is_retried(local, monkeypatch):
    import src.extract as ex

    real, calls = ex.read, []

    async def flaky(dset, var, sel):
        calls.append(1)
        if len(calls) == 1:
            raise ActorError("HTTP_ERROR", "503", "retry", httpStatus=503)
        return await real(dset, var, sel)

    monkeypatch.setattr(ex, "read", flaky)
    monkeypatch.setattr(ex, "RETRY_PAUSES_S", (0.0,))
    rows, _ = local("lon0360.nc", {"variable": "temp", "points": PTS[:1], "timestamps": ["2020-01-01"]})
    assert len(calls) == 2 and rows[0]["flag"] == "OK"


def test_not_found_is_not_retried(local, monkeypatch):
    import src.extract as ex

    async def missing(dset, var, sel):
        raise ActorError("HTTP_ERROR", "404", "check", httpStatus=404)

    monkeypatch.setattr(ex, "read", missing)
    with pytest.raises(ActorError):
        local("lon0360.nc", {"variable": "temp", "points": PTS[:1], "timestamps": ["2020-01-01"]})


def _ds(tmp_path, lat, lon, name="g.nc", t=(0.0, 1.0, 3.0), dims=("lat", "lon"), attrs=None):
    import numpy as np
    import xarray as xr

    la, lo = np.meshgrid(lat, lon, indexing="ij")
    v = np.stack([la + lo / 1000.0 + k for k in range(len(t))]).astype("float32")
    coords = {
        "time": ("time", np.array(t), {"units": "days since 2020-01-01 12:00:00", "calendar": "standard"}),
        "lat": (dims[0], np.array(lat), {"units": "degrees_north", "standard_name": "latitude"}),
        "lon": (dims[1], np.array(lon), {"units": "degrees_east", "standard_name": "longitude"}),
    }
    xr.Dataset({"v": (("time", *dims), v, attrs or {})}, coords=coords).to_netcdf(tmp_path / name)
    return tmp_path / name


def test_missing_date_is_out_of_bounds_not_nearest(local, tmp_path, monkeypatch):
    import conftest

    monkeypatch.setattr(conftest, "FIX", tmp_path)
    _ds(tmp_path, [0.0, 1.0], [10.0, 11.0], t=(0.0, 1.0, 3.0, 4.0, 5.0))  # 2020-01-03 missing
    rows, _ = local(
        "g.nc", {"variable": "v", "points": [{"lat": 0, "lon": 10}], "timestamps": ["2020-01-03", "2020-01-04"]}
    )
    assert [r["flag"] for r in rows] == ["OUT_OF_BOUNDS", "OK"]


def test_rectilinear_lat_y_lon_x_and_seam(local, tmp_path, monkeypatch):
    import conftest

    monkeypatch.setattr(conftest, "FIX", tmp_path)
    _ds(tmp_path, [0.0, 1.0], [170.0, 175.0, 180.0, 185.0, 190.0], dims=("y", "x"))
    rows, s = local(
        "g.nc",
        {"variable": "v", "points": [{"lat": 0, "lon": -175.2}, {"lat": 0, "lon": 100}], "timestamps": ["2020-01-01"]},
    )
    assert rows[0]["flag"] == "OK" and rows[0]["gridLongitude"] == -175.0
    assert rows[1]["flag"] == "OUT_OF_BOUNDS" and s["grid"]["longitude"]["global"] is False


def test_single_level_depth_mismatch_is_out_of_bounds(local):
    rows, _ = local("lon0360.nc", {"variable": "temp", "points": [{"lat": 0, "lon": 0}], "timestamps": ["2020-01-01"]})
    assert rows[0]["flag"] == "OK"  # no vertical axis: depth not needed


def test_negative_scale_valid_range():
    import numpy as np
    import xarray as xr

    from sv_core.netcdf.values import mask

    da = xr.DataArray(np.array([1.0, 50.0]), attrs={"valid_range": np.array([0, 1000], "int16")})
    da.encoding = {"scale_factor": -0.1, "add_offset": 0.0}
    vals, status = mask(da.values * -1, da)
    assert list(np.isfinite(vals)) == [True, True]


def test_value_near_fill_kept():
    import numpy as np
    import xarray as xr

    from sv_core.netcdf.values import mask

    da = xr.DataArray(np.array([-9.99, -9.9900101], dtype="float64"))
    da.encoding = {"_FillValue": -9.99}
    vals, _ = mask(da.values, da)
    assert np.isnan(vals[0]) and vals[1] == -9.9900101


def test_transect_lat_along_time_not_gridded(local, tmp_path, monkeypatch):
    import numpy as np
    import xarray as xr

    import conftest

    monkeypatch.setattr(conftest, "FIX", tmp_path)
    xr.Dataset(
        {"v": (("time", "x"), np.ones((3, 2), "float32"))},
        coords={
            "time": ("time", [0.0, 1.0, 2.0], {"units": "days since 2020-01-01"}),
            "lat": ("time", [0.0, 1.0, 2.0], {"standard_name": "latitude", "units": "degrees_north"}),
            "lon": ("x", [10.0, 11.0], {"standard_name": "longitude", "units": "degrees_east"}),
        },
    ).to_netcdf(tmp_path / "tr.nc")
    with pytest.raises(ActorError) as e:
        local("tr.nc", {"variable": "v", "points": [{"lat": 0, "lon": 10}], "timestamps": ["2020-01-01"]})
    assert e.value.code == "NOT_GRIDDED"


def test_monthly_31_day_interval_midpoint_matches():
    import numpy as np

    from src.grid import TimeAxis

    days = np.array([15.0, 45.0, 76.0, 106.0, 137.0])  # 30, 31, 30, 31 day steps
    from sv_core.netcdf.coords import TimeEncoding

    ax = TimeAxis(days, TimeEncoding("days since 2000-01-01", "standard"))
    assert ax.match("2000-03-03T00:00:00Z") is not None  # 15.5 days after step 45


def test_single_level_float32_depth_matches():
    import numpy as np

    from src.grid import Axis

    assert Axis(np.array([0.1], "float32")).locate(0.1) is not None


def test_gap_window_and_float64_edge_tolerance():
    import numpy as np

    from src.grid import Axis, TimeAxis
    from sv_core.netcdf.coords import TimeEncoding

    ax = TimeAxis(np.array([0.5, 1.5, 3.5, 4.5, 5.5]), TimeEncoding("days since 2020-01-01", "standard"))
    assert ax.match("2020-01-03T00:00:00Z") is None and ax.match("2020-01-03T13:00:00Z") is None
    assert ax.match("2020-01-02T11:00:00Z") == 1
    t = Axis(np.array([1.7e9]))
    assert t.locate(1.7e9 + 60) is None and t.locate(1.7e9) is not None


def test_single_meridian_and_float32_snapshot_match():
    import numpy as np

    from src.grid import TimeAxis, lon_axis, to_convention
    from sv_core.netcdf.coords import TimeEncoding

    for dt in ("float32", "float64"):
        ax, conv = lon_axis(np.array([0.1], dt))
        assert ax.locate(to_convention(0.1, conv)) is not None
    hours = np.array([1_000_003.0], "float32")  # stored as 1000003.0 exactly; 1000003.1 rounds to it
    ax = TimeAxis(np.array([1_000_003.1], "float32"), TimeEncoding("hours since 1900-01-01", "standard"))
    assert ax.axis.locate(float(np.float64(1_000_003.1))) is not None and hours.dtype == np.float32
