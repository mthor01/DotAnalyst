"""One live league game in detail, for its page (GET /api/live/<match id>): Steam's GetLiveLeagueGames for that game,
asked at most every FRESH seconds whoever looks, and its net worth lead over time while the page is open. Nothing is
stored: the history lives in memory. See Live games in IMPLEMENTATION.md."""
import threading
import time

import httpx

from . import explore, steam

LIVE = "IDOTA2Match_570/GetLiveLeagueGames/v1/"
FRESH = 15  # seconds an answer is shown before Steam is asked again
FORGET = 3600  # a game not looked at for this long leaves memory
SEEN: dict[int, dict] = {}  # match id → {"at": asked, "answer": the page's answer}
_lock = threading.Lock()


def cell(position: float | None) -> float:
    """A world position (-16384 to 16384) as the minimap's cell (mapX, mapY)."""
    return ((position or 0) + 16384) / 128


def detail(g: dict) -> dict:
    """The live page's game: the live card's fields (explore.parse_live), then per side its towers and barracks
    standing, picks, bans and players (name as Steam lists it, stats, items, position, respawn)."""
    board = g.get("scoreboard") or {}
    names = {(p.get("team"), p.get("account_id")): p.get("name") for p in g.get("players") or []}
    found = {**explore.parse_live([g])[0], "delay": g.get("stream_delay_s"), "spectators": g.get("spectators"),
             "roshan": board.get("roshan_respawn_timer")}  # fmt: skip
    for team, s in enumerate(("radiant", "dire")):
        b = board.get(s) or {}
        found[s] = {
            **found[s], "towers": (b.get("tower_state") or 0).bit_count(), "barracks": (b.get("barracks_state") or 0).bit_count(),
            "picks": [p["hero_id"] for p in b.get("picks") or []], "bans": [p["hero_id"] for p in b.get("bans") or []],
            "players": [{
                "hero_id": p.get("hero_id"), "name": names.get((team, p.get("account_id"))), "level": p.get("level"),
                "kills": p.get("kills"), "deaths": p.get("death"), "assists": p.get("assists"),
                "last_hits": p.get("last_hits"), "denies": p.get("denies"), "gpm": p.get("gold_per_min"),
                "xpm": p.get("xp_per_min"), "net_worth": p.get("net_worth"), "gold": p.get("gold"),
                "items": [i for i in (p.get(f"item{n}") for n in range(6)) if i], "respawn": p.get("respawn_timer"),
                "x": cell(p.get("position_x")), "y": cell(p.get("position_y")),
            } for p in b.get("players") or []],
        }  # fmt: skip
    return found


def look(client: httpx.Client, key: str, match_id: int, now: float | None = None) -> dict:
    """The game's detail with `history`, its [clock, lead] of each look; {"over": True} once Steam no longer lists
    it. A failed look shows the last answer again."""
    now = now or time.time()
    with _lock:  # two open pages ask Steam once
        for gone in [m for m, s in SEEN.items() if now - s["at"] > FORGET]:
            del SEEN[gone]
        seen = SEEN.get(match_id)
        if seen and now - seen["at"] < FRESH:
            return seen["answer"]
        try:
            games = steam.call(client, key, LIVE, match_id=match_id).get("games", [])
        except steam.SteamError:
            if seen:
                return seen["answer"]
            raise
        game = next((g for g in games if g.get("match_id") == match_id), None)
        if game is None:
            answer = {"match_id": match_id, "over": True}
        else:
            answer = detail(game)
            history = list(seen["answer"].get("history", [])) if seen else []
            if answer["lead"] is not None and answer["duration"] and (not history or answer["duration"] > history[-1][0]):
                history.append([answer["duration"], answer["lead"]])
            answer["history"] = history
        SEEN[match_id] = {"at": now, "answer": answer}
        return answer
