# Blind discovery baseline (before release)

Date: 2026-12-02. Method: Apify MCP server (`https://mcp.apify.com`, tool `search-actors`, limit 5) called with
task-style queries that do not name this Actor. The Actor is private, so it cannot appear; this records what an
agent finds today, to compare after release.

| Query | Results | Relevant results |
|---|---|---|
| netcdf | 2 | jumblemog/grib-netcdf-reader (GRIB2/NetCDF reader); second result unrelated (chromatography) |
| netcdf to csv | 5 | none (Instagram, TikTok, dataset-transform) |
| opendap | 1 | yadroo/nasa-earthdata-search (catalogue search, links to OPeNDAP) |
| convert scientific data file | 5 | none |
| climate model data subset | 5 | not parsed (response truncated); rerun after release |
| sea surface temperature | 5 | none (TikTok, Kalshi weather markets) |
| hdf5 file reader | 5 | none (RSS readers, HTML to PDF) |
| ocean data extraction | 5 | none (TikTok) |

Reading: only the literal keyword `netcdf` returns a NetCDF tool; task phrasings ("netcdf to csv", "sea surface temperature") return unrelated scrapers. Listing text contains the phrases "NetCDF to CSV", "OPeNDAP", "NetCDF4 (HDF5-based)", "CF time", "sea surface temperature", "climate model output" and "ocean model" so that these queries match. "hdf5 file reader" is kept above as a recorded query but is not a target: generic HDF5 is not supported yet.

## Day 0 after listing (2026-12-03)

Published 2026-12-02; Store listing confirmed 2026-12-03. Same method and queries (Apify MCP `search-actors`, limit 5). Categories assigned by Apify: Developer tools, Transform and process data, AI and ML, Government and public data, MCP server (no Open source).

| Query | This Actor's rank | Other relevant results |
|---|---|---|
| netcdf | 2 | jumblemog/grib-netcdf-reader (1) |
| netcdf to csv | not in top 5 | none (dataset-transform, scrapers) |
| opendap | 1 | yadroo/nasa-earthdata-search (2) |
| convert scientific data file | not in top 5 | none |
| climate model data subset | not in top 5 | none |
| sea surface temperature | not in top 5 | none |
| hdf5 file reader | not in top 5 | none (no longer a target phrase; kept for comparability) |
| ocean data extraction | not in top 5 | none |

Day-14 rerun due 2026-12-17.

## Day 14 (2026-12-17)

Same method and queries (Apify MCP `search-actors`, limit 5). Store description now also names "Argo profiles" (since 2026-12-09).

| Query | Day 0 rank | Day 14 rank | Other relevant results (day 14) |
|---|---|---|---|
| netcdf | 2 | 2 | jumblemog/grib-netcdf-reader (1), rhincodontypus/gridded-point-extractor (3, our sibling Actor), gazidev/grib-netcdf-converter (4, new) |
| netcdf to csv | not in top 5 | not in top 5 | none (dataset-transform, scrapers) |
| opendap | 1 | 1 | yadroo/nasa-earthdata-search (2), rhincodontypus/gridded-point-extractor (3) |
| convert scientific data file | not in top 5 | not in top 5 | none (web-fetch, base64, PDF text) |
| climate model data subset | not in top 5 | not in top 5 | datamule/esgf-search-harvester (5, CMIP catalogue search) |
| sea surface temperature | not in top 5 | not in top 5 | none (TikTok, Kalshi weather markets) |
| hdf5 file reader | not in top 5 | not in top 5 | none (not a target phrase) |
| ocean data extraction | not in top 5 | not in top 5 | none (Google Maps, social scrapers) |

Reading: no rank changed. The Actor is found only by the format keywords `netcdf` and `opendap`; task phrasings still return popular unrelated scrapers, which suggests Store search weighs popularity heavily against text match for these queries.

Context (Console, 2026-12-17): quality score 71/100 (day 0: 68), better than 27% of Actors. Remaining flags: "Improve Actor reliability" (daily success rate 100% since Dec 4; the early-December test failures appear to still count) and "Grow your user base". December to date: 59 Actor-page viewers, 6 input-page viewers, 1 Actor start. `GET /v2/acts/68y6NryuovYYiJihL` stats: totalUsers 1, totalUsers30Days 0; the only runs since 2026-12-08 are our health checks.
