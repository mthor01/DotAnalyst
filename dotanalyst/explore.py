"""Explore, the front page of the tournament browser: what the poller keeps for it (Steam's live league games, OpenDota's
recent pro games, team logos) and the answer built from that, the catalog and the kept Liquipedia structures. Explore
itself never asks anyone: see Explore in IMPLEMENTATION.md."""
import json
import time
from collections.abc import Iterable
from pathlib import Path

import httpx
from sqlalchemy import and_, case, or_, select
from sqlalchemy.orm import Session

from . import catalog, liquipedia, lp_structure, steam
from .db import League, LeagueCatalog, LeagueMatch
from .opendota import pace

PRO_MATCHES = "https://api.opendota.com/api/proMatches"
RESULTS_SECONDS = 600  # OpenDota's recent pro games are asked at most this often
DONE_AFTER = 3 * 3600  # a series whose last game ended this long ago is over, whatever its score
SERIES_GAP = 6 * 3600  # games without a series id: the same teams' games this close together are one series
BEST_OF = {0: 1, 1: 3, 2: 5}  # series_type
LOGOS_PER_ROUND = 10  # new Steam logo lookups one live round may make


def _read(path: Path) -> dict | None:
    try:
        found = json.loads(path.read_text())
    except (OSError, ValueError):
        return None
    return found if isinstance(found, dict) else None


def _write(path: Path, found: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(found))


def parse_live(games: list[dict]) -> list[dict]:
    """Steam's live league games: league, teams with their Steam logo id, series score, and the clock, kills, net
    worth lead and whether it is still in its draft (the clock at 0) when Steam sends them."""
    found = []
    for g in games:
        board = g.get("scoreboard") or {}

        def team(s: str) -> dict:
            t = g.get(f"{s}_team") or {}
            return {"team_id": t.get("team_id") or 0, "name": t.get("team_name") or None, "logo_ugc": t.get("team_logo") or None}

        found.append({
            "league_id": g.get("league_id"), "match_id": g.get("match_id"), "radiant": team("radiant"), "dire": team("dire"),
            "series": [g.get("radiant_series_wins") or 0, g.get("dire_series_wins") or 0],
            "best_of": BEST_OF.get(g.get("series_type") or 0, 1), "duration": board.get("duration"),
            "score": [(board.get("radiant") or {}).get("score"), (board.get("dire") or {}).get("score")],
            "drafting": board.get("duration") == 0, "lead": lead(board),
        })  # fmt: skip
    return found


def lead(board: dict) -> int | None:
    """Radiant's net worth lead (negative: Dire's) from a live scoreboard; None before Steam sends the players'."""
    worth = [sum(p.get("net_worth") or 0 for p in (board.get(s) or {}).get("players") or []) for s in ("radiant", "dire")]
    return worth[0] - worth[1] if any(worth) else None


def keep_live(games: list[dict], data: Path, now: float) -> None:
    """Keep the live games of one look at Steam in data/explore/live.json."""
    _write(data / "explore" / "live.json", {"read": now, "games": parse_live(games)})


def logos(data: Path) -> dict[str, dict]:
    """Every team logo known: team id (as text) to its name and logo address, data/team_logos.json."""
    return _read(data / "team_logos.json") or {}


def remember_logos(data: Path, teams: list[dict]) -> None:
    """Note the logos of these teams (team_id, name, logo); a team without an id or a logo is left out."""
    known = logos(data)
    new = {str(t["team_id"]): {"name": t.get("name"), "logo": t["logo"]} for t in teams if t.get("team_id") and t.get("logo")}
    if any(known.get(k) != v for k, v in new.items()):
        _write(data / "team_logos.json", known | new)


def live_logos(client: httpx.Client, key: str, games: list[dict], data: Path) -> None:
    """The logos of the live games' teams, noted in team_logos.json (note_logos)."""
    note_logos(client, key, [g[s] for g in games for s in ("radiant", "dire")], data)


def note_logos(client: httpx.Client, key: str, teams: list[dict], data: Path, limit: int = LOGOS_PER_ROUND) -> bool:
    """The Steam logos of these teams (team_id, name, logo_ugc), up to limit not asked before (steam.team_logo keeps
    every answer), noted in team_logos.json. Returns whether some were left for later."""
    asked = set(_read(data / "logos.json") or {})
    found, new, left = [], 0, False
    for team in teams:
        ugc = team.get("logo_ugc")
        if not team["team_id"] or not ugc:
            continue
        if str(ugc) not in asked:
            if new >= limit:
                left = True
                continue
            new += 1
            asked.add(str(ugc))
        found.append({"team_id": team["team_id"], "name": team["name"], "logo": steam.team_logo(client, key, ugc, data)})
    remember_logos(data, found)
    return left


def fetch_results(client: httpx.Client, data: Path, now: float) -> int:
    """OpenDota's last 100 pro games into data/explore/results.json, unless read under RESULTS_SECONDS ago. A failed
    request keeps the old ones. Returns the games read."""
    stored = data / "explore" / "results.json"
    kept = _read(stored)
    if kept and now - kept.get("read", 0) < RESULTS_SECONDS:
        return 0
    pace()
    try:
        response = client.get(PRO_MATCHES, timeout=30)
        games = response.json() if response.status_code == 200 else None
    except (httpx.HTTPError, ValueError):
        games = None
    if not isinstance(games, list):
        return 0
    _write(stored, {"read": now, "games": games})
    return len(games)


def series_of(games: list[dict], now: float) -> list[dict]:
    """Pro games (OpenDota's, or stored ones in their shape) as finished series, newest end first, each shaped like a
    Liquipedia match (the series window reads it). One series: the same series id; without one, the same league and
    teams within SERIES_GAP, a Bo1 alone. Best of: from series_type, None when no game has one (stored before it was
    kept). Finished: a team won more than half its Bo, or its last game ended over DONE_AFTER ago."""
    groups: list[list[dict]] = []
    open_: dict = {}  # key -> its group, for games without a series id
    for g in sorted(games, key=lambda g: g.get("start_time") or 0):
        teams = tuple(sorted(str(g.get(f"{s}_team_id") or g.get(f"{s}_name") or "") for s in ("radiant", "dire")))
        if g.get("series_id"):
            key = ("id", g["series_id"])
        elif g.get("series_type") != 0 and all(teams):  # a Bo3 or Bo5, or not known
            key = ("teams", g.get("leagueid"), teams)
        else:
            key = ("game", g.get("match_id"))
        group = open_.get(key)
        if group is None or (key[0] == "teams" and g["start_time"] - group[-1]["start_time"] > SERIES_GAP):
            group = open_[key] = []
            groups.append(group)
        group.append(g)
    found = []
    for group in groups:
        first = group[0]
        opponents = [{"name": first.get(f"{s}_name"), "team_id": first.get(f"{s}_team_id") or 0} for s in ("radiant", "dire")]
        maps = []
        for g in group:
            same = (g.get("radiant_team_id") or 0) == opponents[0]["team_id"] if opponents[0]["team_id"] else g.get("radiant_name") == opponents[0]["name"]
            won = g.get("radiant_win")
            maps.append({"team1side": "radiant" if same else "dire", "match_id": g["match_id"],
                         "winner": None if won is None else 0 if won == same else 1})  # fmt: skip
        types = [g["series_type"] for g in group if g.get("series_type") is not None]
        best_of = BEST_OF.get(max(types), 1) if types else None
        score = [sum(m["winner"] == i for m in maps) for i in (0, 1)]
        end = max((g.get("start_time") or 0) + (g.get("duration") or 0) for g in group)
        if best_of and max(score) > best_of / 2:
            winner = 0 if score[0] > score[1] else 1
        elif now - end > DONE_AFTER:
            winner = None if score[0] == score[1] else 0 if score[0] > score[1] else 1
        else:
            continue  # still being played
        found.append({
            "opponents": opponents, "time": end, "match_ids": [m["match_id"] for m in maps], "maps": maps, "score": score,
            "winner": winner, "best_of": best_of, "league_id": first.get("leagueid"), "league_name": first.get("league_name"),
        })  # fmt: skip
    return sorted(found, key=lambda s: -s["time"])


# ---- which tournaments Explore follows, and its answer
SOON_DAYS = 14  # a tournament starting this many days ahead at most has its structure kept
AHEAD_DAYS = 60  # Upcoming tournaments: a start date this many days ahead at most
FINISHED_DAYS = 30  # recently finished: an end date this many days back at most
CALENDAR_BACK, CALENDAR_AHEAD = 14, AHEAD_DAYS  # days the calendar shows around today
UPCOMING_HOURS = 24
SHOWN = 20  # upcoming matches and results at most
NEWCOMERS = 50  # the newest pro leagues without a game that are looked up on Liquipedia
MISS_RETRY_HOURS = 24  # a newcomer Liquipedia's search missed is asked again after this


def _start(r: LeagueCatalog) -> int | None:
    end = catalog.day_end(r.start_date)
    return end - 86399 if end else r.first_game


def ended(r: LeagueCatalog, now: float) -> bool:
    """Over by Liquipedia's end date. A league counts as active 30 days after its last game (catalog.status), so the
    end date is what tells a finished tournament from one with a few days off."""
    end = catalog.day_end(r.end_date)
    return end is not None and end < now


def tournaments(session: Session, now: float) -> list[LeagueCatalog]:
    """The tournaments whose Liquipedia structure Explore keeps: tier 1 to 3 with a page, live or active, starting
    within SOON_DAYS or ended within FINISHED_DAYS. Live first, then by tier and prize pool."""
    found = []
    for r in session.scalars(select(LeagueCatalog).where(LeagueCatalog.lp_page.is_not(None), LeagueCatalog.lp_tier.between(1, 3))):
        start, end = _start(r), catalog.day_end(r.end_date)
        recent = ended(r, now) and end >= now - FINISHED_DAYS * 86400
        soon = start is not None and now <= start <= now + SOON_DAYS * 86400
        playing = catalog.status(r, now) in ("live", "active") and not ended(r, now)
        if recent or soon or playing:
            found.append(r)
    return sorted(found, key=lambda r: (catalog.status(r, now) != "live", r.lp_tier, -(r.prize_usd or 0), -r.league_id))


def followed(session: Session, now: float) -> list[tuple[LeagueCatalog, bool]]:
    """Every tournament whose Liquipedia structure is kept, with whether it is over: yours with a page (Home), then
    Explore's tournaments. Over: Liquipedia's end date passed, or no game for over 30 days."""
    mine = session.scalars(select(LeagueCatalog).join(League, League.league_id == LeagueCatalog.league_id)
                           .where(LeagueCatalog.lp_page.is_not(None)).order_by(LeagueCatalog.league_id))  # fmt: skip
    rows = {r.league_id: r for r in [*mine, *tournaments(session, now)]}
    return [(r, ended(r, now) or catalog.status(r, now) == "finished") for r in rows.values()]


def newcomers(session: Session, now: float, n: int = NEWCOMERS) -> list[int]:
    """The n newest leagues OpenDota lists as premium or professional with no game yet, never asked of Liquipedia or
    missed over MISS_RETRY_HOURS ago: a tournament before its first game, which Explore's Starting soon needs a start
    date for. Liquipedia's search lags behind a page's edits, so a new league's miss is asked again daily."""
    query = select(LeagueCatalog.league_id).where(
        LeagueCatalog.tier.in_(("premium", "professional")), or_(LeagueCatalog.games.is_(None), LeagueCatalog.games == 0),
        or_(LeagueCatalog.lp_checked.is_(None),
            and_(LeagueCatalog.lp_page.is_(None), LeagueCatalog.lp_checked < now - MISS_RETRY_HOURS * 3600)),
    ).order_by(LeagueCatalog.league_id.desc()).limit(n)  # fmt: skip
    return list(session.scalars(query))


def missing_region(session: Session) -> list[int]:
    """Leagues with a Liquipedia page asked before regions were read (region None; "" is asked, none said)."""
    query = select(LeagueCatalog.league_id).where(LeagueCatalog.lp_page.is_not(None), LeagueCatalog.region.is_(None))
    return list(session.scalars(query.order_by(LeagueCatalog.league_id.desc())))


def games_of(session: Session, data: Path, league_id: int) -> list[dict]:
    """The league's games we know a result of (match_id, radiant_win, each side's team id), as lp_structure.identify
    reads them: stored, and its tournament page's preview."""
    stored = session.execute(select(LeagueMatch.match_id, LeagueMatch.radiant_win, LeagueMatch.radiant_team_id,
                                    LeagueMatch.dire_team_id).where(LeagueMatch.league_id == league_id))  # fmt: skip
    preview = (_read(data / "leagues" / f"{league_id}.json") or {}).get("games", [])
    return [{"match_id": i, "radiant_win": w, "radiant": {"team_id": r}, "dire": {"team_id": d}} for i, w, r, d in stored] + preview


def answer(session: Session, data: Path, now: float | None = None) -> dict:
    """GET /api/explore, from what is kept only: every section and the leagues they name (with region and whether
    online), for the browser to filter."""
    now = now or time.time()
    subscribed = set(session.scalars(select(League.league_id)))
    rows: dict[int | str, LeagueCatalog] = {}  # a tournament only Liquipedia's list has: "lp:<page>", a row of no league

    def league(league_id) -> LeagueCatalog | None:
        if league_id not in rows and isinstance(league_id, int) and (r := session.get(LeagueCatalog, league_id)) is not None:
            rows[league_id] = r
        return rows.get(league_id)

    known = logos(data)
    by_name = _by_name(known)
    live = _live(data, now, known, league)
    followed = tournaments(session, now)
    upcoming = _upcoming(session, followed, data, now, UPCOMING_HOURS, by_name)
    recent = (_read(data / "explore" / "results.json") or {}).get("games", [])
    results = _with_logos(series_of(recent, now)[:SHOWN], known)

    every = list(session.scalars(select(LeagueCatalog).where(or_(
        LeagueCatalog.start_date.is_not(None), LeagueCatalog.end_date.is_not(None), LeagueCatalog.first_game.is_not(None)))))  # fmt: skip
    soon = {r.league_id: s for r in every if (s := _start(r)) and catalog.day_end(r.start_date) and now <= s <= now + AHEAD_DAYS * 86400}
    calendar = []
    for r in every:
        if not r.lp_tier or not 1 <= r.lp_tier <= 3 or (start := _start(r)) is None:
            continue
        end = catalog.day_end(r.end_date) or (r.last_game if catalog.status(r, now) == "finished" else None)
        if start > now + CALENDAR_AHEAD * 86400 or (end or now) < now - CALENDAR_BACK * 86400:
            continue
        calendar.append({"league_id": r.league_id, "start": start, "end": end or max(now, start), "open": end is None})
        league(r.league_id)
    # Liquipedia's list of upcoming and ongoing tournaments: those without a league id yet, and dates our rows lack
    shown = {c["league_id"] for c in calendar}
    for t in (_read(data / "explore" / "lp_tournaments.json") or {}).get("tournaments", []):
        r = (session.get(LeagueCatalog, t["league_id"]) if t.get("league_id") else None) or \
            session.scalar(select(LeagueCatalog).where(LeagueCatalog.lp_page == t["page"]).limit(1))  # fmt: skip
        key = r.league_id if r else f"lp:{t['page']}"
        if r is None:
            rows[key] = LeagueCatalog(name=t["name"], lp_page=t["page"], **{f: t.get(f) for f in liquipedia.FIELDS})
        else:
            league(key)
        start, end = catalog.day_end(t.get("start_date")), catalog.day_end(t.get("end_date"))
        if start is None:
            continue
        start -= 86399
        if t["state"] == "upcoming" and now <= start <= now + AHEAD_DAYS * 86400:
            soon.setdefault(key, start)
        tier = t.get("lp_tier")
        if key not in shown and tier and 1 <= tier <= 3 and start <= now + CALENDAR_AHEAD * 86400 and (end or now) >= now - CALENDAR_BACK * 86400:
            calendar.append({"league_id": key, "start": start, "end": end or max(now, start), "open": end is None})
            shown.add(key)
    soon = sorted(soon, key=soon.get)
    finished = []
    for r in sorted((r for r in followed if ended(r, now)), key=lambda r: -(catalog.day_end(r.end_date) or 0)):
        kept = liquipedia.kept(r.league_id, data) or {}
        name = kept.get("winner") or (lp_structure.decide(kept["final"], games_of(session, data, r.league_id) + recent)
                                      if kept.get("final") else None)  # fmt: skip
        finished.append({"league_id": r.league_id,
                         "winner": {"name": name, "logo": by_name.get(name.lower(), (0, None))[1]} if name else None})  # fmt: skip
    big = [r["league_id"] for r in catalog.explore(session, now)["big"]]

    for league_id in [g["league_id"] for g in live] + [m["league_id"] for m in upcoming] + [s["league_id"] for s in results] \
            + soon + [f["league_id"] for f in finished] + big:  # fmt: skip
        league(league_id)
    return {
        "leagues": _rows(rows, now, subscribed), "live": live, "upcoming": upcoming, "results": results,
        "soon": soon, "calendar": calendar, "big": big, "finished": finished,
    }  # fmt: skip


HOME_DAYS = 7  # Home's upcoming matches and results: this many days ahead and back


def home(session: Session, data: Path, now: float | None = None, followed: Iterable[int] = ()) -> dict:
    """GET /api/home: Explore of your tournaments, from what is kept only. Their live games, their Liquipedia matches of
    the next HOME_DAYS, the series of their stored games of the last HOME_DAYS, the tournaments themselves (mine),
    live first, then by last game, and your teams (`followed`, _teams)."""
    now = now or time.time()
    names = dict(session.execute(select(League.league_id, League.name)).all())
    # a league subscribed by id that no list has gets a row of its name only
    rows = {i: session.get(LeagueCatalog, i) or LeagueCatalog(league_id=i, name=n) for i, n in names.items()}
    known = logos(data)
    live = _live(data, now, known, rows.get, set(rows))
    upcoming = _upcoming(session, [r for r in rows.values() if r.lp_page], data, now, HOME_DAYS * 24, _by_name(known))
    stored = session.scalars(select(LeagueMatch).where(LeagueMatch.league_id.in_(names), LeagueMatch.start_time >= now - HOME_DAYS * 86400))
    games = [{
        "match_id": m.match_id, "start_time": m.start_time, "duration": m.raw_json.get("duration"), "leagueid": m.league_id,
        "league_name": rows[m.league_id].name, "radiant_team_id": m.radiant_team_id, "radiant_name": m.radiant_name,
        "dire_team_id": m.dire_team_id, "dire_name": m.dire_name, "radiant_win": m.radiant_win,
        "series_id": m.raw_json.get("series_id"), "series_type": m.raw_json.get("series_type"),
    } for m in stored]  # fmt: skip
    mine = sorted(rows.values(), key=lambda r: (catalog.status(r, now) != "live", -(r.last_game or 0), r.name))
    teams = _teams(session, data, now, list(followed), known, [r for r in rows.values() if r.lp_page])
    for t in teams:  # the tournament pages they link to
        for m in (t["next"], t["last"]):
            if m and m["league_id"] not in rows and (r := session.get(LeagueCatalog, m["league_id"])) is not None:
                rows[m["league_id"]] = r
    return {
        "leagues": _rows(rows, now, set(names)), "live": live, "upcoming": upcoming,
        "results": _with_logos(series_of(games, now)[:SHOWN], known), "mine": [r.league_id for r in mine], "teams": teams,
    }  # fmt: skip


def _teams(session: Session, data: Path, now: float, followed: list[int], known: dict, mine: list[LeagueCatalog]) -> list[dict]:
    """Home's Your teams, in the order followed: each team's name and logo, its live game (any league's), its next
    Liquipedia match within HOME_DAYS (Explore's tournaments and yours) and its last finished series within HOME_DAYS
    (OpenDota's recent pro games and the stored ones)."""
    if not followed:
        return []
    live = _live(data, now, known, lambda i: session.get(LeagueCatalog, i))
    rows = {r.league_id: r for r in tournaments(session, now) + mine}
    ahead = _upcoming(session, list(rows.values()), data, now, HOME_DAYS * 24, _by_name(known), limit=None)
    stored = session.scalars(select(LeagueMatch).where(LeagueMatch.start_time >= now - HOME_DAYS * 86400, or_(
        LeagueMatch.radiant_team_id.in_(followed), LeagueMatch.dire_team_id.in_(followed))))  # fmt: skip
    games = {g["match_id"]: g for g in (_read(data / "explore" / "results.json") or {}).get("games", [])}
    for m in stored:
        games.setdefault(m.match_id, {
            "match_id": m.match_id, "start_time": m.start_time, "duration": m.raw_json.get("duration"), "leagueid": m.league_id,
            "radiant_team_id": m.radiant_team_id, "radiant_name": m.radiant_name, "dire_team_id": m.dire_team_id,
            "dire_name": m.dire_name, "radiant_win": m.radiant_win, "series_id": m.raw_json.get("series_id"),
            "series_type": m.raw_json.get("series_type"),
        })  # fmt: skip
    results = _with_logos(series_of(list(games.values()), now), known)
    plays = lambda m, t: t in (o["team_id"] for o in m["opponents"])  # noqa: E731
    found = []
    for t in followed:
        name = (known.get(str(t)) or {}).get("name") or session.scalar(
            select(case((LeagueMatch.radiant_team_id == t, LeagueMatch.radiant_name), else_=LeagueMatch.dire_name))
            .where(or_(LeagueMatch.radiant_team_id == t, LeagueMatch.dire_team_id == t))
            .order_by(LeagueMatch.start_time.desc()).limit(1))  # fmt: skip
        found.append({
            "team_id": t, "name": name, "logo": (known.get(str(t)) or {}).get("logo"),
            "live": next((g["match_id"] for g in live if t in (g["radiant"]["team_id"], g["dire"]["team_id"])), None),
            "next": next((m for m in ahead if plays(m, t)), None), "last": next((s for s in results if plays(s, t)), None),
        })  # fmt: skip
    return found


def _by_name(known: dict) -> dict[str, tuple[int, str]]:
    """Team logos by the team's name in lower case, for Liquipedia's teams, which have only a name."""
    return {(v.get("name") or "").lower(): (int(k), v["logo"]) for k, v in known.items() if v.get("name")}


def _live(data: Path, now: float, known: dict, league, only: set[int] | None = None) -> list[dict]:
    """The kept live games (of the leagues `only`, when given), when the look is at most LIVE_MINUTES old, with logos:
    by the league's tier and prize pool (`league`: id to its catalog row), then the longest running."""
    kept = _read(data / "explore" / "live.json")
    if not kept or now - kept.get("read", 0) > catalog.LIVE_MINUTES * 60:
        return []
    rank = lambda r: (r.lp_tier or 99, -(r.prize_usd or 0)) if r else (99, 0)  # noqa: E731
    live = []
    for g in kept.get("games", []):
        if only is not None and g["league_id"] not in only:
            continue
        r = league(g["league_id"])
        for s in ("radiant", "dire"):
            g[s]["logo"] = (known.get(str(g[s]["team_id"])) or {}).get("logo")
        g["stream"] = (liquipedia.kept(g["league_id"], data) or {}).get("stream")
        live.append((rank(r), g))
    return [g for _, g in sorted(live, key=lambda x: (*x[0], -(x[1]["duration"] or 0)))]


def _upcoming(
    session: Session, rows: list[LeagueCatalog], data: Path, now: float, hours: int, by_name: dict, limit: int | None = SHOWN,
) -> list[dict]:  # fmt: skip
    """The kept Liquipedia matches of these tournaments starting within `hours`, both teams named, soonest first, at
    most `limit`; a team's logo found by its name; each with its stage and both teams' records in it (lp_structure.records,
    from the league's games we know)."""
    found = []
    for r in rows:
        lp = liquipedia.kept(r.league_id, data) or {}
        soon = [m for m in lp.get("upcoming", []) if now <= (m.get("time") or 0) <= now + hours * 3600]
        if soon and "groups" in lp:
            ids, games = {n: t for n, (t, _) in by_name.items() if t}, games_of(session, data, r.league_id)
            named = lp_structure.identify({**lp, "upcoming": soon}, games, [])  # Liquipedia's aliases by team id
            lp_structure.records(named, games, ids)
            soon = named["upcoming"]
        for m in soon:
            names = [o["name"] if isinstance(o, dict) else o for o in m["opponents"]]
            if None in names:
                continue
            teams = [by_name.get(n.lower(), (0, None)) for n in names]
            found.append({**m, "league_id": r.league_id,
                          "opponents": [{"name": n, "team_id": t, "logo": logo} for n, (t, logo) in zip(names, teams)]})  # fmt: skip
    return sorted(found, key=lambda m: m["time"])[:limit]


def _with_logos(series: list[dict], known: dict) -> list[dict]:
    for s in series:
        for o in s["opponents"]:
            o["logo"] = (known.get(str(o["team_id"])) or {}).get("logo")
    return series


def _rows(rows: dict[int, LeagueCatalog], now: float, subscribed: set[int]) -> dict[str, dict]:
    """The leagues a page names, as the browser reads them: the catalog row, its region and whether online."""
    return {str(i): {**catalog.row(r, now, subscribed), "online": (r.location or "").startswith("Online")} for i, r in rows.items()}
