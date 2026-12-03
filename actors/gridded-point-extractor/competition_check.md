# Competition check: Gridded Point Extractor

Date: 2026-12-03. Sources: Apify Store search API (`https://api.apify.com/v2/store?search=...`, limit 5) and the
Actor detail API. Also checked, as asked: Devin sessions in the org, open PRs in `jyatesbrown/sv-actors`, Actors in
the `rhincodontypus` account. None of those three has a point-extraction Actor or work in progress.

Searches: `point extraction`, `netcdf`, `erddap`, `time series lat lon`, `sea surface temperature`,
`extract values at coordinates`, `gridded data`, `opendap`, `climate data point`.

| # | Actor | Overlap | Pricing | Users (total / 30 d) | Runs |
|---|---|---|---|---|---|
| 1 | `jumblemog/grib-netcdf-reader` (GRIB2 & NetCDF Reader API: Weather Data to CSV, JSON & Maps) | **Does point extraction**: "Values at points as JSON and CSV" from GRIB and NetCDF files (GFS, ECMWF, HRRR, ERA5, CMIP). File-based; no ERDDAP or OPeNDAP subsetting found in its description | $0.005 per file read (per 10 MB / 30 s), $0.00005 per start | 2 / 1 | 6 |
| 2 | `parseforge/noaa-coastwatch-erddap-scraper` (NOAA CoastWatch ERDDAP Ocean Data Scraper) | ERDDAP data, CoastWatch only | not checked | 2 / 1 | 173 |
| 3 | `alizarin_refrigerator-owner/noaa-api---weather-climate-ocean-data-actor` | NOAA API wrapper, not gridded point extraction | not checked | 2 / 0 | 360 |
| 4 | `yadroo/nasa-earthdata-search` | Catalogue search with OPeNDAP links, no values | not checked | 2 / 1 | 330 |
| 5 | `rhincodontypus/netcdf-inspector-converter` (ours) | Bounding-box subsets to tables; no per-point time series | pay per event | 1 / 0 | 28 |

Reading: one third-party Actor (1) overlaps on "values at points from NetCDF". Differences: this Actor reads
ERDDAP griddap and OPeNDAP server-side (no file download), takes up to 500 points × 1,000 times per run, reports the
grid cell used and its distance, and flags fill / out-of-bounds values per row. Prices are not directly comparable
(per file vs per value). No Actor matched "time series lat lon" or "extract values at coordinates".
