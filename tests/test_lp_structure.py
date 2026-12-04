"""Liquipedia's page source read into brackets, groups, upcoming matches and rosters (invented fixtures)."""
import calendar
from pathlib import Path

import pytest

from dotanalyst import lp_structure as lp

FIXTURES = Path(__file__).parent / "fixtures"
EVENT = (FIXTURES / "lp_event.txt").read_text()
LAYOUT = lp.layout((FIXTURES / "lp_layout.txt").read_text())
NOV_20 = calendar.timegm((2026, 11, 20, 0, 0, 0))


@pytest.fixture
def found():
    return lp.structure({"Pro Series 5": EVENT}, {"Bracket/4DE": LAYOUT}, NOV_20)


def names(m: dict) -> list:
    return [o["name"] if isinstance(o, dict) else o for o in m["opponents"]]


def test_the_event_pages_twitch_channel_is_its_stream(found):
    assert found["stream"] == "https://www.twitch.tv/Some%20Stream"


def test_params_respect_nested_braces():
    p = lp.params("Match|date=X {{Abbr/CET}}|map1={{Map|winner=1}}|a=b|[[Link|text]]")
    assert set(p) == {"date", "map1", "a", "1"}
    assert p["date"] == "X {{Abbr/CET}}" and p["map1"] == "{{Map|winner=1}}" and p["1"] == "[[Link|text]]"


def test_when_reads_the_zone():
    assert lp.when("November 13, 2026 - 11:00 {{Abbr/CET}}") == calendar.timegm((2026, 11, 13, 10, 0, 0))
    assert lp.when("November 13, 2026 - 11:00 {{Abbr/XYZ}}") == calendar.timegm((2026, 11, 13, 11, 0, 0))
    assert lp.when("November 13, 2026") == calendar.timegm((2026, 11, 13, 12, 0, 0))
    assert lp.when("TBA") is None


def test_match_reads_teams_date_ids_and_score():
    (_, body), *_ = lp.blocks(EVENT, "Match")
    m = lp.match(body)
    assert m["opponents"] == ["Team A", "Team B"] and m["match_ids"] == [9001, 9002]
    assert m["score"] == [2, 0] and m["winner"] == 0 and len(m["maps"]) == 2
    assert m["time"] == calendar.timegm((2026, 11, 13, 10, 0, 0))


def test_layout_sections_and_feeders():
    by_id = {s["id"]: s for s in LAYOUT}
    assert {i for i, s in by_id.items() if s["section"] == "lower"} == {"R02-M002", "R03-M001"}
    assert by_id["R04-M001"]["root"] and (by_id["R04-M001"]["toupper"], by_id["R04-M001"]["tolower"]) == ("R02-M001", "R03-M001")


def test_round_names_page_header_beats_code_and_unknown_code(found):
    (playoffs,) = found["brackets"]
    assert playoffs["title"] == "Playoffs"
    upper, lower = playoffs["sections"]
    assert [r["name"] for r in upper["rounds"]] == ["Semifinals", "Upper Bracket Final", "Round 4"]  # no reset played
    assert [r["name"] for r in lower["rounds"]] == ["Lower Bracket Round 1", "Lower Bracket Final"]
    final = upper["rounds"][2]["matches"][0]
    assert final["id"] == "R04-M001" and final["feeders"] == ["R02-M001", "R03-M001"]
    assert upper["rounds"][0]["matches"][1]["winner"] == 1  # Team Z beat Team C


def test_tbd_matches_parse_and_are_not_upcoming(found):
    upper, lower = found["brackets"][0]["sections"]
    assert names(upper["rounds"][2]["matches"][0]) == [None, None] and names(lower["rounds"][1]["matches"][0]) == [None, None]
    assert all(None not in names(m) for m in found["upcoming"])


def test_group_standings_from_same_page_matchlists(found):
    (group,) = found["groups"]
    assert group["title"] == "Group A"
    rows = [(r["name"], r["series_wins"], r["series_losses"], r["map_wins"], r["map_losses"]) for r in group["rows"]]
    assert rows == [("Team A", 1, 0, 2, 0), ("Team B", 1, 1, 2, 3), ("Team C", 0, 1, 1, 2)]  # playoff games left out


def test_upcoming_soonest_first_and_not_stale(found):
    assert [names(m) for m in found["upcoming"]] == [["Team A", "Team C"], ["Team A", "Team Z"]]
    later = lp.structure({"Pro Series 5": EVENT}, {"Bracket/4DE": LAYOUT}, calendar.timegm((2026, 12, 2, 0, 0, 0)))
    assert later["upcoming"] == []


def test_rosters(found):
    assert found["rosters"] == [{"name": "Team A", "players": [
        {"handle": "Player 1", "role": "1", "sub": False}, {"handle": "Player 2", "role": "5", "sub": True}]}]  # fmt: skip


def test_identify_by_match_id_then_name(found):
    games = [{"match_id": 9001, "radiant": {"team_id": 3001}, "dire": {"team_id": 3002}}]
    lp.identify(found, games, [{"team_id": 3003, "name": "team c"}])
    first = found["brackets"][0]["sections"][0]["rounds"][0]["matches"]
    assert [o["team_id"] for o in first[0]["opponents"]] == [3001, 3002]  # by match 9001: Team A was Radiant
    assert [o["team_id"] for o in first[1]["opponents"]] == [3003, 0]  # Team C by name, Team Z unknown
    assert found["rosters"][0]["team_id"] == 3001 and found["groups"][0]["rows"][2]["team_id"] == 3003


def test_layout_names():
    assert lp.layout_names({"x": EVENT}) == {"Bracket/4DE"}


def test_group_members_match_their_matches_in_any_case():
    pool = [{"opponents": ["Team A", "TEAM B"], "score": [2, 1]}]
    rows = lp.group_rows(["team a", "Team B"], pool)
    assert [(r["name"], r["series_wins"]) for r in rows] == [("team a", 1), ("Team B", 0)]


# newer Liquipedia pages leave a bracket slot empty and keep the match on a page of its own, whose games name only
# their Dota match id: who won comes from our games
NEW_STYLE = """==={{Stage|Playoffs}}===
{{Bracket|Bracket/4DE|id=QQQQ
|R1M1={{Match}}
|R1M2={{Match
|opponent1={{TeamOpponent|Team C}}
|opponent2={{TeamOpponent|Team D}}
|map1={{Map|team1side=radiant|winner=1}}
}}
}}
===Group A===
{{GroupStandings|{{TeamOpponent|Team A}}|{{TeamOpponent|Team B}}}}
{{Matchlist|id=LLLL|M1={{Match|opponent1={{TeamOpponent|Team A}}|opponent2={{TeamOpponent|Team B}}|map1={{ApiMap|matchid=9201}}}}}}
"""
MATCH_PAGE = """{{MatchPage
|opponent1={{TeamOpponent|Team A}}
|opponent2={{TeamOpponent|Team B}}
|date=November 25, 2026 - 11:15 {{Abbr/CET}}
|map1={{ApiMap|matchid=9101}}
|map2={{ApiMap|matchid=9102|reversed=true}}
|map3={{ApiMap|matchid=9103}}
}}"""
NEW_PAGES = {"Pro Series 6": NEW_STYLE, "Match:ID QQQQ R01-M001": MATCH_PAGE}


def won(match_id, radiant, dire, radiant_win=True) -> dict:
    return {"match_id": match_id, "radiant": {"team_id": radiant}, "dire": {"team_id": dire}, "radiant_win": radiant_win}


def test_empty_bracket_slots_name_their_match_pages():
    assert lp.match_pages({"Pro Series 6": NEW_STYLE}) == ["Match:ID QQQQ R01-M001"]


def test_a_match_page_fills_its_slot_and_api_maps_read_their_side():
    found = lp.structure(NEW_PAGES, {"Bracket/4DE": LAYOUT}, NOV_20)
    assert found["brackets"][0]["title"] == "Playoffs"  # {{Stage|Playoffs}} as its text
    m = found["brackets"][0]["sections"][0]["rounds"][0]["matches"][0]
    assert names(m) == ["Team A", "Team B"]
    assert [(p["match_id"], p["team1side"]) for p in m["maps"]] == [(9101, "radiant"), (9102, "dire"), (9103, "radiant")]
    assert all(names(u) != ["Team A", "Team B"] for u in found["upcoming"])  # its games were played


def test_map_winners_come_from_our_games():
    found = lp.structure(NEW_PAGES, {"Bracket/4DE": LAYOUT}, NOV_20)
    games = [won(9101, 3001, 3002), won(9102, 3002, 3001), won(9103, 3001, 3002), won(9201, 3001, 3002)]
    lp.identify(found, games, [])
    m = found["brackets"][0]["sections"][0]["rounds"][0]["matches"][0]
    assert [o["team_id"] for o in m["opponents"]] == [3001, 3002]
    assert m["score"] == [2, 1] and m["winner"] == 0  # the reversed second game went to Team B, Radiant there
    (group,) = found["groups"]
    assert [(r["name"], r["series_wins"], r["map_wins"]) for r in group["rows"]] == [("Team A", 1, 1), ("Team B", 0, 0)]


def test_empty_match_list_slots_are_read_from_their_match_pages():
    text = "===Group B===\n{{GroupStandings|{{TeamOpponent|Team A}}|{{TeamOpponent|Team B}}}}\n{{Matchlist|id=MMMM|M1={{Match}}}}"
    assert lp.match_pages({"Pro Series 6": text}) == ["Match:ID MMMM 0001"]
    found = lp.structure({"Pro Series 6": text, "Match:ID MMMM 0001": MATCH_PAGE}, {}, NOV_20)
    lp.identify(found, [won(9101, 3001, 3002), won(9102, 3002, 3001), won(9103, 3001, 3002)], [])
    rows = found["groups"][0]["rows"]
    assert [(r["name"], r["series_wins"], r["map_wins"], r["map_losses"]) for r in rows] == [("Team A", 1, 2, 1), ("Team B", 0, 1, 2)]


def test_best_of_from_the_maps_listed_or_the_match():
    (_, body), *_ = lp.blocks(EVENT, "Match")
    assert lp.match(body)["best_of"] == 3  # three maps listed, one skipped
    assert lp.match("Match|bestof=5|map1={{Map|winner=1}}")["best_of"] == 5


def test_winner_from_prize_pool_slots():
    new = "{{Prize pool|\n|{{Slot|place=1|usdprize=100|{{TeamOpponent|Team A}}}}\n|{{Slot|place=2|{{TeamOpponent|Team B}}}}\n}}"
    old = "{{prize pool slot|place=1|usdprize=100|{{TeamOpponent|Team C}}}}"
    assert lp.winner({"E": new}) == "Team A" and lp.winner({"E": old}) == "Team C"
    assert lp.winner({"E": "no table"}) is None
    assert lp.winner({"E": "{{Slot|place=1|{{TeamOpponent|TBD}}}}"}) is None
    assert lp.winner({"E": "{{Slot|place=2|{{TeamOpponent|Team B}}}}"}) is None


def test_structure_names_the_winner():
    pages = {"Pro Series 5": EVENT + "\n{{Slot|place=1|{{TeamOpponent|Team A}}}}"}
    assert lp.structure(pages, {"Bracket/4DE": LAYOUT}, NOV_20)["winner"] == "Team A"
    assert lp.structure({"Pro Series 5": EVENT}, {"Bracket/4DE": LAYOUT}, NOV_20)["winner"] is None


def final(winner: str, date: str) -> str:
    return ("{{Bracket|Bracket/4DE|id=FFFF\n|R4M1={{Match|opponent1={{TeamOpponent|Team A}}|opponent2={{TeamOpponent|Team B}}"
            f"|winner={winner}|date={date}}}}}\n}}}}\n")


def test_winner_of_the_bracket_final_when_the_prize_pool_names_nobody():
    # newer pages: {{TeamPrizePool|import=true}} with empty slots, Liquipedia fills them from the bracket
    pages = {"E": "{{TeamPrizePool|import=true\n|{{Slot|usdprize=100}}\n}}\n" + final("2", "November 25, 2026 - 18:00")}
    assert lp.structure(pages, {"Bracket/4DE": LAYOUT}, NOV_20)["winner"] == "Team B"
    # a group played as a bracket earlier: the latest final names the winner
    pages = {"E": final("2", "November 25, 2026 - 18:00"), "E/Groups": final("1", "November 15, 2026 - 18:00")}
    assert lp.structure(pages, {"Bracket/4DE": LAYOUT}, NOV_20)["winner"] == "Team B"
    assert lp.structure({"E": final("", "November 25, 2026")}, {"Bracket/4DE": LAYOUT}, NOV_20)["winner"] is None


def test_an_undecided_final_is_kept_and_decided_by_our_games():
    pages = {"E": "{{Bracket|Bracket/4DE|id=QQQQ\n|R4M1={{Match}}\n}}", "Match:ID QQQQ R04-M001": MATCH_PAGE}
    found = lp.structure(pages, {"Bracket/4DE": LAYOUT}, NOV_20)
    assert found["winner"] is None and [m["match_id"] for m in found["final"]["maps"]] == [9101, 9102, 9103]
    # 9101: Team A Radiant, Dire won; 9102 reversed: Team B Radiant, Radiant won. Team B 2-0
    games = [{"match_id": 9101, "radiant_win": False}, {"match_id": 9102, "radiant_win": True}]
    assert lp.decide(found["final"], games) == "Team B"
    assert lp.decide(found["final"], games[:1]) is None  # one game of a Bo3 known


def test_final_without_a_root_is_the_match_that_feeds_none_and_two_roots_name_nobody():
    no_root = [{**s, "root": False} for s in LAYOUT]
    pages = {"E": final("2", "November 25, 2026 - 18:00")}
    assert lp.structure(pages, {"Bracket/4DE": no_root}, NOV_20)["winner"] == "Team B"
    two = [{**s, "root": s["id"] in ("R04-M001", "R03-M001")} for s in LAYOUT]  # a qualifier: each root advances a team
    assert lp.structure(pages, {"Bracket/4DE": two}, NOV_20)["winner"] is None


def test_phases_get_their_first_match_time_and_whether_they_began():
    def m(time, winner=None, match_id=None):
        return {"time": time, "winner": winner, "maps": [{"winner": None, "match_id": match_id}]}

    found = {
        "groups": [{"title": "Group A", "pool": [m(300, winner=0), m(100, winner=1)]}, {"title": "Group B", "pool": []}],
        "brackets": [{"title": "Playoffs", "sections": [{"rounds": [{"matches": [m(None), m(900, match_id=5)]}, {"matches": [m(800)]}]}]}],
    }
    lp.phases(found)
    assert [(g["start"], g["played"]) for g in found["groups"]] == [(100, True), (None, False)]
    assert (found["brackets"][0]["start"], found["brackets"][0]["played"]) == (800, True)  # a game of match 5 is on


# a Swiss stage: its rounds name match lists by id, here on a stage page of their own
SWISS = """==Group Stage==
===Standings===
{{SwissStandings
|tiebreakers={{Json|matchscore|buchholzpoints|gamewinrate}}
|bg=1-2=up,3-4=down
|round1={{Round|started=true|finished=false|matchgroups=RND1}}
|round2={{Round|started=false|finished=false|matchgroups=RND2}}
}}"""
SWISS_ROUNDS = """{{Matchlist|id=RND1|title=Round 1
|M1={{Match|opponent1={{TeamOpponent|Alpha}}|opponent2={{TeamOpponent|Bravo}}|map1={{Map|winner=1}}|map2={{Map|winner=1}}}}
|M2={{Match|opponent1={{TeamOpponent|Charlie}}|opponent2={{TeamOpponent|Delta}}|map1={{Map|winner=2}}|map2={{Map|winner=1}}|map3={{Map|winner=1}}}}
}}
{{Matchlist|id=RND2|title=Round 2
|M1={{Match|opponent1={{TeamOpponent|Alpha}}|opponent2={{TeamOpponent|Charlie}}|date=November 25, 2026 - 11:00 {{Abbr/CET}}}}
|M2={{Match|opponent1={{TeamOpponent|Bravo}}|opponent2={{TeamOpponent|Delta}}|map1={{Map|winner=2}}|map2={{Map|winner=2}}}}
}}"""
SWISS_PAGES = {"Cup 3/Group Stage": SWISS, "Cup 3/Group Stage Round 1-2": SWISS_ROUNDS}


def test_swiss_standings_rank_by_the_pages_tiebreakers_with_each_rounds_opponent():
    found = lp.structure(SWISS_PAGES, {}, NOV_20)
    lp.identify(found, [], [])
    (stage,) = found["swiss"]
    assert stage["title"] == "Group Stage" and stage["rounds"] == 2
    rows = {r["name"]: r for r in stage["rows"]}
    assert [r["name"] for r in stage["rows"]] == ["Charlie", "Alpha", "Delta", "Bravo"]  # Charlie's Buchholz beats Alpha's
    assert [r["rank"] for r in stage["rows"]] == [1, 2, 3, 4] and [r["bg"] for r in stage["rows"]] == ["up", "up", "down", "down"]
    assert (rows["Delta"]["matches"], rows["Delta"]["games"], rows["Delta"]["buchholz"]) == ([1, 1], [3, 2], 1)
    assert rows["Bravo"]["buchholz"] == 2 and rows["Alpha"]["game_rate"] == 1.0
    assert rows["Alpha"]["rounds"][0] == {"opponent": {"name": "Bravo", "team_id": 0}, "score": [2, 0], "won": True}
    assert rows["Alpha"]["rounds"][1] == {"opponent": {"name": "Charlie", "team_id": 0}, "score": None, "won": None}


def test_swiss_teams_equal_on_every_tiebreaker_share_their_rank():
    rounds = [[{"opponents": ["A", "B"], "score": [2, 0], "winner": 0}, {"opponents": ["C", "D"], "score": [2, 0], "winner": 0}]]
    rows = lp.swiss_rows(rounds, ["matchscore", "buchholzpoints", "gamewinrate"], [])
    assert [(r["name"], r["rank"]) for r in rows] == [("A", 1), ("C", 1), ("B", 3), ("D", 3)]


def test_swiss_merges_a_teams_aliases_by_key_and_counts_games_of_decided_matches_only():
    rounds = [[{"opponents": ["IC x Insanity", "B"], "score": [2, 0], "winner": 0}],
              [{"opponents": ["Inner Circle x Insanity", "C"], "score": [1, 1], "winner": None}]]  # fmt: skip
    same = {"ic x insanity": 7, "inner circle x insanity": 7}
    rows = lp.swiss_rows(rounds, [], [], key=lambda n: same.get(n.lower(), n.lower()))
    ic = rows[0]
    assert ic["name"] == "IC x Insanity" and len(rows) == 3
    assert ic["matches"] == [1, 0] and ic["games"] == [2, 0]  # the 1:1 still running shows in its round only
    assert ic["rounds"][1] == {"opponent": "C", "score": [1, 1], "won": None}


def test_a_team_pages_disambiguation_is_left_out_of_its_name():
    assert lp.opponent("{{TeamOpponent|RISE (team)}}") == "RISE"


def test_upcoming_matches_say_their_stage_and_each_teams_record_in_it():
    found = lp.structure(SWISS_PAGES, {}, NOV_20)
    (m,) = [u for u in found["upcoming"] if names(u) == ["Alpha", "Charlie"]]
    assert m["stage"] == "Group Stage, round 2"
    lp.records(found, [])
    assert m["records"] == [[1, 0], [1, 0]]


def test_records_take_map_winners_from_our_games_and_brackets_have_none():
    found = lp.structure(NEW_PAGES, {"Bracket/4DE": LAYOUT}, NOV_20)
    group = found["groups"][0]
    assert group["pool"][0]["stage"] == "Group A"
    found["upcoming"] = [{**group["pool"][0], "maps": [], "winner": None}]  # a rematch still to come, say
    lp.records(found, [{"match_id": 9201, "radiant_win": True}])  # the first team was Radiant (no reversed=)
    assert found["upcoming"][0]["records"] == [[1, 0], [0, 1]]
    bracket_match = found["brackets"][0]["sections"][0]["rounds"][0]["matches"][1]
    assert bracket_match["stage"] and "phase" not in bracket_match


def test_records_count_a_teams_aliases_as_one_by_team_id():
    found = lp.structure(SWISS_PAGES, {}, NOV_20)
    found["upcoming"] = [{"opponents": ["Bravo the Second", "Alpha"], "phase": ["swiss", 0]}]
    lp.records(found, [], ids={"bravo": 5, "bravo the second": 5, "delta": 6})
    assert found["upcoming"][0]["records"] == [[0, 2], [1, 0]]
