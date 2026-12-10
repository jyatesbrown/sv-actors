"""One module per engine. Each ``ask`` returns an Answer or raises EngineError."""

from __future__ import annotations

from dataclasses import dataclass, field
from urllib.parse import urlsplit


@dataclass
class Answer:
    text: str
    citations: list[dict] = field(default_factory=list)  # ordered: {"url", "title", "domain"}
    queries: list[str] = field(default_factory=list)
    model: str | None = None
    shown: bool = True  # False when the engine gave no answer (no AI Overview on the SERP)
    sources_consulted: int | None = None
    organic: list[dict] = field(default_factory=list)  # AI Overview runs only: {"rank", "url", "domain", "title"}
    usage: dict = field(default_factory=dict)
    api_cost_usd: float | None = None
    api_cost_is_estimate: bool = True


def domain_of(url: str | None) -> str | None:
    if not url:
        return None
    try:
        host = urlsplit(url if "://" in url else "https://" + url).hostname
    except ValueError:
        return None
    if not host:
        return None
    host = host.lower().rstrip(".")
    return host[4:] if host.startswith("www.") else host


def add_citation(out: list[dict], url: str | None, title: str | None = None, domain: str | None = None) -> None:
    if not url and not domain:
        return
    if url and any(c["url"] == url for c in out):
        return
    out.append({"url": url, "title": (title or None), "domain": domain or domain_of(url)})
