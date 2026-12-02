import json

from src.inspect_mode import inspect


def run(open_fx, fid):
    report = inspect(open_fx(fid), {"input": {"fileUrl": "https://example.com/x.nc"}, "source": {}})
    json.dumps(report, allow_nan=False)  # must be strict JSON
    return report


def var(report, name):
    return next(v for v in report["variables"] if v["name"] == name)


def test_oisst(open_fx):
    r = run(open_fx, "oisst")
    assert r["format"]["name"] == "NetCDF4"
    assert r["fileSizeBytes"] > 1_000_000
    sst = var(r, "sst")
    assert sst["dtype"] == "int16" and sst["scaleFactor"] == 0.01 and sst["fillValue"] == -999
    assert sst["units"] == "Celsius" and sst["shape"] == [1, 1, 720, 1440]
    c = r["coordinates"]
    assert c["longitude"]["convention"] == "0..360" and c["longitude"]["min"] == 0.125
    assert c["time"]["start"] == "2024-01-01T12:00:00Z" and c["time"]["calendar"] == "standard"
    assert c["vertical"]["positive"] == "down"
    assert var(r, "lat")["isCoordinate"] is True
    assert set(r["dataVariables"]) == {"sst", "anom", "err", "ice"}
    assert r["estimatedRows"]["perVariable"]["sst"] == 1036800
    assert r["suggestedConvertEstimatedRows"] <= 100_000
    assert r["suggestedConvertInput"]["mode"] == "convert"


def test_descending_lat(open_fx):
    c = run(open_fx, "ncep_slp")["coordinates"]
    assert c["latitude"]["order"] == "descending"
    assert c["longitude"]["max"] == 357.5
    assert c["time"]["start"] == "1948-01-01T00:00:00Z"


def test_360_day(open_fx):
    c = run(open_fx, "a1b_360day")["coordinates"]["time"]
    assert c["calendar"] == "360_day" and c["start"] == "2070-09-16T00:00:00Z"


def test_groups(open_fx):
    r = run(open_fx, "groups")
    assert {"/", "/MyGroup", "/MyGroup/Group_A", "/MyGroup/Group_B"} <= set(r["groups"])
    assert any(v["name"].startswith("/MyGroup/Group_A/") for v in r["variables"])


def test_argo_dsg(open_fx):
    r = run(open_fx, "argo")
    assert r["format"]["name"] == "NetCDF3"
    assert r["structure"]["type"] == "discreteSamplingGeometry"
    assert r["structure"]["featureType"] == "trajectoryProfile"
    assert r["structure"]["convertSupported"] is True
    assert r["coordinates"]["latitude"]["min"] == 20.13
    assert "TEMP" in r["suggestedConvertInput"]["variables"]


def test_messy_files_report_hints(open_fx):
    assert any("Conventions" in h for h in run(open_fx, "gold_noncf")["cfHints"])
    crm = run(open_fx, "crm032")["coordinates"]
    assert crm["longitude"]["status"] == "allMissing"  # default fill values are not reported as coordinates
    units = run(open_fx, "bad_units")["coordinates"]["time"]
    assert units["status"] == "undecodable"


def test_global_attributes_capped(open_fx):
    r = run(open_fx, "oisst")
    assert all(len(str(v)) <= 500 for v in r["globalAttributes"].values())


def test_netcdf3_classic(open_fx):
    r = run(open_fx, "netcdf3_classic")
    assert (r["format"]["name"], r["format"]["version"]) == ("NetCDF3", "classic")
    tas = var(r, "tas")
    assert tas["dtype"] == "int16" and tas["scaleFactor"] == 0.01 and tas["fillValue"] == -32767
    c = r["coordinates"]
    assert c["time"]["start"] == "2000-01-01T00:00:00Z" and c["time"]["end"] == "2000-01-02T12:00:00Z"
    assert c["latitude"]["min"] == -10 and c["latitude"]["max"] == 10
    assert set(r["dataVariables"]) == {"tas", "pr"}
