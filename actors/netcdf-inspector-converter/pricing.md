# Cost table and pricing proposal (proposal only; no pricing is configured)

## Measured platform cost

All runs: 1,024 MB memory, build 0.1.3–0.1.5, run IDs in `cost_runs.json`. Usage is the platform cost charged to the
Actor owner under pay-per-event.

| Case | Input | Rows | Run time | Peak memory | Platform cost |
|---|---|---|---|---|---|
| Small: inspect | OISST daily file, 1.5 MB | – | 8.7 s | 115 MB | $0.00054 |
| Medium: convert | OISST, 4 variables, wide, stride 4, CSV | 64,800 | 10.0 s | 147 MB | $0.00126 |
| Large: convert | OISST `sst`, long, CSV | 1,036,800 | 11.4 s | 262 MB | $0.01239 |
| Large: convert | OISST `sst`, long, Parquet | 1,036,800 | 13.3 s | 206 MB | $0.00098 |
| Extra large: convert | OISST all variables, long, CSV | 4,147,200 | 12.6 s | 585 MB | $0.04587 |
| OPeNDAP: convert | HYCOM, 1° box, 1 time, 0–50 m, stats | 5,070 | 12.4 s | 141 MB | $0.00083 |
| Error: `OUTPUT_TOO_LARGE` | OISST over `maxRows` | 0 | 9.7 s | 109 MB | $0.00059 |

Findings:

- Compute is small (about $0.0005–0.0008 per run). Cost grows with output size: large CSV results are billed as
  external data transfer (about $0.011 per 1 M CSV rows here) even though the upload goes to the internal API
  address. Parquet output of the same 1 M rows cost 13 times less.
- Not measured: a 2 GB input download (ingress for the 1.5 MB file was below $0.00001), and timeouts near 15 minutes.

## Proposed pay-per-event prices

| Event | When charged | Proposed price |
|---|---|---|
| `file-inspected` | once per successful inspect | $0.005 |
| `rows-converted` | per 1,000 rows written, after the file is saved | $0.0005 |
| `stats-computed` | once per convert with `includeStats` | $0.002 |

Failed runs charge nothing.

Margin per run after Apify's 20% commission (revenue × 0.8 − platform cost):

| Case | Revenue | Net to owner |
|---|---|---|
| Inspect | $0.005 | $0.0035 |
| 64,800 rows | $0.0325 | $0.0247 |
| 1.04 M rows, CSV | $0.519 | $0.403 |
| 4.15 M rows, CSV | $2.074 | $1.613 |
| HYCOM 5,070 rows + stats | $0.005 | $0.0032 |
| Failed run | $0 | −$0.0006 |

Rationale: `file-inspected` matches the closest competitor (jumblemog/grib-netcdf-reader, $0.005 per file read). The
row price keeps the worst case (5 M rows CSV, about $0.06 cost) profitable by a wide margin, and a typical inspect +
small convert costs the user about $0.01. Open questions: whether to charge failed runs a start fee to cover their
~$0.0006 cost, and whether the row price should be lower for Parquet.
