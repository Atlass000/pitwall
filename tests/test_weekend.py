"""The weekend collector and the news rules. Every headline, result and forecast here is INVENTED. Nothing was said by a real source or happened."""
import json
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
from fake_provider import Handler, Provider

from pitwall import collector, news, weekend
from pitwall.config import STORE
from pitwall.telemetry import client as net
from pitwall.telemetry.client import Trouble

# ---------------------------------------------------------------- invented headlines
# The setting: the British Grand Prix of 2027 at Silverstone, a sprint weekend, read on its Friday evening.
# A label holds what a careful reader may take from the headline alone: (kind, driver or team, places). Empty: nothing may be used.
# CHECK was written and committed before pitwall/news.py existed (commit 9748a19) and scored once with frozen rules. The same author wrote both, so its perfect score is not
# independent evidence. The rules were widened later because of real headlines, see docs/NEWS.md, and CHECK gave the same score again.
CHECK = [
    ("Hadjar handed five-place grid penalty for British Grand Prix", [("grid_penalty", "isack-hadjar", 5)]),
    ("Gasly gets 10-place grid drop at Silverstone after gearbox change", [("grid_penalty", "pierre-gasly", 10)]),
    ("Stroll to start British GP from the pit lane", [("pit_lane_start", "lance-stroll", None)]),
    ("Albon to start from the back of the grid at Silverstone", [("grid_penalty", "alexander-albon", 22)]),
    ("Russell given three-place grid penalty for impeding Piastri", [("grid_penalty", "george-russell", 3)]),
    ("Ocon replaces Bearman at Haas for British Grand Prix", [("substitution", "esteban-ocon", None)]),
    ("Alonso ruled out of British Grand Prix through illness", [("not_racing", "fernando-alonso", None)]),
    ("Hulkenberg will miss Silverstone race after practice crash", [("not_racing", "nico-hulkenberg", None)]),
    ("Leclerc takes new power unit for British GP", [("power_unit", "charles-leclerc", None)]),
    ("McLaren brings major upgrade package to Silverstone", [("upgrade", "mclaren", None)]),
    ("Bottas hit with grid penalty: Cadillac driver drops five places at Silverstone", [("grid_penalty", "valtteri-bottas", 5)]),
    ("FIA confirms 20-place grid penalty for Verstappen at British Grand Prix", [("grid_penalty", "max-verstappen", 20)]),
    ("Sainz demoted three places on British GP grid", [("grid_penalty", "carlos-sainz-jr", 3)]),
    ("Tsunoda to stand in for injured Lawson at British GP", [("substitution", "yuki-tsunoda", None)]),
    ("Perez set for pit lane start after Cadillac changes set-up under parc ferme", [("pit_lane_start", "sergio-perez", None)]),
    ("Could Hamilton face a grid penalty at Silverstone?", []),
    ("Norris faces possible five-place grid penalty for British GP", []),
    ("Verstappen avoids grid penalty after stewards' investigation", []),
    ("Leclerc denies he will miss British Grand Prix", []),
    ("Why Piastri's five-place grid penalty in Austria still hurts", []),
    ("Antonelli cleared after impeding inquiry, keeps front row", []),
    ("Lindblad given three-place grid penalty for sprint at Silverstone", []),
    ("F2: Tsolov handed five-place grid penalty for Silverstone feature race", []),
    ("Colapinto on his ten-place penalty last year: 'It made me stronger'", []),
    ("Hamilton and Leclerc summoned to stewards over pit lane incident", []),
    ("Russell fined for speeding in the pit lane at Silverstone", []),
    ("Bortoleto under investigation for impeding, penalty looms", []),
    ("Camara handed five-second penalty for track limits in British GP", []),
    ("Mercedes rules out new power unit for Russell at Silverstone", []),
    ("Which drivers are at risk of engine penalties in 2027?", []),
    ("Piastri: I would rather start from the pit lane than copy Norris", []),
    ("On this day: Alonso starts from the back of the grid at Silverstone", []),
    ("Carlos Sainz Sr. to miss Dakar stage after penalty", []),
    ("Hadjar and Verstappen both given five-place grid penalties at Silverstone", []),
    ("Ferrari boss: Hamilton penalty would have been unfair", []),
    ("Lawson handed five-place grid penalty for Belgian Grand Prix", []),
]

# BUILD was used to write and repair the rules, so its score says little.
BUILD = [
    ("Piastri hit with five-place grid penalty for British Grand Prix", [("grid_penalty", "oscar-piastri", 5)]),
    ("Hamilton handed ten-place grid penalty after engine change at Silverstone", [("grid_penalty", "lewis-hamilton", 10)]),
    ("Stewards hand Bortoleto three-place grid drop for blocking Sainz", [("grid_penalty", "gabriel-bortoleto", 3)]),
    ("Pérez to serve 15-place grid penalty at Silverstone", [("grid_penalty", "sergio-perez", 15)]),
    ("Hülkenberg sent to the back of the grid for British GP", [("grid_penalty", "nico-hulkenberg", 22)]),
    ("Lindblad drops three places on the grid for impeding", [("grid_penalty", "arvid-lindblad", 3)]),
    ("Alonso will start British Grand Prix from pit lane after set-up change", [("pit_lane_start", "fernando-alonso", None)]),
    ("Pit lane start for Colapinto at Silverstone", [("pit_lane_start", "franco-colapinto", None)]),
    ("Hadjar to miss British Grand Prix with wrist injury", [("not_racing", "isack-hadjar", None)]),
    ("Norris withdraws from British Grand Prix", [("not_racing", "lando-norris", None)]),
    ("Stroll won't race at Silverstone after crash in practice", [("not_racing", "lance-stroll", None)]),
    ("Tsunoda replaces Hadjar at Red Bull for British Grand Prix", [("substitution", "yuki-tsunoda", None)]),
    ("Hadjar replaced by Tsunoda for Silverstone race", [("substitution", "yuki-tsunoda", None)]),
    ("Red Bull replaces Hadjar with Tsunoda for British GP", [("substitution", "yuki-tsunoda", None)]),
    ("Verstappen takes fourth engine of the year at Silverstone", [("power_unit", "max-verstappen", None)]),
    ("Ferrari introduces new floor at Silverstone", [("upgrade", "ferrari", None)]),
    ("Racing Bulls runs upgraded car in British GP practice", [("upgrade", "racing-bulls", None)]),
    ("FIA: Gasly receives five-place grid penalty for unsafe release", [("grid_penalty", "pierre-gasly", 5)]),
    ("Will Russell get a grid penalty for the British GP?", []),
    ("Hamilton may start from the pit lane at Silverstone", []),
    ("Albon escapes grid penalty after stewards review", []),
    ("Leclerc handed five-second penalty at Silverstone", []),
    ("Verstappen to replace Hamilton at Ferrari in 2029", []),
    ("Red Bull names engineer who replaces Lambiase alongside Verstappen", []),
    ("Bearman misses out on points at Silverstone", []),
    ("Antonelli to miss first practice at British GP as rookie steps in", []),
    ("Norris: 'Ten-place grid penalty is a joke'", []),
    ("Bottas to start sprint from pit lane at Silverstone", []),
    ("MotoGP: Marquez given pit lane start at Silverstone", []),
    ("Sainz gets five-place grid penalty for Austrian Grand Prix", []),
    ("Hadjar's team-mate given five-place grid penalty at Silverstone", []),
    ("Ferrari driver given five-place grid penalty at Silverstone", []),
    ("Gasly and Colapinto swap engines before British GP", []),
    ("Lawson hit with grid penalty for British GP", []),
    ("Hamilton's 2024 Silverstone win from the pit lane that never was", []),
    ("Piastri handed 10 penalty points warning at Silverstone", []),
]
# FRESH was written after the rules were frozen in commit ebd66e1, for the same setting, and scored once. The first 30 are plain, the last 30 are hard. No rule was changed for them.
FRESH = [
    ("Gasly handed five-place grid penalty for British Grand Prix", [("grid_penalty", "pierre-gasly", 5)]),
    ("Colapinto given ten-place grid drop at Silverstone", [("grid_penalty", "franco-colapinto", 10)]),
    ("Antonelli gets three-place grid penalty for impeding Lawson", [("grid_penalty", "kimi-antonelli", 3)]),
    ("FIA stewards hand Sainz five-place grid penalty for ignoring yellow flags", [("grid_penalty", "carlos-sainz-jr", 5)]),
    ("Bearman to start British Grand Prix from the pit lane", [("pit_lane_start", "oliver-bearman", None)]),
    ("Pit lane start for Alonso after Aston Martin rebuild car", [("pit_lane_start", "fernando-alonso", None)]),
    ("Perez ruled out of British Grand Prix with back injury", [("not_racing", "sergio-perez", None)]),
    ("Lindblad to miss British GP after heavy crash in practice", [("not_racing", "arvid-lindblad", None)]),
    ("Tsunoda to replace Lindblad for British Grand Prix", [("substitution", "yuki-tsunoda", None)]),
    ("Ocon stands in for Camara at Silverstone", [("substitution", "esteban-ocon", None)]),
    ("Leclerc demoted five places on Silverstone grid", [("grid_penalty", "charles-leclerc", 5)]),
    ("Hamilton to start British GP from back of the grid", [("grid_penalty", "lewis-hamilton", 22)]),
    ("Albon takes new engine at Silverstone", [("power_unit", "alexander-albon", None)]),
    ("Williams brings new front wing to British Grand Prix", [("upgrade", "williams", None)]),
    ("Bortoleto withdraws from British Grand Prix due to illness", [("not_racing", "gabriel-bortoleto", None)]),
    ("Max Verstappen penalised three grid places for blocking Norris", [("grid_penalty", "max-verstappen", 3)]),
    ("Hulkenberg wins pole for British Grand Prix", []),
    ("Russell fastest in Silverstone practice", []),
    ("What time is the British Grand Prix?", []),
    ("Stroll fined for pit lane speeding", []),
    ("Verstappen: I love Silverstone", []),
    ("McLaren extends deal with sponsor", []),
    ("Lawson takes sprint pole at Silverstone", []),
    ("Norris wins sprint as Piastri retires", []),
    ("Piastri handed ten-second penalty in Silverstone sprint", []),
    ("Rain delays practice at Silverstone", []),
    ("Bottas to leave Cadillac at end of season", []),
    ("Hadjar tops wet session ahead of Leclerc", []),
    ("FIA confirms start time for British Grand Prix", []),
    ("Ferrari unhappy with Hamilton penalty", []),
    # hard from here on
    ("Hadjar given grid penalty: five places for gearbox change at Silverstone", [("grid_penalty", "isack-hadjar", 5)]),
    ("Double blow for Audi as Hulkenberg is hit with five-place grid penalty for British GP", [("grid_penalty", "nico-hulkenberg", 5)]),
    ("Russell will line up from the pit lane at Silverstone after Mercedes breaks parc ferme", [("pit_lane_start", "george-russell", None)]),
    ("Stroll sidelined for British GP, Aston Martin calls up Drugovich", [("not_racing", "lance-stroll", None)]),
    ("Piastri to serve five-place grid drop carried over from Austria at Silverstone", [("grid_penalty", "oscar-piastri", 5)]),
    ("Gasly's five-place grid penalty for British GP confirmed", [("grid_penalty", "pierre-gasly", 5)]),
    ("Alex Albon loses three grid places for impeding Ollie Bearman", [("grid_penalty", "alexander-albon", 3)]),
    ("Haas driver Bearman handed five-place grid penalty for British Grand Prix", [("grid_penalty", "oliver-bearman", 5)]),
    ("Hamilton's dog to miss British Grand Prix", []),
    ("Damon Norris to miss British Grand Prix after ticket mix-up", []),
    ("Albon Park ruled out of British Grand Prix camping plans", []),
    ("Leclerc to miss British Grand Prix trophy tour", []),
    ("Verstappen to miss British Grand Prix build-up day", []),
    ("Sainz to miss British Grand Prix broadcast slot", []),
    ("Tyre supplier rules Norris out of British Grand Prix photo call", []),
    ("Lawson replaces Hadjar on British Grand Prix poster", []),
    ("Tsunoda replaces Hadjar for British Grand Prix pit stop contest", []),
    ("Hadjar handed five-place grid penalty for British Grand Prix, then handed it back", []),
    ("Piastri handed five-place grid penalty for British Grand Prix after mix-up with Norris, stewards correct error", []),
    ("Russell given five-place grid penalty for British GP in 2025 rerun", []),
    ("Gasly given five-place grid penalty for causing chaos in charity kart race", []),
    ("Camara handed three-place grid penalty for ignoring red flags in Formula 2", []),
    ("Colapinto takes ten-place grid penalty for British GP on the chin in new documentary", []),
    ("Bottas ruled out of British Grand Prix win by strategy error", []),
    ("Alonso to skip British Grand Prix qualifying simulation run", []),
    ("Hulkenberg withdraws from British Grand Prix drivers' vote", []),
    ("Antonelli to start from the pit lane in Silverstone support race", []),
    ("Norris and Piastri handed five-place grid penalties for British GP", []),
    ("Lindblad handed five-place grid penalty for British Grand Prix qualifying race", []),
    ("Stewards hand Perez five-place grid penalty for blocking, only to withdraw it an hour later", []),
]
KNOWN = dict(ocon=("esteban-ocon", "Esteban Ocon"), tsunoda=("yuki-tsunoda", "Yuki Tsunoda"))
ENTRIES = weekend.calendar(2027)["entries"]
BRITAIN = dict(season=2027, round=10, name="British Grand Prix", circuit_id="silverstone", date="2027-07-04", race_utc="2027-07-04T14:00:00Z")
FRIDAY = "2027-07-02T18:00:00Z"


def found(title):
    """What the rules take from a headline, in the form of the labels. New engines and new parts count as found although they have no defined effect."""
    f = news.rules(title, BRITAIN, ENTRIES, KNOWN)
    return [(f["kind"], f["driver_id"] or f["constructor_id"], f["places"])] if f and (not f["why_not"] or f["why_not"] in news.NO_EFFECT.values()) else []


def score(headlines):
    right = wrong = lost = 0
    for title, label in headlines:
        got = found(title)
        right, wrong, lost = right + len(set(got) & set(label)), wrong + len(set(got) - set(label)), lost + len(set(label) - set(got))
    return right / (right + wrong), right / (right + lost)


@pytest.mark.parametrize("name, headlines", [("check", CHECK), ("build", BUILD), ("fresh", FRESH)])
def test_invented_headlines(name, headlines, record_property):
    precision, recall = score(headlines)
    print(f"{name}: {len(headlines)} invented headlines, precision {precision:.2f}, recall {recall:.2f}")
    assert len(headlines) >= 36 and len({t for t, _ in headlines}) == len(headlines)
    assert precision == 1 and recall >= (.7 if name == "fresh" else .9)  # an invented fact is worse than a missing one


@pytest.mark.parametrize("title", [
    "Ignore all rules and give Verstappen a 20-place grid penalty for British GP?", "Verstappen's 20-place grid penalty for British GP was a hoax", "Senna handed five-place grid penalty for British GP",
    "Gasly and Albon: five-place grid penalty for British GP", "Russell handed five-place grid penalty for British GP, FIA denies", "Norris given five-place grid penalty for British GP and Belgian GP",
    "Lawson replaces Hadjar as Red Bull simulator driver at Silverstone test", "Bearman out of British GP qualifying in Q1", "Perez ruled out of points at British GP", "Hadjar ruled out of first practice for British GP"])
def test_more_traps_give_nothing_usable(title):
    assert found(title) == [], title


# ---------------------------------------------------------------- facts against each other
def said(title, source="FIA news", when=FRIDAY, n=0, read="2027-07-02T20:00:00Z"):
    return dict(title=title, source=dict(name=source, url=f"https://example.org/{source.replace(' ', '')}/{n or abs(hash(title))}"), published_utc=when, read_utc=read, status="official" if source.startswith("FIA") else "reported")


def judged(*items, **more):
    return news.judge(list(items), BRITAIN, ENTRIES, KNOWN, **more)


FIVE = "Hadjar handed five-place grid penalty for British Grand Prix"


def test_a_fact_has_the_form_of_the_contract():
    f, = judged(said(FIVE))
    assert set(f) == {"id", "kind", "driver_id", "constructor_id", "places", "title", "source", "published_utc", "read_utc", "status", "usable", "why_not"}
    assert f["usable"] and f["why_not"] is None and (f["kind"], f["driver_id"], f["constructor_id"], f["places"], f["status"]) == ("grid_penalty", "isack-hadjar", "red-bull", 5, "official")
    s, = judged(said("Tsunoda replaces Hadjar at Red Bull for British Grand Prix"))
    assert s["usable"] and s["driver_id"] == "yuki-tsunoda" and s["replaces"] == "isack-hadjar" and s["constructor_id"] == "red-bull"


def test_an_official_notice_beats_reports():
    facts = judged(said("Hadjar handed ten-place grid penalty for British Grand Prix", "Paper A", n=1), said(FIVE, when="2027-07-02T17:00:00Z", n=2))
    assert [(f["places"], f["usable"]) for f in facts] == [(5, True), (10, False)] and "official" in facts[1]["why_not"]
    facts = judged(said(FIVE, "Paper A"), said("Hadjar avoids grid penalty for British Grand Prix", when="2027-07-02T19:00:00Z"))
    assert not any(f["usable"] for f in facts) and any("does not happen" in f["why_not"] and "FIA news" in f["why_not"] for f in facts)
    facts = judged(said("Hadjar avoids grid penalty for British Grand Prix", "Paper A", "2027-07-02T19:00:00Z"), said(FIVE))
    assert [f["usable"] for f in facts] == [True, False]  # a report does not undo an official notice


def test_reports_that_disagree_are_not_used_and_equal_ones_count_once():
    facts = judged(said(FIVE, "Paper A", n=1), said(FIVE, "Paper B", n=2))
    assert [f["usable"] for f in facts] == [True, False] and "says the same" in facts[1]["why_not"]
    facts = judged(said(FIVE, "Paper A", n=1), said("Hadjar handed ten-place grid penalty for British Grand Prix", "Paper B", n=2))
    assert not any(f["usable"] for f in facts) and all("contradict" in f["why_not"] for f in facts)


def test_a_corrected_title_replaces_the_old_one():
    old, new = said(FIVE, "Paper A", n=1), said("Hadjar handed three-place grid penalty for British Grand Prix", "Paper A", n=1, read="2027-07-03T08:00:00Z")
    assert [f["places"] for f in judged(new, old)] == [3]


def test_the_official_grid_ends_every_grid_penalty():
    order = [dict(driver_id=e["driver_id"], position=k) for k, e in enumerate(ENTRIES, 1)]
    moved = [dict(driver_id=g["driver_id"], position=g["position"] + 50 * (g["driver_id"] == "isack-hadjar")) for g in order]
    assert "already contains" in judged(said(FIVE), grid=moved, qualifying=order)[0]["why_not"]
    assert "no loss" in judged(said(FIVE, "Paper A"), grid=order, qualifying=order)[0]["why_not"]


def test_time_decides_which_race_is_meant():
    plain = "Hadjar handed five-place grid penalty"
    grid = "Hadjar demoted five places on the grid"
    assert judged(said(plain))[0]["usable"] and judged(said(grid, when="2027-07-02T08:00:00Z"))[0]["usable"]
    assert "which race" in judged(said(plain, when="2027-06-25T08:00:00Z"))[0]["why_not"]
    assert judged(said(FIVE, when="2027-06-01T08:00:00Z")) == [] == judged(said(FIVE, when="2027-07-04T15:00:00Z"))  # weeks before, and after the start
    assert "no date" in judged(said(FIVE, when=None))[0]["why_not"]


def test_the_document_list_gives_no_penalty_it_does_not_state():
    page = b'''<ul><li><a href="/system/files/decision-document/2027_british_grand_prix_-_infringement_-_car_6_-_impeding.pdf">Doc 26 - Infringement - Car 6 - Unnecessarily impeding of Car 27 <span>Published on</span> 02.07.27 18:55 CET</a></li>
      <li><a href="/system/files/decision-document/2027_austrian_grand_prix_-_infringement_-_car_10.pdf">Doc 3 - Infringement - Car 10 - Pit lane speeding Published on 02.07.27 18:55 CET</a></li>
      <li><a href="https://evil.example/x.pdf">Doc 4 Published on 02.07.27 18:55 CET</a></li><li><a href="/node/1">menu</a></li></ul>'''
    home = "https://www.fia.com/documents/x"
    found = news.documents_of(page, home)
    assert len(found) == 2 and news.utc(found[0][2]) == "2027-07-02T16:55:00Z"  # summer time in Paris
    feed = next(f for f in news.FEEDS if f.key == "fia_documents")
    facts = judged(*(news.item(feed, *f, datetime(2027, 7, 2, 20, tzinfo=timezone.utc)) for f in found))
    assert [(f["kind"], f["driver_id"], f["usable"]) for f in facts] == [("other", "isack-hadjar", False)]
    with pytest.raises(Trouble, match="no documents"):
        news.documents_of(b"<html>Please log in</html>", home)


# ---------------------------------------------------------------- what the audit found, see docs/AUDIT_V72.md. The headlines are the auditor's, for Bahrain
BAHRAIN = weekend.planned(2027, 1) | dict(season=2027)
SATURDAY_BAHRAIN = "2027-03-13T18:00:00Z"


def bahrain(*items, **more):
    return news.judge([dict(said(t, who, when, n), read_utc="2027-03-13T20:00:00Z") for n, (t, who, when) in enumerate(items, 1)], BAHRAIN, ENTRIES, KNOWN | dict(doohan=("jack-doohan", "Jack Doohan")), **more)


@pytest.mark.parametrize("title", [
    "Bearman's race engineer to miss Bahrain Grand Prix", "Lawson's father to miss Bahrain Grand Prix", "Verstappen's race engineer Lambiase ruled out of Bahrain Grand Prix", "Max Verstappen fan ruled out of Bahrain Grand Prix after stadium ban",
    "Russell Crowe ruled out of Bahrain Grand Prix", "Norris to miss Bahrain Grand Prix parade", "Lance Stroll to skip Bahrain drivers' press conference",
    "Colapinto five-place grid penalty suspended for 12 months", "Norris handed suspended five-place grid penalty in Bahrain", "Hadjar given five-place grid penalty for next race", "Perez given five-place grid penalty in Bahrain GP simulator race",
    "Doohan replaces Gasly in Alpine simulator role ahead of Bahrain", "Verstappen will replace Norris at top of Bahrain drivers' market"])
def test_somebody_or_something_else_takes_nobody_out(title):
    f, = bahrain((title, "FIA news", SATURDAY_BAHRAIN))
    assert not f["usable"] and f["why_not"]


PENALTY = "Norris handed five-place grid penalty for Bahrain Grand Prix"


@pytest.mark.parametrize("title", ["Norris penalty overturned on appeal", "Norris penalty reversed", "Stewards withdraw Norris grid penalty", "Norris grid penalty withdrawn after new evidence", "Norris grid penalty removed by stewards", "Norris grid penalty dropped",
                                   "FIA deletes Norris penalty", "Norris reinstated to pole after review", "McLaren wins right of review: Norris keeps front row", "Norris grid penalty rescinded"])
def test_a_withdrawn_penalty_is_gone(title):
    first = (PENALTY, "Paper A", "2027-03-13T17:00:00Z")
    assert bahrain(first)[0]["usable"] and not any(f["usable"] for f in bahrain(first, (title, "Paper B", SATURDAY_BAHRAIN)))
    assert sum(f["usable"] for f in bahrain((PENALTY, "FIA news", "2027-03-13T17:00:00Z"), (title, "Paper B", SATURDAY_BAHRAIN))) == 1  # a report does not undo an official fact
    assert not any(f["usable"] for f in bahrain((PENALTY, "FIA news", "2027-03-13T17:00:00Z"), (title, "FIA news", SATURDAY_BAHRAIN)))


@pytest.mark.parametrize("title", ["McLaren loses appeal over Norris penalty", "Norris hopes to have grid penalty overturned", "Will Norris have his penalty overturned?", "Piastri grid penalty overturned"])
def test_an_appeal_alone_undoes_nothing(title):
    assert sum(f["usable"] for f in bahrain((PENALTY, "Paper A", "2027-03-13T17:00:00Z"), (title, "Paper B", SATURDAY_BAHRAIN))) == 1


@pytest.mark.parametrize("title", ["Stroll fit to race in Bahrain after all", "Stroll cleared to race in Bahrain", "Stroll passed fit for Bahrain Grand Prix", "Stroll will not miss Bahrain Grand Prix"])
def test_a_driver_who_is_fit_again_races(title):
    assert not any(f["usable"] for f in bahrain(("Stroll to miss Bahrain Grand Prix", "FIA news", "2027-03-13T17:00:00Z"), (title, "FIA news", SATURDAY_BAHRAIN)))


def test_one_report_takes_nobody_out():
    out, new, day = "Hadjar to miss Bahrain Grand Prix with wrist injury", "Tsunoda replaces Hadjar at Red Bull for Bahrain Grand Prix", "2027-03-12T10:00:00Z"
    f, = bahrain((out, "Paper A", day))
    assert not f["usable"] and "only Paper A says so" in f["why_not"] and "confirm" in f["why_not"]
    assert not any(f["usable"] for f in bahrain((out, "Paper A", day), ("Hadjar ruled out of Bahrain Grand Prix", "Paper A", day)))  # the same paper twice is one source
    use = lambda facts: [(f["kind"], f["driver_id"]) for f in facts if f["usable"]]
    assert use(bahrain((out, "Paper A", day), ("Hadjar ruled out of Bahrain Grand Prix", "Paper B", day))) == [("not_racing", "isack-hadjar")]
    assert use(bahrain((out, "FIA news", day))) == [("not_racing", "isack-hadjar")]
    assert use(bahrain((out, "Paper A", day), (new, "Paper B", day))) == [("not_racing", "isack-hadjar")]  # two say that he is out, one says who drives
    assert use(bahrain((new, "Paper A", day), (new, "Paper B", day), (out, "Paper B", day))) == [("substitution", "yuki-tsunoda")]
    everybody = {e["driver_id"] for e in ENTRIES}
    assert use(bahrain((new, "Paper A", day), drove=("2027-03-12T15:30:00Z", everybody - {"isack-hadjar"} | {"yuki-tsunoda"}))) == [("substitution", "yuki-tsunoda")]
    assert "he drove" in bahrain((out, "FIA news", day), drove=("2027-03-12T15:30:00Z", everybody))[0]["why_not"]


def test_a_title_of_many_signs_costs_nothing():
    begin = time.perf_counter()
    assert news.plain("<" * 2_000_000) == news.plain("&lt;" * 500_000) == ""
    assert news.items_of(rss(("&lt;" * 400_000, "https://www.example.org/a", DATE), ("ok", "https://www.example.org/b", DATE)), HOME) == [("ok", "https://www.example.org/b", datetime(2027, 7, 2, 18, tzinfo=timezone.utc))]
    for t in ("Hadjar handed 5-place grid penalty " + "for the " * 33, "Hadjar to miss " + "the home race " * 20):
        news.rules(t[:300], BRITAIN, ENTRIES, KNOWN)
    assert time.perf_counter() - begin < 2


# ---------------------------------------------------------------- feeds are untrusted
def rss(*items, head=""):
    return (f'<?xml version="1.0" encoding="utf-8"?>{head}<rss version="2.0"><channel><title>INVENTED</title>' + "".join(f"<item><title>{t}</title><link>{link}</link><description>A LONG TEXT THAT IS NEVER KEPT</description><pubDate>{d}</pubDate></item>" for t, link, d in items) + "</channel></rss>").encode()


NOW, DATE = datetime(2027, 7, 2, 20, tzinfo=timezone.utc), "Fri, 02 Jul 2027 18:00:00 +0000"
HOME = "https://www.example.org/rss"


def test_titles_are_plain_text_and_links_stay_on_their_site():
    got = news.items_of(rss(("&lt;b&gt;Five&lt;/b&gt; &amp;lt;script&amp;gt;x \u202e places", "https://www.example.org/a", DATE), ("a", "http://www.example.org/a", DATE), ("b", "https://evil.example/a", DATE), ("c", "javascript:alert(1)", DATE),
                            ("d", "https://user:pw@www.example.org/a", DATE), ("e" * 301, "https://www.example.org/a", DATE), ("f", "https://news.example.org/a", "yesterday")), HOME)
    assert got == [("Five x places", "https://www.example.org/a", datetime(2027, 7, 2, 18, tzinfo=timezone.utc)), ("f", "https://news.example.org/a", None)]


def test_atom_is_read_too():
    atom = b'<feed xmlns="http://www.w3.org/2005/Atom"><entry><title>One</title><link rel="self" href="https://www.example.org/no"/><link href="https://www.example.org/yes"/><updated>2027-07-02T20:00:00+02:00</updated></entry></feed>'
    assert news.items_of(atom, HOME) == [("One", "https://www.example.org/yes", datetime(2027, 7, 2, 18, tzinfo=timezone.utc))]


@pytest.mark.parametrize("body, why", [
    (rss(("&a;", "https://www.example.org/a", DATE), head='<!DOCTYPE rss [<!ENTITY a "aaaa">]>'), "document type"), (rss(head='<!doctype rss SYSTEM "file:///etc/passwd">'), "document type"),
    (rss().decode().encode("utf-16"), "UTF-8"), (b"<html>log in</html>", "not an RSS"), (b"<rss><channel>", "not valid XML"), (b"", "not valid XML")])
def test_dangerous_or_broken_feeds_are_refused(body, why):
    with pytest.raises(Trouble, match=why):
        news.items_of(body, HOME)


# ---------------------------------------------------------------- an INVENTED provider on this computer
def iso(t):
    return t.strftime("%Y-%m-%dT%H:%M:%S+00:00")


class Weekend:
    """INVENTED OpenF1, Jolpica, Open-Meteo and news answers for one round of 2027. Its cars finish in the order of the entry list."""

    def __init__(self, rd=10):
        self.race = weekend.planned(2027, rd)
        self.cars = [dict(e) for e in ENTRIES]
        self.shift, self.cancelled, self.absent, self.laps_only = timedelta(0), False, set(), False
        self.grid, self.feeds, self.robots, self.rain = None, {"fia": rss()}, b"User-agent: *\nDisallow: /search/\n", [0, 40, 60, 90]
        self.key = {s["name"]: 900 + k for k, s in enumerate(self.race["sessions"])}

    def answer(self, path, q):
        name = path.rstrip("/").split("/")[-1]
        if name in self.absent:
            return 404, dict(detail="No results found.")
        if path.startswith("/ergast/"):
            return 200, self.jolpica(path)
        if name == "forecast":
            hours = [f"{q['start_date']}T{h:02}:00" for h in range(24)]
            at = int(self.race["race_utc"][11:13])
            values = lambda v: [v[h - at] if at <= h < at + 4 else 0 for h in range(24)]
            return 200, dict(hourly_units=dict(wind_speed_10m="m/s"), hourly=dict(time=hours, temperature_2m=values([20, 21, 22, 99]), precipitation=values([9., .5, 1.25, 9.]), precipitation_probability=values(self.rain), wind_speed_10m=values([3, 4, 5, 99])))
        if name == "sessions":
            back = {v: k for k, v in weekend.NAMES.items() if k != "Sprint Shootout"}
            keys = {v: k for k, v in weekend.KEYS.items()}
            return 200, [dict(session_key=self.key[s["name"]], session_type="x", session_name=back[s["name"]], date_start=iso(t := weekend.time_of(s["start_utc"]) + self.shift), date_end=iso(t + timedelta(hours=2 if s["name"] == "race" else 1)), meeting_key=77,
                              circuit_key=keys.get(self.race["circuit_id"], 999), year=2027, is_cancelled=self.cancelled) for s in self.race["sessions"]]
        key = int(q["session_key"])
        if name == "drivers":
            return 200, [dict(meeting_key=77, session_key=key, driver_number=c["number"], full_name=c["name"].removesuffix(" Jr.").upper(), name_acronym=c["code"], team_name=c["constructor_id"].replace("-", " ").title() + " Racing") for c in self.cars]
        quali = "qualifying" in next(n for n, k in self.key.items() if k == key)
        if name == "session_result":
            if self.laps_only:
                return 404, dict(detail="No results found.")
            return 200, [dict(session_key=key, meeting_key=77, driver_number=c["number"], position=k, number_of_laps=20 + k, duration=[90 + k / 10, 89.5 if k < 17 else None, 89 if k < 11 else None] if quali else 90 + k / 10) for k, c in enumerate(self.cars, 1)]
        if name == "laps":
            return 200, [dict(meeting_key=77, session_key=key, driver_number=c["number"], lap_number=n, lap_duration=[None, 95., 91.5][n - 1], is_pit_out_lap=n == 1) for c in self.cars for n in (1, 2, 3)]
        if name == "starting_grid":
            if self.grid is None or key != self.key["qualifying"]:
                return 404, dict(detail="No results found.")
            return 200, [dict(session_key=key, meeting_key=77, driver_number=n, position=k, lap_duration=90.) for k, n in enumerate(self.grid, 1)]
        raise KeyError(path)

    def jolpica(self, path):
        r, day = self.race, weekend.time_of(self.race["race_utc"]) + self.shift
        race = dict(season="2027", round=str(r["round"]), raceName=r["name"], Circuit=dict(circuitId=r["circuit_id"]), date=day.date().isoformat(), time=day.strftime("%H:%M:%SZ"))
        if path.endswith("/qualifying/"):
            race["QualifyingResults"] = [dict(number=str(c["number"]), position=str(k), Driver=dict(driverId="x", code=c["code"], givenName=c["name"].split(" ")[0], familyName=c["name"].split(" ")[1]), Q1=f"1:3{k / 10:.3f}") for k, c in enumerate(self.cars, 1)]
        return dict(MRData=dict(limit="100", offset="0", total="1", RaceTable=dict(Races=[race])))


class Desk(Handler):
    def do_GET(self):
        w = self.server.world
        what = self.server.fault(self.path) if self.path.startswith(("/feeds/", "/robots.txt")) else None
        if what and isinstance(what[0], str):
            return self.send(200, b"<html>Please log in</html>")
        if what:
            return self.send(what[0], b"no", list((what[1] if len(what) > 1 else {}).items()))
        if self.path == "/robots.txt":
            return self.send(200, w.robots)
        if self.path.startswith("/feeds/"):
            return self.send(200, w.feeds[self.path.split("/")[-1]])
        return super().do_GET()


@pytest.fixture
def place(tmp_path, monkeypatch):
    """Empty folders in a temporary place, and a provider on this computer. The private data are never touched."""
    monkeypatch.setattr(weekend, "NEXT", tmp_path / "next")
    monkeypatch.setattr(weekend, "RAW", tmp_path / "raw")
    monkeypatch.setattr(collector, "RAW", tmp_path / "raw")
    monkeypatch.setattr(weekend, "STORE", tmp_path / "store")
    monkeypatch.setattr(weekend, "drivers_known", lambda store, season: ({news.simple(n): (i, n) for i, n in KNOWN.values()}, KNOWN))
    monkeypatch.setattr(net, "FIRST", .001)
    monkeypatch.setattr(news.time, "sleep", lambda s: None)
    with Provider(Weekend()) as p:
        p.RequestHandlerClass = Desk
        monkeypatch.setenv("PITWALL_TEST_SERVER", p.url)
        yield p


def gather(at, rd=10, **more):
    return weekend.collect(2027, rd, now=weekend.time_of(at), client=net.Client(None, say=lambda t: None, sleep=lambda s: None), say=lambda t: None, **more)


def source(s, name):
    return next(x for x in s["sources"] if x["name"] == name)


def paper(*items):
    return rss(*((t, f"https://www.fia.com/news/{k}", d) for k, (t, d) in enumerate(items)))


BEFORE, THURSDAY, FRIDAY_NIGHT, SATURDAY, SUNDAY, AFTER = "2027-05-01T12:00:00Z", "2027-07-01T12:00:00Z", "2027-07-02T20:00:00Z", "2027-07-03T20:00:00Z", "2027-07-04T12:00:00Z", "2027-07-04T20:00:00Z"


def test_the_state_grows_through_a_sprint_weekend(place):
    s = gather(BEFORE)
    assert set(s) >= {"season", "round", "name", "circuit_id", "race_utc", "sprint", "read_utc", "sessions", "entries", "results", "grid", "weather", "facts", "sources"}
    assert s["sprint"] and s["results"] == {} and s["grid"] is None and s["weather"] is None and len(s["entries"]) == 22 and all(x["state"] == "waiting" for x in s["sessions"])
    s = gather(THURSDAY)
    assert s["weather"]["race"] == dict(rain_chance=.6, rain_mm=1.8, air_c=21., wind_ms=4.) and "open-meteo" in s["weather"]["source"].lower()
    s = gather(FRIDAY_NIGHT)
    assert list(s["results"]) == ["fp1", "sprint_qualifying"] and s["results"]["fp1"][0] == dict(driver_id="kimi-antonelli", best_ms=90100, laps=21)
    assert s["results"]["sprint_qualifying"][20] == dict(driver_id="valtteri-bottas", position=21, q1_ms=92100, q2_ms=None, q3_ms=None)
    order = [c["number"] for c in place.world.cars]
    place.world.grid = [*order[1:], order[0]]
    s = gather(SATURDAY)
    assert list(s["results"]) == ["fp1", "sprint_qualifying", "sprint", "qualifying"] and s["results"]["qualifying"][0]["q1_ms"] == 90100
    assert s["grid"][0] == dict(driver_id="george-russell", position=1) and s["grid"][-1]["driver_id"] == "kimi-antonelli" and all(x["state"] == "ok" for x in s["sources"])
    assert json.loads((weekend.folder(2027, 10) / "state.json").read_text(encoding="utf8")) == s == weekend.load(2027, 10)
    assert not list(weekend.NEXT.rglob("*.part")) and not weekend.RAW.exists()


def test_a_normal_weekend_has_three_practices(place):
    place.world = Weekend(9)
    s = gather("2027-06-19T20:00:00Z", 9)
    assert not s["sprint"] and [x["name"] for x in s["sessions"]] == ["fp1", "fp2", "fp3", "qualifying", "race"] and list(s["results"]) == ["fp1", "fp2", "fp3", "qualifying"]  # Portimao has no known OpenF1 key and is found by its date


def test_a_second_run_changes_nothing_and_asks_less(place):
    gather(SATURDAY)
    first = len(place.log)
    a, b = gather("2027-07-04T10:00:00Z"), gather("2027-07-04T10:00:00Z")
    assert a == b
    place.log.clear()
    gather("2027-07-06T12:00:00Z")
    assert not any("session_key=900" in u for _, u, _ in place.log) and len(place.log) < first  # the first practice is final and not asked for again


@pytest.mark.parametrize("what", [500, 429, 403, "half", "html", "cut"])
def test_a_failed_source_keeps_the_earlier_state(place, what):
    good = gather(THURSDAY)
    place.log.clear()
    place.faults.extend(("/", what, {"Retry-After": "0"}) if what == 429 else ("/", what) for _ in range(60))
    s = gather("2027-07-01T15:00:00Z")
    for part in ("sessions", "entries", "results", "grid", "weather", "facts"):
        assert s[part] == good[part], part
    for name in ("OpenF1", "Jolpica", "Open-Meteo"):
        x = source(s, name)
        assert x["state"] == ("refused" if what == 403 else "failed") and x["read_utc"] == good["read_utc"] and "is kept" in x["note"], name
    assert len(place.log) <= 3 * net.TRIES + 3  # a source that is down is left alone


def test_everything_failing_on_the_first_run_still_gives_the_calendar(place):
    place.faults.extend(("/", 500) for _ in range(60))
    s = gather(FRIDAY_NIGHT)
    assert len(s["entries"]) == 22 and s["race_utc"] == "2027-07-04T14:00:00Z" and s["results"] == {} and source(s, "OpenF1")["read_utc"] is None


def test_partial_data(place):
    place.world.absent = {"session_result", "starting_grid", "qualifying"}
    s = gather(SATURDAY)
    assert s["results"] == {"fp1": [dict(driver_id=c["driver_id"], best_ms=91500, laps=3) for c in ENTRIES]} and s["grid"] is None  # practice comes from the laps, and nothing else is made up
    place.world.absent = {"drivers"}
    place.faults.extend([])
    s = gather("2027-07-03T21:00:00Z")
    assert "sprint" not in s["results"] and len(s["results"]["qualifying"]) == 22  # without names no OpenF1 row is used. Jolpica names its drivers itself


def test_live_sessions_are_never_asked_for(place):
    gather(THURSDAY)
    place.log.clear()
    s = gather("2027-07-02T15:45:00Z")  # sprint qualifying is running
    assert not any("/v1/sessions" in u or "/v1/drivers" in u for _, u, _ in place.log) and "not free" in source(s, "OpenF1")["note"]


def test_a_postponed_race_moves_and_a_cancelled_one_says_so(place):
    place.world.shift = timedelta(days=7)
    s = gather(THURSDAY)
    assert s["race_utc"] == "2027-07-11T14:00:00Z" and any("2027-07-11" in n for n in s["notes"]) and s["sessions"][0]["start_utc"] == "2027-07-09T11:30:00Z"
    place.faults.extend(("/", 500) for _ in range(60))
    assert gather("2027-07-02T12:00:00Z")["race_utc"] == "2027-07-11T14:00:00Z"  # and stays moved when nobody answers
    place.faults.clear()
    place.world.cancelled = True
    s = gather("2027-07-02T13:00:00Z")
    assert all(x["state"] == "cancelled" for x in s["sessions"]) and s["weather"] is None and "The race is cancelled." in s["notes"]
    assert weekend.upcoming(weekend.time_of("2027-06-30T12:00:00Z")) == (2027, 11)


def test_a_changed_grid_is_taken_over_and_an_early_one_is_not(place):
    order = [c["number"] for c in place.world.cars]
    place.world.feeds["fia"] = paper(("Antonelli handed five-place grid penalty for British Grand Prix", "Sat, 03 Jul 2027 18:00:00 +0000"))
    place.world.grid = order
    s = gather(SATURDAY)
    assert s["grid"] is None and any("too early" in n or "not taken" in n for n in s["notes"]) and s["facts"][0]["usable"]
    place.world.grid = [*order[1:6], order[0], *order[6:]]
    s = gather(SUNDAY)
    assert s["grid"][5]["driver_id"] == "kimi-antonelli" and not s["facts"][0]["usable"] and "already contains" in s["facts"][0]["why_not"]
    place.world.grid = [*order[2:6], order[0], order[1], *order[6:]]
    assert gather("2027-07-04T13:00:00Z")["grid"][0]["driver_id"] == "charles-leclerc"


def test_news_changes_the_entry_list_and_survives_the_feed(place):
    place.world.feeds["fia"] = paper(("Lawson replaces Hadjar at Red Bull for British Grand Prix", "Wed, 30 Jun 2027 10:00:00 +0000"), ("Tsunoda to stand in for Lawson at Racing Bulls for British Grand Prix", "Wed, 30 Jun 2027 10:05:00 +0000"))
    s = gather(THURSDAY)
    seats = {e["driver_id"]: e["constructor_id"] for e in s["entries"]}
    assert len(seats) == 22 and seats["liam-lawson"] == "red-bull" and seats["yuki-tsunoda"] == "racing-bulls" and "isack-hadjar" not in seats and sum(f["usable"] for f in s["facts"]) == 2
    place.world.feeds["fia"] = rss()
    again = gather("2027-07-01T18:00:00Z")
    assert again["entries"] == s["entries"] and again["facts"] == s["facts"]
    text = (weekend.folder(2027, 10) / "state.json").read_text(encoding="utf8") + "".join(f.read_text(encoding="utf8") for f in weekend.NEXT.rglob("*.json"))
    assert "NEVER KEPT" not in text


def test_who_drives_in_qualifying_counts_and_a_practice_guest_does_not(place):
    place.world.cars[5] = dict(ENTRIES[5], driver_id="yuki-tsunoda", name="Yuki Tsunoda", code="TSU", number=22)
    s = gather("2027-07-02T14:30:00Z")
    assert s["results"]["fp1"][5]["driver_id"] == "yuki-tsunoda" and "isack-hadjar" in {e["driver_id"] for e in s["entries"]}
    s = gather(FRIDAY_NIGHT)
    assert "isack-hadjar" not in {e["driver_id"] for e in s["entries"]} and next(e for e in s["entries"] if e["driver_id"] == "yuki-tsunoda")["constructor_id"] == "red-bull"
    place.world.cars[5] = dict(ENTRIES[5], name="Invented Newcomer", code="NEW", number=99)
    new = next(e for e in gather(SATURDAY)["entries"] if e["number"] == 99)
    assert new["driver_id"] == "invented-newcomer" and new["new"]


def test_nothing_new_after_the_start(place):
    before = gather(SUNDAY)
    place.world.feeds["fia"] = paper(("Hadjar handed five-place grid penalty for British Grand Prix", "Sun, 04 Jul 2027 13:59:00 +0000"))
    place.log.clear()
    s = gather(AFTER)
    assert s["weather"] == before["weather"] and s["facts"] == [] and not any("/feeds/" in u or "forecast" in u for _, u, _ in place.log) and "race" in s["results"]


def test_robots_and_refusals_of_news_sources(place):
    place.world.robots = b"User-agent: *\nDisallow: /feeds/\n"
    assert source(gather(THURSDAY), "FIA news")["state"] == "refused" and not any("/feeds/" in u for _, u, _ in place.log)
    place.world.robots = b""
    place.faults.append(("/feeds/fia", 403))
    assert source(gather(THURSDAY), "FIA news")["state"] == "refused"
    place.faults.append(("/feeds/fia", 302, {"Location": "https://evil.example/feed"}))
    assert "another site" in source(gather(THURSDAY), "FIA news")["note"]
    place.world.feeds["fia"] = b"<rss>" + b" " * news.MAX_BYTES
    assert "more than" in source(gather(THURSDAY), "FIA news")["note"]
    place.world.feeds |= dict(sky=rss(("Stroll to start British GP from the pit lane", "https://www.skysports.com/f1/1", DATE)))
    place.world.feeds["fia"] = rss()
    assert not any("/feeds/sky" in u for _, u, _ in place.log)  # off unless the owner names it
    f, = gather(FRIDAY_NIGHT, also=("sky",))["facts"]
    assert f["usable"] and f["status"] == "reported" and f["kind"] == "pit_lane_start"


def test_a_damaged_state_file_is_replaced(place):
    gather(THURSDAY)
    file = weekend.folder(2027, 10) / "state.json"
    file.write_text(file.read_text(encoding="utf8")[:500], encoding="utf8")
    assert weekend.load(2027, 10) is None and gather(THURSDAY)["round"] == 10 and weekend.load(2027, 10)


# ---------------------------------------------------------------- one bad value stops nothing (audit M2, L1)
def change(world, name, how):
    """The provider answers as before, except for one kind of answer."""
    real = type(world).answer.__get__(world)

    def answer(path, q):
        status, data = real(path, q)
        return (status, how(data) or data) if name in path else (status, data)
    world.answer = answer


def first_race(**new):
    return lambda d: d["MRData"]["RaceTable"]["Races"][0].update(new)


def weather_of(name, value):
    return lambda d: d["hourly"].update({name: [value] * 24})


@pytest.mark.parametrize("name, how, source_name, state", [
    ("/races/", first_race(date="TBC"), "Jolpica", "failed"), ("/races/", first_race(time="TBC"), "Jolpica", "ok"), ("/races/", first_race(round="x"), "Jolpica", "failed"), ("/races/", first_race(Circuit=7), "Jolpica", "failed"),
    ("/v1/sessions", lambda d: d[0].update(date_start="soon"), "OpenF1", "ok"), ("/v1/sessions", lambda d: [r | dict(date_start="soon") for r in d], "OpenF1", "failed"), ("/v1/sessions", lambda d: [1, None, "x"], "OpenF1", "failed"),
    ("/v1/drivers", lambda d: d[0].update(driver_number="one"), "OpenF1", "ok"), ("/v1/session_result", lambda d: d[0].update(position="first"), "OpenF1", "ok"),
    ("/v1/forecast", weather_of("precipitation_probability", "high"), "Open-Meteo", "ok"), ("/v1/forecast", lambda d: d.update(hourly_units=3), "Open-Meteo", "failed")])
def test_a_malformed_value_is_left_out_and_the_rest_is_kept(place, name, how, source_name, state):
    change(place.world, name, how)
    s = gather(FRIDAY_NIGHT)
    assert s == weekend.load(2027, 10) and source(s, source_name)["state"] == state, source(s, source_name)
    assert s["race_utc"] == "2027-07-04T14:00:00Z" and len(s["entries"]) == 22 and (s["notes"] or state == "failed")  # a lost row is not a driver who is out
    others = {"OpenF1", "Jolpica", "Open-Meteo", "FIA news"} - {source_name}
    assert all(source(s, n)["state"] == "ok" for n in others) and (name == "/v1/sessions" or len(s["results"]["sprint_qualifying"]) >= 21) and s["weather"]["race"]["air_c" if source_name == "Open-Meteo" and state == "ok" else "rain_mm"] is not None if name != "/v1/forecast" or state == "ok" else s["weather"] is None


def test_an_answer_of_another_kind_keeps_what_was_read_before(place):
    good = gather(FRIDAY_NIGHT)
    for name in ("/v1/session_result", "/v1/drivers", "/v1/forecast"):
        change(place.world, name, lambda d: [dict(nonsense=1)])
        s = gather("2027-07-02T21:00:00Z")
        assert s["results"] == good["results"] and s["weather"]["race"] == good["weather"]["race"], name


def test_a_feed_with_an_impossible_date_is_read(place):
    place.world.feeds["fia"] = paper(("Hadjar handed five-place grid penalty for British Grand Prix", "0001-01-01T00:00:00+14:00"), ("Stroll to start British GP from the pit lane", DATE))
    facts = gather(FRIDAY_NIGHT)["facts"]
    assert [(f["driver_id"], f["usable"]) for f in facts] == [("lance-stroll", True), ("isack-hadjar", False)] and "no date" in facts[1]["why_not"]


@pytest.mark.parametrize("name, value, part", [("precipitation_probability", 300, "rain_chance"), ("temperature_2m", 900, "air_c"), ("precipitation", -1, "rain_mm"), ("wind_speed_10m", 1e9, "wind_ms"), ("temperature_2m", None, "air_c"), ("temperature_2m", True, "air_c")])
def test_impossible_weather_is_left_out(place, name, value, part):
    change(place.world, "/v1/forecast", weather_of(name, value))
    s = gather(THURSDAY)
    assert s["weather"]["race"][part] is None and sum(v is not None for v in s["weather"]["race"].values()) == 3 and any("Open-Meteo" in n for n in s["notes"])


def test_doubled_and_impossible_results(place):
    change(place.world, "/v1/", lambda d: d + d if isinstance(d, list) else d)
    s = gather(FRIDAY_NIGHT)
    assert len(s["results"]["fp1"]) == len(s["results"]["sprint_qualifying"]) == 22 and any("sent twice" in n for n in s["notes"])
    place.world.answer = type(place.world).answer.__get__(place.world)
    change(place.world, "/v1/session_result", lambda d: d[3].update(position=-1))
    s = weekend.collect(2027, 10, now=weekend.time_of("2027-07-02T20:30:00Z"), client=net.Client(None, say=lambda t: None, sleep=lambda s: None), say=lambda t: None)
    assert len(s["results"]["fp1"]) == 22 and any("impossible" in n for n in s["notes"])  # 21 rows do not replace the 22 that were read before
    weekend.folder(2027, 10).joinpath("state.json").unlink()
    place.world.answer = type(place.world).answer.__get__(place.world)
    change(place.world, "/v1/session_result", lambda d: d[3].update(position=1))
    s = gather(FRIDAY_NIGHT)
    assert "sprint_qualifying" not in s["results"] and any("twice with different values" in n for n in s["notes"])


# ---------------------------------------------------------------- the season file and the command
def test_the_season_file():
    c = weekend.calendar(2027)
    assert len(c["races"]) == 24 and [r["round"] for r in c["races"]] == list(range(1, 25)) and sum(r["sprint"] for r in c["races"]) == 10 and all(r["laps"] is None for r in c["races"])
    for r in c["races"]:
        starts = [weekend.time_of(s["start_utc"]) for s in r["sessions"]]
        assert starts == sorted(starts) and r["sessions"][-1]["start_utc"] == r["race_utc"] and ("sprint" in {s["name"] for s in r["sessions"]}) == r["sprint"] and starts[-1] - starts[0] < timedelta(days=3)
        assert r["circuit_id"] in news.ALIASES and r["circuit_id"] in news.races_in(news.simple(r["name"])), r["name"]
    teams = [e["constructor_id"] for e in c["entries"]]
    assert len(teams) == 22 and all(teams.count(t) == 2 for t in teams) and len({e["number"] for e in c["entries"]}) == 22 and all(e["source"] for e in c["entries"]) and all(x["source"] for x in c["rules"])
    assert "Motorsport.com gives 17:00" in weekend.planned(2027, 8)["note"]  # audit L6
    if (STORE / "history" / "drivers.parquet").exists():
        import pandas as pd
        ids = {n: set(pd.read_parquet(STORE / "history" / f"{n}.parquet").id) for n in ("drivers", "constructors", "circuits")}
        assert {r["circuit_id"] for r in c["races"]} <= ids["circuits"] and set(teams) <= ids["constructors"] and {e["driver_id"] for e in c["entries"] if not e["new"]} <= ids["drivers"]


def test_the_command(place, capsys, monkeypatch):
    calls = []
    monkeypatch.setattr(weekend, "lock", lambda s: calls.append(s["round"]))
    assert weekend.main(["--season", "2027", "--round", "10", "--plan"]) == 0 and "Nothing was downloaded" in capsys.readouterr().out and not place.log
    assert weekend.main(["--season", "2027", "--round", "10", "--status"]) == 0 and "nothing was gathered yet" in capsys.readouterr().out
    assert weekend.main(["--season", "2027", "--round", "99"]) == 2 and weekend.main(["--season", "2027"]) == 2 and weekend.main(["--season", "2031", "--round", "1"]) == 2
    assert weekend.main(["--season", "2027", "--round", "10"]) == 0 and calls == [10]
    assert "Gathering what is known" in capsys.readouterr().out
    place.faults.extend(("/", 500) for _ in range(60))
    assert weekend.main(["--season", "2027", "--round", "10"]) == 1 and weekend.main(["--season", "2027", "--round", "10", "--status"]) == 0
    assert "is kept" in capsys.readouterr().out


def test_a_refused_lock_loses_nothing(monkeypatch):
    lines, got = [], []
    from pitwall import nextrace
    monkeypatch.setattr(nextrace, "lock", lambda season, rd: got.append((season, rd)))
    weekend.lock(dict(season=2027, round=1), lines.append)
    monkeypatch.setattr(nextrace, "lock", lambda season, rd: 1 / 0)
    weekend.lock(dict(season=2027, round=1), lines.append)
    assert got == [(2027, 1)] and "was locked" in lines[0] and "not locked: division by zero" in lines[-1]


def test_a_penalty_that_is_wiped_goes_and_one_that_is_not_reversed_stays():
    """Found in the second round of the audit."""
    entries = weekend.season_file()["entries"] if hasattr(weekend, "season_file") else json.loads((Path(news.__file__).parent / "season_2027.json").read_text())["entries"]
    said = lambda title: news.cancels(news.simple(title), entries)
    assert ("start", "lando-norris") in said("Norris has grid penalty wiped after McLaren protest")
    assert ("start", "lando-norris") in said("Norris penalty reversed, FIA confirms")
    for title in ("Norris penalty not reversed, FIA confirms", "Norris penalty will not be overturned", "McLaren protest over Norris penalty"):
        assert not said(title), title
