# Store listing (published 2026-12-03)

**Title (Store, 61 chars):** Gridded Point Extractor: lat lon time series, NetCDF & ERDDAP

The suggested title "Gridded Data Point Extractor: lat/lon time series from NetCDF & ERDDAP" (70 chars) was
rejected by `apify push` ("must be at most 63 characters"), so "Data" and "from" were dropped. It keeps
"lat lon" and "time series".

**Short description (≤ 300 chars):** Extract lat lon time series from gridded data: ERDDAP griddap, OPeNDAP and NetCDF. Give points and dates, get one row per point per time with grid cell used, distance, value, units and fill flags. Nearest or bilinear. Fetches only the cells needed.

**SEO title (≤ 60 chars):** Lat Lon Time Series from NetCDF, ERDDAP & OPeNDAP Grids

**SEO description (≤ 155 chars):** Extract point time series from ERDDAP, OPeNDAP and NetCDF grids. Up to 500 points, nearest or bilinear, with grid cell, distance and fill flags.

**Categories:** Developer tools; AI. Not Open source.

**Tags / search terms:** netcdf point extraction, lat lon time series, erddap griddap, opendap, thredds, gridded data,
sea surface temperature time series, noaa oisst, climate data at a location, ocean model point values, bilinear
interpolation, cf conventions, nearest grid cell.

Search-term sources: competitor titles in `../competition_check.md` and the queries in `../discovery_baseline.md`.
Search Console exports are pending; revise terms when supplied.

### Site-link block (for stratavitae pages)

> **Gridded Point Extractor**: lat/lon point time series from ERDDAP, OPeNDAP and NetCDF grids, with the grid cell
> used, distance and fill flags on every row. [Run on Apify](https://apify.com/rhincodontypus/gridded-point-extractor)

### AI-agent / MCP example

Prompt: "What was the daily sea surface temperature off Monterey Bay (36.6, -122.1) in January 2024? Use
https://coastwatch.pfeg.noaa.gov/erddap/griddap/ncdcOisst21Agg_LonPM180, variable sst."

Agent call: `{"sourceUrl": "https://coastwatch.pfeg.noaa.gov/erddap/griddap/ncdcOisst21Agg_LonPM180", "variable": "sst", "points": [{"id": "monterey-bay", "lat": 36.6, "lon": -122.1}], "timeRange": ["2024-01-01", "2024-01-31"]}`
→ 31 rows with `time`, `value` (degree_C), `gridLatitude`/`gridLongitude`, `distanceKm`, `flag`.

### MCP Registry

`server.json` is ready (not submitted). The Actor is public; submission still needs approval.
