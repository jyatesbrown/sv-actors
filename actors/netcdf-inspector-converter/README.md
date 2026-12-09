# NetCDF to CSV Converter & Inspector (Parquet, JSON, OPeNDAP)

NetCDF to CSV, Parquet, JSON or NDJSON: inspect a NetCDF file or OPeNDAP dataset, then convert a subset of it to a table. Typical inputs are sea surface temperature grids, climate model output and ocean model output.

- **Inspect** lists groups, dimensions, variables, units, fill values, packing (scale_factor / add_offset), coordinate ranges, the time range and calendar, the vertical range, global attributes and CF-convention hints. It returns a `suggestedConvertInput` you can run as-is.
- **Convert** extracts the variables you choose, filtered by bounding box, time range, vertical range and stride, into a table with coordinates first and units in the column names.

Supported inputs: NetCDF3 (classic, 64-bit offset, 64-bit data), NetCDF4 (HDF5-based) including groups, and OPeNDAP (DAP2) dataset URLs such as THREDDS `dodsC` links. Generic HDF5 files that are not NetCDF4 are not supported yet, and neither is GRIB2.

## How to use it

1. Run with `mode: inspect` and a `fileUrl` (or upload a file). Inspect returns the file's structure and metadata as JSON (variables, dimensions, units, coordinate ranges, CF time and calendars); it does not draw a plot or map.
2. Copy `suggestedConvertInput` from the result, adjust `variables`, `bbox`, `timeRange` or `stride`, and run it.

```json
{
  "mode": "convert",
  "fileUrl": "https://www.ncei.noaa.gov/data/sea-surface-temperature-optimum-interpolation/v2.1/access/avhrr/202401/oisst-avhrr-v02r01.20240101.nc",
  "variables": ["sst", "ice"],
  "layout": "wide",
  "bbox": [179.5, -0.5, -179.5, 0.5],
  "outputFormat": "csv"
}
```

Output (first rows; the box crosses the antimeridian and the file uses 0..360 longitudes):

| time | latitude | longitude | zlev_m | sst_degC | ice_pct |
|---|---|---|---|---|---|
| 2024-01-01T12:00:00Z | -0.375 | 179.625 | 0 | 30.4 | |
| 2024-01-01T12:00:00Z | -0.375 | 179.875 | 0 | 30.4 | |
| 2024-01-01T12:00:00Z | -0.375 | -179.875 | 0 | 30.4 | |
| 2024-01-01T12:00:00Z | -0.375 | -179.625 | 0 | 30.39 | |

`ice` is empty because the file stores a fill value there (open ocean); fill and missing values are always written as empty / null.

## Input

| Field | Description |
|---|---|
| `mode` | `inspect` (default) or `convert`. |
| `fileUrl` | HTTP(S) URL of a NetCDF file, or an OPeNDAP dataset URL. |
| `file` | Uploaded file, instead of `fileUrl`. |
| `variables` | Variable names; `/group/name` inside NetCDF4 groups. Default: all data variables. |
| `bbox` | `[minLon, minLat, maxLon, maxLat]`, longitudes -180..180. `minLon > maxLon` crosses the antimeridian. |
| `timeRange` | `[start, end]`, ISO 8601, UTC. Either end can be `null`. |
| `verticalRange` | `[min, max]` in the file's vertical units (shown by inspect). |
| `stride` | Keep every Nth index, e.g. `{"lat": 4, "lon": 4}`. |
| `layout` | `long` (default): one row per value with `variable`, `value`, `units`. `wide`: one column per variable; the variables must share dimensions. |
| `outputFormat` | `csv` (default), `parquet`, `json`, `ndjson`. |
| `gzip` | Compress a CSV, JSON or NDJSON result file with gzip (`output.csv.gz`). Off by default. Ignored for Parquet, which is already compressed. |
| `includeStats` | Count, missing, min, max and mean per variable for the subset. |
| `dropMissing` | Skip rows where every value is missing. |
| `writeAllRowsToDataset` | Write every row to the dataset, not just the first 100. Charged per 1,000 rows written (`dataset-rows-written`), in addition to `rows-converted`. Off by default. |
| `maxRows` | Stop before extracting if the subset would be larger (default 1,000,000; hard limit 5,000,000). |

## Output

- **Inspect:** one dataset record and the `OUTPUT` key-value record, with the full report.
- **Convert:** the result file is saved in the run's key-value store as `output.<format>`, or `output.<format>.gz` with `gzip`. The first 100 rows are also written to the dataset as a preview, followed by one `result-file` record with the file URL, row count, columns and units. With `writeAllRowsToDataset`, every row is written to the dataset instead (no `result-file` record); if the estimated charge is above the run's maximum cost, the run stops with `CHARGE_LIMIT_TOO_LOW` before extracting. The `OUTPUT` record holds a summary (and statistics when requested).
- **Errors:** one dataset record with `error`, `message` and `fix`, and the run fails with the same message.

Conversion details:

- `scale_factor` and `add_offset` are applied; `_FillValue`, `missing_value` and netCDF default fill values become null.
- CF time is written as ISO 8601 UTC. Non-standard CF calendars (`noleap`, `365_day`, `360_day`, `all_leap`, `julian`) are decoded with cftime; dates that do not exist in the proleptic Gregorian calendar (for example 30 February in `360_day`) are written as they are.
- Longitudes are written in -180..180.
- CSV column names carry units (`sst_degC`); Parquet stores units in each field's metadata.
- Files with several coordinate sets (Argo `N_PROF × N_LEVELS` profiles, curvilinear grids) are converted using their auxiliary coordinates. Ragged-array discrete sampling geometries (`sample_dimension`, `instance_dimension`) return `UNSUPPORTED_STRUCTURE`.
- Quality flags are kept next to the values they describe. A flag variable is a CF `ancillary_variables` entry with `flag_values` or `flag_meanings`, or a variable named `<name>_QC`. In `long` layout the flag of each value is in the `qc` column; in `wide` layout the flag variables of the selected variables are added as columns. Flags of coordinates (for example `PRES_QC`, `JULD_QC`, `POSITION_QC`) are added as columns in both layouts.

### Argo profiles

Argo files hold raw values (`TEMP`, `PSAL`, `PRES`), adjusted values (`TEMP_ADJUSTED`, `PSAL_ADJUSTED`, `PRES_ADJUSTED`) and their QC flags. All of them are kept: raw and adjusted variables are both converted, `PRES_ADJUSTED` is a column next to `PRES`, and every flag is in the output as described above.

Use the `*_ADJUSTED` values where they are present, and check the QC flags before using a value. Flag meanings are listed in Argo reference table 2 (the flag variables' `conventions` attribute names the table).

```json
{
  "mode": "convert",
  "fileUrl": "https://data-argo.ifremer.fr/dac/coriolis/6902746/profiles/D6902746_001.nc",
  "variables": ["TEMP", "TEMP_ADJUSTED", "PSAL", "PSAL_ADJUSTED"],
  "layout": "wide"
}
```

Columns: `time, latitude, longitude, PRES_dbar, N_PROF, N_LEVELS, PRES_ADJUSTED_dbar, JULD_QC, POSITION_QC, PRES_QC, PRES_ADJUSTED_QC, TEMP_degC, TEMP_ADJUSTED_degC, PSAL_psu, PSAL_ADJUSTED_psu, TEMP_QC, TEMP_ADJUSTED_QC, PSAL_QC, PSAL_ADJUSTED_QC`.

## OPeNDAP

For OPeNDAP URLs only the requested slices are transferred, so large remote datasets can be subset without downloading them. Example, a 1° box of HYCOM ocean temperature at one time, 0–50 m:

```json
{
  "mode": "convert",
  "fileUrl": "https://tds.hycom.org/thredds/dodsC/GLBy0.08/expt_93.0",
  "variables": ["water_temp"],
  "bbox": [-71, 40, -70, 41],
  "timeRange": ["2024-01-01T00:00:00Z", "2024-01-01T00:00:00Z"],
  "verticalRange": [0, 50]
}
```

ERDDAP and THREDDS servers already offer subsetting; this Actor accepts their OPeNDAP URLs and adds inspection, CF decoding and table output.

ERDDAP griddap dataset URLs work as they are, without an extension, e.g. `https://coastwatch.pfeg.noaa.gov/erddap/griddap/erdMH1chla8day` (MODIS chlorophyll-a, 8-day).

## Limits

| Limit | Value | Reason |
|---|---|---|
| Input file size | 2 GB | Downloaded files are held on the run's disk. |
| Output rows | 5,000,000 (default `maxRows` 1,000,000) | Keeps result files and run time bounded. |
| Run time | 15 minutes | Conversions are checked against the run's timeout and stop with `TIMEOUT`. |
| Rows in the dataset | 100 (preview) | The full result is always in the file; `writeAllRowsToDataset` writes every row. |

The row count is estimated before any data is read. If it is over the limit the run stops with `OUTPUT_TOO_LARGE`, the estimate and a narrower suggested input.

URLs must be public http(s). Private, loopback and link-local addresses are rejected, also after redirects. File contents are read as data only; attribute text is treated as untrusted and capped in length.

## Errors

| Code | Meaning |
|---|---|
| `INVALID_INPUT` | An input field is wrong; `fix` says which. |
| `URL_NOT_ALLOWED` | Not a public http(s) URL. |
| `HTTP_ERROR`, `FETCH_FAILED` | The server returned an error or could not be reached. |
| `FILE_TOO_LARGE` | Over 2 GB. |
| `NOT_NETCDF` | The file is another format (HTML page, GRIB, zip) or is truncated. |
| `OPENDAP_FAILED` | The OPeNDAP server did not return a usable dataset. |
| `VARIABLE_NOT_FOUND` | A name in `variables` does not exist; the error lists close matches. |
| `COORDINATE_NOT_FOUND` | A filter was given but the variable has no matching coordinate. |
| `EMPTY_SELECTION` | The filters select nothing; the error names the dimension that came out empty. Inspect shows the ranges. |
| `INCOMPATIBLE_DIMENSIONS` | `layout: wide` with variables on different dimensions. |
| `OUTPUT_TOO_LARGE` | Estimated rows exceed `maxRows`. |
| `CHARGE_LIMIT_TOO_LOW` | With `writeAllRowsToDataset`, the estimated charge is above the run's maximum cost. |
| `UNSUPPORTED_STRUCTURE` | Ragged-array discrete sampling geometry, or a NetCDF4 variable that uses a parent group's dimension while its own group defines one of the same name. |
| `TIMEOUT` | The conversion did not finish within the run time. |

## Pricing

Pay per event. Failed runs charge nothing: events are charged only after the run succeeds.

| Event | When charged | Price |
|---|---|---|
| `file-inspected` | once per successful inspect | $0.002 |
| `file-converted` | once per successful convert, after the file is saved | $0.003 |
| `rows-converted` | per 1,000 rows written to the result file (rounded up) | $0.0005 |
| `stats-computed` | once per convert with `includeStats` on | $0.002 |
| `dataset-rows-written` | per 1,000 rows written to the dataset with `writeAllRowsToDataset` on (rounded up) | $0.015 |

Examples: inspecting a file costs $0.002. Converting 64,800 rows to CSV costs $0.0355. Converting about 1 million rows
costs about $0.52, in any output format. Scale and Business plans get 10% and 20% off.

## Use from AI agents (MCP)

The Actor runs through the [Apify MCP server](https://mcp.apify.com). An agent should call it twice: first `mode: inspect`, then `mode: convert` with the returned `suggestedConvertInput`, narrowed as needed. Error records carry a `fix` field that states what to change.

Example prompt: "What variables are in https://www.ncei.noaa.gov/data/sea-surface-temperature-optimum-interpolation/v2.1/access/avhrr/202401/oisst-avhrr-v02r01.20240101.nc, and give me SST for 40–45°N, 10–20°W as CSV."

1. `{"mode": "inspect", "fileUrl": "https://www.ncei.noaa.gov/data/sea-surface-temperature-optimum-interpolation/v2.1/access/avhrr/202401/oisst-avhrr-v02r01.20240101.nc"}` returns `dataVariables`, `coordinates` and `suggestedConvertInput`.
2. `{"mode": "convert", "fileUrl": "https://www.ncei.noaa.gov/data/sea-surface-temperature-optimum-interpolation/v2.1/access/avhrr/202401/oisst-avhrr-v02r01.20240101.nc", "variables": ["sst"], "bbox": [-20, 40, -10, 45]}` saves the full CSV as a file, writes the first 100 rows and a `result-file` record with the file URL to the dataset, and puts the file URL in the `OUTPUT` record.

## Related

Need values at specific lat/lon points over time instead of a bounding box? Use
[Gridded Point Extractor](https://apify.com/rhincodontypus/gridded-point-extractor): up to 500 points × 1,000 times
per run from ERDDAP, OPeNDAP or NetCDF, with the grid cell used, its distance and fill flags per row.

## FAQ

**How do I convert NetCDF to CSV?** Run inspect, then convert with `outputFormat: csv`. Each row has time, latitude, longitude and vertical coordinates followed by the values.

**Can it read a subset from OPeNDAP without downloading the whole dataset?** Yes. Give the OPeNDAP URL and a `bbox`, `timeRange` or `verticalRange`; only those slices are requested from the server.

**Does it handle 0..360 longitudes and descending latitudes?** Yes. Give the bbox in -180..180; output longitudes are -180..180.

**Does it support noleap and 360_day calendars?** Yes, through cftime.

**Can it read NetCDF4 groups?** Yes. Inspect lists the groups; name variables as `/group/variable`.

**Does it read GRIB2 or HDF5?** NetCDF4 files, which are HDF5-based, are supported. Generic HDF5 files that are not NetCDF4, and GRIB2, are not supported yet.
