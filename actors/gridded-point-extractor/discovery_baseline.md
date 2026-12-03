# Blind discovery baseline (before release)

Date: 2026-12-03. Method: Apify Store search API (`https://api.apify.com/v2/store?search=...&limit=5`) with
task-style queries that do not name this Actor. (The NetCDF Actor's baseline used the Apify MCP `search-actors`
tool; the Store API is the same index without the MCP wrapper.) The Actor is private, so it cannot appear; this
records what a user or agent finds today, to compare after release.

| Query | Results | Relevant results |
|---|---|---|
| extract netcdf values at lat lon points | 5 | none (apartments, Temu, YouTube scrapers) |
| erddap time series | 5 | none (Google Trends, Similarweb, Twitter trends) |
| sea surface temperature at coordinates | 5 | none (real-estate scrapers) |
| point time series from gridded data | 5 | none (Yahoo Finance, Google Trends) |
| opendap point extraction | 5 | none (Tripadvisor, Facebook, LinkedIn) |
| climate data for a location | 5 | none (real estate, Instagram location) |
| ocean temperature time series | 5 | none (Google Trends, Similarweb) |
| netcdf | 2 | jumblemog/grib-netcdf-reader; rhincodontypus/netcdf-inspector-converter |
| erddap | 1 | parseforge/noaa-coastwatch-erddap-scraper |

Reading: only the literal keywords `netcdf` and `erddap` return scientific-data Actors; every task phrasing returns
unrelated scrapers. The listing therefore repeats the literal terms ERDDAP, griddap, OPeNDAP, NetCDF, lat lon and
time series in the title, description and first README paragraph. Rerun these queries 7 and 30 days after release.
Google results: not checked in this session (no Search Console export supplied).
