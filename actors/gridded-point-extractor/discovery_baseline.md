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

## Day 0 (after listing)

Date: 2026-12-04, the day after publishing. Same 9 queries, limit 5, through the Store API and through the Apify MCP
`search-actors` tool. Store categories assigned by Apify: Developer tools, AI and ML, Government and public data, MCP
server. Open source is not among them.

| Query | Before release | Store API, day 0 | MCP `search-actors`, day 0 |
|---|---|---|---|
| netcdf | not listed | rank 1 (then jumblemog/grib-netcdf-reader, rhincodontypus/netcdf-inspector-converter) | not in top 5 (jumblemog/grib-netcdf-reader, rhincodontypus/netcdf-inspector-converter) |
| erddap | not listed | rank 2, after parseforge/noaa-coastwatch-erddap-scraper | rank 1 |
| extract netcdf values at lat lon points, erddap time series, sea surface temperature at coordinates, point time series from gridded data, opendap point extraction, climate data for a location, ocean temperature time series | not listed | not in top 5 | not in top 5 |

Reading: on day 0 only the literal keywords find the Actor; every task phrasing still returns unrelated scrapers.
Rerun on 2026-12-17 (day 14).

## Day 14

Date: 2026-12-17. Same 9 queries, limit 5, through the Store API and through the Apify MCP `search-actors` tool.
MCP ranks are read from the `fullName` list in the tool's JSON result. Store categories, as returned by the Store
API: Developer tools, AI and ML, Government and public data, Run.

| Query | Before release | Store API, day 0 | Store API, day 14 | MCP, day 0 | MCP, day 14 |
|---|---|---|---|---|---|
| netcdf | not listed | 1 | 3 (after jumblemog/grib-netcdf-reader, rhincodontypus/netcdf-inspector-converter) | not in top 5 (uncertain, see below) | 3 |
| erddap | not listed | 2 (after parseforge/noaa-coastwatch-erddap-scraper) | 2 | 1 | 1 |
| 7 task-style queries | not listed | not in top 5 | not in top 5 | not in top 5 | not in top 5 |

Day-0 MCP `netcdf`: the day-0 script kept only the first 4,000 characters of the tool's reply and matched names with
a regex. That text covers only the first 2 results, so the Actor may have been 3rd on day 0 too.

Actor stats (`GET /v2/acts/T3a0tGCIpXdCfI1Na`): `totalUsers` 1, `totalRuns` 17, `totalUsers7Days` 0,
`totalUsers30Days` 0. The runs are our own test, task and weekly health-check runs.

Reading: the Store API now places the NetCDF Inspector above this Actor for `netcdf`. `erddap` is unchanged. Task
phrasings still return unrelated scrapers on both channels, and the Actor has no outside users yet.
