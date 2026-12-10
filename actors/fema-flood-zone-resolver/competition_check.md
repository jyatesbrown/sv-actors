# Competition check: FEMA Flood Zone Lookup

Date: 2026-12-10. Sources: Apify Store search API (`https://api.apify.com/v2/store?search=...`) and the Actor detail
API (`/v2/acts/{username}~{name}`). Also checked: open PRs and branches in `jyatesbrown/sv-actors` and the other
`jyatesbrown` Actor repos. None has flood zone work.

Searches: `flood zone`, `fema`, `flood map`, `nfhl`, `flood risk`, plus the discovery queries in
`discovery_baseline.md`.

| # | Actor | Overlap | Pricing | Users (total / 30 d) | Runs |
|---|---|---|---|---|---|
| 1 | `fortuitous_pirate/fema-flood-scraper` (FEMA Flood Zone Data Scraper - flood risk by address) | **Direct**: NFHL flood zone by address | $0.002 per result, $0.005 per start (per GB) | 27 / 7 | 1,138 |
| 2 | `scrapebench/flood-zone-property-owner-leads` | **Direct** in lookup mode (zone, panel, LOMA of an address); main product is owner leads in 20 states | $0.004 per address lookup; $0.01 per owner row | 10 / 8 | 44 |
| 3 | `civic-datalab/property-risk-report` | Flood zone plus 18 National Risk Index hazards per address | $0.006 per location (tiered down to $0.0042) | 1 / 0 | 3 |
| 4 | `afkdigital/bulk-property-flood-zone-screening` | Coordinate screening: zones, panels, coverage, error statuses | $0.015 per coordinate | 2 / 1 | 29 |
| 5 | `sian.agency/redfin-property-detail-scraper` | Flood score from Redfin listings, not FEMA | per event | 116 / n.c. | n.c. |
| 6 | `malonestar/fema-nri-county-risk-profile`, `malonestar/cbrs-coastal-barrier-screener` | County hazard scores; coastal barrier screening. Adjacent, not zone lookup | per event | 4 / n.c. | n.c. |

n.c. = not checked.

Reading: the niche is real but small. The leader has 27 users after 1,138 runs and the rest have under 10 each.
Differences this Actor offers over (1) and (2): lat/lon and addresses mixed in one list; BFE with its vertical datum;
panel effective date; LOMRs at the point and LOMAs near it with outcome and distance; distance band to the nearest
SFHA for zone X; floodway, V-zone and LiMWA flags; per-row statuses that are never charged; and source URLs on every
row. Price is set to match (2) per lookup and to undercut (1) on small runs, which pay its start fee.
