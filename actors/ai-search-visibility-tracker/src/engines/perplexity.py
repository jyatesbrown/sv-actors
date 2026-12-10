"""Perplexity: Sonar through the Agent API (Sonar chat completions ended 2026-09-27) with web_search."""

from __future__ import annotations

import re

from ..config import PERPLEXITY_URL
from ..errors import ENGINE_ERROR, EngineError
from . import Answer, add_citation

MARKER_RE = re.compile(r"\[(?:web:)?(\d{1,3})\]")
INSTRUCTIONS = "Use web_search before answering. Answer the question directly."


def build_body(prompt: str, model: str) -> dict:
    return {"model": model, "input": prompt, "tools": [{"type": "web_search"}], "instructions": INSTRUCTIONS}


def parse(data: dict, model: str) -> Answer:
    if not isinstance(data, dict):
        raise EngineError(ENGINE_ERROR, "Perplexity answer was not an object.")
    if data.get("status") in ("failed", "cancelled"):
        raise EngineError(ENGINE_ERROR, f"Perplexity response status {data.get('status')!r}.")
    results: list[dict] = []
    queries: list[str] = []
    texts: list[str] = []
    annotated: list[tuple[int, str, str | None]] = []
    for item in data.get("output") or []:
        kind = item.get("type")
        if kind == "search_results":
            for q in item.get("queries") or []:
                if q and q not in queries:
                    queries.append(q)
            results.extend(r for r in item.get("results") or [] if isinstance(r, dict))
        elif kind == "message":
            for part in item.get("content") or []:
                if part.get("type") == "output_text":
                    offset = sum(len(t) + 2 for t in texts)
                    texts.append(part.get("text") or "")
                    for ann in part.get("annotations") or []:
                        if ann.get("url"):
                            annotated.append((offset + int(ann.get("start_index") or 0), ann["url"], ann.get("title")))
    # Legacy Sonar shape, in case the alias still serves it.
    if not texts and data.get("choices"):
        texts = [((data["choices"][0] or {}).get("message") or {}).get("content") or ""]
        results = [r for r in data.get("search_results") or [] if isinstance(r, dict)] or [
            {"url": u} for u in data.get("citations") or []
        ]
    text = "\n\n".join(texts).strip()
    if not text:
        raise EngineError(ENGINE_ERROR, "Perplexity returned no answer text.")

    by_id: dict[str, dict] = {}
    for i, r in enumerate(results, 1):
        by_id.setdefault(str(r.get("id")), r)
        by_id.setdefault(str(i), r)
    citations: list[dict] = []
    if annotated:
        for _, url, title in sorted(annotated, key=lambda a: a[0]):
            add_citation(citations, url, title)
    else:
        for m in MARKER_RE.finditer(text):
            r = by_id.get(m.group(1))
            if r:
                add_citation(citations, r.get("url"), r.get("title"))
        if not citations:
            for r in results:
                add_citation(citations, r.get("url"), r.get("title"))
    usage = data.get("usage") or {}
    cost = (usage.get("cost") or {}).get("total_cost") if isinstance(usage.get("cost"), dict) else None
    return Answer(
        text=text,
        citations=citations,
        queries=queries,
        model=data.get("model") or model,
        sources_consulted=len(results) or None,
        usage={"inputTokens": usage.get("input_tokens"), "outputTokens": usage.get("output_tokens")},
        api_cost_usd=float(cost) if cost is not None else None,
        api_cost_is_estimate=cost is None,
    )


def clean_text(text: str) -> str:
    """Answer text without [web:N] markers (they would otherwise split brand names in rare cases)."""
    return MARKER_RE.sub("", text)


async def ask(http, key: str, prompt: str, model: str, req) -> Answer:
    data = await http.post_json(
        PERPLEXITY_URL, build_body(prompt, model), {"Authorization": f"Bearer {key}"}, "Perplexity", secrets=(key,)
    )
    return parse(data, model)
