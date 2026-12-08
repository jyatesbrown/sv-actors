# v1 report: NetCDF Inspector & Converter

Private Actor: https://console.apify.com/actors/68y6NryuovYYiJihL (build 0.1.16). Not published. Pay-per-event pricing configured 2026-12-02 (four custom events, no `apify-actor-start` or `apify-default-dataset-item`); icon set. Failed/timed-out runs alert by email (Apify monitoring alert).

## Tests

- `core`: 31 passed.
- Actor: 76 passed, 0 failed, 0 skipped (`pytest -rA tests`), including the live HYCOM OPeNDAP test and a live ERDDAP griddap test (`erdMH1chla8day`) checked value by value against ERDDAP's own CSV subset.
- `ruff check` and `ruff format --check`: clean.

## Fixtures

| Fixture | Covers | Status |
|---|---|---|
| oisst | CF gridded SST, packed int16, 0..360 lon | pass (inspect, convert, antimeridian, stride, CSV/JSON/Parquet, oversized request) |
| ncep_slp | 0..360 lon, descending lat, NetCDF3 64-bit | pass |
| hycom | 4D ocean model over OPeNDAP, packed | pass (live; skips if the server is unreachable) |
| a1b_360day, ref_360day | 360_day calendar | pass |
| groups | NetCDF4 nested groups | pass |
| argo | Argo profiles (DSG trajectoryProfile) | pass (raw, `*_ADJUSTED` and `*_QC` kept; QC in `qc` column / `*_QC` columns) |
| netcdf3_classic | NETCDF3_CLASSIC generated with netCDF4-python (`scripts/make_netcdf3_classic.py`) | pass (inspect, convert, gzip) |
| gold_noncf, crm032, bad_units | messy non-CF files | pass (CF hints reported, default fill masked) |
| truncated, html | non-NetCDF input | pass (`NOT_NETCDF`) |
| bad_url | 404 | pass (`HTTP_ERROR`) |
| ragged contiguous array | `UNSUPPORTED_STRUCTURE` | pass (synthetic in test) |

Not available, excluded rather than marked passed: `small_FC_167_mon_19601101.nc`, `Cloud_Top_Height.nc`,
`ref_nctest_classic.nc` (source URLs no longer served the files).

## Costs and pricing

See `pricing.md` (measured cost table, proposed events and prices, margins). Raw run data: `cost_runs.json`.

## Discovery

`discovery_baseline.md` (blind search baseline), `discovery/listing.md` (title, descriptions, SEO, tags, site-link
block, agent example), `discovery/server.json` (MCP Registry draft), `README.md`.

## Limits and rationale

| Limit | Value | Reason |
|---|---|---|
| Input file size | 2 GB | Fits the run disk and download time inside the timeout. |
| Output rows | 1,000,000 default, 5,000,000 max | 4.1 M rows CSV used 585 MB of 1,024 MB; 5 M leaves headroom. |
| Rows inline in dataset | 10,000 | Larger results go to one file; dataset writes stay cheap. |
| Read block | 2,000,000 elements | Bounded memory per block. |
| Auxiliary coordinates | 50,000,000 elements | Caps memory for 2D lat/lon and profile coordinates. |
| Run timeout | 900 s, 45 s margin | Leaves time to write a structured error before the platform stops the run. |

## Quality score (Console)

Console computes the Actor quality score only for published Actors: the Actor-quality page lists the four public
Actors and not this one. The pre-publish checks Console does show, as of build 0.1.9:

| Item | Status |
|---|---|
| Title, description (220/300), README, input schema with working prefill | done |
| Dataset schema, key-value store schema (`OUTPUT`, `output.*`), output schema | done (Console shows a generic "Consider adding these schemas" hint on published Actors that have them too) |
| Custom SEO title and description | set (private until publish) |
| Limited permissions | set |
| Icon | set (Jonathan's image) |
| Categories | Apify assigns them after publication |
| Monetization | not set, by instruction |

The prefill input (inspect the NOAA OISST 2024-01-01 file) succeeded in the cost run. Apify's automated tests use it.

## Health check

Weekly private Schedule `netcdf-inspector-weekly-health` (ID ALVeHJcZTYTECG0Q3), Mondays 06:00 UTC. It converts the
OISST fixture stored in the private key-value store `netcdf-inspector-health` and compares with the stored golden
result, retrying once. Verified run: x065XSun0dojMvYlG (passed). Runs started by this Schedule should be excluded
from demand metrics (filter on run origin SCHEDULER and this input).

Opening a GitHub issue on a second failure needs a `GITHUB_TOKEN` environment variable on the Actor; none is set,
so a failure currently only fails the run (Apify can email on failed runs).

## Test runs to exclude from demand metrics

All runs listed in `cost_runs.json`, plus golden/health-check runs HoBKNeYzaiEhggDUh, 9oLGQGlCvAeXzrs66,
2slA0w7v6Qh2xDzoe, K1n4c4KTeQrIPQBFV, x065XSun0dojMvYlG. All were started from the owner account.

## Decisions not covered by the specification

- A NetCDF4 variable that uses a parent group's dimension while its own group defines one with the same name is read by netCDF4-python/xarray with the child's length and coordinates (wrong values). Such files are now detected at open (HDF5 dimension-scale references) and fail with `UNSUPPORTED_STRUCTURE`, charging nothing.

1. Large CSV outputs cost more than expected: platform bills them as external data transfer (about $0.011 per 1 M
   rows) even when uploaded via the internal API address. Kept CSV as the default as specified.
2. Ragged DSG arrays return `UNSUPPORTED_STRUCTURE`; multidimensional DSG (Argo) is converted.
3. `file` upload input accepts an Apify key-value-store record or URL string.
4. Health-check fixture and golden are read through signed key-value-store URLs, because the Actor's
   limited-permission run token cannot open the owner's named store.
5. Coordinate values stored at the NetCDF default fill (9.97e36) are treated as missing.

6. gzip applies to CSV, JSON and NDJSON. With Parquet it is ignored and a note is added to the summary, rather
   than failing the run.
7. Quality flags: a variable is treated as the flag of another when it is a CF `ancillary_variables` entry with
   `flag_values`/`flag_meanings`, or is named `<name>_QC`; Argo `POSITION_QC` is attached to latitude/longitude.
   In wide layout the flags of the selected variables are added as columns automatically.
8. Variables with the same dimensions but different coordinates are converted as separate parts (long layout) or
   rejected with `INCOMPATIBLE_DIMENSIONS` (wide layout).

9. The health-check golden record gained `"gzip": false` (new summary field); the first run on the new build failed
   on that field alone (run vxRthrpdDOb9YsaR1), the rerun passed (run I5fbp36g2hVil2A5e).
10. Failure alerts: Apify monitoring alert "Run failed or timed out" on this Actor, email to jyatesbrown@gmail.com
    plus Console notification. Aborted runs are not alerted.
11. Store categories cannot be chosen before publishing: Console says they are auto-assigned after publication. Target
    Developer tools and AI; if Apify assigns others, use its category feedback link.

## Test runs this round (exclude from demand metrics)

Qejn575TfpKSuo086 (10-row convert), BKZkBRqnJB9FmjtG8 (gzip run rejected by `maxRows`), mBBijdZtxD8Yl4E1e (1 M-row gzip
CSV), vxRthrpdDOb9YsaR1, I5fbp36g2hVil2A5e, PRiN81GuJt1VAjZ5N, A54YMhrSFHUaPxSDv and kugM8V6K2tbJDtbbG (health check), ifgPouROqh2gR7Wkl and 4uHeJKbXIsW8GaYF2 (pricing check: success charged `file-converted` 1 and `rows-converted` 1; `URL_NOT_ALLOWED` failure charged nothing). Build 0.1.16: k2yuKMAcCI6heWUkx (ERDDAP griddap convert, 25 rows) and vi3Kq7WqnfH2mcMaV (health check, passed); 2026-12-04 TTKcbuEKNT9otWZf6 (prefilled input only, to check the quality-score reliability flag; succeeded in 9.4 s). Earlier runs are listed in `cost_runs.json`.

## Open questions

1. Synthetic events: removed (your decision); failed runs cost the customer nothing and we absorb their platform cost. Fail-fast URL validation and HEAD/DDS size checks stay before any download.
2. GitHub token for health-check issues: not now (your decision); failures alert by Apify monitoring email.
3. Icon: set.
4. Google autocomplete / People Also Ask terms were not collected.

## v2 items

- GRIB2 adapter (`cfgrib`/`eccodes`); generic HDF5 adapter.
- Ragged DSG (contiguous and indexed) conversion.
- Zarr and NetCDF output; GeoTIFF for 2D grids.
- Polygon selection, nearest-point extraction for a list of stations.

## Store quality score (2026-12-04)

68/100 ("better than 15% of Actors"); input schema better than 99%. Flags:
- **Improve Actor reliability** (low success rate or prefilled input fails): the prefilled input succeeds (run TTKcbuEKNT9otWZf6). The success rate is 22/29 runs, and all 7 failures were ours on 2026-12-02: 4 deliberate error-path tests (`OUTPUT_TOO_LARGE` x3, `URL_NOT_ALLOWED`), 1 health-check golden mismatch fixed in 0.1.12, and 2 key-value-store permission errors on builds 0.1.5-0.1.6, fixed before 0.1.7. No code fix; the rate rises with real runs. Extra runs to raise it are not made (usage rule).
- **Publish a task**: done 2026-12-06 on Jonathan's approval. Public task `rhincodontypus/netcdf-to-csv-noaa-oisst` "NetCDF to CSV: NOAA sea surface temperature (OISST)" (ID 33f6JnGKcsZXneNWn): OISST 2024-01-01 `sst`, bbox [-20, 40, -10, 45], CSV. Check run 2XnLtjqvdyyJ9a6FK succeeded in 10.8 s. Shown at https://apify.com/rhincodontypus/netcdf-inspector-converter/examples/netcdf-to-csv-noaa-oisst.
- **Enable Store discounts**: applied 2026-12-07 on Jonathan's "apply discounts" (Console pricing dialog; confirmed via `GET /v2/acts/68y6NryuovYYiJihL`, pricing record started 2026-12-07T01:44:53Z). Base prices unchanged by the discount change. `file-inspected` was lowered afterwards (below).

  | Event | Free / Bronze | Silver (-10%) | Gold (-20%) |
  |---|---|---|---|
  | file-converted | $0.003 | $0.0027 | $0.0024 |
  | file-inspected | $0.002 (was $0.005) | $0.0018 (was $0.0045) | $0.0016 (was $0.004) |
  | rows-converted (per 1,000) | $0.0005 | $0.00045 | $0.0004 |
  | stats-computed | $0.002 | $0.0018 | $0.0016 |

  Not covered by the instruction: Apify also stores Platinum and Diamond tiers; it set them to the Gold price.
- **Grow your user base**: skipped for now; revisit after the 2026-12-17 discovery recheck.

## Inspect vs convert cost (2026-12-07)

Question: `file-inspected` ($0.005) costs more than `file-converted` ($0.003), and inspect is usually a new user's first run. Does inspect do more work? No new runs were made; all figures come from existing runs on the same OISST file (`oisst-avhrr-v02r01.20240101.nc`, 1.5 MB, NetCDF4), 1,024 MB memory.

| Run | Mode | Rows | Duration | Compute units | Peak memory | Downloaded | Platform cost | of which dataset writes |
|---|---|---|---|---|---|---|---|---|
| TTKcbuEKNT9otWZf6 (0.1.16) | inspect | - | 9.4 s | 0.00261 | 107 MB | 26 KB | $0.00073 | $0.000005 |
| hXwdBNAg0Sa4kxgYg (0.1.3) | inspect | - | 8.7 s | 0.00243 | 115 MB | 0.7 MB | $0.00054 | $0 |
| Qejn575TfpKSuo086 | convert | 10 | 10.2 s | 0.00283 | 105 MB | | $0.00077 | $0.00005 |
| 2XnLtjqvdyyJ9a6FK (0.1.16, public task) | convert | 800 | 10.8 s | 0.00299 | 121 MB | 1.6 MB | $0.00486 | $0.004 |
| 6AG9sHIjUbkg4aFt6 | convert | 64,800 | 10.0 s | 0.00277 | 147 MB | | $0.00126 | $0 |

Findings:
- Inspect does less work than convert. It reads the file's metadata and the coordinate arrays (time, zlev, lat, lon) to report ranges; it never reads a data variable, writes no result file, and stores one dataset item. Convert reads the same metadata plus the selected data, subsets it, writes and uploads the result file, and stores the rows. On build 0.1.16 inspect fetched 26 KB, convert 1.6 MB.
- Both runs are dominated by a fixed cost: about 9 s of container start and Python imports, about $0.0005-0.0006 of compute. That is why compute differs by only 13% (0.00261 vs 0.00299 CU) and duration by 1.4 s.
- The large difference in platform cost is dataset writes, not compute. Apify charges $0.005 per 1,000 dataset writes on this account's Free plan (https://apify.com/pricing: "Dataset ... 1,000 writes $0.005 $0.005 $0.0045 $0.004" for Free, Starter, Scale, Business); convert pushes every row to the dataset when the result has at most 10,000 rows (`small_result_rows`). The 800-row task run paid $0.004 for that, 82% of its cost.
- The current $0.005 came from matching jumblemog/grib-netcdf-reader's $0.005 per file read, not from measured cost.

Inspect prices: proposed, approved by Jonathan and applied 2026-12-07 (pricing record started 2026-12-07T04:30:17Z, confirmed via `GET /v2/acts/68y6NryuovYYiJihL`):

| Tier | Before | Now | Owner net per inspect at $0.00073 cost (0.8 x price - cost) |
|---|---|---|---|
| Free | $0.005 | $0.002 | $0.00087 |
| Bronze | $0.005 | $0.002 | $0.00087 |
| Silver (-10%) | $0.0045 | $0.0018 | $0.00071 |
| Gold (-20%) | $0.004 | $0.0016 | $0.00055 |

Reasoning: $0.002 keeps every tier profitable at the measured inspect cost and makes the first event cheaper than a conversion. An inspect plus a small convert falls from $0.0085 to $0.0055 for a Free user. $0.001 would lose money at Gold ($0.0008 x 0.8 = $0.00064 < $0.00073).

Related finding (no change made; proposal in the next section): converts that put rows in the dataset lose money above about 400 rows. With dataset writes at $0.000005 per row, an 800-row convert nets -$0.0021 (revenue $0.0035), 5,000 rows about -$0.022, and 10,000 rows about -$0.044. Above 10,000 rows only one summary item is stored, so those converts are profitable. Options for Jonathan: lower `small_result_rows` (code change; agents then read small results from `fileUrl`), or raise the row price for dataset-stored rows.

## Convert loss and dataset preview proposal (2026-12-07; decisions and build below)

### Why the loss stops at 10,000 rows

Every row pushed to the dataset is one dataset write at $0.000005. Convert pushes all rows to the dataset while the result has at most `small_result_rows` = 10,000 rows (`src/config.py`). Once the writer passes 10,000 rows, `_emit` (`src/convert_mode.py`) drops the buffer and `main.py` pushes a single `result-file` item instead. Dataset-write cost therefore rises to $0.05 at exactly 10,000 rows, then falls to $0.000005 at 10,001 rows. The row price never covered the write: per 1,000 rows pushed we keep 0.8 x $0.0005 = $0.0004 and pay $0.005, so we lose $0.0046 per 1,000 rows. The run-level break-even is about 390 rows: 0.8 x $0.0035 = $0.0028 covers the fixed ~$0.00085 plus 390 x $0.000005.

### Proposed setup

- **Default:** write only the first 100 rows to the dataset as a preview. The full result file stays in the key-value store (`output.<format>`, as now). `OUTPUT` and the output schema give `fileUrl`, `rowCount` and `rowsInDataset`. `small_result_rows` changes from 10,000 to 100 (`datasetRowsInline` in the inspect report follows). The preview rows are not charged separately.
- **Option `writeAllRowsToDataset`:** writes every row to the dataset and charges a new event `dataset-rows-written` per 1,000 rows (rounded up), in addition to `rows-converted`. Rows are pushed in batches as each block is converted, rather than held in memory. `maxRows` (default 1,000,000, hard limit 5,000,000) still applies. Before extraction, if the estimated charge exceeds the user's maximum charge per run, the run fails with a structured error and charges nothing.
- `rows-converted`, `file-converted`, `stats-computed` and `file-inspected` are unchanged.

### Price for `dataset-rows-written` (3x the dataset write cost, same tier discounts)

The cost is $0.005 per 1,000 dataset writes. Price = 3 x cost.

| Tier | Price per 1,000 rows | Our net per 1,000 rows (0.8 x price - $0.005) | Multiple of break-even price ($0.00625) |
|---|---|---|---|
| Free | $0.015 | $0.0070 | 2.4x |
| Bronze | $0.015 | $0.0070 | 2.4x |
| Silver (-10%) | $0.0135 | $0.0058 | 2.2x |
| Gold (-20%) | $0.012 | $0.0046 | 1.9x |

Break-even price per 1,000 rows = $0.005 / 0.8 = $0.00625. If "3x margin" should mean 3x the cost after Apify's 20% (net = 3 x cost), the price would be 4 x $0.005 / 0.8 = $0.025 (Silver $0.0225, Gold $0.02).

### Run-level net to us, Free tier

Cost model from the measured runs: fixed about $0.00085 (compute plus key-value-store writes), plus $0.000005 per dataset row, plus result-file transfer (about $0.011 per 1 M CSV rows).

| Rows | Today | Proposed default (100-row preview) | With `writeAllRowsToDataset` |
|---|---|---|---|
| 10 | +$0.0019 | +$0.0019 | +$0.0139 |
| 800 | -$0.0021 (measured, run 2XnLtjqvdyyJ9a6FK) | +$0.0015 | +$0.0100 |
| 5,000 | -$0.022 | +$0.0030 | +$0.038 |
| 10,000 | -$0.045 | +$0.0049 | +$0.075 |
| 100,000 | +$0.040 | +$0.040 | +$0.74 |

For a Gold user with 10,000 rows and the option on, revenue is $0.1264 and we net +$0.050.

### Input schema change

```json
"writeAllRowsToDataset": {
    "title": "Write all rows to dataset",
    "type": "boolean",
    "description": "Write every row to the run's dataset, not just the first 100 (preview). Charged per 1,000 rows written (dataset-rows-written), in addition to rows-converted. Off by default: the full result is always saved as a file, with its URL in OUTPUT (fileUrl).",
    "default": false
}
```

New charge event: `dataset-rows-written`, titled "1,000 rows written to dataset", with the description "Per 1,000 rows written to the dataset with writeAllRowsToDataset on (rounded up), charged once the run succeeds."

### Also changes on applying

- README: output section, limits table ("Rows in the dataset: 100"), agent example.
- Health-check golden output: `rowsInDataset` field.
- Public task (800 rows): its dataset would show the 100-row preview.

### Decisions not covered by the instruction

1. **Meaning of "3x margin":** price = 3x cost ($0.015, above) or our net = 3x cost after commission ($0.025).
2. **Rows charged under `dataset-rows-written`:** all rows written, including the first 100 (proposed: counts then match the dataset), or only rows beyond the preview.
3. **What the dataset holds when only a preview is written:** the 100 rows only (proposed: keeps the dataset a uniform table for CSV export), or the 100 rows plus a final `result-file` item with `fileUrl` (easier for agents that read only the dataset, but it mixes two record shapes).
4. **Push throughput:** not measured for large `writeAllRowsToDataset` runs (for example 1 M rows). One test run is needed before release.


## Dataset preview and write-all: decisions, build and 100k test (2026-12-07; released 2026-12-08)

Jonathan's decisions on the four open points above: price = 3x cost ($0.015 / $0.015 / $0.0135 / $0.012); `dataset-rows-written` charges all rows written, including the first 100; the dataset layout depends on whether agents can see a named `fileUrl` output (below); one 100k-row test instead of 1 M.

### Is an output-schema `fileUrl` visible to agents?

- **API run responses: yes.** `GET /v2/actor-runs/{id}` has an `output` property with the output schema's URLs, signed (checked on run 2XnLtjqvdyyJ9a6FK). Apify's docs: "the Actor run's `GET` endpoint includes them in the output property" (https://docs.apify.com/platform/actors/development/actor-definition/output-schema).
- **Apify MCP server: no.** In apify/apify-mcp-server at 6663b2b (2026-12-04), the `call-actor` / `get-actor-run` result (`src/tools/actors/actor_run_response.ts`) carries storage IDs, key-value-store key names, a `summary` and a `nextStep` that points to `get-dataset-items`. It never includes `run.output`. `fetch-actor-details` returns only the dataset `fields` as `output.outputSchema`.
- **Result:** following the instruction ("If not, add a final dataset item with the file URL"), a default convert writes the first 100 rows, then one `result-file` item with `fileUrl`, `rowCount`, `rowsInDataset`, columns and units.

### What was built (build 0.1.18, tag `beta` only; `latest` is still 0.1.16)

- Default convert: the full result goes to the key-value store as before. The dataset gets the first 100 rows and a final `result-file` item, also when the result has 100 rows or fewer. `OUTPUT` has `rowsInDataset` (a count, previously a boolean) and `datasetPreview` (true when the dataset holds only the first 100 of more rows).
- `writeAllRowsToDataset: true`: rows stream to the dataset in chunks of 10,000 while the file is written (memory stays bounded), with no `result-file` item. Charges `dataset-rows-written` = ceil(rows / 1,000), in addition to `rows-converted`.
- If the run's maximum cost cannot cover the estimate (`file-converted` + stats + both per-1,000 events), the run fails with `CHARGE_LIMIT_TOO_LOW` before extracting and charges nothing.
- Until `dataset-rows-written` has a price, `writeAllRowsToDataset` fails with `INVALID_INPUT` before extracting, so rows are never written unbilled (Devin Review finding).
- Inspect's `limits.datasetRowsInline` (10,000) became `limits.datasetPreviewRows` (100).
- Input schema: the `writeAllRowsToDataset` field exactly as proposed above. README, dataset schema and output schema titles updated to the 100-row preview.

### 100k-row write-all test (run LWTlCr0f3xcYGX1PW, build 0.1.17, 1,024 MB)

Input: OISST 2024-01-01 `sst`, bbox [-100, 0, 0, 62.5], long layout, CSV, `writeAllRowsToDataset: true`.

| | 100,000 rows (measured) | 1,000,000 rows (estimate) |
|---|---:|---:|
| Duration | 13.7 s (about 5 s of convert and dataset push, rest start-up and image pull) | about 60 s (10 x 5 s + start-up) |
| Compute units | 0.0038 | about 0.017 |
| Peak memory | 171 MB | about 200 MB (chunks of 10,000 rows; file on disk) |
| Dataset writes | $0.500 (100,000 items) | $5.00 |
| Platform cost | $0.5013 | about $5.01 |
| Timeouts or errors | none | 900 s timeout not near |
| Charges at Free (after approval) | $0.003 + 100 x $0.0005 + 100 x $0.015 = $1.553 | $15.503 |
| Our net (0.8 x charges - cost) | +$0.741 | about +$7.39 |

All 100,000 rows were in the dataset; `rowsInDataset` = 100,000. `dataset-rows-written` was logged as an unknown event (no price yet), so it charged nothing. The 1 M figures are linear extrapolation from one run. Dataset push rate at 1 M rows was not measured.

### Health check

New goldens `golden-oisst-wide-v2` (32 rows, `rowsInDataset` 32) and `golden-oisst-preview-v2` (640 rows, `rowsInDataset` 100, `datasetPreview` true) are in store 9BHh48ucLOVPu8UXH. Both passed on build 0.1.17 (run HEdpGawhwnn9CBeU6, 9.9 s, $0.0016). The weekly schedule still uses `golden-oisst-wide` against `latest` (0.1.16). It switches to the v2 cases when the new build is tagged `latest`.

### Public task description (to apply on release)

Current text still describes the old behavior. On release it becomes: "Converts one day of NOAA OISST v2.1 daily sea surface temperature (NetCDF, 0.25°) to CSV for a box in the North Atlantic (40–45°N, 10–20°W). The full 800-row CSV is saved as a file; the dataset shows the first 100 rows and a link to the file. Change fileUrl, variables and bbox to convert your own NetCDF file or OPeNDAP dataset."

### Release steps, after the price is approved

1. Add `dataset-rows-written` ("1,000 rows written to dataset") at $0.015 / $0.015 / $0.0135 / $0.012 in Console.
2. Tag the build `latest` (version 0.1's default build tag is `beta` since these pushes; set it back to `latest`).
3. Switch the weekly schedule to the two v2 golden cases.
4. Update the public task description (above).

### Decisions not covered by the instruction

1. **`latest` left unchanged.** Releasing the preview now would ship `writeAllRowsToDataset` before it has a price, so everything is on the `beta` tag. The health check and public task description are prepared but not switched, because both must match the live build.
2. **`result-file` item also for results of 100 rows or fewer,** so every default convert ends with the file link.
3. **`rowsInDataset` changed from boolean to count,** with `datasetPreview` added. This breaks consumers that read `rowsInDataset` as a boolean. None are known; the Actor has no customer runs.
4. **`CHARGE_LIMIT_TOO_LOW` fail-fast** applies only to `writeAllRowsToDataset` runs. The existing `rows-converted` charge was left as is.

### Test runs (exclude from demand metrics)

LWTlCr0f3xcYGX1PW (100k write-all), HEdpGawhwnn9CBeU6 (beta health check with v2 goldens).

### Release (2026-12-08, Jonathan's approval)

1. `dataset-rows-written` added in Console at $0.015 / $0.015 / $0.0135 / $0.012 (Platinum and Diamond at the Gold price, set by Apify). It took effect immediately: there are no paying users. Confirmed with `GET /v2/acts/68y6NryuovYYiJihL`. The other four events are unchanged.
2. Build 0.1.18 tagged `latest`; version 0.1's default build tag set back to `latest`.
3. Weekly schedule ALVeHJcZTYTECG0Q3 now runs the two v2 golden cases. Run 7eIgI4o3aKf4VEmWD on `latest` (0.1.18) passed (10.2 s, $0.0017); exclude it from demand metrics.
4. Public task 33f6JnGKcsZXneNWn description updated to the text above.
