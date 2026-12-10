"""Brand analysis of one answer: mentions, order, list position, context and citations."""

from __future__ import annotations

import re

from .config import CONTEXT_CHARS, MAX_CITATIONS
from .engines import Answer
from .inputs import Brand

ITEM_RE = re.compile(r"^[ \t]*(?:#{1,6}\s*)?(?:\*\*)?(?:\d{1,2}[.)]|[-*•+])\s+\S")
HEADING_RE = re.compile(r"^\s{0,3}#{1,6}\s")
MD_LINK_RE = re.compile(r"\[((?:[^\[\]]|\[[^\]]*\])*)\]\((?:[^()\s]|\([^)]*\))*\)")
SENT_END = re.compile(r"[.!?\n]")


def term_pattern(term: str) -> re.Pattern:
    """Whole-word, case-insensitive match; tolerant of spaces vs hyphens inside multi-word names."""
    parts = [re.escape(p) for p in re.split(r"[\s\-]+", term.strip()) if p]
    body = r"[\s\-]+".join(parts)
    return re.compile(rf"(?<![\w@-]){body}(?![\w-]|\.[a-z])", re.IGNORECASE)


def visible_text(text: str) -> str:
    """Markdown link targets removed, so a URL in a link does not count as a mention by name."""
    return MD_LINK_RE.sub(lambda m: m.group(1), text)


def find_mentions(text: str, brand: Brand) -> list[int]:
    starts: set[int] = set()
    for t in brand.terms:
        starts.update(m.start() for m in term_pattern(t).finditer(text))
    return sorted(starts)


def list_items(text: str) -> list[tuple[int, int, int, str]]:
    """(list number, position in list, start offset, line) for each list item line.

    A list is a run of item lines; a heading or an unindented paragraph line after a blank line starts a new one.
    """
    out = []
    list_no, pos, offset, blank, base = 0, 0, 0, True, 0
    for line in text.splitlines(keepends=True):
        stripped = line.strip()
        indent = len(line.expandtabs(4)) - len(line.expandtabs(4).lstrip())
        if ITEM_RE.match(line) and not (pos and indent > base + 1):
            if pos == 0:
                list_no += 1
                base = indent
            pos += 1
            out.append((list_no, pos, offset, line))
        elif ITEM_RE.match(line):
            pass  # nested item under the current one: not a peer recommendation
        elif HEADING_RE.match(line) or (stripped and blank and not line[:1].isspace() and pos):
            pos = 0
        blank = not stripped
        offset += len(line)
    return out


def context_at(text: str, start: int) -> str:
    left = max((m.end() for m in SENT_END.finditer(text, 0, start)), default=0)
    m = SENT_END.search(text, start)
    right = m.end() if m else len(text)
    snippet = " ".join(text[left:right].split())
    if len(snippet) > CONTEXT_CHARS:
        rel = max(0, start - left - CONTEXT_CHARS // 2)
        snippet = snippet[rel : rel + CONTEXT_CHARS].strip()
    return snippet


def domain_matches(domain: str | None, brand_domains: list[str]) -> bool:
    if not domain:
        return False
    return any(domain == d or domain.endswith("." + d) for d in brand_domains)


def brand_result(text: str, items, citations: list[dict], organic: list[dict], brand: Brand) -> dict:
    hits = find_mentions(text, brand)
    list_pos = None
    for _, pos, _off, line in items:
        if find_mentions(line, brand):
            list_pos = pos
            break
    cite_rank = next((i for i, c in enumerate(citations, 1) if domain_matches(c.get("domain"), brand.domains)), None)
    org_rank = next((o.get("rank") for o in organic if domain_matches(o.get("domain"), brand.domains)), None)
    return {
        "name": brand.name,
        "mentioned": bool(hits),
        "mentionCount": len(hits),
        "firstMentionAt": hits[0] if hits else None,
        "listPosition": list_pos,
        "context": context_at(text, hits[0]) if hits else None,
        "cited": cite_rank is not None,
        "citationRank": cite_rank,
        "citationCount": sum(1 for c in citations if domain_matches(c.get("domain"), brand.domains)),
        "organicRank": org_rank,
    }


def analyze(answer: Answer, brand: Brand | None, competitors: list[Brand], clean=None) -> dict:
    text = visible_text(clean(answer.text) if clean else answer.text)
    items = list_items(text)
    citations = answer.citations[:MAX_CITATIONS]
    tracked = [b for b in [brand, *competitors] if b]
    results = [brand_result(text, items, citations, answer.organic, b) for b in tracked]
    mentioned = sorted((r for r in results if r["mentioned"]), key=lambda r: r["firstMentionAt"])
    for rank, r in enumerate(mentioned, 1):
        r["mentionRank"] = rank
    for r in results:
        r.setdefault("mentionRank", None)
    own = results[0] if brand else None
    comps = results[1:] if brand else results
    return {
        "brand": own,
        "competitors": comps,
        "mentionedBrands": [r["name"] for r in mentioned],
        "citations": [{"rank": i, **c} for i, c in enumerate(citations, 1)],
        "citedDomains": list(dict.fromkeys(c["domain"] for c in citations if c.get("domain"))),
        "listItems": len(items),
    }
