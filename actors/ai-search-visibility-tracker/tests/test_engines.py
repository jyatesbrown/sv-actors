import pytest

from conftest import load
from src.engines import aio, gemini, openai, perplexity
from src.errors import EngineError


def test_openai_parse():
    a = openai.parse(load("openai.json"), "gpt-6-luna")
    assert a.text.startswith("Here are strong picks")
    assert [c["domain"] for c in a.citations] == ["asana.com", "acmeprojects.io", "zapier.com"]
    assert a.queries == ["best project management software small teams 2026"]
    assert a.sources_consulted == 3
    assert a.api_cost_usd == pytest.approx(0.01 + 9200 * 0.10 / 1e6 + 640 * 0.50 / 1e6)


def test_openai_body_location_and_reasoning():
    b = openai.build_body("q", "gpt-6-luna", "US", "Florida", "Stuart")
    assert b["tools"][0]["user_location"] == {
        "type": "approximate",
        "country": "US",
        "region": "Florida",
        "city": "Stuart",
    }
    assert b["reasoning"] == {"effort": "low"} and b["store"] is False
    assert "reasoning" not in openai.build_body("q", "custom-model", "US", None, None)


def test_perplexity_markers_map_to_results():
    a = perplexity.parse(load("perplexity.json"), "perplexity/sonar")
    assert [c["domain"] for c in a.citations] == ["trello.com", "forbes.com", "blog.acmeprojects.io"]
    assert a.api_cost_usd == 0.003825 and a.api_cost_is_estimate is False
    assert "[web:" not in perplexity.clean_text(a.text)


def test_gemini_parse_orders_by_support():
    a = gemini.parse(load("gemini.json"), "gemini-3.1-flash-lite")
    assert [c["domain"] for c in a.citations] == ["monday.com", "asana.com", "pcmag.com"]
    assert len(a.queries) == 2
    assert a.api_cost_usd == pytest.approx(2 * 0.014 + 1512 * 0.25 / 1e6 + 60 * 1.5 / 1e6)


def test_gemini_blocked():
    with pytest.raises(EngineError):
        gemini.parse({"promptFeedback": {"blockReason": "SAFETY"}}, "gemini-3.1-flash-lite")


def test_aio_parse():
    a = aio.parse(load("dataforseo.json"))
    assert a.shown and "Asana" in a.text
    assert [c["domain"] for c in a.citations] == ["asana.com", "techradar.com"]
    assert [o["domain"] for o in a.organic] == ["forbes.com", "acmeprojects.io"]
    assert a.api_cost_usd == 0.004


def test_aio_absent_and_auth_error():
    a = aio.parse(load("dataforseo-no-aio.json"))
    assert a.shown is False and a.text == "" and a.organic[0]["rank"] == 1
    with pytest.raises(EngineError) as e:
        aio.parse({"status_code": 40100, "status_message": "You are not authorized."})
    assert e.value.status == "KEY_INVALID" and e.value.fatal


def test_aio_location_name():
    from src.inputs import parse_input

    req = parse_input({"brand": "A", "prompts": ["best crm"], "country": "us", "city": "Austin", "region": "Texas"})
    assert aio.location_name(req) == "Austin,Texas,United States"
    req = parse_input({"brand": "A", "prompts": ["best crm"], "country": "DE"})
    assert aio.build_body("q", req)[0]["location_name"] == "Germany"


def test_uncited_sources_are_not_citations():
    data = load("gemini.json")
    data["candidates"][0]["groundingMetadata"]["groundingChunks"].append(
        {"web": {"uri": "https://x", "title": "trello.com"}}
    )
    a = gemini.parse(data, "gemini-3.1-flash-lite")
    assert "trello.com" not in [c["domain"] for c in a.citations] and a.sources_consulted == 4
    p = load("perplexity.json")
    p["output"][1]["content"][0]["text"] = "Trello is the easiest start."
    a = perplexity.parse(p, "perplexity/sonar")
    assert a.citations == [] and a.sources_consulted == 3


def test_openai_forces_web_search():
    assert openai.build_body("q", "gpt-6-luna", "US", None, None)["tool_choice"] == "required"


def test_aio_query_level_error_is_not_fatal():
    with pytest.raises(EngineError) as e:
        aio.parse({"status_code": 20000, "tasks": [{"status_code": 40102, "status_message": "No Search Results."}]})
    assert e.value.status == "ENGINE_ERROR" and not e.value.fatal
