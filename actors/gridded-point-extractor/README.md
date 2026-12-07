# Gridded Point Extractor: lat lon time series, NetCDF & ERDDAP

Give a gridded dataset, a variable, a list of lat/lon points and a set of dates. Get back one row per point per time
with the value, its units, the grid cell actually used, how far that cell is from your point, and a flag that tells
you whether the value is real, a fill value or outside the grid.

Works with **ERDDAP griddap** datasets, **OPeNDAP** endpoints (THREDDS dodsC, Hyrax) and **direct NetCDF files**
(NetCDF3 and NetCDF4). ERDDAP and OPeNDAP sources are subset on the server, so only the cells around your points
are transferred, never the whole grid.

**Works on any ERDDAP griddap, OPeNDAP or NetCDF URL. Reports the grid cell actually used and its distance from the
requested point.**

## What it does

- **Nearest grid cell by default; bilinear interpolation as an option.** Every row says which method was used.
- **Any longitude convention.** Points can be given as -180–180 or 0–360, on grids of either convention. Global grids
  wrap across the antimeridian and the 0°/360° seam.
- **Ascending or descending latitude axes.**
- **CF time decoding**, including `360_day`, `noleap` and other non-standard calendars.
- **Packed data unpacked** (`scale_factor`, `add_offset`). `_FillValue`, `missing_value` and `valid_range` are applied:
  missing values are returned as `null` with a flag, never as the raw fill number.
- **Out-of-grid points and out-of-range times** come back as rows flagged `OUT_OF_BOUNDS`, not as errors.
- **Depth or level** for 4D data (ocean models): give `depth` per point in the dataset's vertical units; the nearest
  level is used.
- **JSON dataset rows by default; CSV file optional.**

## Input

| Field | Required | Description |
|---|---|---|
| `sourceUrl` | yes | ERDDAP griddap dataset URL, OPeNDAP URL or direct NetCDF URL |
| `variable` | yes | Variable name, for example `sst` |
| `points` | yes | Up to 500 points: `{"id": "a", "lat": 36.6, "lon": -122.1, "depth": 10}` (`id` and `depth` optional) |
| `timestamps` | one of | Up to 1,000 ISO 8601 times. A date matches the time step on that date; a date-time matches the nearest step |
| `timeRange` | one of | `[start, end]`, inclusive; every time step in the range, up to 1,000 |
| `method` | no | `nearest` (default) or `bilinear` |
| `outputFormat` | no | `json` (default) or `csv` |

Over-limit input (more than 500 points, more than 1,000 timestamps, or a `timeRange` with more than 1,000 steps)
fails at once with a `LIMIT_EXCEEDED` error and nothing is charged.

## Output

One dataset row per point per time:

```json
{
  "pointId": "monterey-bay",
  "requestedLatitude": 36.6,
  "requestedLongitude": -122.1,
  "requestedDepth": null,
  "gridLatitude": 36.625,
  "gridLongitude": -122.125,
  "gridDepth": 0.0,
  "distanceKm": 3.555,
  "requestedTime": "2024-01-15",
  "time": "2024-01-15T12:00:00Z",
  "variable": "sst",
  "value": 13.37,
  "units": "degree_C",
  "flag": "OK",
  "method": "nearest",
  "cellsUsed": 1
}
```

| `flag` | Meaning | `value` |
|---|---|---|
| `OK` | Value read from the grid | number |
| `FILL` | Grid cell holds a fill or missing value (for example land in a sea surface temperature grid) | `null` |
| `PARTIAL_FILL` | Bilinear only: some of the 4 cells were missing; the value uses the remaining cells | number |
| `OUT_OF_VALID_RANGE` | Value outside the variable's `valid_range` / `valid_min` / `valid_max` | `null` |
| `OUT_OF_BOUNDS` | Point outside the grid, depth not on the levels, time outside the time axis, or no time step on the requested date (gaps in daily data are not filled from a neighbouring day) | `null` |

`gridLatitude`/`gridLongitude` is the cell used (for bilinear, the nearest of the 4 cells), in the longitude
convention you used for the point. `distanceKm` is the great-circle distance to that cell's centre.

The run summary (grid layout, longitude convention, calendar, counts per flag, values fetched, billable values) is
in the key-value store record `OUTPUT`. With `outputFormat: "csv"` the rows are in `output.csv` and the dataset holds
one row with its URL.

## Example: NOAA OISST sea surface temperature

Ready to run as a task: [Sea surface temperature time series at lat lon (NOAA OISST)](https://apify.com/rhincodontypus/gridded-point-extractor/tasks/sea-surface-temperature-time-series-oisst).

```json
{
  "sourceUrl": "https://coastwatch.pfeg.noaa.gov/erddap/griddap/ncdcOisst21Agg_LonPM180",
  "variable": "sst",
  "points": [
    {"id": "monterey-bay", "lat": 36.6, "lon": -122.1},
    {"id": "hawaii", "lat": 21.3, "lon": -157.9},
    {"id": "gulf-stream", "lat": 38.0, "lon": -70.0}
  ],
  "timeRange": ["2024-01-01", "2024-01-31"]
}
```

This returns 93 rows (3 points × 31 days) from NOAA's daily 0.25° Optimum Interpolation SST v2.1.

## Use from an AI agent (MCP)

Add the Apify MCP server with this Actor, for example in Claude Desktop or Cursor:

```json
{
  "mcpServers": {
    "gridded-point-extractor": {
      "url": "https://mcp.apify.com/?tools=rhincodontypus/gridded-point-extractor",
      "headers": {"Authorization": "Bearer YOUR_APIFY_TOKEN"}
    }
  }
}
```

Then ask: *"What was the daily sea surface temperature off Monterey Bay (36.6, -122.1) in January 2024? Use
https://coastwatch.pfeg.noaa.gov/erddap/griddap/ncdcOisst21Agg_LonPM180, variable sst."* The agent calls the Actor
with the input above and gets one row per day.

Or call it directly:

```bash
curl -X POST "https://api.apify.com/v2/acts/rhincodontypus~gridded-point-extractor/run-sync-get-dataset-items?token=YOUR_APIFY_TOKEN" \
  -H "Content-Type: application/json" \
  -d '{"sourceUrl": "https://coastwatch.pfeg.noaa.gov/erddap/griddap/ncdcOisst21Agg_LonPM180", "variable": "sst", "points": [{"id": "monterey-bay", "lat": 36.6, "lon": -122.1}], "timestamps": ["2024-01-15"]}'
```

## How the data is fetched

| Source | How |
|---|---|
| ERDDAP griddap | Metadata once, then index-constrained `.nc` requests covering only the cells around your points |
| OPeNDAP | DAP2 slicing on the server; only the requested hyperslabs are transferred |
| Direct NetCDF file | Downloaded once (maximum 2 GB) and read locally, because a plain file server cannot subset. A THREDDS `fileServer` link is read through the same server's OPeNDAP endpoint when it has one |

Points close together share one request. Times are fetched in runs; widely spaced dates are fetched separately
instead of as one long block.

## Pricing

Pay per event, no start fee, failed runs charge nothing:

- `points-extracted`: $0.001 per 10 point-time values (rounded up). `OUT_OF_BOUNDS` rows are not charged.
- `run-completed`: $0.003 per successful run.

A 1-point, 1-date run costs $0.004. 500 points × 30 dates (15,000 values) costs $1.503.

Apify Scale plans get 10% off and Business plans 20% off both events.

## Limits (v1)

- 500 points and 1,000 time steps per run.
- 1D latitude and longitude axes (regular or rectilinear grids). Curvilinear grids with 2D lat/lon (many regional
  ocean models in native coordinates) are not supported yet and return `NOT_GRIDDED`.
- One variable per run.
- Bilinear interpolation is in latitude and longitude only; depth and time use the nearest level and step.

## Errors

Errors are returned as `{"error": "...", "message": "...", "fix": "..."}` in the dataset and in `OUTPUT`, for example
`LIMIT_EXCEEDED`, `VARIABLE_NOT_FOUND` (with the variables the dataset has), `NOT_GRIDDED`, `FETCH_FAILED`,
`OPENDAP_FAILED`, `NOT_NETCDF`.

## Related

Need to see what is in a NetCDF file first, or convert a whole subset (bounding box, time, depth) to CSV, Parquet or
JSON? Use [NetCDF Inspector & Converter](https://apify.com/rhincodontypus/netcdf-inspector-converter).

Built by Strata Vitae Labs.
