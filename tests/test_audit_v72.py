"""Properties that the audit of version 7.2 found true and that must stay true. The findings are in docs/AUDIT_V72.md.

Every headline, result and state here is INVENTED. Nothing was said by a real source or happened."""
import copy
import hashlib
import json
from datetime import datetime, timedelta, timezone

import pytest

from pitwall import history, news, nextrace, weekend
from pitwall.config import STORE, InputError
from pitwall.livefeed import hub, sources

real = pytest.mark.skipif(not (STORE / "history" / "results.parquet").exists() or (STORE / "SYNTHETIC.txt").exists(), reason="needs the race history")
BAHRAIN = weekend.planned(2027, 1) | dict(season=2027)
ENTRIES = weekend.calendar(2027)["entries"]
IDS = [e["driver_id"] for e in ENTRIES]
START = datetime(2027, 3, 14, 15, tzinfo=timezone.utc)
at = lambda text: datetime.fromisoformat(text).replace(tzinfo=timezone.utc)


def usable(title, sources=1):
    """`sources` papers have the same title. Since the audit one report alone takes nobody out of a race (H1)."""
    items = [news.item(news.Feed("x", f"X{k}", "https://x.example/f", "reported", True, ""), title, f"https://x.example/{k}", at("2027-03-13T18:00"), at("2027-03-13T19:00")) for k in range(sources)]
    return [(f["kind"], f["driver_id"], f["places"]) for f in news.judge(items, BAHRAIN, ENTRIES, {}) if f["usable"]]


@pytest.mark.parametrize("title, fact", [
    ("Verstappen handed five-place grid penalty for Bahrain Grand Prix", ("grid_penalty", "max-verstappen", 5)),
    ("Stewards give Russell three-place grid penalty for impeding Hamilton", ("grid_penalty", "george-russell", 3)),
    ("Colapinto to start Bahrain GP from pit lane after Alpine set-up changes", ("pit_lane_start", "franco-colapinto", None)),
    ("Sainz will not race in Bahrain, Williams confirms", ("not_racing", "carlos-sainz-jr", None)),
])
def test_fresh_headlines_that_state_a_fact(title, fact):
    assert usable(title, 2) == [fact] and (usable(title) == [fact]) == (fact[0] != "not_racing")


@pytest.mark.parametrize("title", [
    "Norris faces possible five-place grid penalty in Bahrain", "Could Leclerc start the Bahrain Grand Prix from the pit lane?", "Mercedes win appeal: Antonelli five-place grid penalty rescinded",
    "Hadjar carries five-place grid penalty to Saudi Arabia", "Verstappen and Norris collide; one gets five-place grid penalty", "Verstappen says Norris deserved a five-place grid penalty", "Stroll will not miss Bahrain Grand Prix despite wrist injury",
    "Marquez handed three-place grid penalty for Qatar MotoGP", "Formula 2: Camara hit with five-place grid drop in Bahrain", "Leclerc given three-place grid penalty, Norris five in Bahrain", "Lindblad handed five-place grid penalty for Bahrain sprint",
    "Russell out of Bahrain FP1 after hydraulic leak", "Hamilton to start from pit lane if Ferrari change gearbox",
])
def test_fresh_headlines_that_state_no_fact(title):
    assert usable(title) == [] == usable(title, 2)


@pytest.mark.parametrize("link", ["javascript:alert(1)", "http://www.fia.com/a", "https://www.fia.com.evil.example/", "https://u:p@www.fia.com/a", "https://www.fia.com@evil.example/", "https://fia.com:8443/a", "//evil.example"])
def test_a_foreign_link_is_dropped(link):
    assert news.safe_link(link, "https://www.fia.com/rss/news") is None


def test_the_season_file_has_ten_sprints_and_the_right_bahrain_and_melbourne_times():
    races = weekend.calendar(2027)["races"]
    assert [r["round"] for r in races if r["sprint"]] == [1, 3, 4, 7, 8, 10, 14, 21, 23, 24] and len(races) == 24 and len(set(IDS)) == 22
    # Summer time ends in Melbourne in the night before the race, so the race is one hour further from UTC than qualifying.
    assert races[0]["race_utc"] == "2027-03-14T15:00:00Z" and [s["start_utc"][11:16] for s in races[2]["sessions"][-2:]] == ["05:00", "05:00"]


def weekend_state():
    s = copy.deepcopy(nextrace.state_of(2027, 1)[0])
    table = [dict(driver_id=d, position=k, q1_ms=90_000 + 50 * k) for k, d in enumerate(IDS[::-1], 1)]
    return s | dict(read_utc="2027-03-14T14:00:00Z", results=dict(fp1=[dict(driver_id=d, best_ms=90_000 + 100 * k) for k, d in enumerate(IDS[::-1])], sprint_qualifying=table, qualifying=table),
                    sessions=[x | dict(state="done") for x in s["sessions"]], grid=[dict(driver_id=r["driver_id"], position=r["position"]) for r in table])


@pytest.fixture
def folder(tmp_path, monkeypatch):
    monkeypatch.setattr(nextrace, "FOLDER", tmp_path)
    return tmp_path


def drivers(state, now):
    return nextrace.forecast(state, at(now), 500)["drivers"]


@real
def test_what_comes_later_changes_no_stage(folder):
    s, empty = weekend_state(), nextrace.state_of(2027, 1)[0]
    assert drivers(s, "2027-03-12T10:00") == drivers(empty, "2027-03-12T10:00")  # nothing was run yet
    only = s | dict(results=dict(fp1=s["results"]["fp1"]), grid=None)
    assert drivers(s, "2027-03-12T13:00") == drivers(only, "2027-03-12T13:00")
    more = s | dict(results=s["results"] | dict(race=[dict(driver_id=IDS[3], position=1)], sprint=[dict(driver_id=IDS[3], position=1)]))
    for now in ("2027-03-13T18:00", "2027-03-14T14:30", "2027-03-14T20:00"):
        assert drivers(more, now) == drivers(s, now)


@real
@pytest.mark.parametrize("published", ["2027-03-13T11:00:01Z", None, "rubbish"])
def test_a_late_or_undated_fact_is_ignored(folder, published):
    fact = dict(id="a", kind="grid_penalty", driver_id=IDS[0], places=10, usable=True, why_not=None, status="official", published_utc=published)
    s = nextrace.state_of(2027, 1)[0]
    f = nextrace.forecast(s | dict(facts=[fact]), at("2027-03-13T11:00"), 500)
    assert not f["used"] and len(f["ignored"]) == 1 and f["drivers"] == drivers(s, "2027-03-13T11:00")


@real
def test_no_lock_from_the_start_on(folder):
    for late in (START, START + timedelta(seconds=1)):
        with pytest.raises(InputError, match="has started"):
            nextrace.lock(2027, 1, late)
    assert nextrace.lock(2027, 1, START - timedelta(seconds=1))["seq"] == 1
    file = folder / "2027-01" / "locks.jsonl"
    file.write_text(file.read_text(encoding="utf8").replace('"seq": 1', '"seq": 1, "x": 0', 1), encoding="utf8")
    assert nextrace.locks(2027, 1)[1]


def test_a_release_with_a_wrong_checksum_or_from_elsewhere_is_refused(tmp_path, monkeypatch):
    def offer(digest, url):
        release = dict(tag_name="v9999.1.0", assets=[dict(name="f1db-csv.zip", digest="sha256:" + digest, browser_download_url=url)])
        monkeypatch.setattr(history, "fetch", lambda u, most: json.dumps(release).encode() if u == history.LATEST else b"INVENTED")
        with pytest.raises(ValueError, match="checksum"):
            history.newest(tmp_path / "x.zip")
        assert not any(tmp_path.iterdir())
    offer("0" * 64, "https://github.com/f1db/f1db/releases/download/v1/f1db-csv.zip")
    offer(hashlib.sha256(b"INVENTED").hexdigest(), "https://evil.example/f1db-csv.zip")


def test_a_recording_is_named_as_one():
    assert sources.Recorded.name == "recorded" and "Recording" in hub.WHO["recorded"] and "live" not in hub.WHO["recorded"].lower()
