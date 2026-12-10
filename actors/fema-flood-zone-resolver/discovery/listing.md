# Store listing (draft, not published)

**Title (Store, 55 chars):** FEMA Flood Zone Lookup: address or lat lon to NFHL zone

**Short description (272 chars):** Bulk FEMA flood zone lookup for US addresses or lat lon points. Each row gives the NFHL flood zone, SFHA flag, base flood elevation and datum, FIRM panel and effective date, community, LOMRs, nearby LOMAs, distance band to the nearest high-risk zone and FEMA source links.

**SEO title (≤ 60 chars):** FEMA Flood Zone Lookup by Address or Lat Lon (NFHL, BFE)

**SEO description (≤ 155 chars):** Bulk FEMA flood zone lookup: zone, SFHA, base flood elevation, FIRM panel date, LOMAs and distance to the nearest high-risk zone for any US address.

**Categories:** Real estate; Developer tools; Government and public data (if offered). Not Open source.

**Tags / search terms:** fema flood zone, flood zone lookup, flood zone by address, nfhl, special flood hazard area,
sfha, base flood elevation, firm panel, loma, lomr, flood insurance required, flood risk, zone ae, zone x, zone ve,
floodway, real estate due diligence, lat lon flood zone.

Search-term sources: competitor titles in `../competition_check.md` and the queries in `../discovery_baseline.md`.

### Suggested saved task

"Is this address in a flood zone?" with input:

```json
{"locations": ["1700 Convention Center Dr, Miami Beach, FL 33139"]}
```

### Site-link block (for stratavitae pages)

> **FEMA Flood Zone Lookup**: flood zone, SFHA, base flood elevation, FIRM panel date and nearby LOMAs for any US
> address or lat/lon, with FEMA source links on every row.
> [Run on Apify](https://apify.com/rhincodontypus/fema-flood-zone-resolver)

### Agent / MCP example

Prompt: "Which of these 3 addresses are in a FEMA high-risk flood zone, and what are their base flood elevations?"

Agent call: `{"locations": ["...", "...", "..."]}` → one row each with `floodZone`, `sfha`, `baseFloodElevation`,
`verticalDatum`, `firmPanel`, `panelEffectiveDate`.

### MCP Registry

`server.json` is ready (not submitted). Submit only after the Actor is public.
