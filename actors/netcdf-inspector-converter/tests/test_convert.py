import csv
import json

import numpy as np
import pyarrow.parquet as pq
import pytest

from src.convert_mode import convert
from src.inputs import parse_input
from sv_core.errors import ActorError
from sv_core.limits import Deadline


def run(open_fx, tmp_path, fid, fmt="csv", **inp):
    req = parse_input({"fileUrl": "https://example.com/x.nc", "mode": "convert", "outputFormat": fmt, **inp})
    out = tmp_path / f"out.{fmt}"
    return convert(open_fx(fid), req, Deadline(300), str(out)), out


def rows_csv(path):
    with open(path, newline="") as fh:
        return list(csv.DictReader(fh))


def test_antimeridian_and_packed_values(open_fx, tmp_path):
    res, out = run(open_fx, tmp_path, "oisst", variables=["sst"], bbox=[179, -1, -179, 1], includeStats=True)
    rows = rows_csv(out)
    lons = sorted({float(r["longitude"]) for r in rows})
    assert lons == [-179.875, -179.625, -179.375, -179.125, 179.125, 179.375, 179.625, 179.875]
    assert res.rows == res.estimated_rows == 8 * 8
    assert list(rows[0])[:4] == ["time", "latitude", "longitude", "zlev_m"]
    assert rows[0]["time"] == "2024-01-01T12:00:00Z"
    # packed int16 * 0.01: values have at most two decimals and are plausible tropical SST
    vals = [float(r["value"]) for r in rows]
    assert all(abs(v * 100 - round(v * 100)) < 1e-6 for v in vals) and 25 < min(vals) < max(vals) < 32
    assert res.stats["sst"]["count"] == 64 and len(res.preview) == 64


def test_fill_values_become_null(open_fx, tmp_path):
    # Box over Greenland: sst is land (fill -999) -> empty value, never -999 or -9.99
    res, out = run(open_fx, tmp_path, "oisst", variables=["sst"], bbox=[-42, 72, -40, 73])
    rows = rows_csv(out)
    assert rows and all(r["value"] == "" for r in rows)
    res2, _ = run(open_fx, tmp_path, "oisst", variables=["sst"], bbox=[-42, 72, -40, 73], dropMissing=True)
    assert res2.rows == 0


def test_descending_lat_and_0_360(open_fx, tmp_path):
    res, out = run(
        open_fx, tmp_path, "ncep_slp", fmt="ndjson", bbox=[-5, 40, 5, 45], timeRange=["1948-02-01", "1948-02-28"]
    )
    rows = [json.loads(line) for line in open(out)]
    assert {r["time"] for r in rows} == {"1948-02-01T00:00:00Z"}
    assert sorted({r["latitude"] for r in rows}) == [40.0, 42.5, 45.0]
    assert sorted({r["longitude"] for r in rows}) == [-5.0, -2.5, 0.0, 2.5, 5.0]
    assert all(950 < r["value"] < 1050 for r in rows) and rows[0]["units"] == "millibars"


def test_360_day_time_range(open_fx, tmp_path):
    res, _ = run(
        open_fx,
        tmp_path,
        "a1b_360day",
        variables=["cdf_temp_dmax_tmean_abs"],
        timeRange=["2070-09-01", "2070-09-30"],
        stride={"percentile": 50},
    )
    assert res.rows > 0 and res.preview[0]["time"] == "2070-09-16T00:00:00Z"
    with pytest.raises(ActorError) as ei:
        run(open_fx, tmp_path, "a1b_360day", variables=["cdf_temp_dmax_tmean_abs"], timeRange=["2071-01-01", None])
    assert ei.value.code == "EMPTY_SELECTION"


def test_wide_parquet_units(open_fx, tmp_path):
    res, out = run(
        open_fx, tmp_path, "oisst", fmt="parquet", variables=["sst", "ice"], layout="wide", bbox=[-1, 50, 1, 51]
    )
    t = pq.read_table(out)
    assert t.num_rows == 32 and t.schema.names[-2:] == ["sst", "ice"]
    assert t.schema.field("sst").metadata[b"units"] == b"Celsius"
    assert t.schema.field("ice").metadata[b"units"] == b"%"


def test_csv_unit_suffix_and_json(open_fx, tmp_path):
    res, out = run(
        open_fx, tmp_path, "oisst", fmt="json", variables=["sst", "ice"], layout="wide", bbox=[-1, 50, 1, 51]
    )
    assert len(json.load(open(out))) == 32
    res, out = run(open_fx, tmp_path, "oisst", variables=["sst", "ice"], layout="wide", bbox=[-1, 50, 1, 51])
    assert list(rows_csv(out)[0])[-2:] == ["sst_degC", "ice_pct"]


def test_vertical_and_argo_profiles(open_fx, tmp_path):
    res, out = run(open_fx, tmp_path, "argo", variables=["TEMP", "PSAL"], layout="wide", verticalRange=[0, 20])
    rows = rows_csv(out)
    assert rows and all(0 <= float(r["PRES_dbar"]) <= 20 for r in rows)
    assert {"N_PROF", "N_LEVELS", "TEMP_degC", "PSAL_psu"} <= set(rows[0])
    assert float(rows[0]["latitude"]) == 20.13 and float(rows[0]["longitude"]) == pytest.approx(-60.14)


def test_stride(open_fx, tmp_path):
    res, _ = run(open_fx, tmp_path, "oisst", variables=["sst"], stride={"lat": 10, "lon": 10})
    assert res.rows == 72 * 144 and len(res.preview) == 100  # preview only; full result in the file


def test_write_all_rows_streams_every_row_to_sink(open_fx, tmp_path):
    req = parse_input(
        {
            "fileUrl": "https://example.com/x.nc",
            "mode": "convert",
            "variables": ["sst"],
            "stride": {"lat": 10, "lon": 10},
        }
    )
    chunks = []
    res = convert(open_fx("oisst"), req, Deadline(300), str(tmp_path / "out.csv"), chunks.append)
    assert sum(len(c) for c in chunks) == res.rows == 72 * 144
    assert max(len(c) for c in chunks) <= 10_000 and chunks[0][:100] == res.preview


def test_row_budget_fails_before_extracting(open_fx, tmp_path):
    req = parse_input(
        {
            "fileUrl": "https://example.com/x.nc",
            "mode": "convert",
            "variables": ["sst"],
            "stride": {"lat": 10, "lon": 10},
        }
    )
    chunks = []
    with pytest.raises(ActorError) as ei:
        convert(open_fx("oisst"), req, Deadline(300), str(tmp_path / "out.csv"), chunks.append, row_budget=5_000)
    assert ei.value.code == "CHARGE_LIMIT_TOO_LOW" and ei.value.details["limitRows"] == 5_000 and not chunks


def test_groups_convert(open_fx, tmp_path):
    res, _ = run(open_fx, tmp_path, "groups", variables=["/MyGroup/Group_A/dset2"])
    assert res.rows > 0 and res.preview[0]["variable"] == "/MyGroup/Group_A/dset2"


def test_output_too_large(open_fx, tmp_path):
    with pytest.raises(ActorError) as ei:
        run(open_fx, tmp_path, "oisst", maxRows=10_000)
    e = ei.value
    assert e.code == "OUTPUT_TOO_LARGE" and e.details["estimatedRows"] == 4 * 1036800
    assert e.details["suggestedInput"]["stride"]


def test_incompatible_wide_and_unknown_variable(open_fx, tmp_path):
    with pytest.raises(ActorError) as ei:
        run(open_fx, tmp_path, "argo", variables=["TEMP", "JULD"], layout="wide")
    assert ei.value.code in ("INCOMPATIBLE_DIMENSIONS", "INVALID_INPUT")
    with pytest.raises(ActorError) as ei:
        run(open_fx, tmp_path, "oisst", variables=["nope"])
    assert ei.value.code == "VARIABLE_NOT_FOUND"


def test_bbox_on_file_without_coordinates(open_fx, tmp_path):
    with pytest.raises(ActorError) as ei:
        run(open_fx, tmp_path, "a1b_360day", variables=["cdf_temp_dmax_tmean_abs"], bbox=[0, 0, 1, 1])
    assert ei.value.code == "COORDINATE_NOT_FOUND"


def test_ragged_is_unsupported(tmp_path):
    import xarray as xr

    from sv_core.netcdf.adapters import NetCDFAdapter

    p = tmp_path / "ragged.nc"
    ds = xr.Dataset(
        {
            "rowSize": ("profile", np.array([2, 3], "i4"), {"sample_dimension": "obs"}),
            "temp": ("obs", np.arange(5.0), {"units": "degC"}),
        },
        attrs={"featureType": "profile", "Conventions": "CF-1.8"},
    )
    ds.to_netcdf(p)
    req = parse_input({"fileUrl": "https://e.com/x.nc", "mode": "convert"})
    with pytest.raises(ActorError) as ei:
        convert(NetCDFAdapter().open(str(p)), req, Deadline(60), str(tmp_path / "o.csv"))
    assert ei.value.code == "UNSUPPORTED_STRUCTURE"


def test_lon_in_bbox_antimeridian_edges():
    from src.subset import lon_in_bbox

    lons = np.array([-180.0, -179.5, 0.0, 179.5, 180.0])
    assert lon_in_bbox(lons, -180, -179).tolist() == [True, True, False, False, True]
    assert lon_in_bbox(lons, 179, 180).tolist() == [True, False, False, True, True]


def test_float32_time_offsets_not_rounded():
    import xarray as xr

    from src.convert_mode import _CoordCache

    t = np.array([1078800.5], dtype="float32")
    ds = xr.Dataset({"time": ("time", t, {"units": "hours since 1900-01-01", "calendar": "standard"})})
    assert _CoordCache(ds).full("time", "time").tolist() == ["2023-01-26T00:30:00Z"]


def _curvilinear_two_grids(path):
    import netCDF4

    with netCDF4.Dataset(path, "w") as nc:
        nc.createDimension("y", 2)
        nc.createDimension("x", 2)
        for tag, base in (("a", 0.0), ("b", 50.0)):
            lat = nc.createVariable(f"lat_{tag}", "f8", ("y", "x"))
            lat.standard_name, lat.units = "latitude", "degrees_north"
            lat[:] = [[base, base], [base + 1, base + 1]]
            lon = nc.createVariable(f"lon_{tag}", "f8", ("y", "x"))
            lon.standard_name, lon.units = "longitude", "degrees_east"
            lon[:] = [[base, base + 1], [base, base + 1]]
            v = nc.createVariable(tag, "f8", ("y", "x"))
            v.coordinates = f"lat_{tag} lon_{tag}"
            v[:] = [[1, 2], [3, 4]]


def test_variables_with_different_coordinates_use_their_own(tmp_path):
    from sv_core.netcdf.adapters import NetCDFAdapter

    path = tmp_path / "two.nc"
    _curvilinear_two_grids(path)
    src = NetCDFAdapter().open(str(path))
    req = parse_input(
        {"fileUrl": "https://e.org/x.nc", "mode": "convert", "variables": ["a", "b"], "bbox": [0.5, -1, 51, 50.5]}
    )
    res = convert(src, req, Deadline(300), str(tmp_path / "o.csv"))
    rows = rows_csv(tmp_path / "o.csv")
    b = [(float(r["latitude"]), float(r["longitude"]), float(r["value"])) for r in rows if r["variable"] == "b"]
    assert sorted(b) == [(50.0, 50.0, 1.0), (50.0, 51.0, 2.0)] and res.rows == 4
    src.close()


def test_coordinate_column_names_do_not_collide(tmp_path):
    import netCDF4

    from sv_core.netcdf.adapters import NetCDFAdapter

    path = tmp_path / "c.nc"
    with netCDF4.Dataset(path, "w") as nc:
        nc.createDimension("latitude", 2)
        nc.createDimension("x", 2)
        lat = nc.createVariable("nav_lat", "f8", ("latitude", "x"))
        lat.standard_name = "latitude"
        lat[:] = [[10.5, 10.5], [11.5, 11.5]]
        lon = nc.createVariable("nav_lon", "f8", ("latitude", "x"))
        lon.standard_name = "longitude"
        lon[:] = [[20.5, 21.5], [20.5, 21.5]]
        v = nc.createVariable("v", "f8", ("latitude", "x"))
        v.coordinates = "nav_lat nav_lon"
        v[:] = [[1, 2], [3, 4]]
    src = NetCDFAdapter().open(str(path))
    req = parse_input({"fileUrl": "https://e.org/x.nc", "mode": "convert", "layout": "wide"})
    res = convert(src, req, Deadline(300), str(tmp_path / "o.csv"))
    rows = rows_csv(tmp_path / "o.csv")
    assert "latitude" in res.columns and "latitude_index" in res.columns
    assert sorted({float(r["latitude"]) for r in rows}) == [10.5, 11.5]
    assert sorted({r["latitude_index"] for r in rows}) == ["0", "1"]
    src.close()


def test_2d_coordinates_read_per_block(tmp_path, monkeypatch):
    from src.convert_mode import _CoordCache
    from sv_core.netcdf.adapters import NetCDFAdapter

    def no_full(self, name, kind):
        assert self.ds[name].ndim <= 1, f"{name} loaded in full"
        return orig(self, name, kind)

    orig = _CoordCache.full
    monkeypatch.setattr(_CoordCache, "full", no_full)
    path = tmp_path / "two.nc"
    _curvilinear_two_grids(path)
    src = NetCDFAdapter().open(str(path))
    req = parse_input({"fileUrl": "https://e.org/x.nc", "mode": "convert", "variables": ["b"], "stride": {"x": 2}})
    convert(src, req, Deadline(300), str(tmp_path / "o.csv"))
    rows = rows_csv(tmp_path / "o.csv")
    assert [(r["latitude"], r["longitude"]) for r in rows] == [("50", "50"), ("51", "50")]
    src.close()


def test_child_group_uses_parent_coordinates(tmp_path):
    import netCDF4

    from src.inspect_mode import inspect
    from sv_core.netcdf.adapters import NetCDFAdapter

    path = tmp_path / "g.nc"
    with netCDF4.Dataset(path, "w") as nc:
        nc.createDimension("time", 2)
        t = nc.createVariable("time", "f8", ("time",))
        t.units, t.standard_name = "days since 2024-01-01", "time"
        t[:] = [0, 1]
        v = nc.createGroup("obs").createVariable("v", "f8", ("time",))
        v[:] = [1.5, 2.5]
    src = NetCDFAdapter().open(str(path))
    req = parse_input({"fileUrl": "https://e.org/x.nc", "mode": "convert", "timeRange": ["2024-01-02", "2024-01-02"]})
    convert(src, req, Deadline(300), str(tmp_path / "o.csv"))
    rows = rows_csv(tmp_path / "o.csv")
    assert [(r["time"], r["variable"], r["value"]) for r in rows] == [("2024-01-02T00:00:00Z", "/obs/v", "2.5")]
    paths = [v["name"] for v in inspect(src, {"source": "x", "sizeBytes": 1})["variables"]]
    assert sorted(paths) == ["/obs/v", "time"]
    src.close()


def test_argo_keeps_adjusted_and_qc(open_fx, tmp_path):
    res, out = run(open_fx, tmp_path, "argo", variables=["TEMP", "TEMP_ADJUSTED"], layout="wide")
    rows = rows_csv(out)
    for col in ("TEMP_degC", "TEMP_ADJUSTED_degC", "TEMP_QC", "TEMP_ADJUSTED_QC", "PRES_ADJUSTED_dbar", "PRES_QC"):
        assert col in res.columns, col
    assert {"JULD_QC", "POSITION_QC"} <= set(res.columns)
    assert {r["TEMP_QC"] for r in rows} <= set("0123456789AB ") | {""}
    res, out = run(open_fx, tmp_path, "argo", variables=["TEMP", "TEMP_ADJUSTED"])
    rows = rows_csv(out)
    assert {r["variable"] for r in rows} == {"TEMP", "TEMP_ADJUSTED"} and "qc" in res.columns
    assert all(r["qc"] for r in rows if r["value"])


def test_netcdf3_classic_convert(open_fx, tmp_path):
    res, out = run(open_fx, tmp_path, "netcdf3_classic", variables=["tas"], bbox=[80, -5, 180, 15])
    rows = rows_csv(out)
    assert res.rows == len(rows) == 8  # 2 times x 2 lats (10, 0) x 2 lons (90, 180)
    first = rows[0]
    assert (first["time"], first["latitude"], first["longitude"]) == ("2000-01-01T00:00:00Z", "10", "90")
    assert float(first["value"]) == pytest.approx(274.15)
    assert first["units"] == "K"
    res, out = run(open_fx, tmp_path, "netcdf3_classic", variables=["tas"], timeRange=["2000-01-02", None])
    vals = [r["value"] for r in rows_csv(out)]
    assert len(vals) == 12 and vals.count("") == 1


@pytest.mark.parametrize("fmt", ["csv", "json", "ndjson"])
def test_gzip_output(open_fx, tmp_path, fmt):
    import gzip

    plain_res, plain = run(open_fx, tmp_path, "netcdf3_classic", fmt)
    req = parse_input({"fileUrl": "https://e.org/x.nc", "mode": "convert", "outputFormat": fmt, "gzip": True})
    out = tmp_path / f"o.{fmt}.gz"
    res = convert(open_fx("netcdf3_classic"), req, Deadline(300), str(out))
    assert out.read_bytes()[:2] == b"\x1f\x8b"
    text = gzip.decompress(out.read_bytes()).decode()
    assert text == plain.read_text() and res.rows == plain_res.rows == 48
    if fmt == "json":
        assert len(json.loads(text)) == 48


def test_gzip_ignored_for_parquet(open_fx, tmp_path):
    req = parse_input({"fileUrl": "https://e.org/x.nc", "mode": "convert", "outputFormat": "parquet", "gzip": True})
    res = convert(open_fx("netcdf3_classic"), req, Deadline(300), str(tmp_path / "o.parquet"))
    assert pq.read_table(tmp_path / "o.parquet").num_rows == 48
    assert any("gzip was not applied" in n for n in res.notes)


def test_coordinate_order_does_not_split_wide(tmp_path):
    import netCDF4

    from sv_core.netcdf.adapters import NetCDFAdapter

    path = tmp_path / "o.nc"
    _curvilinear_two_grids(path)
    with netCDF4.Dataset(path, "a") as nc:
        v = nc.createVariable("a2", "f8", ("y", "x"))
        v.coordinates = "lon_a lat_a"
        v[:] = [[5, 6], [7, 8]]
    src = NetCDFAdapter().open(str(path))
    req = parse_input({"fileUrl": "https://e.org/x.nc", "mode": "convert", "variables": ["a", "a2"], "layout": "wide"})
    res = convert(src, req, Deadline(300), str(tmp_path / "o.csv"))
    assert res.rows == 4 and {"a", "a2"} <= set(res.columns)
    src.close()


def test_inspect_suggestion_runs_on_two_grids(tmp_path):
    from src.inspect_mode import inspect
    from sv_core.netcdf.adapters import NetCDFAdapter

    path = tmp_path / "two.nc"
    _curvilinear_two_grids(path)
    src = NetCDFAdapter().open(str(path))
    s = inspect(src, {"input": {"fileUrl": "https://e.org/x.nc"}, "source": {}})["suggestedConvertInput"]
    s = {k: v for k, v in s.items() if not k.startswith("_")}
    assert len(s["variables"]) == 1
    convert(src, parse_input(s), Deadline(300), str(tmp_path / "o.csv"))
    src.close()


def test_long_export_skips_grid_outside_bbox(tmp_path):
    from sv_core.netcdf.adapters import NetCDFAdapter

    path = tmp_path / "two.nc"
    _curvilinear_two_grids(path)
    src = NetCDFAdapter().open(str(path))
    req = parse_input(
        {"fileUrl": "https://e.org/x.nc", "mode": "convert", "variables": ["a", "b"], "bbox": [49, 49, 52, 52]}
    )
    res = convert(src, req, Deadline(300), str(tmp_path / "o.csv"))
    assert {r["variable"] for r in rows_csv(tmp_path / "o.csv")} == {"b"} and res.rows == 4
    assert any("a: no values" in n for n in res.notes)
    req = parse_input(
        {"fileUrl": "https://e.org/x.nc", "mode": "convert", "variables": ["a", "b"], "bbox": [100, 60, 101, 61]}
    )
    with pytest.raises(ActorError) as e:
        convert(src, req, Deadline(300), str(tmp_path / "o.csv"))
    assert e.value.code == "EMPTY_SELECTION"
    src.close()


def test_child_dimension_shadowing_parent_keeps_own_index(tmp_path):
    import netCDF4

    from sv_core.netcdf.adapters import NetCDFAdapter

    path = tmp_path / "s.nc"
    with netCDF4.Dataset(path, "w") as nc:
        nc.createDimension("time", 2)
        t = nc.createVariable("time", "f8", ("time",))
        t.units, t.standard_name = "days since 2024-01-01", "time"
        t[:] = [0, 1]
        g = nc.createGroup("obs")
        g.createDimension("time", 2)
        g.createVariable("v", "f8", ("time",))[:] = [1.5, 2.5]
    src = NetCDFAdapter().open(str(path))
    assert "time" not in src.groups["/obs"].variables
    req = parse_input({"fileUrl": "https://e.org/x.nc", "mode": "convert", "variables": ["/obs/v"]})
    convert(src, req, Deadline(300), str(tmp_path / "o.csv"))
    rows = rows_csv(tmp_path / "o.csv")
    assert [(r["time"], r["value"]) for r in rows] == [("0", "1.5"), ("1", "2.5")]
    src.close()


def test_ancestor_dimension_shadowed_by_local_namesake_is_unsupported(tmp_path):
    """netCDF4-python cannot write this (it resolves names), so the file is built with the C library."""
    import ctypes
    import glob
    import os

    import netCDF4

    from sv_core.netcdf.adapters import NetCDFAdapter

    libs = glob.glob(os.path.join(os.path.dirname(netCDF4.__file__), "..", "netcdf4.libs", "libnetcdf*"))
    if not libs:
        pytest.skip("bundled libnetcdf not found")
    lib, c, ref = ctypes.CDLL(libs[0]), ctypes.c_int, ctypes.byref
    path = str(tmp_path / "shadow.nc")
    nc, rt, tv, g, gt, gtv, w = (c() for _ in range(7))
    for rc in (
        lib.nc_create(path.encode(), 0x1000, ref(nc)),
        lib.nc_def_dim(nc, b"time", 3, ref(rt)),
        lib.nc_def_var(nc, b"time", 6, 1, ref(rt), ref(tv)),
        lib.nc_def_grp(nc, b"obs", ref(g)),
        lib.nc_def_dim(g, b"time", 2, ref(gt)),
        lib.nc_def_var(g, b"time", 6, 1, ref(gt), ref(gtv)),
        lib.nc_def_var(g, b"w", 6, 1, ref(rt), ref(w)),
        lib.nc_close(nc),
    ):
        assert rc == 0
    with pytest.raises(ActorError) as ei:
        NetCDFAdapter().open(path)
    assert ei.value.code == "UNSUPPORTED_STRUCTURE" and ei.value.details["variables"] == ["/obs/w"]


def test_selected_aux_coordinate_does_not_merge_grids(tmp_path):
    import netCDF4

    from sv_core.netcdf.adapters import NetCDFAdapter

    path = tmp_path / "p.nc"
    with netCDF4.Dataset(path, "w") as nc:
        nc.createDimension("n", 2)
        nc.createVariable("p", "f8", ("n",))[:] = [10, 20]
        a = nc.createVariable("a", "f8", ("n",))
        a.coordinates = "p"
        a[:] = [1, 2]
        nc.createVariable("b", "f8", ("n",))[:] = [3, 4]
    src = NetCDFAdapter().open(str(path))
    for order in (["a", "b", "p"], ["b", "a", "p"]):
        req = parse_input({"fileUrl": "https://e.org/x.nc", "mode": "convert", "variables": order})
        convert(src, req, Deadline(300), str(tmp_path / "o.csv"))
        rows = rows_csv(tmp_path / "o.csv")
        assert {r["p"] for r in rows if r["variable"] == "a"} == {"10", "20"}
        assert {r["p"] for r in rows if r["variable"] == "b"} == {""}
    src.close()


def test_flag_uses_grid_of_flagged_value_and_not_drop_missing(tmp_path):
    import netCDF4

    from sv_core.netcdf.adapters import NetCDFAdapter

    path = tmp_path / "f.nc"
    with netCDF4.Dataset(path, "w") as nc:
        nc.createDimension("n", 3)
        nc.createVariable("station", "f8", ("n",))[:] = [7, 8, 9]
        t = nc.createVariable("TEMP", "f8", ("n",), fill_value=-999.0)
        t.coordinates = "station"
        t[:] = [1.0, -999.0, 3.0]
        q = nc.createVariable("TEMP_QC", "S1", ("n",))
        q[:] = np.array([b"1", b"9", b"1"])
    src = NetCDFAdapter().open(str(path))
    for order in (["TEMP"], ["TEMP_QC", "TEMP"]):
        req = parse_input(
            {
                "fileUrl": "https://e.org/x.nc",
                "mode": "convert",
                "variables": order,
                "layout": "wide",
                "dropMissing": True,
            }
        )
        res = convert(src, req, Deadline(300), str(tmp_path / "o.csv"))
        rows = rows_csv(tmp_path / "o.csv")
        assert "station" in res.columns and "TEMP_QC" in res.columns
        assert [(r["station"], r["TEMP"], r["TEMP_QC"]) for r in rows] == [("7", "1", "1"), ("9", "3", "1")]
    src.close()


def test_coordinate_flag_default_fill_is_null(tmp_path):
    import netCDF4

    from sv_core.netcdf.adapters import NetCDFAdapter

    path = tmp_path / "q.nc"
    with netCDF4.Dataset(path, "w") as nc:
        nc.createDimension("n", 2)
        p = nc.createVariable("PRES", "f8", ("n",))
        p.axis, p.standard_name, p.units = "Z", "sea_water_pressure", "dbar"
        p[:] = [5, 10]
        q = nc.createVariable("PRES_QC", "i1", ("n",))
        q.set_auto_maskandscale(False)
        q[:] = np.array([1, -127], dtype="i1")
        nc.createVariable("v", "f8", ("n",))[:] = [1, 2]
    src = NetCDFAdapter().open(str(path))
    req = parse_input({"fileUrl": "https://e.org/x.nc", "mode": "convert", "variables": ["v"]})
    convert(src, req, Deadline(300), str(tmp_path / "o.csv"))
    assert [r["PRES_QC"] for r in rows_csv(tmp_path / "o.csv")] == ["1", ""]
    src.close()


def test_dimension_coordinate_keeps_flag(tmp_path):
    import netCDF4

    from sv_core.netcdf.adapters import NetCDFAdapter

    path = tmp_path / "d.nc"
    with netCDF4.Dataset(path, "w") as nc:
        nc.createDimension("station", 2)
        nc.createVariable("station", "i4", ("station",))[:] = [101, 102]
        nc.createVariable("station_QC", "S1", ("station",))[:] = np.array([b"1", b"4"])
        nc.createVariable("v", "f8", ("station",))[:] = [1, 2]
    src = NetCDFAdapter().open(str(path))
    for layout in ("long", "wide"):
        req = parse_input({"fileUrl": "https://e.org/x.nc", "mode": "convert", "variables": ["v"], "layout": layout})
        convert(src, req, Deadline(300), str(tmp_path / "o.csv"))
        assert [(r["station"], r["station_QC"]) for r in rows_csv(tmp_path / "o.csv")] == [("101", "1"), ("102", "4")]
    src.close()


def test_intermediate_group_coordinate_is_nearest(tmp_path):
    import netCDF4

    from sv_core.netcdf.adapters import NetCDFAdapter

    path = tmp_path / "n.nc"
    with netCDF4.Dataset(path, "w") as nc:
        nc.createDimension("x", 2)
        nc.createVariable("x", "f8", ("x",))[:] = [0, 1]
        a = nc.createGroup("a")
        a.createVariable("x", "f8", ("x",))[:] = [10, 20]
        a.createGroup("b").createVariable("v", "f8", ("x",))[:] = [1.5, 2.5]
    src = NetCDFAdapter().open(str(path))
    req = parse_input({"fileUrl": "https://e.org/x.nc", "mode": "convert", "variables": ["/a/b/v"]})
    convert(src, req, Deadline(300), str(tmp_path / "o.csv"))
    assert [(r["x"], r["value"]) for r in rows_csv(tmp_path / "o.csv")] == [("10", "1.5"), ("20", "2.5")]
    src.close()


def test_filters_that_never_overlap_are_empty_selection(tmp_path):
    import netCDF4

    from sv_core.netcdf.adapters import NetCDFAdapter

    # The bbox keeps (0,1) and (1,0); the depth range keeps (0,0) and (1,1): each dimension overlaps, the points do not.
    path = tmp_path / "m.nc"
    with netCDF4.Dataset(path, "w") as nc:
        for d, n in (("z", 1), ("y", 2), ("x", 2)):
            nc.createDimension(d, n)
        for name, std, units in (("lat", "latitude", "degrees_north"), ("lon", "longitude", "degrees_east")):
            c = nc.createVariable(name, "f8", ("y", "x"))
            c.standard_name, c.units = std, units
            c[:] = [[0, 10], [10, 0]]
        dep = nc.createVariable("depth", "f8", ("z", "y", "x"))
        dep.standard_name, dep.units, dep.positive, dep.axis = "depth", "m", "down", "Z"
        dep[:] = [[[5, 100], [100, 5]]]
        v = nc.createVariable("v", "f8", ("z", "y", "x"))
        v.coordinates = "depth lat lon"
        v[:] = [[[1, 2], [3, 4]]]
    src = NetCDFAdapter().open(str(path))
    req = parse_input(
        {
            "fileUrl": "https://e.org/x.nc",
            "mode": "convert",
            "variables": ["v"],
            "bbox": [5, 5, 15, 15],
            "verticalRange": [0, 10],
        }
    )
    with pytest.raises(ActorError) as e:
        convert(src, req, Deadline(300), str(tmp_path / "o.csv"))
    assert e.value.code == "EMPTY_SELECTION"
    src.close()
