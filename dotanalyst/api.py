"""Run with: uv run uvicorn dotanalyst.api:app (it reads .env when there is one)"""
import os
import re
from contextlib import asynccontextmanager
from datetime import date
from pathlib import Path
from typing import Annotated

import httpx
from fastapi import Body, Depends, FastAPI, HTTPException, Query, Response
from fastapi.staticfiles import StaticFiles
from sqlalchemy import select
from sqlalchemy.orm import Session

from . import catalog, derive, explore, league_page, league_stats, liquipedia, live, load_env, opendota, parser, poll, queries, replay, restart, save_env, settings, update
from .db import DATA, Ability, Account, Hero, Item, League, LeagueCatalog, open_engine
from .replay import ReplayError
from .steam import ANONYMOUS, STEAM_ID_BASE, SteamError, leagues, store_avatars, store_names

load_env()  # before the poller reads the keys, and so the salts script it starts inherits them
engine = open_engine()
FRONTEND = Path(__file__).parent.parent / "frontend" / "dist"


@asynccontextmanager
async def lifespan(app: FastAPI):
    replay_parser = parser.start()  # before the poller, which sends it replays
    stop = poll.start(engine)
    yield
    replay.CLOSING.set()
    stop.set()
    parser.stop(replay_parser)


app = FastAPI(lifespan=lifespan)


def db():
    with Session(engine) as session:
        yield session


Db = Annotated[Session, Depends(db)]


def where(
    session: Db,
    found: Annotated[list, Depends(queries.conditions)],
    position: Annotated[list[int] | None, Query()] = None,
    party: bool | None = None,
    last: int | None = None,
) -> list:
    """The shared filters, then the role, the queue and the newest `last` of what is left: see queries.narrowed."""
    return queries.narrowed(session, found, position, party, last)


Where = Annotated[list, Depends(where)]


@app.get("/api/accounts")
def accounts(session: Db) -> list[dict]:
    rows = session.scalars(select(Account).where(Account.active).order_by(Account.label, Account.account_id))
    heroes = queries.played_heroes(session)
    return [
        {"account_id": a.account_id, "label": a.label, "history_exposed": a.history_exposed, "avatar": a.avatar,
         "heroes": heroes.get(a.account_id, [])}
        for a in rows
    ]  # fmt: skip


def track(session: Session, account_ids: list[int]) -> None:
    """Track these accounts from the next poll on; one tracked before is tracked again, with its stored matches.
    Their Steam names and pictures are asked for at once, so the Account menu shows them before their matches load."""
    for account_id in account_ids:
        account = session.get(Account, account_id) or Account(account_id=account_id)
        account.active = True
        session.add(account)
    session.commit()
    if key := os.environ.get("STEAM_API_KEY"):
        try:
            with httpx.Client() as client:
                store_avatars(session, client, key)
        except SteamError:
            pass  # the picture stays unasked, so the poller asks again on its next round


@app.post("/api/accounts")
def add_account(session: Db, account_id: Annotated[int, Body(embed=True)]) -> dict:
    """Track a profile by its friend id (32 bits) or its Steam id (64 bits)."""
    if account_id >= STEAM_ID_BASE:
        account_id -= STEAM_ID_BASE
    if not 0 < account_id < ANONYMOUS:
        raise HTTPException(422, f"{account_id} is not a friend id or a Steam id")
    track(session, [account_id])
    return {"account_id": account_id}


@app.delete("/api/accounts/{account_id}")
def remove_account(session: Db, account_id: int) -> dict:
    """Stop tracking an account: no new matches are fetched for it, its stored ones stay, and adding it again brings
    them back. It is no longer the main profile."""
    account = session.get(Account, account_id)
    if account is None or not account.active:
        raise HTTPException(404, f"account {account_id} is not tracked")
    account.active = False
    session.commit()
    if settings.text("main_account") == str(account_id):
        settings.change("main_account", "")
    return {"account_id": account_id}


@app.get("/api/accounts/{account_id}/example")
def example(session: Db, account_id: int) -> dict:
    """The tour's example player for the player comparison (queries.example_player); null without one."""
    return {"account_id": queries.example_player(session, account_id)}


@app.post("/api/accounts/{account_id}/teammates")
def add_teammates(session: Db, account_id: int) -> dict:
    """Track every player with queries.TEAMMATE_GAMES games on this account's team in its newest
    queries.TEAMMATE_MATCHES. Returns those that were not tracked yet."""
    tracked = set(session.scalars(select(Account.account_id).where(Account.active)))
    added = [a for a in queries.frequent_teammates(session, account_id) if a not in tracked]
    track(session, added)
    return {"added": added}


@app.get("/api/constants")
def constants(session: Db) -> dict:
    return {
        "heroes": {h.id: {"name": h.name, "localized_name": h.localized_name} for h in session.scalars(select(Hero))},
        "items": {i.id: i.name for i in session.scalars(select(Item))},
        "abilities": {a.name: a.dname for a in session.scalars(select(Ability))},
        "leagues": leagues(session),
    }


@app.get("/api/matches")
def matches(session: Db, where: Where) -> list[dict]:
    return queries.matches(session, where)


@app.get("/api/pros/heroes")
def pro_heroes(session: Db) -> dict[int, dict]:
    """Each hero's numbers in the stored league games, for the profile's Heroes tab (queries.pro_heroes)."""
    return queries.pro_heroes(session)


@app.get("/api/matches/{match_id}")
def match(session: Db, match_id: int) -> dict:
    found = queries.match(session, match_id)
    if found is None:
        raise HTTPException(404, f"match {match_id} is not stored")
    # the players' Steam names, asked once, when the match is first opened
    # shortcut: one Steam has no profile for is asked again at every opening; store it nameless if that ever matters
    unnamed = [p["account_id"] for p in found["players"] if p["account_id"] and p["name"] is None]
    if unnamed and (key := os.environ.get("STEAM_API_KEY")):
        try:
            with httpx.Client() as client:
                store_names(session, client, key, unnamed)
            found = queries.match(session, match_id)
        except SteamError:
            pass  # the scoreboard shows without names
    return found


@app.post("/api/matches/{match_id}/replay")
def request_replay(match_id: int) -> dict:
    """Fetch this match's replay now. About 15 seconds; the answer is the replay state it ends in."""
    try:
        state = poll.refresh_replay(engine, match_id)
    except ReplayError as error:
        raise HTTPException(502, str(error)) from None
    if state is None:
        raise HTTPException(404, f"match {match_id} is not stored")
    return {"replay_state": state}


@app.post("/api/matches/{match_id}/reparse")
def reparse_replay(match_id: int) -> dict:
    """Download and parse this match's replay again, with the parser as it is now. About half a minute."""
    try:
        done = poll.refresh_replay(engine, match_id, again=True)
    except ReplayError as error:
        raise HTTPException(502, str(error)) from None
    if done is None:
        raise HTTPException(404, f"match {match_id} has no parsed replay to parse again")
    if not done:
        raise HTTPException(410, "Valve no longer has this replay; the stored one is kept")
    return {"reparsed": True}


@app.get("/api/matches/{match_id}/positions")
def positions(match_id: int, start: int, end: int) -> list[dict]:
    log = DATA / "raw" / f"{match_id}.jsonl.gz"
    if not log.is_file():
        raise HTTPException(404, f"no replay log for match {match_id}")
    return derive.positions(log, start, end)


@app.get("/api/metric-averages")
def metric_averages(session: Db, where: Where) -> list[dict]:
    return queries.metric_averages(session, where)


@app.get("/api/wards")
def wards(session: Db, where: Where) -> list[dict]:
    return queries.wards(session, where)


@app.get("/api/teammates")
def teammates(session: Db, where: Where) -> list[dict]:
    return queries.teammates(session, where)


@app.get("/api/matchups")
def matchups(session: Db, where: Where) -> list[dict]:
    return queries.matchups(session, where)


# plain functions, so FastAPI runs them in a worker thread and a long check does not stall the other requests
@app.post("/api/refresh")
def refresh() -> dict:
    try:
        return poll.refresh(engine)
    except SteamError as error:
        raise HTTPException(502, f"Steam: {error}") from None


@app.get("/api/queue")
def queue(session: Db) -> dict:
    return poll.queue(session, poll.replay_dir())


@app.get("/api/progress")
def progress(session: Db) -> dict:
    return poll.progress(session)


@app.get("/api/settings")
def get_settings() -> dict:
    # the page tells the restarted server from the old one by its process id
    return {**settings.values(), "server_pid": os.getpid() if restart.running_server() else None}


@app.post("/api/restart")
def restart_server() -> dict:
    """Stop the server and start it again with the same command: only one run with uvicorn from a shell, see restart."""
    if not restart.restart_server():
        raise HTTPException(409, "only a server started with uvicorn from a shell can restart itself")
    return {"restarting": True}


@app.post("/api/settings")
def set_settings(changes: Annotated[dict, Body()]) -> dict:
    """Change some settings at once, {name: value}; nothing is kept when one of them is refused."""
    try:
        for name, value in changes.items():  # checked first, so a refused one changes nothing
            settings.check(name, value)
        for name, value in changes.items():
            settings.change(name, value)
    except ValueError as error:
        raise HTTPException(422, str(error)) from None
    return settings.values()


@app.get("/api/settings/storage")
def storage() -> list[dict]:
    return poll.storage(DATA)


@app.post("/api/settings/remove-parser-output")
def remove_parser_output(session: Db, days: Annotated[int, Body(embed=True)]) -> dict:
    if days < 1:
        raise HTTPException(422, "only matches at least a day old")
    return settings.remove_parser_output(session, days)


@app.post("/api/settings/recompute")
def recompute() -> dict:
    settings.start_recompute(engine)
    return settings.RECOMPUTE


@app.get("/api/settings/recompute")
def recomputing() -> dict:
    return settings.RECOMPUTE


@app.post("/api/settings/open")
def open_folder(what: Annotated[str, Body(embed=True)]) -> dict:
    """Show the data folder or the app's log in Windows; the server runs on the user's own machine."""
    path = {"data": Path.cwd(), "log": Path("dotanalyst.log").resolve()}.get(what)
    if path is None or not path.exists():
        raise HTTPException(404, f"no {what} to open")
    os.startfile(path)
    return {"opened": str(path)}


@app.get("/api/settings/update")
def newest_version() -> dict:
    """The installed version (None when run from the repo) and the newest release on GitHub."""
    try:
        with httpx.Client() as client:
            newest = update.latest(client)["tag_name"].removeprefix("v")
    except (httpx.HTTPError, KeyError, ValueError) as error:
        raise HTTPException(502, f"GitHub: {error!r}") from None
    current = update.installed_version()
    return {"current": current, "newest": newest, "newer": current is not None and update.parse(newest) > update.parse(current)}


@app.post("/api/settings/steam-key")
def set_steam_key(key: Annotated[str, Body(embed=True)]) -> dict:
    """Save the Steam Web API key in .env, so the app needs no file edited by hand. The poller reads it each round."""
    key = key.strip()
    if not re.fullmatch(r"[0-9A-Fa-f]{32}", key):  # also keeps a line break out of .env
        raise HTTPException(422, "a Steam Web API key is 32 letters and digits (0-9, A-F)")
    save_env("STEAM_API_KEY", key.upper())
    return settings.values()


@app.post("/api/teams/refresh")
def refresh_leagues() -> dict:
    if not os.environ.get("STEAM_API_KEY"):
        raise HTTPException(503, "STEAM_API_KEY is not set")
    try:
        return poll.refresh_leagues(engine)
    except SteamError as error:
        raise HTTPException(502, f"Steam: {error}") from None


@app.post("/api/teams/{team_id}/players/refresh")
def refresh_team_players(session: Db, team_id: int) -> dict:
    """The games outside the league of the team's league players, for their role wheels, of those never asked for."""
    found = queries.team(session, team_id, None, None, None)
    if found is None:
        raise HTTPException(404, f"no league games of team {team_id} are stored")
    try:
        return {"players": poll.refresh_players(engine, [p["account_id"] for p in found["players"]])}
    except httpx.HTTPError as error:
        raise HTTPException(502, f"OpenDota: {error}") from None


@app.get("/api/leagues")
def tournaments(session: Db) -> list[dict]:
    return queries.tournaments(session)


@app.post("/api/leagues")
def add_tournament(session: Db, league_id: Annotated[int, Body(embed=True)]) -> dict:
    """Track a tournament by its league id: the poller then stores its games. Its name comes from the tournament
    browser's catalog, else from OpenDota, once."""
    if league_id <= 0:
        raise HTTPException(422, f"{league_id} is not a league id")
    known = leagues(session)
    if league_id not in known:
        listed = session.get(LeagueCatalog, league_id)
        if listed is not None and listed.name != f"League {league_id}":
            known[league_id] = listed.name
        else:
            with httpx.Client() as client:
                known[league_id] = opendota.league_name(client, league_id) or f"League {league_id}"
        session.add(League(league_id=league_id, name=known[league_id]))
        session.commit()
    return {"league_id": league_id, "name": known[league_id]}


@app.get("/api/catalog")
def league_search(session: Db, text: str = "", tier: str = "", state: str = "", sort: str = "last", offset: int = 0) -> list[dict]:
    """The tournament browser's Search: every league OpenDota lists or Steam showed live, see catalog.search."""
    return catalog.search(session, text, tier, state, sort, max(0, offset))


@app.get("/api/explore")
def explore_page(session: Db) -> dict:
    """Explore: live series, upcoming matches, results, calendar and more, from what the poller keeps (explore.py)."""
    return explore.answer(session, DATA)


@app.get("/api/home")
def home_page(session: Db) -> dict:
    """Home: your tournaments, their live games, upcoming matches and recent results, from what is kept (explore.py)."""
    return explore.home(session, DATA, followed=settings.followed_teams())


@app.get("/api/teams/{a}/vs/{b}")
def head_to_head(session: Db, a: int, b: int) -> dict:
    """Two teams' record against each other over every stored league game."""
    if a == b:
        raise HTTPException(422, "pick two different teams")
    return league_stats.head_to_head(session, a, b)


@app.get("/api/leagues/{league_id}/page")
def league(session: Db, league_id: int) -> dict:
    """A tournament page: may ask OpenDota, Steam and Liquipedia the first time, up to half a minute for an amateur league."""
    if league_id <= 0:
        raise HTTPException(422, f"{league_id} is not a league id")
    with httpx.Client() as client:
        return league_page.page(session, client, os.environ.get("STEAM_API_KEY", ""), league_id)


@app.get("/api/live/{match_id}")
def live_game(session: Db, match_id: int) -> dict:
    """A live league game in detail (live.look), with its teams' logos, its league and the event's stream."""
    if not (key := os.environ.get("STEAM_API_KEY")):
        raise HTTPException(503, "STEAM_API_KEY is not set")
    try:
        with httpx.Client() as client:
            game = live.look(client, key, match_id)
    except SteamError as error:
        raise HTTPException(502, str(error)) from None
    if game.get("over"):
        return game
    known, row = explore.logos(DATA), session.get(LeagueCatalog, game["league_id"])
    for s in ("radiant", "dire"):
        game[s]["logo"] = (known.get(str(game[s]["team_id"])) or {}).get("logo")
    return {**game, "league_name": row.name if row else None, "subscribed": session.get(League, game["league_id"]) is not None,
            "stream": (liquipedia.kept(game["league_id"], DATA) or {}).get("stream")}  # fmt: skip


MAX_DRAFTS = 7  # one series, Bo7 at most: each game not stored may be one OpenDota call


@app.get("/api/drafts")
def game_drafts(session: Db, ids: Annotated[list[int], Query()]) -> list[dict]:
    """The games of one series: result, length, picks and bans."""
    if not 0 < len(ids) <= MAX_DRAFTS:
        raise HTTPException(422, f"ask for 1 to {MAX_DRAFTS} games")
    with httpx.Client() as client:
        return league_page.drafts(session, client, ids, DATA / "opendota")


@app.delete("/api/leagues/{league_id}")
def remove_tournament(session: Db, league_id: int) -> dict:
    """Stop following a tournament: no new games of it are fetched, nor replays of the stored ones; those stay."""
    league = session.get(League, league_id)
    if league is None:
        raise HTTPException(404, f"league {league_id} is not tracked")
    session.delete(league)
    session.commit()
    return {"league_id": league_id}


@app.get("/api/teams")
def teams(session: Db) -> list[dict]:
    return queries.teams(session)


@app.get("/api/teams/{team_id}")
def team(
    session: Db, team_id: int, date_from: date | None = None, date_to: date | None = None, league_id: int | None = None
) -> dict:
    found = queries.team(session, team_id, date_from, date_to, league_id)
    if found is None:
        raise HTTPException(404, f"no league games of team {team_id} are stored")
    found.pop("logo_id")  # too big for a JavaScript number; the poller notes each team's newest logo (poll.league_logos)
    found["logo"] = explore.logos(DATA).get(str(team_id), {}).get("logo")
    return found


class Frontend(StaticFiles):
    """The built site. The page itself is asked for again each time (no-cache: a quick 304 while unchanged): the app's
    window keeps its HTTP cache between starts, and an index.html it reused after an update would load the old
    version's scripts from that cache. The files under assets/ carry a hash of their content in the name, so they may
    stay cached."""

    async def get_response(self, path: str, scope) -> Response:
        response = await super().get_response(path, scope)
        if Path(path).parts[:1] != ("assets",):  # path is the OS's: assets\x.js on Windows
            response.headers["Cache-Control"] = "no-cache"
        return response


if FRONTEND.is_dir():  # after the API routes, so /api/* wins
    app.mount("/", Frontend(directory=FRONTEND, html=True))
