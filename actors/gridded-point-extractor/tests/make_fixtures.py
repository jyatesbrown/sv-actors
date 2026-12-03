"""Build the small local fixtures (run once; outputs are committed)."""

from pathlib import Path

import numpy as np
import xarray as xr

HERE = Path(__file__).parent / "fixtures"
T_ATTRS = {"standard_name": "time", "units": "days since 2020-01-01 12:00:00", "calendar": "standard", "axis": "T"}


def field(lat, lon, nt):
    la, lo = np.meshgrid(lat, lon, indexing="ij")
    return np.stack([la + (lo % 360) / 1000.0 + t for t in range(nt)])  # value = lat + lon360/1000 + t


def main():
    HERE.mkdir(exist_ok=True)
    lat = np.arange(-89.5, 90, 1.0)
    lon = np.arange(0.5, 360, 1.0)
    ds = xr.Dataset(
        {"temp": (("time", "lat", "lon"), field(lat, lon, 3).astype("float32"), {"units": "degC"})},
        coords={
            "time": ("time", np.arange(3.0), T_ATTRS),
            "lat": ("lat", lat, {"units": "degrees_north"}),
            "lon": ("lon", lon, {"units": "degrees_east"}),
        },
    )
    ds.to_netcdf(HERE / "lon0360.nc", encoding={"temp": {"_FillValue": -999.0}})
    d = ds.isel(lat=slice(None, None, -1))
    d = d.assign_coords(lon=(((d.lon + 180) % 360) - 180)).sortby("lon")
    d["lon"].attrs = {"units": "degrees_east"}
    d.to_netcdf(HERE / "desc_lat.nc", encoding={"temp": {"_FillValue": -999.0}})
    # packed int16 with scale/offset, _FillValue and valid_range; corner cells filled
    small = ds.isel(lat=slice(0, 10), lon=slice(0, 10))
    v = small["temp"].values.copy()
    v[:, 0, 0] = np.nan
    v[:, 1, 1] = 500.0  # outside valid_range
    small["temp"] = (("time", "lat", "lon"), v, {"units": "degC", "valid_range": np.array([-1000, 1000], "int16")})
    small.to_netcdf(
        HERE / "fill.nc",
        encoding={"temp": {"dtype": "int16", "scale_factor": 0.1, "add_offset": 0.0, "_FillValue": np.int16(-32767)}},
    )
    c = ds.isel(lat=slice(80, 100), lon=slice(0, 20))
    c["time"] = (
        "time",
        np.array([0.0, 30.0, 60.0]),
        {**T_ATTRS, "units": "days since 2000-01-01", "calendar": "360_day"},
    )
    c.to_netcdf(HERE / "classic.nc", format="NETCDF3_CLASSIC", encoding={"temp": {"_FillValue": -999.0}})


if __name__ == "__main__":
    main()
