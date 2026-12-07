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
- **Enable Store discounts**: Jonathan chose Free/Bronze at list price, Silver -10%, Gold -20%; awaiting his OK on the per-tier numbers before applying.
- **Grow your user base**: skipped for now; revisit after the 2026-12-17 discovery recheck.
