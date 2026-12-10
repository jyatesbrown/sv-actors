"""Actor entry point: ask each prompt on each engine, analyze brand visibility, one row per answer."""

from __future__ import annotations

import asyncio
import os
from collections import Counter, defaultdict
from datetime import UTC, datetime
from decimal import Decimal

from apify import Actor

from sv_core import runtime
from sv_core.billing import Ledger
from sv_core.errors import INVALID_INPUT, ActorError

from .analyze import analyze
from .config import (
    CONCURRENCY_PER_ENGINE,
    ENGINE_LABELS,
    ENV_KEYS,
    EVENT_BY_ENGINE,
    EVENT_OWN_KEY,
    HARD_LIMITS,
)
from .engines import aio, gemini, openai, perplexity
from .errors import (
    KEY_MISSING,
    OK,
    SKIPPED_CHARGE_LIMIT,
    SKIPPED_TIMEOUT,
    EngineError,
)
from .http import Http, make_client
from .inputs import Request, check_google_location, parse_input

ASK = {"chatgpt": openai.ask, "perplexity": perplexity.ask, "gemini": gemini.ask, "google_ai_overview": aio.ask}
CLEAN = {"perplexity": perplexity.clean_text}
TIMEOUT_MESSAGE = "The run's time limit was reached before this answer finished. Not charged."
LIMIT_MESSAGE = "The run's maximum charge was reached first. Not charged."


def now() -> str:
    return datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def resolve_key(engine: str, req: Request, env=os.environ):
    """(key, source): the user's own key first, then the Actor's key from its environment, else (None, None)."""
    if engine in req.keys:
        return req.keys[engine], "own"
    names = ENV_KEYS[engine]
    values = [env.get(n) for n in names]
    if all(values):
        return (values[0] if len(values) == 1 else tuple(values)), "actor"
    return None, None


class Budget:
    """Keeps answers within the user's maximum charge, counting answers in flight as reserved."""

    def __init__(self, manager=None):
        self.unlimited = True
        self.prices: dict[str, Decimal] = {}
        self.max = Decimal(0)
        self.reserved = Decimal(0)
        self.manager = manager
        self.cond = asyncio.Condition()
        try:
            info = manager.get_pricing_info() if manager else None
        except Exception:  # noqa: BLE001 - local runs without pricing info
            info = None
        if info is not None and getattr(info, "is_pay_per_event", False):
            mx = Decimal(str(info.max_total_charge_usd))
            if mx.is_finite():
                self.unlimited = False
                self.max = mx
                self.prices = {k: Decimal(str(v)) for k, v in (info.per_event_prices or {}).items()}

    def charged(self) -> Decimal:
        try:
            return Decimal(str(self.manager.calculate_total_charged_amount()))
        except Exception:  # noqa: BLE001
            return Decimal(0)

    async def reserve(self, event: str, timeout: float | None = None) -> bool:
        """Hold the event's price. Waits while answers in flight hold the room it needs, since a failed one frees
        its hold; gives up at once when settled charges alone leave no room, or when ``timeout`` runs out."""
        if self.unlimited:
            return True
        price = self.prices.get(event, Decimal(0))
        limit = self.max + Decimal("1e-9")
        async with self.cond:
            while True:
                if self.charged() + price > limit:
                    return False
                if self.charged() + self.reserved + price <= limit:
                    self.reserved += price
                    return True
                try:
                    await asyncio.wait_for(self.cond.wait(), timeout=timeout)
                except TimeoutError:
                    return False

    async def release(self, event: str) -> None:
        if not self.unlimited:
            async with self.cond:
                self.reserved -= self.prices.get(event, Decimal(0))
                self.cond.notify_all()


def base_row(req: Request, i: int, prompt: str, repeat: int, engine: str, source: str | None) -> dict:
    return {
        "prompt": prompt,
        "promptIndex": i + 1,
        "repeat": repeat,
        "engine": engine,
        "engineLabel": ENGINE_LABELS[engine],
        "model": req.models[engine],
        "keySource": source,
        "status": None,
        "message": None,
        "chargedEvent": None,
        "answerShown": None,
        "brand": req.brand.name if req.brand else None,
        "brandMentioned": None,
        "brandMentionCount": None,
        "brandMentionRank": None,
        "brandListPosition": None,
        "brandCited": None,
        "brandCitationRank": None,
        "brandOrganicRank": None,
        "brandContext": None,
        "mentionedBrands": [],
        "competitors": [],
        "citations": [],
        "citedDomains": [],
        "searchQueries": [],
        "sourcesConsulted": None,
        "answerText": None,
        "answerChars": None,
        "usage": None,
        "apiCostUsd": None,
        "apiCostIsEstimate": None,
        "country": req.country,
        "language": req.language,
        "retrievedAt": None,
    }


def fill_row(row: dict, req: Request, engine: str, answer) -> None:
    a = analyze(answer, req.brand, req.competitors, CLEAN.get(engine))
    b = a["brand"] or {}
    row.update(
        status=OK,
        model=answer.model or row["model"],
        answerShown=answer.shown,
        brandMentioned=b.get("mentioned"),
        brandMentionCount=b.get("mentionCount"),
        brandMentionRank=b.get("mentionRank"),
        brandListPosition=b.get("listPosition"),
        brandCited=b.get("cited"),
        brandCitationRank=b.get("citationRank"),
        brandOrganicRank=b.get("organicRank") if engine == "google_ai_overview" else None,
        brandContext=b.get("context"),
        mentionedBrands=a["mentionedBrands"],
        competitors=[
            {
                k: c[k]
                for k in (
                    "name",
                    "mentioned",
                    "mentionCount",
                    "mentionRank",
                    "listPosition",
                    "cited",
                    "citationRank",
                    "organicRank",
                    "context",
                )
            }
            for c in a["competitors"]
        ],
        citations=a["citations"],
        citedDomains=a["citedDomains"],
        searchQueries=answer.queries,
        sourcesConsulted=answer.sources_consulted,
        answerText=answer.text if req.include_answer_text else None,
        answerChars=len(answer.text),
        usage=answer.usage or None,
        apiCostUsd=answer.api_cost_usd,
        apiCostIsEstimate=answer.api_cost_is_estimate if answer.api_cost_usd is not None else None,
    )
    if not answer.shown:
        row["message"] = "Google showed no AI Overview for this query (checked; charged as a check)."
        if req.brand:
            row.update(brandMentioned=False, brandCited=False)


async def run_tasks(http: Http, req: Request, deadline, budget: Budget, keys: dict, on_row) -> list[dict]:
    sems = {e: asyncio.Semaphore(CONCURRENCY_PER_ENGINE) for e in keys}
    dead: dict[str, EngineError] = {}

    async def one(i: int, prompt: str, repeat: int, engine: str) -> dict:
        key, source = keys[engine]
        event = EVENT_OWN_KEY if source == "own" else EVENT_BY_ENGINE[engine]
        row = base_row(req, i, prompt, repeat, engine, source)
        async with sems[engine]:
            if engine in dead:
                err = dead[engine]
                row.update(status=err.status, message=f"Not asked: {err.message}", retrievedAt=now())
                return await on_row(row, None)
            if deadline.expired():
                row.update(status=SKIPPED_TIMEOUT, message=TIMEOUT_MESSAGE, retrievedAt=now())
                return await on_row(row, None)
            if not await budget.reserve(event, timeout=max(1.0, deadline.remaining())):
                if deadline.expired():
                    row.update(status=SKIPPED_TIMEOUT, message=TIMEOUT_MESSAGE, retrievedAt=now())
                    return await on_row(row, None)
                row.update(status=SKIPPED_CHARGE_LIMIT, message=LIMIT_MESSAGE, retrievedAt=now())
                return await on_row(row, None)
            charge = None
            try:
                answer = await asyncio.wait_for(
                    ASK[engine](http, key, prompt, req.models[engine], req), timeout=max(1.0, deadline.remaining())
                )
                fill_row(row, req, engine, answer)
                charge = event
            except TimeoutError:
                row.update(status=SKIPPED_TIMEOUT, message=TIMEOUT_MESSAGE)
            except EngineError as err:
                if err.fatal:
                    dead.setdefault(engine, err)
                row.update(status=err.status, message=err.message + " Not charged.")
            row["retrievedAt"] = now()
            try:
                return await on_row(row, charge)
            finally:
                await budget.release(event)

    jobs = [
        one(i, prompt, r, engine)
        for i, prompt in enumerate(req.prompts)
        for r in range(1, req.repeats + 1)
        for engine in req.engines
        if engine in keys
    ]
    return list(await asyncio.gather(*jobs))


def pct(n: int, d: int) -> float | None:
    return round(100.0 * n / d, 1) if d else None


def mean(xs: list) -> float | None:
    xs = [x for x in xs if x is not None]
    return round(sum(xs) / len(xs), 2) if xs else None


def summarize(rows: list[dict], req: Request) -> dict:
    ok = [r for r in rows if r["status"] == OK]
    names = [b.name for b in req.tracked]
    engines: dict[str, dict] = {}
    for engine in req.engines:
        er = [r for r in ok if r["engine"] == engine]
        shown = [r for r in er if r["answerShown"]]
        vis: dict[str, float | None] = {}
        for n in names:
            vis[n] = pct(sum(1 for r in shown if n in r["mentionedBrands"]), len(shown))
        engines[engine] = {
            "answers": len(er),
            "answersShown": len(shown),
            "brandMentionRate": pct(sum(1 for r in shown if r["brandMentioned"]), len(shown)) if req.brand else None,
            "brandCitationRate": pct(sum(1 for r in shown if r["brandCited"]), len(shown)) if req.brand else None,
            "brandAvgMentionRank": mean([r["brandMentionRank"] for r in shown]) if req.brand else None,
            "brandAvgListPosition": mean([r["brandListPosition"] for r in shown]) if req.brand else None,
            "mentionRateByBrand": vis,
            "apiCostUsd": round(sum(r["apiCostUsd"] or 0 for r in er), 6),
        }
    all_shown = [r for r in ok if r["answerShown"]]
    sov_counts = Counter(n for r in all_shown for n in r["mentionedBrands"])
    total_mentions = sum(sov_counts.values())
    domains = Counter(d for r in all_shown for d in r["citedDomains"])
    by_prompt = defaultdict(dict)
    for r in ok:
        if req.brand:
            cell = by_prompt[r["prompt"]].setdefault(r["engine"], {"answers": 0, "mentioned": 0})
            cell["answers"] += 1
            cell["mentioned"] += int(bool(r["brandMentioned"]))
    return {
        "type": "summary",
        "brand": req.brand.name if req.brand else None,
        "competitors": [c.name for c in req.competitors],
        "prompts": len(req.prompts),
        "repeats": req.repeats,
        "answersRequested": len(rows),
        "answersOk": len(ok),
        "statuses": dict(sorted(Counter(r["status"] for r in rows).items())),
        "chargedEvents": dict(sorted(Counter(r["chargedEvent"] for r in rows if r["chargedEvent"]).items())),
        "engines": engines,
        "apiCostUsd": round(sum(r["apiCostUsd"] or 0 for r in ok), 6),
        "shareOfVoice": {n: pct(sov_counts.get(n, 0), total_mentions) for n in names} if total_mentions else {},
        "topCitedDomains": [{"domain": d, "answers": c} for d, c in domains.most_common(25)],
        "brandByPrompt": dict(by_prompt) if req.brand else None,
        "finishedAt": now(),
    }


async def process(raw: dict, ledger: Ledger, client=None, env=None) -> dict:
    req = parse_input(raw)
    if req.health_check:
        raise ActorError(INVALID_INPUT, "Health checks are not offered for this Actor.", "Remove healthCheck.")
    env = os.environ if env is None else env
    keys: dict = {}
    skipped: dict[str, str] = {}
    for engine in req.engines:
        key, source = resolve_key(engine, req, env)
        if key is None:
            skipped[engine] = KEY_MISSING
        else:
            keys[engine] = (key, source)
    if not keys:
        raise ActorError(
            INVALID_INPUT,
            f"No API key for any selected engine ({', '.join(req.engines)}).",
            "Add your own key for at least one engine (openaiApiKey, perplexityApiKey, geminiApiKey, or "
            "dataforseoLogin + dataforseoPassword). Nothing was charged.",
        )
    if "google_ai_overview" in keys:
        check_google_location(req)
    for engine in skipped:
        Actor.log.warning(f"Skipping {ENGINE_LABELS[engine]}: no API key given for it.")
    deadline = runtime.run_deadline(HARD_LIMITS)
    try:
        manager = Actor.get_charging_manager()
    except Exception:  # noqa: BLE001
        manager = None
    budget = Budget(manager)
    own = client is None
    client = client or make_client()
    http = Http(client)
    lock = asyncio.Lock()

    async def on_row(row: dict, event: str | None) -> dict:
        # Push first, then charge, so every charged answer is already in the dataset.
        async with lock:
            if event:
                row["chargedEvent"] = event
            await Actor.push_data(row)
            if event:
                await Actor.charge(event_name=event, count=1)
        return row

    try:
        rows = await run_tasks(http, req, deadline, budget, keys, on_row)
    finally:
        if own:
            await client.aclose()
    summary = summarize(rows, req)
    summary["enginesSkippedNoKey"] = sorted(skipped)
    summary["requests"] = http.requests
    summary["retries"] = http.retries
    await Actor.set_value("OUTPUT", summary)
    Actor.log.info(
        f"{len(rows)} answers requested, {summary['answersOk']} OK, statuses {summary['statuses']}, "
        f"charged {summary['chargedEvents']}"
    )
    return {**summary, "rows": rows}


async def main() -> None:
    await runtime.run_actor(process)
