"""ChatGPT stand-in: OpenAI Responses API with the web_search tool."""

from __future__ import annotations

from ..config import OPENAI_SEARCH_CALL_USD, OPENAI_URL, TOKEN_PRICES
from ..errors import ENGINE_ERROR, EngineError
from . import Answer, add_citation

REASONING_PREFIXES = ("gpt-5", "gpt-6", "o1", "o3", "o4")


def build_body(prompt: str, model: str, country: str, region: str | None, city: str | None) -> dict:
    loc = {"type": "approximate", "country": country}
    if region:
        loc["region"] = region
    if city:
        loc["city"] = city
    body = {
        "model": model,
        "input": prompt,
        "tools": [{"type": "web_search", "user_location": loc}],
        "tool_choice": "required",
        "include": ["web_search_call.action.sources"],
        "store": False,
    }
    if model.startswith(REASONING_PREFIXES):
        body["reasoning"] = {"effort": "low"}
    return body


def parse(data: dict, model: str) -> Answer:
    if not isinstance(data, dict):
        raise EngineError(ENGINE_ERROR, "OpenAI answer was not an object.")
    if data.get("status") not in (None, "completed", "incomplete"):
        raise EngineError(ENGINE_ERROR, f"OpenAI response status {data.get('status')!r}.")
    texts: list[str] = []
    cites: list[tuple[int, str, str | None]] = []
    queries: list[str] = []
    consulted: set[str] = set()
    searches = 0
    for item in data.get("output") or []:
        kind = item.get("type")
        if kind == "web_search_call":
            searches += 1
            action = item.get("action") or {}
            if action.get("query"):
                queries.append(action["query"])
            for q in action.get("queries") or []:
                if q and q not in queries:
                    queries.append(q)
            for s in action.get("sources") or []:
                if isinstance(s, dict) and s.get("url"):
                    consulted.add(s["url"])
        elif kind == "message":
            for part in item.get("content") or []:
                if part.get("type") != "output_text":
                    continue
                offset = sum(len(t) + 2 for t in texts)
                texts.append(part.get("text") or "")
                for ann in part.get("annotations") or []:
                    if ann.get("type") == "url_citation" and ann.get("url"):
                        cites.append((offset + int(ann.get("start_index") or 0), ann["url"], ann.get("title")))
    text = "\n\n".join(texts).strip()
    if not text:
        raise EngineError(ENGINE_ERROR, "OpenAI returned no answer text.")
    citations: list[dict] = []
    for _, url, title in sorted(cites, key=lambda c: c[0]):
        add_citation(citations, url, title)
    usage = data.get("usage") or {}
    tin, tout = int(usage.get("input_tokens") or 0), int(usage.get("output_tokens") or 0)
    cost = None
    if model in TOKEN_PRICES:
        pin, pout = TOKEN_PRICES[model]
        cost = round(searches * OPENAI_SEARCH_CALL_USD + tin * pin / 1e6 + tout * pout / 1e6, 6)
    return Answer(
        text=text,
        citations=citations,
        queries=queries,
        model=data.get("model") or model,
        sources_consulted=len(consulted) or None,
        usage={"inputTokens": tin, "outputTokens": tout, "searchCalls": searches},
        api_cost_usd=cost,
    )


async def ask(http, key: str, prompt: str, model: str, req) -> Answer:
    body = build_body(prompt, model, req.country, req.region, req.city)
    data = await http.post_json(OPENAI_URL, body, {"Authorization": f"Bearer {key}"}, "OpenAI", secrets=(key,))
    return parse(data, model)
