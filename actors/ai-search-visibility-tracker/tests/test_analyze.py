from src.analyze import analyze, find_mentions, list_items
from src.engines import Answer
from src.inputs import Brand

ACME = Brand("Acme Projects", ["AcmePM"], ["acmeprojects.io"])
TRELLO = Brand("Trello", [], ["trello.com"])
ASANA = Brand("Asana", [], ["asana.com"])


def test_mentions_word_boundaries_and_hyphens():
    assert find_mentions("Try acme-projects today", ACME) == [4]
    assert find_mentions("Acme Projects' timeline", ACME) == [0]
    assert find_mentions("ProAcme Projects", ACME) == []
    assert find_mentions("see www.acmeprojects.io now", ACME) == [8]
    assert find_mentions("Asana's boards; asanas", ASANA) == [0]


def test_link_targets_do_not_count():
    a = Answer(text="Read [this review](https://acmeprojects.io/x) of Trello.", citations=[])
    r = analyze(a, ACME, [TRELLO])
    assert r["brand"]["mentioned"] is False
    assert r["mentionedBrands"] == ["Trello"]


def test_list_position_and_rank():
    text = "Intro.\n\n1. **Asana** - big\n2. Trello - simple\n3. Acme Projects - new\n\nAlso Acme Projects again."
    a = Answer(
        text=text, citations=[{"url": "https://app.acmeprojects.io/a", "title": None, "domain": "app.acmeprojects.io"}]
    )
    r = analyze(a, ACME, [TRELLO, ASANA])
    b = r["brand"]
    assert b["listPosition"] == 3 and b["mentionCount"] == 2 and b["mentionRank"] == 3
    assert b["cited"] is True and b["citationRank"] == 1
    assert r["mentionedBrands"] == ["Asana", "Trello", "Acme Projects"]
    assert "Acme Projects - new" in b["context"]


def test_list_resets_after_heading():
    items = list_items("## Paid\n- Asana\n- Trello\n## Free\n- Acme Projects\n")
    assert [(n, p) for n, p, _, _ in items] == [(1, 1), (1, 2), (2, 1)]


def test_nested_bullets_do_not_shift_positions():
    text = "1. Asana\n   - Free plan\n   - Timelines\n2. Trello\n3. Acme Projects\n"
    r = analyze(Answer(text=text), ACME, [TRELLO, ASANA])
    assert r["brand"]["listPosition"] == 3
    assert r["competitors"][0]["listPosition"] == 2


def test_google_citation_links_are_not_mentions():
    from conftest import load
    from src.engines import aio

    a = aio.parse(load("dataforseo.json"))
    r = analyze(a, ASANA, [TRELLO])
    assert r["brand"]["mentionCount"] == 1
    assert r["brand"]["cited"] is True
