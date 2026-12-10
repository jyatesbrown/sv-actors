import pytest

from src.inputs import parse_brand, parse_input
from sv_core.errors import ActorError

BASE = {"brand": "Acme Projects", "brandDomains": ["https://www.AcmeProjects.io/"], "prompts": ["best pm tool"]}


def test_defaults():
    req = parse_input(BASE)
    assert req.brand.name == "Acme Projects"
    assert req.brand.domains == ["acmeprojects.io"]
    assert req.engines == ["chatgpt", "perplexity", "gemini", "google_ai_overview"]
    assert req.country == "US" and req.language == "en" and req.repeats == 1
    assert req.keys == {}


def test_competitor_forms():
    b = parse_brand("Trello | trello.com | Atlassian Trello", "c")
    assert b.name == "Trello" and b.domains == ["trello.com"] and b.aliases == ["Atlassian Trello"]
    req = parse_input({**BASE, "competitors": ["Asana | asana.com", {"name": "ClickUp", "aliases": ["Click Up"]}]})
    assert [c.name for c in req.competitors] == ["Asana", "ClickUp"]
    assert req.competitors[1].terms == ["ClickUp", "Click Up"]


def test_prompts_text_and_dedupe():
    req = parse_input({**BASE, "prompts": "best pm tool\nBest PM  tool\n\nasana alternatives"})
    assert req.prompts == ["best pm tool", "asana alternatives"]


def test_engine_aliases_and_keys():
    req = parse_input(
        {
            **BASE,
            "engines": ["openai", "AI Overview"],
            "openaiApiKey": " sk-test ",
            "dataforseoLogin": "me",
            "dataforseoPassword": "pw",
        }
    )
    assert req.engines == ["chatgpt", "google_ai_overview"]
    assert req.keys == {"chatgpt": "sk-test", "google_ai_overview": ("me", "pw")}


@pytest.mark.parametrize(
    "patch",
    [
        {"brand": None},
        {"prompts": []},
        {"engines": ["bing"]},
        {"repeats": 9},
        {"country": "USA"},
        {"brandDomains": ["not a domain"]},
        {"competitors": ["Acme Projects"]},
        {"dataforseoLogin": "me"},
    ],
)
def test_bad_input(patch):
    with pytest.raises(ActorError) as e:
        parse_input({**BASE, **patch})
    assert e.value.code == "INVALID_INPUT"


def test_unknown_country_ok_with_google_location_or_without_aio():
    assert parse_input({**BASE, "country": "XX", "googleLocation": "Iceland"}).google_location == "Iceland"
    assert parse_input({**BASE, "country": "XX", "engines": ["chatgpt"]}).country == "XX"


def test_task_limit():
    with pytest.raises(ActorError) as e:
        parse_input({**BASE, "prompts": [f"q{i}" for i in range(200)], "repeats": 2})
    assert e.value.code == "LIMIT_EXCEEDED"


def test_multiline_prompt_kept_as_written():
    req = parse_input({**BASE, "prompts": ["Compare:\n- Asana\n- Trello", "compare: - asana - trello"]})
    assert req.prompts == ["Compare:\n- Asana\n- Trello"]


def test_unknown_country_checked_only_when_google_runs():
    req = parse_input({**BASE, "country": "XX"})
    from src.inputs import check_google_location

    with pytest.raises(ActorError):
        check_google_location(req)
