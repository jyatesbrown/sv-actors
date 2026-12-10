# Blind discovery baseline (before release)

Date: 2026-12-10. Method: Apify Store search API (`https://api.apify.com/v2/store?search=...&limit=5`) with
task-style queries that do not name this Actor. The Actor is not on Apify yet, so it cannot appear; this records what
a user or agent finds today, to compare after release.

| Query | Results | Relevant results (FEMA flood zone lookup) |
|---|---|---|
| flood zone lookup | 5 | none direct (Zillow/Redfin scraper, email and phone lookups) |
| fema flood zone | 5 | fortuitous_pirate/fema-flood-scraper (3), scrapebench/flood-zone-property-owner-leads (5) |
| is this address in a flood zone | 5 | none direct (Zillow/Redfin scraper, social scrapers) |
| flood zone by address | 5 | fortuitous_pirate/fema-flood-scraper (4) |
| nfhl | 4 | fortuitous_pirate/fema-flood-scraper (1), afkdigital/bulk-property-flood-zone-screening (3), civic-datalab/property-risk-report (4) |
| base flood elevation | 5 | fortuitous_pirate/fema-flood-scraper (1) |
| flood insurance required | 5 | fortuitous_pirate/fema-flood-scraper (1) |
| lat lon flood zone | 5 | fortuitous_pirate/fema-flood-scraper (3) |
| fema flood map | 5 | scrapebench/flood-zone-property-owner-leads (2), fortuitous_pirate/fema-flood-scraper (3) |

Reading: one competitor owns most queries. Plain-language queries ("flood zone lookup", "is this address in a flood
zone") return no direct match at all, so the title, description and first README paragraph repeat "flood zone
lookup", "address", "lat lon", "FEMA", "NFHL", "SFHA" and "base flood elevation". Rerun these queries on day 0, 7
and 30 after release.
