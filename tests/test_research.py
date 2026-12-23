"""The research library: complete entries, plausible identifiers, own words, and a search that finds the right paper."""
import json
import re
from datetime import date
from urllib.parse import urlsplit

import pytest

from pitwall import research

ENTRIES = research.load()
TEXT = ("title", "venue", "method", "data", "findings", "limitations", "relevance_to_pitwall", "licence", "check_note")
REQUIRED = ("id", "title", "url", "method", "data", "findings", "limitations", "relevance_to_pitwall", "access", "verified_on", "checked")
QUOTED = re.compile(r'"([^"]+)"|“([^”]+)”|«([^»]+)»')


def long_quotes(text):
    return [q for m in QUOTED.finditer(text) if len((q := next(g for g in m.groups() if g)).split()) > 14]


def test_size_and_unique_keys():
    assert 35 <= len(ENTRIES) <= 50
    for key in ("id", "url", "title"):
        assert len({e[key] for e in ENTRIES}) == len(ENTRIES), key
    dois = [e["doi"].lower() for e in ENTRIES if e["doi"]]
    assert len(set(dois)) == len(dois)


@pytest.mark.parametrize("e", ENTRIES, ids=lambda e: e["id"])
def test_schema(e):
    assert re.fullmatch(r"[a-z0-9]+(-[a-z0-9]+)*", e["id"])
    assert all(isinstance(e[k], str) and e[k].strip() for k in REQUIRED)
    assert all(e[k] is None or (isinstance(e[k], str) and e[k].strip()) for k in ("venue", "doi", "licence", "page_copy_date", "check_note"))
    assert e["year"] is None or (isinstance(e["year"], int) and 1900 < e["year"] <= date.fromisoformat(e["verified_on"]).year)
    for k in ("authors", "topics"):
        assert e[k] and all(isinstance(v, str) and v.strip() for v in e[k])
    assert e["access"] in {"open", "abstract only"}
    assert e["checked"] in {"abstract", "full text", "landing page"}
    assert not (e["access"] == "abstract only" and e["checked"] == "full text")
    assert e["page_copy_date"] is None or date.fromisoformat(e["page_copy_date"]) <= date.fromisoformat(e["verified_on"])


@pytest.mark.parametrize("e", ENTRIES, ids=lambda e: e["id"])
def test_identifiers(e):
    url = urlsplit(e["url"])
    assert url.scheme == "https" and "." in url.netloc and not url.username
    assert e["doi"] is None or re.fullmatch(r"10\.\d{4,9}/[-._;()/:A-Za-z0-9]+", e["doi"])


@pytest.mark.parametrize("e", ENTRIES, ids=lambda e: e["id"])
def test_no_long_quotes(e):
    assert not [q for k in TEXT if e[k] for q in long_quotes(e[k])]


def test_quote_check_works():
    assert long_quotes('He wrote "' + "word " * 15 + '" there')
    assert not long_quotes('He wrote "a short phrase" there')


@pytest.mark.parametrize("query, expected", [
    ("tyre degradation state space", "cappello-hoegh2025-tyres"),
    ("tire degradation state-space", "cappello-hoegh2025-tyres"),
    ("driver skill versus constructor advantage", "vankesteren-bergkamp2023"),
    ("virtual strategy engineer", "heilmeier2020-vse"),
    ("temperature scaling calibration", "guo2017-calibration"),
    ("proper scoring rules", "gneiting-raftery2007"),
    ("discrete-time survival hazard", "gensheimer2018-nnet-survival"),
    ("Spalart-Allmaras turbulence", "tmr-spalart-allmaras"),
    ("inverted wing ground effect", "zerihan-zhang2000-ground-effect"),
    ("Pacejka magic formula", "singh-sivaramakrishnan2023-pacejka"),
    ("data leakage", "kapoor-narayanan2022-leakage"),
    ("Velickovic graph attention", "velickovic2017-gat"),
])
def test_search_puts_the_right_source_first(query, expected):
    assert research.search(query)[0]["id"] == expected


def test_search_filters_and_limits():
    hits = research.search("formula race", topic="Reinforcement Learning", limit=3)
    assert len(hits) == 3 and all("reinforcement learning" in h["topics"] for h in hits)
    scores = [h["score"] for h in research.search("race strategy pit stop", limit=50)]
    assert scores == sorted(scores, reverse=True) and all(s > 0 for s in scores)
    assert research.search("zzzz qqqq") == [] and research.search("tyre", topic="no such topic") == [] and research.search("tyre", limit=0) == []
    assert {h["id"] for h in research.search("", topic="datasets")} == {"openf1", "jolpica-f1", "f1db", "fastf1"}
    assert research.topics()["datasets"] == 4


def test_library_text_is_only_data():
    """Odd queries stay plain text, and callers cannot change the library through a result."""
    assert research.search("__import__('os').system('x') ${7*7} .*") == research.search("import os system x 7 7")
    first = research.search("tyre")[0]
    first["topics"].clear()
    assert research.search("tyre")[0]["topics"]


def test_load_rejects_a_broken_file(tmp_path):
    bad = tmp_path / "library.json"
    for content in ({}, {"entries": [{"id": "x"}]}):
        bad.write_text(json.dumps(content))
        with pytest.raises(ValueError):
            research.load(bad)


def test_research_endpoint():
    from fastapi.testclient import TestClient

    from pitwall.api import app
    r = TestClient(app).get("/api/v1/research", params=dict(q="tyre strategy", limit=5)).json()
    assert 0 < len(r["results"]) <= 5 and r["topics"]
    assert r["results"][0]["score"] >= r["results"][-1]["score"] > 0
