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
