# Competition check: NetCDF Inspector & Converter

Date: 2026-12-02. Source: Apify Store search API (`https://api.apify.com/v2/store?search=...`) and Actor detail API
(`https://api.apify.com/v2/acts/<user>~<name>`). Prices are the FREE-tier price per event as listed.

Searches run: `netcdf`, `hdf5`, `opendap`, `grib`, `scientific data`, `climate data`, `OGC coverage`, `WCS`,
`nasa earthdata`, `ERDDAP`.

## Top five closest Actors

| # | Actor | What it does | Pricing (pay per event) | Total users | Users, last 30 days | Total runs |
|---|---|---|---|---|---|---|
| 1 | `jumblemog/grib-netcdf-reader` (GRIB2 & NetCDF Reader API: Weather Data to CSV, JSON & Maps) | Reads GRIB2 and NetCDF files into CSV/JSON | $0.005 per "File read", $0.00005 per Actor start | 2 | 1 | 6 |
| 2 | `datamule/wcs-coverage-extractor` (OGC WCS Coverage Extractor) | Lists coverage offerings from WCS servers (metadata) | $0.0005 per coverage offering | 2 | 1 | 129 |
| 3 | `datamule/ogc-api-coverages-extractor` (OGC API Coverages Extractor) | Lists collections from OGC API - Coverages servers (metadata) | $0.0005 per record | 2 | 1 | 129 |
| 4 | `yadroo/nasa-earthdata-search` (NASA Earthdata Search: Satellite Datasets and Data Files) | Searches the CMR catalog, returns dataset and file links | $0.001 per start, $0.002 per row | 2 | 1 | 330 |
| 5 | `datamule/esgf-search-harvester` (ESGF Search Harvester: CMIP6 / CORDEX Climate Data) | Searches the ESGF catalog for climate model datasets | $0.0005 per record | 2 | 1 | 131 |

Also seen: `parseforge/noaa-coastwatch-erddap-scraper` (ERDDAP queries; 2 total users, 1 in 30 days, 173 runs).
No Store Actor matched `hdf5` or `opendap` as a file tool.

## Assessment

- Only one Actor reads NetCDF files at all (`jumblemog/grib-netcdf-reader`), with 2 total users and 6 runs.
  No competitor has meaningful usage, so the Standards' stop condition does not apply.
- The others are catalog or metadata tools (WCS, OGC API, CMR, ESGF): they find data but do not open files.
  They are complements: an agent can find a file with them and pass its URL to this Actor.
- Differentiators of this Actor, all implemented in v1:
  - a separate low-cost `inspect` mode whose output includes a ready-to-run convert input;
  - OPeNDAP URLs, so the subset happens on the server before download;
  - bbox (including 0..360 files and antimeridian crossing), CF time with non-standard calendars, vertical range
    and stride subsetting;
  - row estimate before extraction, with a structured `OUTPUT_TOO_LARGE` error and a narrower suggested input;
  - Parquet output with units in the schema metadata.
- Gap versus `jumblemog/grib-netcdf-reader`: it reads GRIB2; this Actor does not in v1 (planned as a v2 adapter).
