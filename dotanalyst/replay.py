import bz2
import gzip
import json
import logging
import os
import subprocess
import threading
import time
from collections import Counter, deque
from compression import zstd
from pathlib import Path

import httpx
from sqlalchemy.orm import Session

from . import settings
from .db import DATA, Match
from .opendota import pace

log = logging.getLogger("uvicorn.error")  # the logger uvicorn already prints, as the poller's
PARSER_URL = "http://127.0.0.1:5600/"  # the parser listens on IPv4 only
ZSTD_MAGIC = b"\x28\xb5\x2f\xfd"
OPENDOTA_MATCH = "https://api.opendota.com/api/matches/{}"
SALT_SCRIPT = Path(__file__).parent.parent / "steam" / "salts.mjs"
MAX_AGE_DAYS = 90  # how far back replays are downloaded; Valve keeps them about 100 days (30 before 2026-11-20)
RETRY_DAYS = 14  # a match this old with no replay to get is given up on
# for the queue page's download speed; in memory only, so a restart starts them empty
DOWNLOADING: dict[int, dict] = {}  # per match: since when, bytes so far, bytes in all
DOWNLOADED: deque[dict] = deque(maxlen=10)  # the last downloads that ended, cut off or whole


class ReplayError(Exception):
    pass


def max_age_days() -> int:
    """How far back replays are downloaded: the settings' number of days, MAX_AGE_DAYS unless changed there."""
    return settings.number("max_age_days")


class Throttle:
    """The settings' download cap, over every download at once: each chunk takes its turn on one schedule, and the
    reader waits until the cap allows that many bytes. Waiting before the next read lets TCP slow the sender too."""

    def __init__(self, clock=time.monotonic, sleep=time.sleep) -> None:
        self.clock, self.sleep, self.lock, self.free = clock, sleep, threading.Lock(), 0.0

    def take(self, size: int, limit: int) -> None:
        """`size` bytes just arrived; `limit` bytes a second, 0 for no cap."""
        if limit <= 0:
            return
        with self.lock:
            now = self.clock()
            self.free = max(now, self.free) + size / limit  # an idle cap saves up no allowance for later
            wait = self.free - now
        self.sleep(wait)


THROTTLE = Throttle()
# set as the app closes: a download under way stops, as its worker thread keeps the process (and the mutex an update's
# setup waits for, about 30 s) alive until it ends, and Valve may take 80 s
CLOSING = threading.Event()


def replay_complete(dem: Path) -> bool:
    """Whether a .dem file is whole. Its header points at the file info record, the last thing in a replay: a file
    that ends exactly where that record ends is complete, one still being written stops short of it."""
    with dem.open("rb") as f:
        head = f.read(12)
        if len(head) < 12 or head[:8] != b"PBDEMS2\0":
            return False
        offset = int.from_bytes(head[8:12], "little")
        f.seek(offset)
        record = f.read(16)
    values, value, shift = [], 0, 0  # the record starts with three varints: kind, tick, length of its body
    for i, byte in enumerate(record):
        value |= (byte & 0x7F) << shift
        shift += 7
        if byte < 0x80:
            values.append(value)
            value = shift = 0
            if len(values) == 3:
                kind, _, length = values
                return kind == 0x42 and offset + i + 1 + length == dem.stat().st_size  # 0x42: file info, compressed
    return False


def _game_info(log: bytes) -> dict | None:
    """The epilogue line's game info (matchId_, gameMode_, ...), or None if the parse did not complete."""
    for line in reversed(log.splitlines()):
        if b"epilogue" not in line:
            continue
        try:
            event = json.loads(line)
            if event["type"] == "epilogue":
                return json.loads(event["key"])["gameInfo_"]["dota_"]
        except (ValueError, KeyError, TypeError):
            continue
    return None


def epilogue_match_id(log: bytes) -> int | None:
    """Match id from the epilogue line, or None if the parse did not complete."""
    return (_game_info(log) or {}).get("matchId_")


# the events the stats are worked out from that every parse of a whole game has (at least 298 of 300 measured;
# a very short game can lack wards or runes), and ranked_ban in every All Pick game, ranked or not (game mode 22)
EXPECTED = (
    "interval", "DOTA_COMBATLOG_DEATH", "DOTA_COMBATLOG_DAMAGE", "DOTA_COMBATLOG_HEAL", "DOTA_COMBATLOG_PURCHASE",
    "DOTA_COMBATLOG_MODIFIER_ADD", "DOTA_COMBATLOG_MODIFIER_REMOVE", "DOTA_ABILITY_LEVEL", "obs", "sen",
    "CHAT_MESSAGE_RUNE_PICKUP", "creep",  # creep: our parser's creep positions, for pulls
)  # fmt: skip
MISSING_STREAK = 3  # parses in a row without an event before it is reported: a Dota patch takes it from every replay
# shortcut: in memory, so a restart counts from zero again; a break still shows within the next 3 parses
_missing: Counter[str] = Counter()  # per event type: parses in a row without it
_missing_lock = threading.Lock()


def lacking(log: bytes) -> tuple[list[str], list[str]]:
    """The events expected of this parse, and those of them it lacks."""
    expected = [*EXPECTED, *(["ranked_ban"] if (_game_info(log) or {}).get("gameMode_") == 22 else [])]
    return expected, [kind for kind in expected if b'"type":"%s"' % kind.encode() not in log]


def missing_events(log: bytes) -> list[str]:
    """The expected events the last MISSING_STREAK parses in a row lacked, each named once when its run reaches that.
    After a Dota patch the parser can stop giving an event without any error, and a stat then goes quietly empty."""
    expected, lacks = lacking(log)
    with _missing_lock:  # parses run on several threads
        for kind in expected:
            _missing[kind] = _missing[kind] + 1 if kind in lacks else 0
        return [kind for kind in expected if _missing[kind] == MISSING_STREAK]


def parse_replay(
    session: Session, dem: Path, client: httpx.Client, raw_dir: Path = DATA / "raw"
) -> Path:
    """Send a .dem to the parser and store its event log. Never re-parses a stored match."""
    if not dem.stem.isdigit():
        raise ReplayError(f"{dem.name}: file name must be <match_id>.dem")
    match_id = int(dem.stem)
    match = session.get(Match, match_id)
    if match is None:
        raise ReplayError(f"match {match_id} is not stored; run sync first")
    out = raw_dir / f"{match_id}.jsonl.gz"
    if match.replay_state != "parsed" or not out.exists():
        settle(session, match, "parsed" if parse_dem(dem, match_id, client, raw_dir) else "failed")
    return out


def parse_dem(dem: Path, match_id: int, client: httpx.Client, raw_dir: Path) -> bool:
    """Send a .dem to the parser and store its event log; False when the log is incomplete or for another match.
    Touches no database, so it runs on any thread."""
    # shortcut: whole replay held in memory (up to ~250 MB), stream it if that ever hurts
    response = client.post(PARSER_URL, content=dem.read_bytes(), timeout=600)
    # the parser answers 200 even when it crashed, so only the epilogue proves completeness
    # Valve leaves the id at 0 in some replays, so 0 passes; another real id means the wrong file
    if epilogue_match_id(response.content) not in (0, match_id):
        return False
    raw_dir.mkdir(parents=True, exist_ok=True)
    (raw_dir / f"{match_id}.jsonl.gz").write_bytes(gzip.compress(response.content))
    if missing := missing_events(response.content):
        log.warning("match %s: the last %d parsed replays have no %s: did a Dota patch break the parser? See "
                    "packaging/build_parser.ps1", match_id, MISSING_STREAK, ", ".join(missing))  # fmt: skip
    return True


def mark_tried(session: Session, match: Match) -> None:
    match.replay_state = "pending"
    match.replay_tried_at = int(time.time())
    session.commit()


def settle(session: Session, match: Match, state: str | None) -> bool:
    """Record what download_and_parse found. False when there was no replay to get (yet); a bad parse is marked
    failed and raises ReplayError."""
    if state is None:
        if time.time() - match.start_time > RETRY_DAYS * 86400:
            match.replay_state = "unavailable"
            session.commit()
        return False
    match.replay_state = state
    session.commit()
    if state == "failed":
        raise ReplayError(f"match {match.match_id}: parser output is incomplete or for another match")
    return True


def replay_url(match_id: int, cluster: int, salt: int) -> str:
    return f"http://replay{cluster}.valve.net/570/{match_id}_{salt}.dem.bz2"


def steam_salts(match_ids: list[int], data: Path = DATA) -> dict[int, int]:
    """Replay salts straight from Valve, asked for by the second Steam account (steam/salts.mjs).

    Returns every salt known this way. One is kept in data/salts.json and never asked for again; Valve allows an
    account about 100 questions a day.
    """
    stored = data / "salts.json"
    known = {int(k): v for k, v in json.loads(stored.read_text()).items()} if stored.exists() else {}
    missing = [str(match_id) for match_id in match_ids if match_id not in known]
    if not missing:
        return known
    try:
        done = subprocess.run(
            ["node", str(SALT_SCRIPT), *missing],
            capture_output=True, text=True, stdin=subprocess.DEVNULL, timeout=60 + 6 * len(missing),
        )  # fmt: skip
        if done.returncode:
            raise ReplayError(done.stderr.strip()[-300:] or f"salts.mjs ended with code {done.returncode}")
        answer = json.loads(done.stdout)
    except (OSError, subprocess.TimeoutExpired, ValueError) as error:  # no node, no answer in time, not JSON
        raise ReplayError(repr(error)) from error
    # a salt goes into a URL, so nothing but a number passes
    known |= {int(k): v for k, v in answer.items() if k in missing and type(v) is int}
    data.mkdir(parents=True, exist_ok=True)
    # the downloads step reads this file while the salts step writes it, so it is swapped in whole
    (data / "salts.json.tmp").write_text(json.dumps(known))
    os.replace(data / "salts.json.tmp", stored)
    return known


def opendota_match(match_id: int, client: httpx.Client, opendota_dir: Path) -> dict | None:
    """OpenDota's answer for one match, or None if it has none. An answer with a replay salt is kept and never asked
    for again."""
    stored = opendota_dir / f"{match_id}.json.gz"
    if stored.exists():
        return json.loads(gzip.decompress(stored.read_bytes()))
    pace()
    response = client.get(OPENDOTA_MATCH.format(match_id), timeout=30)
    if response.status_code == 404:
        return None
    response.raise_for_status()
    try:
        found = response.json()
    except ValueError:
        return None
    if not isinstance(found, dict):
        return None
    if type(found.get("replay_salt")) is int:
        opendota_dir.mkdir(parents=True, exist_ok=True)
        stored.write_bytes(gzip.compress(response.content))
    return found


def replay_salt(match_id: int, client: httpx.Client, opendota_dir: Path) -> int | None:
    """Replay salt from OpenDota, or None if it has none."""
    salt = (opendota_match(match_id, client, opendota_dir) or {}).get("replay_salt")
    return salt if type(salt) is int else None  # it goes into a URL, so nothing but a number passes


def download_replay(url: str, dem: Path, client: httpx.Client) -> bool:
    """Download a .dem.bz2 and write it decompressed. False when Valve does not have the file."""
    decompressor = None
    with client.stream("GET", url, timeout=60) as response:
        if response.status_code == 404:
            return False
        response.raise_for_status()
        dem.parent.mkdir(parents=True, exist_ok=True)
        match_id = int(dem.stem)
        size = int(response.headers.get("content-length", 0)) or None
        now = DOWNLOADING[match_id] = {"match_id": match_id, "started": time.time(), "bytes": 0, "total": size}
        try:
            with dem.open("wb") as out:
                for chunk in response.iter_bytes():
                    if CLOSING.is_set():
                        raise ReplayError(f"{dem.name}: download stopped, the app is closing")
                    now["bytes"] += len(chunk)  # as sent, compressed: Valve adds no content encoding
                    # the name says bz2, but in 2026 Valve sends Zstandard; the first bytes tell which
                    decompressor = decompressor or (
                        zstd.ZstdDecompressor() if chunk.startswith(ZSTD_MAGIC) else bz2.BZ2Decompressor()
                    )
                    try:
                        content = decompressor.decompress(chunk)
                    except (OSError, EOFError, zstd.ZstdError) as error:
                        raise ReplayError(f"{dem.name}: download is not a valid archive") from error
                    out.write(content)
                    THROTTLE.take(len(chunk), 1024 * settings.number("download_limit"))
        finally:
            DOWNLOADING.pop(match_id, None)
            whole = decompressor is not None and decompressor.eof
            DOWNLOADED.append({**now, "seconds": time.time() - now["started"], "whole": whole})
    if decompressor is None or not decompressor.eof:
        raise ReplayError(f"{dem.name}: download ended early")
    return True


def fetch_replay(
    session: Session, match: Match, client: httpx.Client, data: Path = DATA, salt: int | None = None
) -> bool:
    """Download and parse one match's replay. False when there is no replay to get (yet).

    Without a salt from the caller (see steam_salts), OpenDota is asked for it.
    """
    # recorded before any request, so a match that keeps erroring waits for its retry like any other
    mark_tried(session, match)
    return settle(session, match, download_and_parse(match.match_id, match.cluster, client, data, salt))


def download_and_parse(
    match_id: int, cluster: int, client: httpx.Client, data: Path = DATA, salt: int | None = None
) -> str | None:
    """Download and parse one replay: "parsed", "failed" for a bad parse, None when there is no replay to get (yet).
    Touches no database, so it runs on any thread; settle records the outcome."""
    dem = data / "tmp" / f"{match_id}.dem"
    try:
        salt = salt or replay_salt(match_id, client, data / "opendota")
        if salt is None or not download_replay(replay_url(match_id, cluster, salt), dem, client):
            return None
        return "parsed" if parse_dem(dem, match_id, client, data / "raw") else "failed"
    finally:
        dem.unlink(missing_ok=True)
