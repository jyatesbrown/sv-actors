"""Google AI Overview: Google organic SERP from DataForSEO (live), with asynchronous AI Overviews loaded."""

from __future__ import annotations

import httpx

from ..config import DATAFORSEO_ASYNC_AIO_USD, DATAFORSEO_LIVE_USD, DATAFORSEO_URL
from ..errors import ENGINE_ERROR, KEY_INVALID, QUOTA_EXCEEDED, EngineError
from . import Answer, add_citation, domain_of

# DataForSEO status codes (docs.dataforseo.com/v3/appendix/errors): 40100 unauthorized, 40200 payment required,
# 40210 insufficient funds are account-wide. 40101 engine error, 40102 no results, 40103 task failed are per query.
AUTH_ERROR = 40100

COUNTRIES = {
    "US": "United States",
    "GB": "United Kingdom",
    "CA": "Canada",
    "AU": "Australia",
    "NZ": "New Zealand",
    "IE": "Ireland",
    "DE": "Germany",
    "FR": "France",
    "ES": "Spain",
    "IT": "Italy",
    "NL": "Netherlands",
    "BE": "Belgium",
    "CH": "Switzerland",
    "AT": "Austria",
    "SE": "Sweden",
    "NO": "Norway",
    "DK": "Denmark",
    "FI": "Finland",
    "PL": "Poland",
    "PT": "Portugal",
    "CZ": "Czechia",
    "RO": "Romania",
    "GR": "Greece",
    "HU": "Hungary",
    "BR": "Brazil",
    "MX": "Mexico",
    "AR": "Argentina",
    "CL": "Chile",
    "CO": "Colombia",
    "PE": "Peru",
    "IN": "India",
    "JP": "Japan",
    "KR": "South Korea",
    "SG": "Singapore",
    "MY": "Malaysia",
    "PH": "Philippines",
    "ID": "Indonesia",
    "TH": "Thailand",
    "VN": "Vietnam",
    "AE": "United Arab Emirates",
    "SA": "Saudi Arabia",
    "IL": "Israel",
    "TR": "Turkiye",
    "ZA": "South Africa",
    "NG": "Nigeria",
    "KE": "Kenya",
    "EG": "Egypt",
    "HK": "Hong Kong",
    "TW": "Taiwan",
    "UA": "Ukraine",
}


def location_name(req) -> str | None:
    if req.google_location:
        return req.google_location
    country = COUNTRIES.get(req.country)
    if country and req.city and req.region:
        return f"{req.city},{req.region},{country}"
    return country


def build_body(prompt: str, req) -> list[dict]:
    return [
        {
            "keyword": prompt,
            "location_name": location_name(req),
            "language_code": req.language.split("-")[0],
            "device": "desktop",
            "depth": 10,
            "load_async_ai_overview": True,
        }
    ]


def _check(code, message, where: str) -> None:
    if code == 20000:
        return
    text = f"DataForSEO {where}: {code} {message}"
    if code == AUTH_ERROR:
        raise EngineError(KEY_INVALID, text, fatal=True)
    if code in (40200, 40210):
        raise EngineError(QUOTA_EXCEEDED, text, fatal=True)
    raise EngineError(ENGINE_ERROR, text)


def parse(data: dict) -> Answer:
    if not isinstance(data, dict):
        raise EngineError(ENGINE_ERROR, "DataForSEO answer was not an object.")
    _check(data.get("status_code"), data.get("status_message"), "request")
    tasks = data.get("tasks") or []
    if not tasks:
        raise EngineError(ENGINE_ERROR, "DataForSEO returned no task.")
    task = tasks[0]
    _check(task.get("status_code"), task.get("status_message"), "task")
    result = (task.get("result") or [{}])[0] or {}
    items = result.get("items") or []
    aio = next((i for i in items if i.get("type") == "ai_overview"), None)
    organic = [
        {
            "rank": i.get("rank_group"),
            "url": i.get("url"),
            "domain": domain_of(i.get("url")) or i.get("domain"),
            "title": i.get("title"),
        }
        for i in items
        if i.get("type") == "organic"
    ]
    cost = task.get("cost")
    if cost is None:
        cost = DATAFORSEO_LIVE_USD + DATAFORSEO_ASYNC_AIO_USD
    if not aio:
        return Answer(
            text="",
            shown=False,
            organic=organic,
            model="google-serp",
            api_cost_usd=cost,
            api_cost_is_estimate=task.get("cost") is None,
        )
    text = aio.get("markdown") or ""
    if not text:
        parts = []
        for el in aio.get("items") or []:
            if el.get("title"):
                parts.append(el["title"])
            if el.get("text"):
                parts.append(el["text"])
        text = "\n".join(parts)
    citations: list[dict] = []
    refs = list(aio.get("references") or [])
    for el in aio.get("items") or []:
        refs += el.get("references") or []
    for r in refs:
        if isinstance(r, dict):
            add_citation(citations, r.get("url"), r.get("title"), domain_of(r.get("url")) or r.get("domain"))
    return Answer(
        text=text.strip(),
        citations=citations,
        model="google-serp",
        shown=True,
        sources_consulted=len(citations) or None,
        organic=organic,
        api_cost_usd=cost,
        api_cost_is_estimate=task.get("cost") is None,
    )


async def ask(http, key: tuple[str, str], prompt: str, model: str, req) -> Answer:
    if not location_name(req):
        raise EngineError(
            ENGINE_ERROR,
            f'No Google location for country {req.country}. Set googleLocation, e.g. "United States".',
            fatal=True,
        )
    login, password = key
    data = await http.post_json(
        DATAFORSEO_URL,
        build_body(prompt, req),
        {"Content-Type": "application/json"},
        "DataForSEO",
        secrets=(password,),
        auth=httpx.BasicAuth(login, password),
    )
    return parse(data)
