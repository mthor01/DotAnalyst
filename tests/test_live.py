"""A live league game's detail from Steam's GetLiveLeagueGames (made-up game, no request)."""
import httpx

from dotanalyst import explore, live, steam


def player(slot, hero, net_worth, kills=1, x=0.0, y=0.0):
    return {"player_slot": slot, "account_id": 2000 + slot, "hero_id": hero, "kills": kills, "death": 2, "assists": 3,
            "last_hits": 40, "denies": 4, "gold": 500, "level": 9, "gold_per_min": 420, "xp_per_min": 480,
            "net_worth": net_worth, "item0": 1, "item1": 0, "item2": 36, "item3": 0, "item4": 0, "item5": 0,
            "respawn_timer": 0, "position_x": x, "position_y": y}  # fmt: skip


def game(duration=600.0, match_id=9700) -> dict:
    side = lambda base, nw: {  # noqa: E731
        "score": 7, "tower_state": 0b11111111110, "barracks_state": 0b111111,
        "picks": [{"hero_id": base + i} for i in range(5)], "bans": [{"hero_id": 90 + base}],
        "players": [player(i, base + i, nw) for i in range(5)],
    }
    return {
        "match_id": match_id, "league_id": 1003, "series_type": 1, "radiant_series_wins": 1, "dire_series_wins": 0,
        "stream_delay_s": 120, "spectators": 5000,
        "radiant_team": {"team_id": 3001, "team_name": "Team A", "team_logo": 7001},
        "dire_team": {"team_id": 3002, "team_name": "Team B", "team_logo": 7002},
        "players": [{"account_id": 2000 + i, "name": f"Player {i + 1}", "hero_id": 0, "team": 0} for i in range(5)],
        "scoreboard": {"duration": duration, "roshan_respawn_timer": 0, "radiant": side(1, 3000), "dire": side(11, 2000)},
    }  # fmt: skip


def test_live_cards_say_drafting_and_the_net_worth_lead():
    (playing,) = explore.parse_live([game()])
    assert playing["lead"] == 5000 and not playing["drafting"]  # 5 × 3000 against 5 × 2000
    (draft,) = explore.parse_live([{**game(duration=0), "scoreboard": {"duration": 0, "radiant": {"picks": []}, "dire": {}}}])
    assert draft["drafting"] and draft["lead"] is None


def test_detail_reads_both_sides_players_and_buildings():
    d = live.detail(game())
    r = d["radiant"]
    assert (r["name"], r["towers"], r["barracks"], d["score"]) == ("Team A", 10, 6, [7, 7])
    assert r["picks"] == [1, 2, 3, 4, 5] and r["bans"] == [91]
    p = r["players"][0]
    assert (p["name"], p["kills"], p["deaths"], p["items"], p["net_worth"]) == ("Player 1", 1, 2, [1, 36], 3000)
    assert (p["x"], p["y"]) == (128.0, 128.0)  # the middle of the map, in the minimap's cells
    assert d["dire"]["players"][0]["name"] is None  # Steam named only Radiant's here
    assert (d["duration"], d["lead"], d["delay"]) == (600.0, 5000, 120)


def test_look_asks_steam_at_most_every_15_seconds_and_keeps_the_lead_over_time(monkeypatch):
    monkeypatch.setattr(steam, "PAUSE", 0)
    live.SEEN.clear()
    asked = []
    clock = [600.0]

    def answer(request: httpx.Request) -> httpx.Response:
        asked.append(request.url.params["match_id"])
        return httpx.Response(200, json={"result": {"games": [game(duration=clock[0])]}})

    client = httpx.Client(transport=httpx.MockTransport(answer))
    first = live.look(client, "key", 9700, now=1000)
    again = live.look(client, "key", 9700, now=1010)
    assert asked == ["9700"] and again == first
    clock[0] = 660.0
    later = live.look(client, "key", 9700, now=1020)
    assert len(asked) == 2 and later["history"] == [[600.0, 5000], [660.0, 5000]]


def test_a_game_steam_no_longer_lists_is_over(monkeypatch):
    monkeypatch.setattr(steam, "PAUSE", 0)
    live.SEEN.clear()
    client = httpx.Client(transport=httpx.MockTransport(lambda r: httpx.Response(200, json={"result": {"games": []}})))
    assert live.look(client, "key", 9701, now=1000) == {"match_id": 9701, "over": True}
