# Listing draft (not published)

**Title (Store):** NetCDF Inspector & Converter (CSV, Parquet, JSON, OPeNDAP)

**Short description (≤ 300 chars):** Inspect NetCDF3, NetCDF4 and OPeNDAP datasets: variables, dimensions, units, coordinate ranges, CF time and calendars. Then convert a subset by bounding box, time range, depth and stride to CSV, Parquet, JSON or NDJSON.

**SEO title (≤ 60 chars):** NetCDF to CSV & Parquet Converter with OPeNDAP Subsetting

**SEO description (≤ 155 chars):** Convert NetCDF and OPeNDAP data to CSV, Parquet or JSON. Subset by bbox, time and depth; decodes CF time, calendars, packing and fill values.

**Categories:** Developer tools; Open source / Other (Apify has no science category; final choice in Console).

**Tags / search terms:** netcdf, netcdf to csv, netcdf to parquet, netcdf viewer, opendap, thredds, erddap griddap, cf conventions, climate model output, ocean model, sea surface temperature, hdf5 netcdf4, argo profiles, scientific data converter.

Search-term sources: Store titles of competing Actors (jumblemog/grib-netcdf-reader "GRIB2 & NetCDF Reader API: Weather Data to CSV, JSON & Maps"; yadroo/nasa-earthdata-search), and the blind-discovery queries in `../discovery_baseline.md`. Google autocomplete and People Also Ask were not collected in this session (no browser search run); open item.

## Site-link block (for stratavitae pages)

> **NetCDF Inspector & Converter** — inspect NetCDF and OPeNDAP datasets and convert subsets to CSV, Parquet or JSON. [Run on Apify](https://apify.com/<username>/netcdf-inspector-converter)

## AI-agent / MCP example

Prompt: "What variables are in https://www.ncei.noaa.gov/.../oisst-avhrr-v02r01.20240101.nc, and give me SST for 40–45°N, 10–20°W as CSV."

1. Agent calls the Actor with `{"mode": "inspect", "fileUrl": "..."}` and reads `dataVariables`, `coordinates` and `suggestedConvertInput`.
2. Agent calls `{"mode": "convert", "fileUrl": "...", "variables": ["sst"], "bbox": [-20, 40, -10, 45]}` and reads the rows from the dataset (up to 10,000) or `fileUrl` from the result record.
