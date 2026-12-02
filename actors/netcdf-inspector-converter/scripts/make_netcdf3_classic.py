"""Generate tests/fixtures/netcdf3_classic.nc: a small CF grid in NETCDF3_CLASSIC format (netCDF4-python)."""

from pathlib import Path

import netCDF4
import numpy as np

OUT = Path(__file__).resolve().parents[1] / "tests" / "fixtures" / "netcdf3_classic.nc"


def main() -> None:
    OUT.unlink(missing_ok=True)
    with netCDF4.Dataset(OUT, "w", format="NETCDF3_CLASSIC") as nc:
        nc.Conventions = "CF-1.8"
        nc.title = "sv-actors NETCDF3_CLASSIC test grid"
        nc.createDimension("time", None)
        nc.createDimension("lat", 3)
        nc.createDimension("lon", 4)
        t = nc.createVariable("time", "f8", ("time",))
        t.standard_name, t.units, t.calendar = "time", "days since 2000-01-01 00:00:00", "standard"
        t[:] = [0.0, 1.5]
        lat = nc.createVariable("lat", "f4", ("lat",))
        lat.standard_name, lat.units = "latitude", "degrees_north"
        lat[:] = [10.0, 0.0, -10.0]
        lon = nc.createVariable("lon", "f4", ("lon",))
        lon.standard_name, lon.units = "longitude", "degrees_east"
        lon[:] = [0.0, 90.0, 180.0, 270.0]
        tas = nc.createVariable("tas", "i2", ("time", "lat", "lon"), fill_value=np.int16(-32767))
        tas.standard_name, tas.units = "air_temperature", "K"
        tas.scale_factor, tas.add_offset = np.float32(0.01), np.float32(273.15)
        tas.set_auto_maskandscale(False)
        raw = (np.arange(24, dtype="int16").reshape(2, 3, 4) * 100).astype("int16")
        raw[1, 2, 3] = -32767
        tas[:] = raw
        pr = nc.createVariable("pr", "f4", ("time", "lat", "lon"), fill_value=np.float32(1e20))
        pr.standard_name, pr.units = "precipitation_flux", "kg m-2 s-1"
        pr[:] = np.full((2, 3, 4), 1e-5, dtype="f4")


if __name__ == "__main__":
    main()
