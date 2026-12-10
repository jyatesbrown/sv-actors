# FEMA Flood Zone Lookup: address or lat lon to NFHL zone

Give a list of US addresses or lat/lon points. Get back one row per location with its **FEMA flood zone**, whether it
is in a **Special Flood Hazard Area (SFHA)**, the **base flood elevation** and its datum, the **FIRM panel** and its
**effective date**, the NFIP **community**, any **LOMR** that revised the map there, **LOMA** letters on or near the
lot, and how far the nearest high-risk zone is. Every row carries the exact FEMA and Census query URLs it came from.

Data comes live from FEMA's **National Flood Hazard Layer (NFHL)** map service, the same data behind the FEMA Flood
Map Service Center and the NFHL viewer. Addresses are geocoded with the **US Census Bureau geocoder**. No login, no
API key, no scraping of web pages.

**For screening, due diligence and research. This is not an official flood zone determination (FEMA Form 086-0-32)
and not a substitute for an Elevation Certificate.**

## What it does

- **Bulk lookup.** Up to 1,000 addresses or points per run; mix both in one list.
- **Flood zone with meaning.** `floodZone` and `zoneSubtype` as FEMA publishes them, plus `sfha`, a plain
  `riskLevel` (high, moderate, minimal, undetermined), `coastalHighHazard` (V/VE) and `floodway` flags.
- **Base flood elevation with its datum.** `baseFloodElevation`, `lengthUnit` and `verticalDatum` (NAVD88 or the
  older NGVD29), so elevations are never compared across datums by mistake.
- **FIRM panel and effective date.** Know which map is in force and how old it is.
- **Map changes.** LOMRs whose area contains the point, and LOMA / LOMR-F letters within 100 m (configurable up to
  500 m) with case number, outcome ("Property out as shown", "Structure removed", ...), date and distance.
- **Distance to the nearest high-risk zone** for locations outside the SFHA: 0-100 m, 100-250 m, 250-500 m,
  500-1000 m or over 1000 m. A zone X lot 50 m from an AE zone is not the same risk as one 2 km away.
- **Coastal A hint.** For A zones near the coast, flags a Limit of Moderate Wave Action line within 150 m.
- **Boundary cases.** When a point sits on a zone boundary, all zones are listed and the row shows the higher risk.
- **Honest statuses.** Addresses the geocoder cannot match, places without a digital FEMA map, and FEMA outages are
  reported per row and **not charged**.
- **Source links on every row.** The Census and FEMA query URLs used, plus a FEMA Map Service Center link to pull
  the official FIRMette.

## Input

| Field | Required | Description |
|---|---|---|
| `locations` | yes | Up to 1,000 items: an address string, `{"id": "a", "address": "..."}`, `{"id": "b", "lat": 27.44, "lon": -80.33}` or `[lat, lon]` |
| `includeLomas` | no | List LOMA / LOMR-F letters near each point (default `true`) |
| `lomaRadiusMeters` | no | LOMA search radius, 1-500 m (default 100) |
| `includeNearestSfha` | no | Distance band to the nearest SFHA for locations outside it (default `true`) |

```json
{
  "locations": [
    "1700 Convention Center Dr, Miami Beach, FL 33139",
    {"id": "orlando-downtown", "lat": 28.5383, "lon": -81.3792},
    {"id": "hutchinson-island", "address": "2400 N Ocean Dr, Fort Pierce, FL 34949"}
  ]
}
```

Give `lat` and `lon` when you have them: rural routes, new streets and PO boxes geocode poorly, and coordinates skip
the geocoder entirely. Always compare `matchedAddress` with what you asked for: the Census geocoder can match a close
variant (for example S Ocean Dr matched as N Ocean Dr) rather than fail.

## Output

One dataset row per location, in input order. Example (live data, 2026-12-10; query strings shortened):

```json
{
  "id": "loc1",
  "status": "OK",
  "message": null,
  "inputAddress": "1700 Convention Center Dr, Miami Beach, FL 33139",
  "inputLatitude": null,
  "inputLongitude": null,
  "matchedAddress": "1700 CONVENTION CENTER DR, MIAMI BEACH, FL, 33139",
  "latitude": 25.792247,
  "longitude": -80.134934,
  "locationSource": "US Census Bureau geocoder",
  "floodZone": "AE",
  "zoneSubtype": null,
  "sfha": true,
  "riskLevel": "high",
  "coastalHighHazard": false,
  "floodway": false,
  "baseFloodElevation": 8.0,
  "floodDepth": null,
  "lengthUnit": "Feet",
  "verticalDatum": "NGVD29",
  "zonesAtPoint": [],
  "firmPanel": "12086C0317L",
  "panelSuffix": "L",
  "panelType": "Countywide, Panel Printed",
  "panelEffectiveDate": "2009-09-11",
  "communityName": "CITY OF MIAMI BEACH",
  "communityId": "120651",
  "countyFips": "12086",
  "floodStudyId": "12086C",
  "lomrs": [],
  "lomasNearby": [],
  "lomaRadiusMeters": 100,
  "nearestSfha": "inside",
  "limwaNearby": false,
  "insuranceNote": "In a Special Flood Hazard Area: flood insurance is required for mortgages from federally regulated or insured lenders.",
  "femaMapServiceCenterUrl": "https://msc.fema.gov/portal/search?AddressQuery=25.792247%2C-80.134934",
  "sources": [
    "https://geocoding.geo.census.gov/geocoder/locations/onelineaddress?address=1700+Convention+Center+Dr%2C+Miami+Beach%2C+FL+33139&benchmark=Public_AR_Current&format=json",
    "https://hazards.fema.gov/arcgis/rest/services/public/NFHL/MapServer/identify?geometry=-80.134934%2C25.792247&...",
    "https://hazards.fema.gov/arcgis/rest/services/public/NFHL/MapServer/34/query?...",
    "https://hazards.fema.gov/arcgis/rest/services/public/NFHL/MapServer/19/query?..."
  ],
  "retrievedAt": "2026-12-10T14:31:19Z"
}
```

A run summary (`statuses`, `floodZones`, `inSfha`, `billableLocations`) is stored as `OUTPUT` in the key-value
store. The **Flood zones** dataset view shows the key columns as a table; export to CSV, Excel or JSON from the
dataset.

### Statuses

| Status | Meaning | Charged |
|---|---|---|
| `OK` | Flood zone found | yes |
| `ADDRESS_NOT_FOUND` | The Census geocoder found no match; give lat/lon instead | no |
| `NO_DIGITAL_MAP` | No digital FEMA map covers the point (paper maps only, unmapped, or outside the US) | no |
| `NOT_MAPPED` | FEMA's digital map covers the area but has no zone at that exact point | no |
| `SOURCE_UNAVAILABLE` | FEMA or the geocoder did not answer after 5 tries | no |
| `SKIPPED_TIMEOUT`, `SKIPPED_CHARGE_LIMIT` | The run's time limit or maximum charge was reached first | no |

## Use cases

- **Real estate and lending:** screen a listing feed or a loan tape for SFHA properties before ordering official
  determinations.
- **Insurance:** pre-qualify flood quotes; flag zone X properties sitting next to an AE zone.
- **Property management and REITs:** map flood exposure across a portfolio, with panel dates to spot stale maps.
- **Contractors and permit expediters:** check floodway and BFE before bidding.
- **Agents and automations:** a clean, typed answer with citations for any US address, through the Apify API or MCP.

## Use from an AI agent (MCP)

Add the Apify MCP server with this Actor to any MCP client:

```json
{
  "mcpServers": {
    "fema-flood-zone-resolver": {
      "url": "https://mcp.apify.com/?tools=rhincodontypus/fema-flood-zone-resolver",
      "headers": {"Authorization": "Bearer YOUR_APIFY_TOKEN"}
    }
  }
}
```

Then ask: *"What FEMA flood zone is 1700 Convention Center Dr, Miami Beach, FL in, and what is the base flood
elevation?"*

## How the data is fetched

1. Addresses: one request to the US Census Bureau geocoder (`Public_AR_Current` benchmark).
2. One NFHL `identify` request returns the flood zone, FIRM panel, LOMRs, community and map coverage at the point.
3. One NFHL query lists LOMAs within the radius (when `includeLomas` is on).
4. Outside the SFHA: two count queries place the nearest SFHA polygon in a distance band. In an A zone: one query
   for a nearby LiMWA line.

FEMA's public server sometimes drops connections; every request is retried up to 4 times with backoff, and only 4
locations are looked up at a time.

## Pricing

Pay per event: **`location-resolved`**, charged once per location with status `OK`. Nothing else is charged: no
start fee, no charge for addresses that do not geocode, places without a digital map, or FEMA outages. Set a
maximum charge on the run and the Actor stops before exceeding it (remaining rows get `SKIPPED_CHARGE_LIMIT`).

## Limits (v1)

- 1,000 locations per run (split larger lists across runs).
- US states and territories covered by FEMA's digital NFHL. Areas with paper-only FIRMs return `NO_DIGITAL_MAP`.
- Effective maps only. Preliminary and pending map changes are not included yet.
- The geocoder matches street addresses; it does not know parcels. Use coordinates for parcels and vacant land.

## Errors

Bad input fails at once with a structured error (`INVALID_INPUT` or `LIMIT_EXCEEDED`), a message and a fix, before
any request is made, and nothing is charged.

## Related

- [Florida Marina Slip Rates](https://apify.com/rhincodontypus/florida-marina-slip-rates)
- [Marine Conditions Resolver](https://apify.com/rhincodontypus/marine-conditions-resolver)
- [USACE Waterway Transit Constraint Resolver](https://apify.com/rhincodontypus/usace-waterway-transit-constraint-resolver)
