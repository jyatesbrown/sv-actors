"""Queries against FEMA's National Flood Hazard Layer (NFHL) map service, and parsing of its answers."""

from __future__ import annotations

import math
from datetime import UTC, datetime
from typing import Any

from .config import (
    IDENTIFY_LAYERS,
    LAYER_AVAILABILITY,
    LAYER_JURISDICTIONS,
    LAYER_LIMWA,
    LAYER_LOMA,
    LAYER_LOMR,
    LAYER_PANELS,
    LAYER_ZONES,
    NFHL,
)
from .http import Http, full_url

WHAT = "FEMA's flood map service (NFHL)"
SENTINELS = {"", "null", "none", "-9999", "-9999.0", "9/9/9999"}


def clean(v: Any) -> Any:
    """NFHL uses "Null", -9999 and 9/9/9999 for missing values."""
    if v is None:
        return None
    if isinstance(v, str) and v.strip().lower() in SENTINELS:
        return None
    if isinstance(v, int | float) and v == -9999:
        return None
    return v.strip() if isinstance(v, str) else v


def number(v: Any) -> float | None:
    v = clean(v)
    if v is None:
        return None
    try:
        x = float(v)
    except (TypeError, ValueError):
        return None
    return x if math.isfinite(x) else None


def date(v: Any) -> str | None:
    """Identify answers carry M/D/YYYY strings; query answers carry epoch milliseconds."""
    v = clean(v)
    if v is None:
        return None
    if isinstance(v, int | float):
        return datetime.fromtimestamp(v / 1000, UTC).date().isoformat()
    for fmt in ("%m/%d/%Y", "%Y-%m-%d", "%m/%d/%Y %I:%M:%S %p"):
        try:
            return datetime.strptime(str(v), fmt).date().isoformat()
        except ValueError:
            pass
    if str(v).lstrip("-").isdigit():
        return date(int(v))
    return None


def haversine_m(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    r = 6_371_008.8
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp, dl = p2 - p1, math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.asin(math.sqrt(a))


# --- zone semantics -------------------------------------------------------------------------------------------------

RISK_ORDER = {"high": 4, "undetermined": 3, "moderate": 2, "minimal": 1, "open water": 0, "not mapped": 0}


def risk_level(zone: str | None, subtype: str | None, sfha: bool) -> str:
    z = (zone or "").upper()
    s = (subtype or "").upper()
    compact = s.replace(" ", "")  # FEMA publishes both "0.2 PCT" and "0.2PCT"
    if sfha:
        return "high"
    if z == "D":
        return "undetermined"
    if z == "OPEN WATER":
        return "open water"
    if z == "AREA NOT INCLUDED" or not z:
        return "not mapped"
    if z == "B" or "0.2PCT" in compact or "REDUCEDFLOODRISK" in compact or "LEVEE" in compact:
        return "moderate"
    return "minimal"


def zone_record(attrs: dict) -> dict:
    zone = clean(attrs.get("FLD_ZONE"))
    subtype = clean(attrs.get("ZONE_SUBTY"))
    sfha = str(clean(attrs.get("SFHA_TF")) or "").upper() == "T"
    unit = clean(attrs.get("LEN_UNIT"))
    return {
        "floodZone": zone,
        "zoneSubtype": subtype,
        "sfha": sfha,
        "riskLevel": risk_level(zone, subtype, sfha),
        "coastalHighHazard": bool(zone and zone.upper().startswith("V")),
        "floodway": bool(subtype and "FLOODWAY" in subtype.upper()),
        "baseFloodElevation": number(attrs.get("STATIC_BFE")),
        "floodDepth": number(attrs.get("DEPTH")),
        "lengthUnit": unit,
        "verticalDatum": clean(attrs.get("V_DATUM")),
        "floodAreaId": clean(attrs.get("FLD_AR_ID")),
        "sourceCitation": clean(attrs.get("SOURCE_CIT")),
    }


def panel_record(attrs: dict) -> dict:
    return {
        "firmPanel": clean(attrs.get("FIRM_PAN")),
        "panelSuffix": clean(attrs.get("SUFFIX")),
        "panelType": clean(attrs.get("PANEL_TYP")),
        "panelEffectiveDate": date(attrs.get("EFF_DATE")),
    }


def lomr_record(attrs: dict) -> dict:
    return {
        "caseNumber": clean(attrs.get("CASE_NO")),
        "effectiveDate": date(attrs.get("EFF_DATE")),
        "status": clean(attrs.get("STATUS")),
    }


def community_record(attrs: dict) -> dict:
    st, co = clean(attrs.get("ST_FIPS")), clean(attrs.get("CO_FIPS"))
    return {
        "communityName": clean(attrs.get("POL_NAME1")),
        "communityId": clean(attrs.get("CID")),
        "countyFips": f"{st}{co}" if st and co else None,
    }


class Nfhl:
    def __init__(self, http: Http):
        self.http = http

    async def identify(self, lat: float, lon: float) -> tuple[dict[int, list[dict]], str]:
        """One call for zone, panel, LOMR, community and NFHL availability at the point."""
        params = {
            "geometry": f"{lon},{lat}",
            "geometryType": "esriGeometryPoint",
            "sr": 4326,
            "layers": "all:" + ",".join(str(x) for x in IDENTIFY_LAYERS),
            "tolerance": 0,
            "mapExtent": f"{lon},{lat},{lon},{lat}",
            "imageDisplay": "100,100,96",
            "returnGeometry": "false",
            "f": "json",
        }
        url = f"{NFHL}/identify"
        data = await self.http.get_json(url, params, WHAT)
        by_layer: dict[int, list[dict]] = {}
        for r in data.get("results") or []:
            by_layer.setdefault(int(r.get("layerId", -1)), []).append(r.get("attributes") or {})
        return by_layer, full_url(url, params)

    async def query(self, layer: int, lat: float, lon: float, distance_m: float = 0, **extra: Any) -> tuple[dict, str]:
        params = {
            "geometry": f"{lon},{lat}",
            "geometryType": "esriGeometryPoint",
            "inSR": 4326,
            "spatialRel": "esriSpatialRelIntersects",
            "returnGeometry": "false",
            "f": "json",
            **({"distance": distance_m, "units": "esriSRUnit_Meter"} if distance_m else {}),
            **extra,
        }
        url = f"{NFHL}/{layer}/query"
        return await self.http.get_json(url, params, WHAT), full_url(url, params)

    async def count_sfha_within(self, lat: float, lon: float, distance_m: float) -> tuple[int, str]:
        data, url = await self.query(LAYER_ZONES, lat, lon, distance_m, where="SFHA_TF='T'", returnCountOnly="true")
        return int(data.get("count") or 0), url

    async def nearest_sfha_band(self, lat: float, lon: float) -> tuple[str, list[str]]:
        """Distance band to the nearest SFHA polygon, in two count queries (250 m, then 100 m or 1000 m / 500 m)."""
        urls: list[str] = []

        async def within(d: int) -> bool:
            n, u = await self.count_sfha_within(lat, lon, d)
            urls.append(u)
            return n > 0

        if await within(250):
            return ("0-100 m" if await within(100) else "100-250 m"), urls
        if not await within(1000):
            return "over 1000 m", urls
        return ("250-500 m" if await within(500) else "500-1000 m"), urls

    async def limwa_nearby(self, lat: float, lon: float, radius_m: float) -> tuple[bool, str]:
        data, url = await self.query(LAYER_LIMWA, lat, lon, radius_m, returnCountOnly="true")
        return int(data.get("count") or 0) > 0, url

    async def lomas_nearby(self, lat: float, lon: float, radius_m: float) -> tuple[list[dict], str]:
        fields = "CASENUMBER,PROJECTCATEGORY,DETERMINATIONTYPE,OUTCOME,LOTTYPE,STATUS,DATEENDED,LAT,LON,COMMUNITYNAME"
        data, url = await self.query(LAYER_LOMA, lat, lon, radius_m, outFields=fields)
        out = []
        for f in data.get("features") or []:
            a = f.get("attributes") or {}
            flat, flon = number(a.get("LAT")), number(a.get("LON"))
            out.append(
                {
                    "caseNumber": clean(a.get("CASENUMBER")),
                    "type": clean(a.get("PROJECTCATEGORY")),
                    "outcome": clean(a.get("OUTCOME")),
                    "lotType": clean(a.get("LOTTYPE")),
                    "status": clean(a.get("STATUS")),
                    "dateIssued": date(a.get("DATEENDED")),
                    "distanceMeters": (
                        round(haversine_m(lat, lon, flat, flon)) if flat is not None and flon is not None else None
                    ),
                }
            )
        out.sort(key=lambda r: (r["distanceMeters"] is None, r["distanceMeters"] or 0, r["caseNumber"] or ""))
        return out, url


__all__ = [
    "LAYER_AVAILABILITY",
    "LAYER_JURISDICTIONS",
    "LAYER_LOMR",
    "LAYER_PANELS",
    "LAYER_ZONES",
    "Nfhl",
    "RISK_ORDER",
    "community_record",
    "lomr_record",
    "panel_record",
    "zone_record",
]
