"""Checks the bundled parser (build/parser) end to end: starts it, parses one replay, checks the replay's epilogue
and that it has every event the stats are worked out from (replay.lacking).
uv run python packaging/smoke_parser.py [<match_id>.dem]. Without a file it takes a recent pro match's replay from
OpenDota, which is what the release workflow does before it publishes a parser. Exits with NO_REPLAY when OpenDota
gives no replay: that says nothing about the parser, so the release workflow publishes anyway, with a warning."""
import sys
import tempfile
from pathlib import Path

import httpx

sys.path.insert(0, str(Path(__file__).parent.parent))
from dotanalyst import parser  # noqa: E402
from dotanalyst.replay import PARSER_URL, ReplayError, download_replay, epilogue_match_id, lacking  # noqa: E402

NO_REPLAY = 2


def pro_replay(client: httpx.Client, folder: Path) -> tuple[int, bytes] | None:
    """A recent pro match's replay, downloaded as the app downloads one (download_replay: Valve sends Zstandard under
    the name .dem.bz2, and bz2 alone left every release unchecked until December 2026)."""
    try:
        # the newest have no replay yet, so look a little further back
        matches = client.get("https://api.opendota.com/api/proMatches").raise_for_status().json()[5:15]
    except (httpx.HTTPError, ValueError) as error:  # down, or an error page
        print(f"OpenDota: {error!r}")
        return None
    for match in matches:
        dem = folder / f"{match['match_id']}.dem"
        try:
            url = client.get(f"https://api.opendota.com/api/matches/{match['match_id']}").json().get("replay_url")
            if url and download_replay(url, dem, client):
                return match["match_id"], dem.read_bytes()
        except (httpx.HTTPError, ValueError, ReplayError, OSError) as error:  # a cut-off replay: the next may do
            print(f"match {match['match_id']}: {error!r}")
    return None


with httpx.Client(follow_redirects=True, timeout=30) as client, tempfile.TemporaryDirectory() as folder:
    if len(sys.argv) > 1:
        dem = Path(sys.argv[1])
        match_id, replay = int(dem.stem), dem.read_bytes()
    elif found := pro_replay(client, Path(folder)):
        match_id, replay = found
    else:
        print("no recent pro replay to check the parser with")
        sys.exit(NO_REPLAY)
    if parser.answers():
        sys.exit("a parser answers on port 5600 already: stop it, so that the bundled one is the one checked")
    process = parser.start()
    try:
        if process is None or process.poll() is not None:
            sys.exit(f"the bundled parser did not start, see {parser.DATA / 'parser.log'}")
        log = client.post(PARSER_URL, content=replay, timeout=600).content
        found, (_, lacks) = epilogue_match_id(log), lacking(log)
    finally:
        parser.stop(process)
if found not in (0, match_id):  # Valve leaves the id at 0 in some replays
    sys.exit(f"the parser's output for match {match_id} has {'no epilogue' if found is None else f'match {found}'}")
if lacks:  # a change of odota's, or a Dota patch, took events the stats are worked out from
    sys.exit(f"the parser's output for match {match_id} has no {', '.join(lacks)}")
print(f"parser ok: match {match_id} parsed, with every expected event")
