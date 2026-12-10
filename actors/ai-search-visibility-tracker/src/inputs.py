"""Input parsing and validation. Bad or over-limit input fails here, before any request and with no charge."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any

from sv_core.errors import INVALID_INPUT, ActorError

from .config import (
    DEFAULT_MODELS,
    ENGINES,
    MAX_ALIASES,
    MAX_COMPETITORS,
    MAX_PROMPT_CHARS,
    MAX_PROMPTS,
    MAX_REPEATS,
    MAX_TASKS,
)
from .errors import LIMIT_EXCEEDED

ENGINE_ALIASES = {
    "chatgpt": "chatgpt",
    "openai": "chatgpt",
    "perplexity": "perplexity",
    "gemini": "gemini",
    "google_ai_overview": "google_ai_overview",
    "ai_overview": "google_ai_overview",
    "aio": "google_ai_overview",
    "google": "google_ai_overview",
}
DOMAIN_RE = re.compile(r"^(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,63}$")


def bad(message: str, fix: str, **details: Any) -> ActorError:
    return ActorError(INVALID_INPUT, message, fix, **details)


@dataclass
class Brand:
    name: str
    aliases: list[str] = field(default_factory=list)
    domains: list[str] = field(default_factory=list)

    @property
    def terms(self) -> list[str]:
        """Names to look for in answer text: the name, aliases and the domains themselves."""
        seen: list[str] = []
        for t in [self.name, *self.aliases, *self.domains]:
            if t and t.lower() not in (s.lower() for s in seen):
                seen.append(t)
        return seen


@dataclass
class Request:
    brand: Brand | None = None
    competitors: list[Brand] = field(default_factory=list)
    prompts: list[str] = field(default_factory=list)
    engines: list[str] = field(default_factory=lambda: list(ENGINES))
    repeats: int = 1
    country: str = "US"
    region: str | None = None
    city: str | None = None
    language: str = "en"
    google_location: str | None = None
    include_answer_text: bool = True
    models: dict[str, str] = field(default_factory=lambda: dict(DEFAULT_MODELS))
    keys: dict[str, Any] = field(default_factory=dict)  # engine -> user key (str, or (login, password))
    health_check: dict | None = None

    @property
    def tracked(self) -> list[Brand]:
        return [self.brand, *self.competitors] if self.brand else list(self.competitors)


def normalize_domain(value: Any, where: str) -> str:
    text = str(value).strip().lower()
    text = re.sub(r"^[a-z][a-z0-9+.-]*://", "", text)
    text = text.split("/")[0].split("?")[0].split("#")[0].split(":")[0]
    if text.startswith("www."):
        text = text[4:]
    if not DOMAIN_RE.match(text):
        raise bad(f"{where} {value!r} is not a domain.", 'Give a bare domain like "example.com".')
    return text


def _str_list(value: Any, where: str, limit: int) -> list[str]:
    if value is None or value == "":
        return []
    if isinstance(value, str):
        value = [v for v in re.split(r"[\n,]", value)]
    if not isinstance(value, list):
        raise bad(f"{where} must be a list of strings.", f'Use ["a", "b"] for {where}.')
    out = [str(v).strip() for v in value if v is not None and str(v).strip()]
    if len(out) > limit:
        raise bad(f"{where} has {len(out)} items; the limit is {limit}.", f"Keep the {limit} most useful.")
    return out


def parse_brand(raw: Any, where: str, aliases: Any = None, domains: Any = None) -> Brand:
    """A brand is "Name", "Name | domain.com" or {"name", "aliases", "domains"}."""
    if isinstance(raw, str):
        parts = [p.strip() for p in raw.split("|")]
        name = parts[0]
        extra = [p for p in parts[1:] if p]
        raw = {"name": name, "domains": [p for p in extra if "." in p], "aliases": [p for p in extra if "." not in p]}
    if not isinstance(raw, dict):
        raise bad(f"{where} must be a name or an object.", 'Use "Acme" or {"name": "Acme"}.')
    name = str(raw.get("name") or "").strip()
    if not name or len(name) > 100:
        raise bad(f"{where} needs a name of 1-100 characters.", 'Give the brand as people write it, e.g. "Acme".')
    al = _str_list(raw.get("aliases") if aliases is None else aliases, f"{where}.aliases", MAX_ALIASES)
    dom = [
        normalize_domain(d, f"{where}.domains")
        for d in _str_list(raw.get("domains") if domains is None else domains, f"{where}.domains", MAX_ALIASES)
    ]
    for a in al:
        if len(a) < 2:
            raise bad(f"{where}.aliases has {a!r}; aliases need 2+ characters.", "Drop very short aliases.")
    return Brand(name, al, list(dict.fromkeys(dom)))


def _bool(raw: dict, key: str, default: bool) -> bool:
    v = raw.get(key)
    if v is None:
        return default
    if isinstance(v, bool):
        return v
    raise bad(f"{key} must be true or false, got {v!r}.", f"Set {key} to true or false.")


def _opt_str(raw: dict, key: str, max_len: int = 100) -> str | None:
    v = raw.get(key)
    if v is None or str(v).strip() == "":
        return None
    v = str(v).strip()
    if len(v) > max_len:
        raise bad(f"{key} is too long ({len(v)} characters).", f"Keep {key} under {max_len} characters.")
    return v


def parse_engines(value: Any) -> list[str]:
    if value is None or value == []:
        return list(ENGINES)
    if isinstance(value, str):
        value = [value]
    if not isinstance(value, list):
        raise bad("engines must be a list.", f"Use any of {list(ENGINES)}.")
    out: list[str] = []
    for v in value:
        key = ENGINE_ALIASES.get(str(v).strip().lower().replace("-", "_").replace(" ", "_"))
        if key is None:
            raise bad(f"Unknown engine {v!r}.", f"Use any of {list(ENGINES)}.")
        if key not in out:
            out.append(key)
    return out


def parse_keys(raw: dict) -> dict[str, Any]:
    keys: dict[str, Any] = {}
    fields = (("chatgpt", "openaiApiKey"), ("perplexity", "perplexityApiKey"), ("gemini", "geminiApiKey"))
    for engine, field_name in fields:
        v = _opt_str(raw, field_name, 500)
        if v:
            keys[engine] = v
    login, password = _opt_str(raw, "dataforseoLogin", 200), _opt_str(raw, "dataforseoPassword", 200)
    if bool(login) != bool(password):
        raise bad("Give both dataforseoLogin and dataforseoPassword, or neither.", "Fill in both DataForSEO fields.")
    if login:
        keys["google_ai_overview"] = (login, password)
    return keys


def parse_input(raw: dict[str, Any] | None) -> Request:
    raw = raw or {}
    if raw.get("healthCheck"):
        return Request(health_check=raw["healthCheck"])
    req = Request()
    if raw.get("brand") in (None, "") and not raw.get("competitors"):
        raise bad("brand is required.", 'Give the brand to track, e.g. "brand": "Acme", "brandDomains": ["acme.com"].')
    if raw.get("brand") not in (None, ""):
        req.brand = parse_brand(raw["brand"], "brand", raw.get("brandAliases"), raw.get("brandDomains"))
    comps = raw.get("competitors") or []
    if isinstance(comps, str):
        comps = [c for c in comps.splitlines() if c.strip()]
    if not isinstance(comps, list):
        raise bad("competitors must be a list.", 'Use ["Rival A | rivala.com", {"name": "Rival B"}].')
    if len(comps) > MAX_COMPETITORS:
        raise bad(f"{len(comps)} competitors given; the limit is {MAX_COMPETITORS}.", "Keep the closest rivals.")
    req.competitors = [parse_brand(c, f"competitors[{i}]") for i, c in enumerate(comps)]
    names = [b.name.lower() for b in req.tracked]
    if len(names) != len(set(names)):
        raise bad("A brand name appears twice in brand and competitors.", "Give each brand once.")

    prompts = raw.get("prompts")
    if isinstance(prompts, str):
        prompts = [p for p in prompts.splitlines() if p.strip()]
    if not isinstance(prompts, list) or not prompts:
        raise bad(
            "prompts must be a non-empty list.",
            'Give the questions buyers ask, like ["best project management tool for small teams"].',
        )
    clean: list[str] = []
    seen: set[str] = set()
    for i, p in enumerate(prompts):
        text = str(p or "").strip()
        if not 2 <= len(text) <= MAX_PROMPT_CHARS:
            raise bad(f"prompts[{i}] must be 2-{MAX_PROMPT_CHARS} characters.", "Shorten or remove that prompt.")
        norm = " ".join(text.split()).lower()
        if norm not in seen:
            seen.add(norm)
            clean.append(text)
    if len(clean) > MAX_PROMPTS:
        raise ActorError(
            LIMIT_EXCEEDED,
            f"{len(clean)} prompts were given; the limit is {MAX_PROMPTS} per run.",
            f"Split the prompts into runs of at most {MAX_PROMPTS}. Nothing was charged.",
        )
    req.prompts = clean
    req.engines = parse_engines(raw.get("engines"))

    rep = raw.get("repeats", 1)
    if isinstance(rep, bool) or not isinstance(rep, int | float) or int(rep) != rep or not 1 <= rep <= MAX_REPEATS:
        raise bad(f"repeats must be a whole number from 1 to {MAX_REPEATS}.", "Use 1, or 3 to average out variation.")
    req.repeats = int(rep)
    tasks = len(req.prompts) * len(req.engines) * req.repeats
    if tasks > MAX_TASKS:
        raise ActorError(
            LIMIT_EXCEEDED,
            f"{tasks} answers requested (prompts x engines x repeats); the limit is {MAX_TASKS} per run.",
            "Use fewer prompts, engines or repeats per run. Nothing was charged.",
            answers=tasks,
            maxAnswers=MAX_TASKS,
        )

    country = (_opt_str(raw, "country", 2) or "US").upper()
    if not re.fullmatch(r"[A-Z]{2}", country):
        raise bad(f"country must be a 2-letter code, got {country!r}.", 'Use "US", "GB", "DE", ...')
    req.country = country
    req.region = _opt_str(raw, "region")
    req.city = _opt_str(raw, "city")
    lang = (_opt_str(raw, "language", 5) or "en").lower()
    if not re.fullmatch(r"[a-z]{2}(-[a-z]{2})?", lang):
        raise bad(f"language must be a code like en or pt-br, got {lang!r}.", 'Use "en".')
    req.language = lang
    req.google_location = _opt_str(raw, "googleLocation", 200)
    req.include_answer_text = _bool(raw, "includeAnswerText", True)
    for engine, key in (("chatgpt", "openaiModel"), ("perplexity", "perplexityModel"), ("gemini", "geminiModel")):
        m = _opt_str(raw, key, 80)
        if m:
            if not re.fullmatch(r"[A-Za-z0-9._/:-]+", m):
                raise bad(f"{key} {m!r} is not a model id.", f"Leave {key} empty for {DEFAULT_MODELS[engine]}.")
            req.models[engine] = m
    req.keys = parse_keys(raw)
    return req


def check_google_location(req: Request) -> None:
    """Called only when Google AI Overview will actually run (a key is available for it)."""
    from .engines.aio import location_name

    if not location_name(req):
        raise bad(
            f"No Google location is known for country {req.country}.",
            'Set googleLocation in DataForSEO form, e.g. "Iceland" or "Austin,Texas,United States", '
            "or leave google_ai_overview out of engines.",
        )
