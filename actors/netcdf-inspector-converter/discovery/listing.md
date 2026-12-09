# Listing draft (not published)

**Title (Store, 60 chars):** NetCDF to CSV Converter & Inspector (Parquet, JSON, OPeNDAP)

**Short description (277 of 300 chars):** NetCDF to CSV, Parquet or JSON. Inspect NetCDF3, NetCDF4 (HDF5-based) and OPeNDAP datasets, then convert a subset by bbox, time, depth and stride. Decodes CF time, calendars and fill values. For sea surface temperature, Argo profiles, climate model output and ocean model data.

**SEO title (≤ 60 chars):** NetCDF to CSV & Parquet Converter with OPeNDAP Subsetting

**SEO description (≤ 155 chars):** Convert NetCDF and OPeNDAP data to CSV, Parquet or JSON. Subset by bbox, time and depth; decodes CF time, calendars, packing and fill values.

**Categories:** Developer tools; AI. Not Open source.

**Tags / search terms:** netcdf, netcdf to csv, netcdf to parquet, netcdf viewer, opendap, thredds, erddap griddap, cf conventions, cf time, climate model output, ocean model, sea surface temperature, argo profiles, netcdf4, scientific data converter.

Not targeted: generic HDF5 (not supported yet; the text says "NetCDF4 (HDF5-based)"). "argo profiles" added 2026-12-09 after the Argo fixture tests passed (raw, `*_ADJUSTED` and `*_QC` kept), approved by Jonathan.

Apify has no tag field: Store search reads the title, descriptions and README, so a search term only counts where it appears in that text. The README has an "Argo profiles" section.

Search-term sources: Store titles of competing Actors (jumblemog/grib-netcdf-reader "GRIB2 & NetCDF Reader API: Weather Data to CSV, JSON & Maps"; yadroo/nasa-earthdata-search), and the blind-discovery queries in `../discovery_baseline.md`. Search Console exports are pending; the listing will be revised when they arrive.

### Site-link block (for stratavitae pages)

> **NetCDF to CSV Converter & Inspector**: inspect NetCDF and OPeNDAP datasets and convert subsets to CSV, Parquet or JSON. [Run on Apify](https://apify.com/rhincodontypus/netcdf-inspector-converter)

### AI-agent / MCP example

Prompt: "What variables are in https://www.ncei.noaa.gov/data/sea-surface-temperature-optimum-interpolation/v2.1/access/avhrr/202401/oisst-avhrr-v02r01.20240101.nc, and give me SST for 40–45°N, 10–20°W as CSV."

1. Agent calls the Actor with `{"mode": "inspect", "fileUrl": "https://www.ncei.noaa.gov/data/sea-surface-temperature-optimum-interpolation/v2.1/access/avhrr/202401/oisst-avhrr-v02r01.20240101.nc"}` and reads `dataVariables`, `coordinates` and `suggestedConvertInput`.
2. Agent calls `{"mode": "convert", "fileUrl": "https://www.ncei.noaa.gov/data/sea-surface-temperature-optimum-interpolation/v2.1/access/avhrr/202401/oisst-avhrr-v02r01.20240101.nc", "variables": ["sst"], "bbox": [-20, 40, -10, 45]}` and reads the rows from the dataset (up to 10,000) or `fileUrl` from the result record.
