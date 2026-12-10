# Cost table and pricing (proposed, not yet configured on Apify)

## Status

The Actor has not been pushed to Apify yet, so `cost_runs.json` is empty. The numbers below are **local benchmarks**
(same code, same live FEMA and Census services, run from a cloud container) plus an **estimate** of Apify platform
cost from them. Replace them with measured runs before publishing:

1. Push privately: `./scripts/push.sh` from this folder.
2. Run the three inputs in `scripts/cost_cases/` at 256 MB and record run ID, run time, compute units, peak memory
   and `usageTotalUsd` in `cost_runs.json` (same fields as `../gridded-point-extractor/cost_runs.json`).

## Local benchmark (2026-12-10)

| Case | Input | OK rows (billable) | Other rows | Requests | Retries | Wall time | Peak memory |
|---|---|---|---|---|---|---|---|
| 6 mixed | `tests/fixtures` locations: 2 addresses (1 unmatched), 4 points (1 outside US) | 4 | 2 | 26 | 6 | 23.8 s | not measured |
| 100 Florida points | `scripts/cost_cases/100-florida-points.json` (random over a FL bounding box, much of it sea) | 31 | 69 `NO_DIGITAL_MAP` | 173 | 1 | 7.1 s | 72 MB |
| 1,000 US points | `scripts/cost_cases/1000-us-points.json` (random over the contiguous-US box) | 440 | 554 `NO_DIGITAL_MAP`, 6 `NOT_MAPPED` | 2,347 | 0 | 98.1 s | 76 MB |

Retries vary with FEMA's server load: the 6-location run hit 6 dropped connections, all recovered on retry.

## Estimated platform cost at 256 MB

Compute: 1 CU = 1 GB-hour at $0.20 (Starter). Dataset writes and key-value store operations add roughly $0.005 per
1,000 rows. Run start-up is assumed at about 5 s.

| Case | Est. run time | Compute units | Compute cost | Storage ops | Est. platform cost |
|---|---|---|---|---|---|
| 1 address | ~7 s | 0.0005 | $0.0001 | ~$0.0001 | **~$0.0002** |
| 1,000 points | ~105 s | 0.0073 | $0.0015 | ~$0.005 | **~$0.007** |

Memory peaked at 76 MB, so 256 MB default (128 MB minimum) leaves ample headroom.

## Margin (proposed price)

Event: `location-resolved` at **$0.004 per location with status `OK`** ($4 per 1,000), no start fee. Nothing is
charged for `ADDRESS_NOT_FOUND`, `NO_DIGITAL_MAP`, `NOT_MAPPED`, `SOURCE_UNAVAILABLE` or skipped rows. Net =
0.8 × revenue − platform cost.

| Case | Billable | Revenue | After 20% commission | Est. platform cost | Est. net |
|---|---|---|---|---|---|
| 1 address | 1 | $0.004 | $0.0032 | ~$0.0002 | **~+$0.0030** |
| 1,000 US points | 440 | $1.76 | $1.408 | ~$0.007 | **~+$1.40** |
| 1,000 points, none billable (worst case) | 0 | $0 | $0 | ~$0.007 | **~−$0.007** |

The worst case (a whole run of points outside FEMA's digital map) loses under a cent per 1,000 rows. A start fee of
$0.001 would cover it, but the competitor comparison below argues against adding one.

### Store discount tiers (suggested)

| Apify plan | `location-resolved` |
|---|---|
| Free, Starter | $0.004 |
| Scale | $0.0036 |
| Business and higher | $0.0032 |

At the Business price the 1-address case still nets about +$0.0024.

## Competitor prices (Store API, 2026-12-10; details in `competition_check.md`)

| Actor | Price | Users (total / 30 d) |
|---|---|---|
| `fortuitous_pirate/fema-flood-scraper` | $0.002 per result + $0.005 per start (per GB) | 27 / 7 |
| `scrapebench/flood-zone-property-owner-leads` | $0.004 per address lookup, $0.01 per owner row | 10 / 8 |
| `civic-datalab/property-risk-report` | $0.006 per location (tiered to $0.0042) | 1 / 0 |
| `afkdigital/bulk-property-flood-zone-screening` | $0.015 per coordinate | 2 / 1 |

$0.004 matches the second-most-used competitor and costs a one-address user less than the leader ($0.004 vs
$0.007 with its start fee). Undercutting to $0.002 is possible (still ~70% margin) if the listing needs a price lead.

## Commission formula

> "Your profit is calculated from the following formula: `profit = (0.8 * revenue) - platform costs`"
> (see ../netcdf-inspector-converter/pricing.md)

## Events in code

`src/config.py` (`EVENT_LOCATION = "location-resolved"`) and `src/main.py`: the count of rows with status `OK` is
added to the ledger and charged once, after all rows are pushed (`sv_core.runtime.run_actor`). A failed run charges
nothing. Before work starts, `calculate_max_event_charge_count_within_limit` caps billable rows at the user's
maximum charge.
