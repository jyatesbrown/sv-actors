# Cost table and pricing (configured on Apify 2026-12-03)

## Measured platform cost

All runs: 1,024 MB memory, source NOAA OISST v2.1 on ERDDAP
(`https://coastwatch.pfeg.noaa.gov/erddap/griddap/ncdcOisst21Agg_LonPM180`, variable `sst`), JSON output, nearest
neighbour. 1-point run: build 0.1.1. 500 × 30 runs: build 0.1.3. Run IDs and full usage in `cost_runs.json`.

| Case | Input | Rows | Subset requests | Values fetched | Run time | Peak memory | Platform cost |
|---|---|---|---|---|---|---|---|
| 1 point | Monterey Bay, 1 date | 1 | 1 | 1 | 11.1 s | 118 MB | $0.00068 |
| 500 × 30 consecutive | 500 random ocean/land points (60° S–60° N), 30 consecutive days | 15,000 | 175 | 4.3 M | 134 s | 179 MB | $0.00510 |
| 500 × 30 spread | same 500 points, the 15th of 30 consecutive months | 15,000 | 1,680 | 13.3 M | 311 s | 288 MB | $0.01518 |

Both 500 × 30 runs returned 11,370 `OK` and 3,630 `FILL` rows (land cells). Cost is mostly compute time spent
waiting on ERDDAP; spread-out dates cost about 3 times more than consecutive dates because each date is a separate
request per tile.

## Margin (prices as requested)

Prices: `points-extracted` $0.001 per 10 point-time values (rounded up, `OUT_OF_BOUNDS` rows not counted),
`run-completed` $0.003 per successful run, no start fee. Net = 0.8 × revenue − platform cost.

| Case | Billable values | Revenue | After 20% commission | Platform cost | Net margin | Margin % of revenue |
|---|---|---|---|---|---|---|
| 1 point × 1 date | 1 | $0.004 | $0.0032 | $0.00068 | **+$0.00252** | 63% |
| 500 × 30 consecutive | 15,000 | $1.503 | $1.2024 | $0.00510 | **+$1.1973** | 80% |
| 500 × 30 spread | 15,000 | $1.503 | $1.2024 | $0.01518 | **+$1.1872** | 79% |

**Neither case loses money.**

### Store discounts (enabled 2026-12-07)

| Apify plan | `points-extracted` | `run-completed` |
|---|---|---|
| Free, Starter (Bronze) | $0.001 | $0.003 |
| Scale (Silver) | $0.0009 | $0.0027 |
| Business and higher (Gold) | $0.0008 | $0.0024 |

At the deepest (Gold) discount:

| Case | Revenue | After 20% commission | Platform cost | Net margin |
|---|---|---|---|---|
| 1 point × 1 date | $0.0032 | $0.00256 | $0.00068 | **+$0.00188** |
| 500 × 30 consecutive | $1.2024 | $0.96192 | $0.00510 | **+$0.9568** |
| 500 × 30 spread | $1.2024 | $0.96192 | $0.01518 | **+$0.9467** |

No case loses money at any discount level.

Other cases worth knowing:

- Failed runs earn nothing; measured failed runs cost $0.0006–0.0027 each (ERDDAP timeouts/503s before retries were
  added; run IDs in the build-0.1.1/0.1.2 history). Busy-server errors are now retried 3 times.
- A run where every row is `OUT_OF_BOUNDS` earns only $0.003 against about $0.0007 of cost: still positive.
- Not measured: 1,000 time steps × 500 points (500,000 rows; push and dataset-write cost grows with rows), direct
  NetCDF downloads near 2 GB, slower OPeNDAP servers. The per-value event keeps revenue proportional to rows.

## Commission formula (verified 2026-12-02, see ../netcdf-inspector-converter/pricing.md)

> "Your profit is calculated from the following formula: `profit = (0.8 * revenue) - platform costs`"
> (https://docs.apify.com/platform/actors/publishing/monetize/pay-per-event)

Only paid-plan users count toward profit; free-plan usage is covered by Apify.

## Events in code

`src/config.py`: `points-extracted` (units of 10 values, `sv_core.billing.units`) and `run-completed` (1 per run).
Both are collected during the run and charged by `sv_core.runtime.run_actor` only after output is saved; on any error
they are discarded. Both events were set on the Apify Actor on 2026-12-03 after approval, with no start event. The Actor's default run
memory is 1,024 MB, the memory these costs were measured at.
