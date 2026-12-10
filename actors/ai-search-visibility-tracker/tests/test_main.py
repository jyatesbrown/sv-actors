import httpx
import pytest

from conftest import FakeActor, engine_client, load
from src import main
from sv_core.billing import Ledger
from sv_core.errors import ActorError

INPUT = {
    "brand": "Acme Projects",
    "brandDomains": ["acmeprojects.io"],
    "competitors": ["Asana | asana.com", "Trello | trello.com", "monday.com | monday.com"],
    "prompts": ["best project management software for small teams", "asana alternatives"],
}
ENV = {
    "OPENAI_API_KEY": "sk-actor-key-123456",
    "PERPLEXITY_API_KEY": "pplx-actor-123456",
    "GEMINI_API_KEY": "AIzaActorKey1234567890",
    "DATAFORSEO_LOGIN": "actor@example.com",
    "DATAFORSEO_PASSWORD": "pw",
}
PRICES = {
    "chatgpt-answer": 0.03,
    "perplexity-answer": 0.02,
    "gemini-answer": 0.05,
    "ai-overview-check": 0.01,
    "own-key-answer": 0.003,
}


async def run(raw, env=ENV, client=None):
    return await main.process(raw, Ledger(), client=client or engine_client(), env=env)


async def test_actor_keys_all_engines(fake_actor):
    out = await run(INPUT)
    rows = out["rows"]
    assert len(rows) == 8 and all(r["status"] == "OK" for r in rows)
    assert sorted(fake_actor.charges) == sorted(
        ["chatgpt-answer", "perplexity-answer", "gemini-answer", "ai-overview-check"] * 2
    )
    assert len(fake_actor.pushed) == 8
    by = {r["engine"]: r for r in rows if r["promptIndex"] == 1}
    assert by["chatgpt"]["brandMentioned"] and by["chatgpt"]["brandListPosition"] == 3
    assert by["chatgpt"]["brandCitationRank"] == 2
    assert by["perplexity"]["brandMentioned"] and by["perplexity"]["brandCited"]
    assert by["gemini"]["brandMentioned"] is False
    assert by["gemini"]["citations"][0]["url"] == "https://monday.com/blog/pm"
    assert by["google_ai_overview"]["brandMentioned"] is False and by["google_ai_overview"]["brandOrganicRank"] == 2
    assert by["gemini"]["mentionedBrands"] == ["monday.com", "Asana", "Trello"]
    s = fake_actor.records["OUTPUT"]
    assert s["engines"]["chatgpt"]["brandMentionRate"] == 100.0
    assert s["engines"]["gemini"]["brandMentionRate"] == 0.0
    assert s["shareOfVoice"]["Asana"] > 0
    assert s["engines"]["perplexity"]["apiCostUsd"] == pytest.approx(2 * 0.003825)
    assert s["topCitedDomains"][0]["answers"] >= 2
    assert s["brandByPrompt"][INPUT["prompts"][0]]["chatgpt"] == {"answers": 1, "mentioned": 1}


async def test_own_keys_charge_own_key_event_and_skip_missing(fake_actor):
    log = []
    out = await run(
        {**INPUT, "engines": ["chatgpt", "perplexity"], "openaiApiKey": "sk-user-abcdef"},
        env={},
        client=engine_client(log=log),
    )
    assert {r["engine"] for r in out["rows"]} == {"chatgpt"}
    assert fake_actor.charges == ["own-key-answer", "own-key-answer"]
    assert out["enginesSkippedNoKey"] == ["perplexity"]
    assert log[0].headers["authorization"] == "Bearer sk-user-abcdef"


async def test_no_keys_fails_without_charge(fake_actor):
    with pytest.raises(ActorError) as e:
        await run(INPUT, env={})
    assert e.value.code == "INVALID_INPUT" and fake_actor.charges == []


async def test_bad_user_key_stops_engine_not_charged_and_redacted(fake_actor):
    calls = []

    def refuse(request):
        calls.append(1)
        return httpx.Response(401, json={"error": {"message": "Incorrect API key provided: sk-user-abcdef."}})

    out = await run(
        {**INPUT, "engines": ["chatgpt"], "openaiApiKey": "sk-user-abcdef"},
        env={},
        client=engine_client({"api.openai.com": refuse}),
    )
    assert [r["status"] for r in out["rows"]] == ["KEY_INVALID", "KEY_INVALID"]
    assert fake_actor.charges == []
    assert all("sk-user" not in r["message"] for r in out["rows"])
    assert len(calls) <= 2


async def test_server_errors_retry_then_row_error(fake_actor, monkeypatch):
    real = main.Http
    monkeypatch.setattr(main, "Http", lambda c: real(c, pauses=(0, 0)))
    out = await run(
        {**INPUT, "engines": ["perplexity"]}, client=engine_client({"api.perplexity.ai": (503, {"error": "busy"})})
    )
    assert {r["status"] for r in out["rows"]} == {"ENGINE_ERROR"}
    assert fake_actor.charges == []


async def test_charge_limit(monkeypatch):
    fake = FakeActor(max_usd=0.07, prices=PRICES)
    monkeypatch.setattr(main, "Actor", fake)
    out = await main.process(
        {**INPUT, "engines": ["chatgpt"], "prompts": ["best crm", "best erp", "best hr app"]},
        Ledger(),
        client=engine_client(),
        env=ENV,
    )
    statuses = sorted(r["status"] for r in out["rows"])
    assert statuses == ["OK", "OK", "SKIPPED_CHARGE_LIMIT"]
    assert fake.charges == ["chatgpt-answer", "chatgpt-answer"]


async def test_no_ai_overview_is_a_charged_check(fake_actor):
    out = await run(
        {**INPUT, "engines": ["aio"]},
        client=engine_client({"api.dataforseo.com": (200, load("dataforseo-no-aio.json"))}),
    )
    r = out["rows"][0]
    assert r["status"] == "OK" and r["answerShown"] is False and r["brandMentioned"] is False
    assert r["brandOrganicRank"] == 1
    assert fake_actor.charges == ["ai-overview-check", "ai-overview-check"]
    assert fake_actor.records["OUTPUT"]["engines"]["google_ai_overview"]["brandMentionRate"] is None


async def test_google_location_not_required_when_google_has_no_key(fake_actor):
    out = await run({**INPUT, "country": "IS", "openaiApiKey": "sk-user-abcdef"}, env={})
    assert {r["engine"] for r in out["rows"]} == {"chatgpt"}


async def test_google_location_required_when_google_runs(fake_actor):
    with pytest.raises(ActorError):
        await run({**INPUT, "country": "IS"})


async def test_failed_answer_frees_its_hold_for_a_waiting_one(monkeypatch):
    import asyncio

    fake = FakeActor(max_usd=0.05, prices=PRICES)
    monkeypatch.setattr(main, "Actor", fake)

    async def handler(request):
        if request.url.host == "generativelanguage.googleapis.com":
            await asyncio.sleep(0.05)
            return httpx.Response(401, json={"error": {"message": "API key not valid"}})
        return httpx.Response(200, json=load("openai.json"))

    client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    out = await main.process(
        {**INPUT, "engines": ["gemini", "chatgpt"], "prompts": ["best crm"]}, Ledger(), client=client, env=ENV
    )
    statuses = {r["engine"]: r["status"] for r in out["rows"]}
    assert statuses == {"gemini": "KEY_INVALID", "chatgpt": "OK"}
    assert fake.charges == ["chatgpt-answer"]


async def test_one_failed_google_query_does_not_stop_the_rest(fake_actor):
    def answer(request):
        body = request.content.decode()
        if "asana alternatives" in body:
            return httpx.Response(
                200,
                json={"status_code": 20000, "tasks": [{"status_code": 40102, "status_message": "No Search Results."}]},
            )
        return httpx.Response(200, json=load("dataforseo.json"))

    out = await run({**INPUT, "engines": ["google_ai_overview"]}, client=engine_client({"api.dataforseo.com": answer}))
    assert sorted(r["status"] for r in out["rows"]) == ["ENGINE_ERROR", "OK"]
