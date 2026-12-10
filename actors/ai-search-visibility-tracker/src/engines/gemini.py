"""Gemini: generateContent with the google_search grounding tool."""

from __future__ import annotations

import asyncio

from ..config import GEMINI3_SEARCH_QUERY_USD, GEMINI25_GROUNDED_PROMPT_USD, GEMINI_URL, TOKEN_PRICES
from ..errors import ENGINE_ERROR, EngineError
from . import Answer, domain_of

REDIRECT_HOSTS = ("vertexaisearch.cloud.google.com",)


def build_body(prompt: str) -> dict:
    return {"contents": [{"role": "user", "parts": [{"text": prompt}]}], "tools": [{"google_search": {}}]}


def parse(data: dict, model: str) -> Answer:
    if not isinstance(data, dict):
        raise EngineError(ENGINE_ERROR, "Gemini answer was not an object.")
    cands = data.get("candidates") or []
    if not cands:
        reason = (data.get("promptFeedback") or {}).get("blockReason")
        raise EngineError(ENGINE_ERROR, f"Gemini gave no answer{f' (blocked: {reason})' if reason else ''}.")
    cand = cands[0]
    parts = (cand.get("content") or {}).get("parts") or []
    text = "".join(p.get("text") or "" for p in parts if not p.get("thought")).strip()
    if not text:
        raise EngineError(ENGINE_ERROR, f"Gemini returned no answer text (finishReason {cand.get('finishReason')}).")
    gm = cand.get("groundingMetadata") or {}
    chunks = [c.get("web") or {} for c in gm.get("groundingChunks") or []]
    order: list[int] = []
    supports = gm.get("groundingSupports") or []
    for s in sorted(supports, key=lambda s: int((s.get("segment") or {}).get("startIndex") or 0)):
        for i in s.get("groundingChunkIndices") or []:
            if isinstance(i, int) and 0 <= i < len(chunks) and i not in order:
                order.append(i)
    order += [i for i in range(len(chunks)) if i not in order]
    citations = []
    for i in order:
        c = chunks[i]
        title = c.get("title")
        dom = title.lower().removeprefix("www.") if title and "." in title and " " not in title else None
        citations.append({"url": c.get("uri"), "title": title, "domain": dom or domain_of(c.get("uri"))})
    queries = [q for q in gm.get("webSearchQueries") or [] if q]
    um = data.get("usageMetadata") or {}
    tin = int(um.get("promptTokenCount") or 0) + int(um.get("toolUsePromptTokenCount") or 0)
    tout = int(um.get("candidatesTokenCount") or 0) + int(um.get("thoughtsTokenCount") or 0)
    cost = None
    if model in TOKEN_PRICES:
        pin, pout = TOKEN_PRICES[model]
        search = (
            GEMINI25_GROUNDED_PROMPT_USD * bool(queries or chunks)
            if model.startswith("gemini-2")
            else GEMINI3_SEARCH_QUERY_USD * len(queries)
        )
        cost = round(search + tin * pin / 1e6 + tout * pout / 1e6, 6)
    return Answer(
        text=text,
        citations=citations,
        queries=queries,
        model=data.get("modelVersion") or model,
        sources_consulted=len(chunks) or None,
        usage={"inputTokens": tin, "outputTokens": tout, "searchQueries": len(queries)},
        api_cost_usd=cost,
    )


async def resolve_links(http, answer: Answer) -> None:
    """Grounding links are Google redirect URLs; follow one hop to show the real page URL."""

    async def one(c: dict) -> None:
        url = c.get("url") or ""
        if domain_of(url) in REDIRECT_HOSTS:
            target = await http.resolve_redirect(url)
            if target:
                c["url"] = target
                c["domain"] = domain_of(target) or c["domain"]

    await asyncio.gather(*(one(c) for c in answer.citations))


async def ask(http, key: str, prompt: str, model: str, req) -> Answer:
    data = await http.post_json(
        GEMINI_URL.format(model=model), build_body(prompt), {"x-goog-api-key": key}, "Gemini", secrets=(key,)
    )
    answer = parse(data, model)
    await resolve_links(http, answer)
    return answer
