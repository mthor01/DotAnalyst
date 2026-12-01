"""Prize pool, tier, dates and place of a league from Liquipedia's wiki, found by its league id."""
import json
import threading
import time
from pathlib import Path

import httpx
import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from dotanalyst import liquipedia
from dotanalyst.db import Base, Derived, LeagueCatalog

FIXTURES = Path(__file__).parent / "fixtures"
NOW = 1_795_100_000
DAY = 86400


@pytest.fixture
def session():
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    Derived.metadata.create_all(engine)
    with Session(engine) as s:
        yield s


def wiki(asked: list[httpx.Request], fixture: str) -> httpx.Client:
    def answer(request: httpx.Request) -> httpx.Response:
        asked.append(request)
        return httpx.Response(200, content=(FIXTURES / fixture).read_bytes())

    return httpx.Client(transport=httpx.MockTransport(answer))


def test_infobox_reads_the_fields():
    text = json.loads((FIXTURES / "lp_found.json").read_text(encoding="utf-8"))["query"]["pages"]["501"]["revisions"][0]
    assert liquipedia.infobox(text["slots"]["main"]["*"]) == {
        "lp_tier": 3, "prize_usd": 50000, "start_date": "2026-11-07", "end_date": "2026-11-20", "location": "Jönköping, Sweden",
        "region": "Europe",
    }  # fmt: skip


def test_infobox_survives_odd_values():
    box = "{{Infobox league\n|liquipediatier=Qualifier\n|prizepoolusd=TBA\n|sdate=2026-11-??\n|type=Online\n|country=Europe\n}}"
    assert liquipedia.infobox(box) == {"lp_tier": None, "prize_usd": None, "start_date": None, "end_date": None, "location": "Online, Europe", "region": "Europe"}
    assert liquipedia.infobox("no infobox here") == {**dict.fromkeys(("lp_tier", "prize_usd", "start_date", "end_date", "location")), "region": ""}
    assert liquipedia.infobox("{{Infobox league\n|prizepoolusd=$1,600,000.00\n|liquipediatier=1}}")["prize_usd"] == 1600000


def test_lookup_stores_a_found_page_and_sends_the_agent(session):
    session.add(LeagueCatalog(league_id=1001, name="Grand Cup 2026"))
    asked: list[httpx.Request] = []
    assert liquipedia.lookup(session, wiki(asked, "lp_found.json"), 1001, NOW)
    (request,) = asked
    assert request.headers["User-Agent"] == liquipedia.AGENT and "github.com/mthor01/DotAnalyst" in liquipedia.AGENT
    assert request.url.params["gsrsearch"] == 'insource:"leagueid=1001"'
    row = session.get(LeagueCatalog, 1001)
    assert (row.lp_page, row.lp_tier, row.prize_usd, row.end_date, row.lp_checked) == ("Grand Cup/2026", 3, 50000, "2026-11-20", NOW)


def test_a_miss_is_kept_and_not_asked_again_for_a_week(session):
    session.add(LeagueCatalog(league_id=1003, name="Friday Amateur League S9", last_game=NOW - DAY))
    assert not liquipedia.lookup(session, wiki([], "lp_none.json"), 1003, NOW)
    row = session.get(LeagueCatalog, 1003)
    assert row.lp_checked == NOW and row.lp_page is None
    assert not liquipedia.due(row, NOW + 6 * DAY)
    assert liquipedia.due(row, NOW + 8 * DAY)  # still playing: asked again, a page may have come
    row.last_game = NOW - 90 * DAY
    assert not liquipedia.due(row, NOW + 8 * DAY)  # finished: never again


def test_a_page_of_an_event_long_before_the_leagues_games_is_another_events(session):
    # a lobby league (FACEIT's) once hosted a two-day qualifier whose page names its id; the league plays on for years
    session.add(LeagueCatalog(league_id=1001, name="Lobby League", first_game=NOW + 200 * DAY, last_game=NOW + 300 * DAY))
    assert not liquipedia.lookup(session, wiki([], "lp_found.json"), 1001, NOW + 300 * DAY)  # the page ends 2026-11-20
    row = session.get(LeagueCatalog, 1001)
    assert (row.lp_page, row.lp_tier, row.end_date, row.lp_checked) == (None, None, None, NOW + 300 * DAY)
    # within MISMATCH_DAYS of its first game it is the league's own
    row.first_game = liquipedia.catalog.day_end("2026-11-20") + 20 * DAY
    assert liquipedia.lookup(session, wiki([], "lp_found.json"), 1001, NOW + 300 * DAY)


def test_a_kept_page_that_does_not_fit_the_games_is_asked_again(session):
    row = LeagueCatalog(league_id=1001, name="Lobby League", lp_page="Cup/Qualifier", lp_checked=NOW, start_date="2026-01-01",
                        end_date="2026-01-02", first_game=NOW - 10 * DAY, last_game=NOW)  # fmt: skip
    assert liquipedia.due(row, NOW + DAY)
    row.end_date = row.start_date = None
    assert not liquipedia.due(row, NOW + DAY)


def test_a_league_seen_live_long_after_the_pages_event_has_another_page():
    # an amateur league's games are known only once its page is opened; Steam's live list still saw it playing
    row = LeagueCatalog(league_id=1001, name="Lobby League", live_seen=NOW)
    assert not liquipedia.fits(row, "2026-01-01", "2026-01-02")
    assert liquipedia.fits(row, "2026-11-01", None)  # started under 30 days before


def test_a_league_liquipedia_was_never_asked_about_is_due(session):
    assert liquipedia.due(LeagueCatalog(league_id=1, name="x"), NOW)


def test_a_failed_request_changes_nothing(session):
    session.add(LeagueCatalog(league_id=1001, name="Grand Cup 2026"))
    broken = httpx.Client(transport=httpx.MockTransport(lambda r: httpx.Response(503)))
    assert not liquipedia.lookup(session, broken, 1001, NOW)
    assert session.get(LeagueCatalog, 1001).lp_checked is None


def test_lookups_keep_two_seconds_apart(monkeypatch):
    monkeypatch.setattr(liquipedia, "PAUSE", 0.05)
    monkeypatch.setitem(liquipedia._paced, "last", 0.0)
    start = time.monotonic()
    threads = [threading.Thread(target=liquipedia.pace) for _ in range(3)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert time.monotonic() - start >= 0.1


def structure_client(asked: list[httpx.Request], fail: bool = False) -> httpx.Client:
    """Liquipedia's subpage list, the event page with its subpages in one answer, and the commons bracket layout."""

    def answer(request: httpx.Request) -> httpx.Response:
        asked.append(request)
        if fail:
            return httpx.Response(500)
        if request.url.host == "liquipedia.net" and request.url.path.startswith("/commons/"):
            return httpx.Response(200, content=(FIXTURES / "lp_layout.json").read_bytes())
        if request.url.params.get("list") == "allpages":
            return httpx.Response(200, content=(FIXTURES / "lp_allpages.json").read_bytes())
        return httpx.Response(200, content=(FIXTURES / "lp_pages.json").read_bytes())

    return httpx.Client(transport=httpx.MockTransport(answer))


def row() -> LeagueCatalog:
    return LeagueCatalog(league_id=1002, name="Pro Series 5", lp_page="Pro Series 5", lp_checked=NOW)


def test_structure_fetches_pages_and_layouts_once(tmp_path):
    asked: list[httpx.Request] = []
    found = liquipedia.structure(structure_client(asked), row(), tmp_path, NOW, finished=False)
    assert len(asked) == 3 and found["brackets"][0]["title"] == "Playoffs"
    titles = asked[1].url.params["titles"].split("|")
    assert titles == ["Pro Series 5", "Pro Series 5/Playoffs", "Pro Series 5/Region", "Pro Series 5/prizepool"]  # no Statistics, nothing deeper; prizepool names the winner
    assert any(m["time"] and m["opponents"] == ["Team A", "Team B"] for m in found["upcoming"])  # from the subpage
    liquipedia.structure(structure_client(asked), row(), tmp_path, NOW + 5 * 3600, finished=False)
    assert len(asked) == 3  # within 6 hours: from data/leagues/1002.lp.json
    liquipedia.structure(structure_client(asked), row(), tmp_path, NOW + 7 * 3600, finished=False)
    assert len(asked) == 5  # pages again, the layout not: it never changes
    liquipedia.structure(structure_client(asked), row(), tmp_path, NOW + 90 * DAY, finished=True)
    assert len(asked) == 5


def test_a_qualifier_child_is_dropped(tmp_path):
    found = liquipedia.structure(structure_client([]), row(), tmp_path, NOW, finished=False)
    assert [g["title"] for g in found["groups"]] == ["Group A"]  # not Group Q of the Region qualifier (league 1999)


def test_a_failed_refresh_keeps_the_old_structure(tmp_path):
    old = liquipedia.structure(structure_client([]), row(), tmp_path, NOW, finished=False)
    asked: list[httpx.Request] = []
    again = liquipedia.structure(structure_client(asked, fail=True), row(), tmp_path, NOW + 7 * 3600, finished=False)
    assert asked and again == old
    assert liquipedia.structure(structure_client([], fail=True), row(), tmp_path / "empty", NOW, finished=False) is None


def test_empty_bracket_slots_are_read_from_their_match_pages(tmp_path):
    from tests.test_lp_structure import MATCH_PAGE, NEW_STYLE

    def revisions(pages: dict) -> dict:
        return {"query": {"pages": {str(i): {"title": t, "revisions": [{"slots": {"main": {"*": x}}}]} for i, (t, x) in enumerate(pages.items())}}}

    asked: list[httpx.Request] = []

    def answer(request: httpx.Request) -> httpx.Response:
        asked.append(request)
        if request.url.params.get("list") == "allpages":
            return httpx.Response(200, json={"query": {"allpages": []}})
        if "Match:ID" in request.url.params.get("titles", ""):
            return httpx.Response(200, json=revisions({"Match:ID QQQQ R01-M001": MATCH_PAGE}))
        return httpx.Response(200, json=revisions({"Pro Series 6": NEW_STYLE}))

    found = liquipedia.pages(httpx.Client(transport=httpx.MockTransport(answer)), "Pro Series 6", 1002)
    assert len(asked) == 3 and asked[2].url.params["titles"] == "Match:ID QQQQ R01-M001"
    assert set(found) == {"Pro Series 6", "Match:ID QQQQ R01-M001"}


def test_a_structure_kept_by_an_older_version_is_read_again(tmp_path):
    (tmp_path / "leagues").mkdir()
    (tmp_path / "leagues" / "1002.lp.json").write_text(json.dumps({"fetched": NOW, "page": "Pro Series 5", "found": {}}))
    asked: list[httpx.Request] = []
    found = liquipedia.structure(structure_client(asked), row(), tmp_path, NOW, finished=True)
    assert asked and found["brackets"]


def test_infobox_reads_region():
    assert liquipedia.infobox("{{Infobox league\n|country=Germany\n|type=Offline\n}}")["region"] == "Europe"
    assert liquipedia.infobox("{{Infobox league\n|region=Southeast Asia\n|country=Singapore\n}}")["region"] == "SEA"


def test_kept_and_due(tmp_path):
    row = LeagueCatalog(league_id=1002, name="Pro Series 5", lp_page="Pro Series 5")
    assert liquipedia.kept(1002, tmp_path) is None and liquipedia.structure_due(row, tmp_path, 0, False)
    kept = tmp_path / "leagues" / "1002.lp.json"
    kept.parent.mkdir()
    kept.write_text(json.dumps({"version": liquipedia.VERSION, "fetched": 1000, "page": "Pro Series 5", "found": {"x": 1}}))
    assert liquipedia.kept(1002, tmp_path) == {"x": 1}  # whatever its age
    assert not liquipedia.structure_due(row, tmp_path, 1000 + 3600, False)
    assert liquipedia.structure_due(row, tmp_path, 1000 + liquipedia.STRUCTURE_HOURS * 3600, False)
    assert not liquipedia.structure_due(row, tmp_path, 10**9, True)  # a finished league's is kept for good
    kept.write_text(json.dumps({"version": 1, "fetched": 1000, "page": "Pro Series 5", "found": {"x": 1}}))
    assert liquipedia.kept(1002, tmp_path) is None and liquipedia.structure_due(row, tmp_path, 1001, True)
    kept.write_text("not json")
    assert liquipedia.kept(1002, tmp_path) is None


# ---- Liquipedia's list of upcoming and ongoing tournaments (its sidebar), for Explore
SIDEBAR = """
*Upcoming
** Grand_Cup/30 | Grand Cup S30 | icon= | iconfile=File:Grand.png | startdate=Dec 02 | enddate=Dec 13
** Small_Cup/4/Open_Qualifier_1 | Small Cup OQ1 | icon= | startdate=Dec 04 | enddate=Dec 07

*Ongoing
** Big_League/41 | Big League 41 | icon= | startdate=Nov 12 | enddate=Nov 28

*Completed
** Old_Cup/2 | Old Cup S2 | icon= | startdate=Nov 03 | enddate=Nov 20
"""


def box(name: str, tier: int, sdate: str, edate: str, leagueid: str = "") -> str:
    return (f"{{{{Infobox league\n|name={name}\n|liquipediatier={tier}\n|sdate={sdate}\n|edate={edate}\n|type=Online\n"
            f"|region=Europe\n|prizepoolusd=$100,000\n|leagueid={leagueid}\n}}}}")  # fmt: skip


def lp_pages(texts: dict[str, str]) -> dict:
    pages = {str(i): {"title": t, "revisions": [{"slots": {"main": {"*": x}}}]} for i, (t, x) in enumerate(texts.items())}
    return {"query": {"pages": pages}}


def test_sidebar_reads_upcoming_and_ongoing():
    assert liquipedia.sidebar(SIDEBAR) == [
        {"page": "Grand Cup/30", "state": "upcoming"},
        {"page": "Small Cup/4/Open Qualifier 1", "state": "upcoming"},
        {"page": "Big League/41", "state": "ongoing"},
    ]


def test_the_tournament_list_is_kept(tmp_path):
    asked: list[httpx.Request] = []

    def answer(request: httpx.Request) -> httpx.Response:
        asked.append(request)
        if request.url.params["titles"] == "Liquipedia:Tournaments":
            return httpx.Response(200, json=lp_pages({"Liquipedia:Tournaments": SIDEBAR}))
        return httpx.Response(200, json=lp_pages({  # the qualifier's page not answered: left out
            "Grand Cup/30": box("Grand Cup Season 30", 1, "2026-12-02", "2026-12-13", leagueid="1009"),
            "Big League/41": box("Big League 41", 3, "2026-11-12", "2026-11-28"),
        }))  # fmt: skip

    client = httpx.Client(transport=httpx.MockTransport(answer))
    assert liquipedia.fetch_list(client, tmp_path, NOW) == 2
    assert asked[1].url.params["titles"] == "Grand Cup/30|Small Cup/4/Open Qualifier 1|Big League/41"
    assert asked[1].headers["User-Agent"] == liquipedia.AGENT
    kept = json.loads((tmp_path / "explore" / "lp_tournaments.json").read_text())
    grand, big = kept["tournaments"]
    assert kept["read"] == NOW and grand == {
        "page": "Grand Cup/30", "name": "Grand Cup Season 30", "state": "upcoming", "league_id": 1009, "lp_tier": 1,
        "prize_usd": 100000, "start_date": "2026-12-02", "end_date": "2026-12-13", "location": "Online", "region": "Europe",
    }  # fmt: skip
    assert (big["league_id"], big["state"]) == (None, "ongoing")
    assert liquipedia.fetch_list(client, tmp_path, NOW + 5 * 3600) == 0 and len(asked) == 2  # read under 6 hours ago


def test_a_league_the_list_names_takes_its_page_when_the_lookup_missed(session, tmp_path):
    # Liquipedia's search lags behind a page's edits: the lookup of a new league id can miss a page the list names
    kept = tmp_path / "explore" / "lp_tournaments.json"
    kept.parent.mkdir()
    listed = {"page": "Grand Cup/30", "name": "Grand Cup Season 30", "state": "upcoming", "league_id": 1009, "lp_tier": 1,
              "prize_usd": 100000, "start_date": "2026-12-02", "end_date": "2026-12-13", "location": "Online", "region": "Europe"}  # fmt: skip
    other = {**listed, "page": "Small Cup/4", "league_id": 1010, "lp_tier": 2}
    kept.write_text(json.dumps({"read": NOW, "tournaments": [listed, other, {**listed, "page": "No Id/1", "league_id": None}]}))
    session.add_all([LeagueCatalog(league_id=1009, name="Grand Cup Season 30", lp_checked=NOW),
                     LeagueCatalog(league_id=1010, name="Small Cup 4", lp_page="Small Cup/4", lp_tier=3, lp_checked=NOW)])  # fmt: skip
    assert liquipedia.adopt(session, tmp_path, NOW + 60) == 1
    row = session.get(LeagueCatalog, 1009)
    assert (row.lp_page, row.lp_tier, row.prize_usd, row.start_date, row.region, row.lp_checked) == \
        ("Grand Cup/30", 1, 100000, "2026-12-02", "Europe", NOW + 60)  # fmt: skip
    assert session.get(LeagueCatalog, 1010).lp_tier == 3  # a page found by its lookup is left as it is
    assert liquipedia.adopt(session, tmp_path / "nothing", NOW) == 0  # no list kept


def test_a_failed_tournament_list_keeps_the_old(tmp_path):
    kept = tmp_path / "explore" / "lp_tournaments.json"
    kept.parent.mkdir()
    kept.write_text(json.dumps({"read": 0, "tournaments": [{"page": "Old"}]}))
    broken = httpx.Client(transport=httpx.MockTransport(lambda r: httpx.Response(503)))
    assert liquipedia.fetch_list(broken, tmp_path, NOW) == 0
    assert json.loads(kept.read_text())["tournaments"] == [{"page": "Old"}]
