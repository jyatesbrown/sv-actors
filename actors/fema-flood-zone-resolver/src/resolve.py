"""Resolve one location (address or lat/lon) to its FEMA flood zone record."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any
from urllib.parse import urlencode

from sv_core.errors import ActorError

from .config import LIMWA_RADIUS_M, MSC_SEARCH
from .fema import (
    LAYER_AVAILABILITY,
    LAYER_JURISDICTIONS,
    LAYER_LOMR,
    LAYER_PANELS,
    LAYER_ZONES,
    RISK_ORDER,
    Nfhl,
    clean,
    community_record,
    lomr_record,
    panel_record,
    zone_record,
)
from .geocode import geocode
from .http import Http
from .inputs import Location, Request

OK = "OK"
NO_DIGITAL_MAP = "NO_DIGITAL_MAP"
NOT_MAPPED = "NOT_MAPPED"
ADDRESS_NOT_FOUND = "ADDRESS_NOT_FOUND"
SOURCE_UNAVAILABLE = "SOURCE_UNAVAILABLE"
BILLABLE = frozenset({OK})

ZONE_FIELDS = (
    "floodZone",
    "zoneSubtype",
    "sfha",
    "riskLevel",
    "coastalHighHazard",
    "floodway",
    "baseFloodElevation",
    "floodDepth",
    "lengthUnit",
    "verticalDatum",
)

INSURANCE_NOTES = {
    "high": "In a Special Flood Hazard Area: flood insurance is required for mortgages from federally regulated "
    "or insured lenders.",
    "moderate": "Outside the Special Flood Hazard Area: flood insurance is not federally required but is available.",
    "minimal": "Outside the Special Flood Hazard Area: flood insurance is not federally required but is available.",
    "undetermined": "Zone D: flood risk has not been studied; insurance is available and rated case by case.",
}


def now() -> str:
    return datetime.now(UTC).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def msc_url(lat: float, lon: float) -> str:
    return f"{MSC_SEARCH}?{urlencode({'AddressQuery': f'{lat:.6f},{lon:.6f}'})}"


def base_record(loc: Location) -> dict[str, Any]:
    return {
        "type": "location",
        "id": loc.id,
        "inputAddress": loc.address,
        "inputLatitude": loc.lat,
        "inputLongitude": loc.lon,
        "status": None,
        "message": None,
        "latitude": None,
        "longitude": None,
        "matchedAddress": None,
        "locationSource": None,
        **{k: None for k in ZONE_FIELDS},
        "zonesAtPoint": [],
        "firmPanel": None,
        "panelSuffix": None,
        "panelType": None,
        "panelEffectiveDate": None,
        "communityName": None,
        "communityId": None,
        "countyFips": None,
        "floodStudyId": None,
        "lomrs": [],
        "lomasNearby": [],
        "lomaRadiusMeters": None,
        "nearestSfha": None,
        "limwaNearby": None,
        "insuranceNote": None,
        "femaMapServiceCenterUrl": None,
        "sources": [],
        "retrievedAt": None,
    }


def pick_zone(zones: list[dict]) -> dict:
    return max(zones, key=lambda z: (RISK_ORDER.get(z["riskLevel"], 0), z["baseFloodElevation"] or -1e9))


async def resolve_location(http: Http, loc: Location, req: Request) -> dict[str, Any]:
    rec = base_record(loc)
    try:
        await _resolve(http, loc, req, rec)
    except ActorError as exc:
        rec["status"] = SOURCE_UNAVAILABLE
        rec["message"] = f"{exc.message} {exc.fix}"
    rec["retrievedAt"] = now()
    return rec


async def _resolve(http: Http, loc: Location, req: Request, rec: dict[str, Any]) -> None:
    nfhl = Nfhl(http)
    if loc.lat is not None and loc.lon is not None:
        lat, lon = loc.lat, loc.lon
        rec["locationSource"] = "input coordinates"
    else:
        g, url = await geocode(http, loc.address or "")
        rec["sources"].append(url)
        if g is None:
            rec["status"] = ADDRESS_NOT_FOUND
            rec["message"] = (
                "The US Census geocoder found no match for this address. Check the street, city, state and ZIP, "
                "or give lat and lon instead. Not charged."
            )
            return
        lat, lon = g.lat, g.lon
        rec["matchedAddress"] = g.matched_address
        rec["locationSource"] = "US Census Bureau geocoder"
    rec["latitude"], rec["longitude"] = round(lat, 6), round(lon, 6)
    rec["femaMapServiceCenterUrl"] = msc_url(lat, lon)

    layers, url = await nfhl.identify(lat, lon)
    rec["sources"].append(url)
    zones = [zone_record(a) for a in layers.get(LAYER_ZONES, [])]
    available = layers.get(LAYER_AVAILABILITY, [])
    if available:
        rec["floodStudyId"] = clean(available[0].get("STUDY_ID"))
    for a in layers.get(LAYER_PANELS, [])[:1]:
        rec.update(panel_record(a))
    for a in layers.get(LAYER_JURISDICTIONS, [])[:1]:
        rec.update(community_record(a))
    rec["lomrs"] = [lomr_record(a) for a in layers.get(LAYER_LOMR, [])]

    if not zones:
        if available:
            rec["status"] = NOT_MAPPED
            rec["message"] = (
                "FEMA's digital flood map covers this area but has no flood zone at this exact point. Not charged."
            )
        else:
            rec["status"] = NO_DIGITAL_MAP
            rec["message"] = (
                "No digital FEMA flood map (NFHL) covers this point: the area may have paper maps only, no map, "
                "or lie outside the US. Check the FEMA Map Service Center link. Not charged."
            )
        return

    primary = pick_zone(zones)
    rec.update({k: primary[k] for k in ZONE_FIELDS})
    if len({(z["floodZone"], z["zoneSubtype"], z["baseFloodElevation"]) for z in zones}) > 1:
        rec["zonesAtPoint"] = [{k: z[k] for k in ZONE_FIELDS} for z in zones]
    rec["insuranceNote"] = INSURANCE_NOTES.get(primary["riskLevel"])

    if req.include_lomas:
        rec["lomasNearby"], url = await nfhl.lomas_nearby(lat, lon, req.loma_radius_m)
        rec["lomaRadiusMeters"] = req.loma_radius_m
        rec["sources"].append(url)
    if primary["sfha"]:
        rec["nearestSfha"] = "inside"
        if (primary["floodZone"] or "").upper().startswith("A"):
            rec["limwaNearby"], url = await nfhl.limwa_nearby(lat, lon, LIMWA_RADIUS_M)
            rec["sources"].append(url)
    elif req.include_nearest_sfha and primary["riskLevel"] in ("moderate", "minimal", "undetermined"):
        rec["nearestSfha"], urls = await nfhl.nearest_sfha_band(lat, lon)
        rec["sources"].extend(urls)
    rec["status"] = OK
