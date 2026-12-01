# DotAnalyst — Spec

A personal Dota 2 stats site that runs on this PC. It tracks a changeable list of Steam accounts, stores every match's basic data, parses replays into a raw event log, and computes its own stats from that log.

Stack and rules are in [CLAUDE.md](CLAUDE.md). This file says what to build and in what order. How each stat the site works out itself is computed, with its numbers and known limits, is in [IMPLEMENTATION.md](IMPLEMENTATION.md).

## Decisions from the interview

| Topic | Decision |
|---|---|
| Accounts | A list that changes over time (friends, rivals, pros), managed without code changes |
| Why build it | Own metric definitions, friend-group view, improvement tracking |
| Basic views | Match history, hero performance, teammates and matchups |
| Replay views | Laning phase, economy timelines, fights and deaths, vision and map |
| First custom metrics | Lane CS differential, vision habits, fight participation |
| Replay URLs | `replay_salt` comes from Valve's game coordinator through a second Steam account, or else from the OpenDota API; the site downloads from Valve itself |
| Fetching | The backend polls while it is running |
| Out of scope | Logins and multi-user, hosting beyond this PC, live-game tracking, pro matches, league games older than 90 days without being asked for (their drafts and scoreboards are in since November 2026; younger ones get their replays like any match, see Teams), global percentiles, MMR tracking, mobile layout, own Game Coordinator client |

Defaults chosen without asking — change any of them before the milestone that uses it:

- Accounts are managed with CLI commands, not a UI form.
- All game modes are stored. The UI filters by mode and lobby type.
- First sync pulls everything the API offers (500 matches per account).
- A downloaded `.dem` is deleted after a successful parse. Files in the Dota client's folder are never modified.
- No migration tool. Raw tables are created once; derived tables are dropped and rebuilt by `recompute`.

## Facts the design depends on

Read from the OpenDota source (`odota/core`, `odota/parser`) in November 2026:

- **`GetMatchDetails` is broken.** Match details come from `GetMatchHistoryBySequenceNum`, using the `match_seq_num` that `GetMatchHistory` returns for each match.
- **`GetMatchHistory`** returns 100 matches per page and 500 at most per account, paged with `start_at_match_id`. The hero filter does not work. `status: 15` means the account has not enabled "Expose Public Match Data". High-rank matches have been omitted from results since March 2025.
- **Party size is not in the Web API.** "Played together" is derived from tracked accounts appearing on the same team.
- **Replay URL** is `http://replay{cluster}.valve.net/570/{match_id}_{replay_salt}.dem.bz2`. The salt is not in the Web API. Despite the name, the file is Zstandard-compressed (see below).
- **Parser**: `odota/parser` builds with Maven into one jar (`stats-0.1.0.jar`, main class `opendota.Main`, Java 21). It listens on port 5600, fixed in its code, and on every network interface, so `packaging/build_parser.ps1` patches it to listen on localhost only. Its Docker image runs it with `-XX:-UseCompressedClassPointers -XX:+ExitOnOutOfMemoryError`. Its output from the bundled runtime is byte for byte what the Docker image gives (checked on one replay, November 2026). `POST /` with the raw `.dem` body returns the raw event stream as JSON lines. `GET /healthz` returns `ok`. The server answers HTTP 200 even when the parse fails, so a result is valid only if it contains an `epilogue` line.
- **Event times** are seconds on the game clock, with 0 at the horn.
- **`interval` events** arrive once per second per player and carry `slot`, `x`, `y`, `gold`, `lh`, `denies`, `xp`, `networth`, `level`, `kills`, `deaths`, `assists`, `obs_placed`, `sen_placed`, `camps_stacked`, `rune_pickups`.
- **`player_slot` events** map event slot 0–9 to `player_slot` (0–4 Radiant, 128–132 Dire), which joins replay data to Web API data.

Checked live on 2026-11-11:

- `GetMatchHistoryBySequenceNum` with `matches_requested=1` returns exactly the requested match, with the full scoreboard.
- The parser handles a real replay in about 2 seconds; the output ends with one `epilogue` line that carries the match ID, and gzips to under 1 MB for a 17-minute game.
- `x`/`y` in `interval` events ran from about 61 to 195 in that replay.
- `sqlalchemy`, `httpx`, `pytest`, `fastapi` and `uvicorn` install on Python 3.14.
- OpenDota's `GET /api/matches/{match_id}` returns `replay_salt` and the same `cluster` as the Web API for ordinary public matches, without a key. Its headers show a free limit of 60 calls a minute and about 3,000 a day.
- OpenDota has no salt for some matches (2 of 15 tried, 60 and 120 days old), and asking again did not produce one.
- OpenDota only has a salt once it has looked the match up itself. On 2026-11-14 a match that had ended 2.6 hours before still had none; others had theirs after 8 to 20 minutes.
- OpenDota's own retriever (`odota/core`, `svc/retriever.ts`) gets the salt from the Dota 2 game coordinator with a Steam account: `CMsgGCMatchDetailsRequest` (7095), whose answer holds `replay_salt` as field 13 of the match. Its notes give the limits as about 100 questions per account and 500 per IP address a day.
- Valve served every replay tried, up to 75 days old. Each carries a header dated 100 days after upload, which is probably when it is deleted.
- All six replays inspected were Zstandard files under the `.dem.bz2` name, 40–67 MB each. Python 3.14 reads them with the standard library (`compression.zstd`).
- One match takes about 15 seconds to download and parse, and its raw output is about 2.5 MB.

Checked on 2026-11-12 against 69 parsed replays:

- **Map position**: `x`/`y` are map cells. The 7.40 map image from `odota/web` covers cells 64–191, so a point sits at `(x − 64) / 127` from the left and `(191 − y) / 127` from the top. Laying the hero positions of 30 replays over the image puts the lanes on the lane paths. A few positions lie up to 4 cells outside the image and are drawn on its edge.
- **Deaths**: `death_tick` events equal the Web API scoreboard for all 690 players. The combat log reports up to 18 extra deaths per match (Aegis, reincarnation, clones), so it is used only to find the killer.
- **Wards**: `obs_left`/`sen_left` always name an attacker. One from the owner's team means the ward ran out (360 s observer, 420 s sentry); anyone else destroyed it.
- **Purchases**: `DOTA_COMBATLOG_PURCHASE` names the buying hero; only purchases before the horn carry a `slot`.
- **Epilogue match id**: one complete, correct replay carried match id 0. Output is rejected only when it has no `epilogue` line or names a different match.
- **Lanes**: the rule below gives a 2-1-2 split for 136 of 140 teams.

## Prerequisites

1. Install `uv`; it installs Python 3.14 itself. This PC has only Python 3.9.
2. Build the replay parser with `packaging/build_parser.ps1`. It downloads JDK 21 and Maven into `build/tools`, then uses jlink to make a runtime of just the modules the parser needs. The server starts the parser from `build/parser` unless one already answers on port 5600. It listens on localhost only because the parser will fetch any URL it is given.
3. Put `STEAM_API_KEY=...` in `.env`. Commands run as `uv run python -m dotanalyst <command>`, written below as `dotanalyst <command>`.
4. Approve the dependency list: `fastapi`, `uvicorn`, `sqlalchemy`, `httpx`, `pytest`; frontend `svelte`, `vite`, `typescript`, `echarts`. Nothing else is added without asking.

## Data model

Raw data is fetched once and never refetched:

- `accounts` — account_id, label, active flag, whether match history is exposed.
- `matches` — match_id, match_seq_num, start time, duration, winner, mode, lobby type, cluster, the full API response as JSON, and replay state (`none`, `pending`, `parsed`, `unavailable`, `failed`) with last attempt time.
- `match_players` — one row per player per match with the end-of-game numbers from the API.
- `data/raw/{match_id}.jsonl.gz` — the parser output.
- `data/opendota/{match_id}.json.gz` — the OpenDota response that supplied the replay salt.
- `data/salts.json` — the replay salts the second Steam account got from Valve, by match id.
- `data/steam/` — that account's login token and the Steam library's own files. Never committed.
- `league_matches` — one row per league game: league, start time, both team ids and names, winner, and the full API response as JSON (the draft is its `picks_bans`). A league game younger than 90 days is copied into `matches` and `match_players` by the poller, and an older one when its replay is asked for; it joins no account's stats either way, since those select on the tracked account's rows.
- `player_names` — Steam name per account of a league player, as it was when first asked for.
- `heroes`, `items` — id-to-name lookups.
- `recipes` — for each item that is built from others, the names of its components.
- `abilities` — the name the game shows for each ability and talent, from dotaconstants' `abilities.json` (filled by `sync-constants`).

Derived tables are rebuilt from raw data by `dotanalyst recompute`: `player_minute`, `purchases`, `deaths`, `teamfights`, `teamfight_players`, `wards`, `lanes`, since November 2026 `buildings` and `ability_upgrades`, and from Milestone 5 `metrics`.

## Milestone 1 — Match data and one parsed replay

No Game Coordinator and no OpenDota.

- `add-account <account_id> [label]`, `remove-account <account_id>`, `status`.
- `sync`: for each active account, page through `GetMatchHistory`, then fetch details for match IDs not yet stored. One request per second at most. An account with `status: 15` is flagged and reported, not treated as an error.
- `sync-constants`: hero names from `IEconDOTA2_570/GetHeroes`.
- `parse-replay <file.dem>`: post the file to the parser, reject output with no `epilogue` line, write `data/raw/{match_id}.jsonl.gz`, set replay state to `parsed`. The match ID comes from the file name. A match that is not stored is refused.
- Fixtures: saved API responses, and the saved parser output of the shortest replay in the Dota client folder.

**Done when**

- `uv run pytest` passes with no network access. Tests cover history paging, details parsing, a second `sync` making zero detail requests, the `status: 15` case, and rejection of parser output without `epilogue`.
- `dotanalyst add-account <your id>` followed by `dotanalyst sync` prints the number of matches stored; running `sync` again prints `0 new`.
- `dotanalyst parse-replay "C:\Program Files (x86)\Steam\steamapps\common\dota 2 beta\game\dota\replays\<match_id>.dem"` creates `data/raw/<match_id>.jsonl.gz`, and `dotanalyst status` shows 1 parsed match.

## Milestone 2 — Site for basic stats, with polling

- Run with `uv run uvicorn dotanalyst.api:app`, then open `http://localhost:8000/`.
- FastAPI: `GET /api/accounts`, `/api/constants`, `/api/matches`, `/api/heroes`, `/api/teammates`, `/api/matchups`. The last four take `account_id`, `date_from`, `date_to`, `game_mode` and `lobby_type`.
- `sync-constants` also stores item names, taken from `odota/dotaconstants` because the Web API has no working item list. Hero and item icons load from Valve's CDN.
- Polling: background threads in the FastAPI process, one per step (new matches, league games, usual games, folder replays, salts, downloads, player lists, stats). Each step looks for work every 10 seconds and does all it finds, independent of the others (since 2026-11-20; before, one poll ran the steps in order every `POLL_MINUTES`, default 1 since 2026-11-16, 15 before). It also parses any new `.dem` in the Dota client folder whose match is stored, once the file is whole: its header points at the file info record that ends every replay, and a file that does not end exactly there is still being written (checked on 50 replays; before 2026-11-16 a file was left alone for 2 minutes instead).
- The first poll after a start reads each account's whole history (500 matches, 5 requests) and every league's whole list, so whatever an interrupted run missed is picked up. Later polls stop at the first page whose matches are all stored: about 1 request per account and per league when nothing is new. With 7 accounts and 3 leagues that is about 10 Steam requests a minute, 14,000 a day, against the Web API's 100,000.
- Svelte pages:
  - **Matches** — filterable table: hero, result, K/D/A, GPM/XPM, duration, items.
  - **Heroes** — sortable table plus a bar chart of win rate and games per hero.
  - **Teammates & matchups** — win rate with each tracked account, and with and against each hero.
- An account switcher applies to every page.
- `npm run build` output is served by FastAPI, so daily use is one process.

**Done when**

- `uv run pytest` passes, including tests of the aggregation queries on fixture data.
- `curl "http://localhost:8000/api/heroes?account_id=<id>"` returns a non-empty JSON array with games and wins per hero.
- `http://localhost:8000/` shows the Matches table, and the Heroes page renders the win-rate bar chart.
- With the server left running, the Queue page shows the steps at work within 10 seconds, and a replay newly downloaded in the Dota client appears as parsed in `dotanalyst status` without a manual command.

## Milestone 3 — Automatic replay download

This comes before the replay stats because replays expire: raw output collected now can be turned into stats later, but a missed replay is gone.

- Each poll, for stored matches with replay state `none` or `pending`: get the `replay_salt` (see below), build the URL from the stored `cluster` and that salt, download from Valve, decompress with the standard library (Zstandard or bz2, told apart by the first bytes), parse, store, delete the `.dem`.
- Every due match, never-tried matches first, newest first, 4 downloading and parsing at a time; the downloads step looks for due matches every 10 seconds, while the other steps run (changed 2026-11-20 from 10 a poll, one after another). A backlog is held back only by the downloads and parses themselves and by OpenDota's 60 calls a minute for salts.
- League games younger than 90 days are copied into `matches` by the league step (since 2026-11-16) and so are downloaded like any match.
- Matches older than 90 days are not downloaded (`MAX_AGE_DAYS` in `replay.py`; 30 days chosen on 2026-11-11, raised to 90 on 2026-11-20 because Valve keeps replays longer than expected, about 100 days). They keep state `none`.
- A match is tried at most once per hour (since 2026-11-20: once per 10 seconds). A try that finds no salt or no file leaves it `pending`; once the match is 14 days old such a try makes it `unavailable`, and it is never tried again.
- An OpenDota response with a salt is stored, so a salt is never requested twice.
- Added 2026-11-14: when `STEAM_ALT_USER` and `STEAM_ALT_PASSWORD` are set, the salts come from Valve first. Once per poll `steam/salts.mjs` (Node, the `steam-user` library) logs in with that second account, connects to the Dota 2 game coordinator and asks for the match details of the next 10 due matches (`SALTS_PER_POLL`; Valve allows about 100 a day). Its salts are stored in `data/salts.json` and never asked for again. OpenDota is asked for the matches it got no salt for, and for all of them when the script fails. The first login is done by hand (`node --env-file=.env steam/salts.mjs`) to type the Steam Guard code; the login token it leaves in `data/steam/` serves the later ones.

**Done when**

- `uv run pytest` passes with a saved OpenDota response and a fake download. Tests cover the URL built from cluster and salt, the retry wait, the 14-day cutoff, and a failed parse leaving the state `failed` with no raw file written.
- A match played after this milestone shows as `parsed` in `dotanalyst status` soon after the accounts step found it, with no manual download. If OpenDota has no salt yet, it follows on a later retry.

## Milestone 4 — Replay stats and the match page

- `recompute` drops the derived tables and rebuilds them from raw output (about 1 second per match). The poller computes the same rows for each newly parsed match, so `recompute` is only needed after a derivation changes.
  - `player_minute` — total gold earned, XP, net worth, last hits, denies, hero damage, healing, camps stacked, camps pulled and lotuses collected so far, per player per minute. Hero damage is the replay's own running count; healing is every heal of another hero of the own team, and what a hero heals itself (regeneration, lifesteal) is not counted.
    - Lotuses collected and camps pulled are worked out, because the replay records neither; the rules are in IMPLEMENTATION.md.
  - `ability_upgrades` — every skill point in the order it was spent (`DOTA_ABILITY_LEVEL`), with the ability's new level and the hero's level; a talent is an ability named `special_bonus_*`. The list of all abilities the log prints at the second a hero appears is skipped, and Shadow Fiend's three Shadowrazes count as one point.
  - `buildings` — the second each tower, barracks and Ancient fell. The two tier-4 towers of a side share one name.
  - `purchases` — item, time, and `built_at`: when the item became part of a bigger one. The log reports a finished item as a purchase of its own at the moment its parts come together; the `recipes` table (item → components, from dotaconstants' `items.json`, filled by `sync-constants`) tells which earlier purchases it used up. Power Treads take a Band of Elvenskin or a Robe in the place of the listed Belt of Strength. A part an ally bought is not found, and stays an item of its own.
  - `deaths` — time, position, killing hero if any, whether inside a teamfight.
  - `teamfights` — a window opens 15 s before a hero death and closes 15 s after the last one; deaths less than 15 s apart belong to the same window. It counts as a teamfight when 3 or more heroes died.
  - `teamfight_players` — per fight and player: damage dealt to enemy heroes, healing of the other heroes on the own team, deaths, net worth and XP gained from the fight's start to its end, and took part or not. A player took part by dealing hero damage, taking hero damage, or dying. Net worth is used for the gain, not gold earned, so that gold lost by dying or spent on a buyback counts.
  - `wards` — type, owner, position, placed time, removed time, whether destroyed and by which hero.
  - `lanes` — the zone (top, mid, bot, jungle) where the player spent most of 0:00–10:00, time in a base not counted.
- `GET /api/matches/{match_id}` returns the scoreboard and one list per derived table; the lists are empty without a parsed replay. A league game answers too, from the answer Steam gave for it. An unknown match is a 404.
- `POST /api/matches/{match_id}/replay` fetches that match's replay now (salt, download, parse, stats; about 15 seconds), whatever its age and whenever it was last tried, and answers with the replay state it ended in. A parsed match is not fetched again. Asked for a league game, it first copies the game into `matches`.
- `GET /api/matches/{match_id}/positions?start=<s>&end=<s>` returns where each hero was at every second of that time, and whether it was alive. It is read from the raw log on each call, not stored in a table; a match without a raw log is a 404.
- **Match page** (`#match/<id>`, linked from the date in the Matches table; a tab other than the first is in the address too, `#match/<id>/graphs`, as on every page with tabs, so a reload keeps the tab):
  - Header in the layout of the game's top bar: Radiant portraits, kill score and duration, Dire portraits; the losing side dimmed.
  - Under the header a row of tabs (since November 2026; before, one long page): General, Graphs, Laning, Builds, Wards and deaths, Teamfights. The tab stays when another match is opened. Without a replay there is only General.
  - General: the scoreboard, and a map of who played where: every hero's icon on the lane it spent the first ten minutes in, and the towers, barracks and Ancients, filled if they stood at the end and an empty outline if not. A hero is drawn at the place laners of its side usually stand (the median over 60 replays), not where it was.
  - Graphs: one chart, chosen with buttons above it. Team lead: net worth and XP (area, green where Radiant leads, red where Dire leads). Net worth, hero damage and healing: one line per hero, all ten in one chart; the colour is the hero's place in its team and Dire's lines are dashed. The hero icons above the chart are its legend; a click takes a hero's line out or puts it back, and the scale follows the heroes shown.
  - Laning: top, mid and bottom each once, Radiant's heroes against Dire's, with the lane's net worth and XP lead from 0:00 to 10:00 (all lane charts on one scale); then one row per hero at 10:00 with last hits, denies, net worth, XP, camps stacked, camps pulled and lotuses collected. A game shorter than 10 minutes uses its last minute.
  - Builds, first the item timeline: one row per player, each item at the time it was bought, items from before 0:00 in their own column; consumables, wards and recipes left out. A part bought after 0:00 that was built into a bigger item within a minute is left out too, so a finished item does not sit on a pile of its parts. Then skills and talents: per hero every skill point as the ability's icon with the hero's level under it, and the talents as text with the level they were taken at.
  - Every map (since November 2026): the wheel zooms in and out around the pointer, dragging moves the picture, and scrolling all the way out shows the whole map again (there is no Reset view button since December 2026). Buttons above each map show and hide what it draws: the buildings, and per map the teams, the kinds of ward, the deaths or the wards. Marks keep their size on the screen when the map is zoomed, so a crowded spot comes apart. This is `lib/MiniMap.svelte`, so the playbacks have it too.
  - Ward map and death map on the minimap image (`frontend/public/minimap.webp`, Valve's artwork as redrawn by the OpenDota project). A death is the hero's icon with an edge in its team's colour. Both maps take one timeline, as on the profile's ward map: a button per ten minutes of the game (0–10, 10–20, …), each switched on and off on its own, and All on / All off. A ward belongs to the ten minutes it was placed in, a death to those it happened in, and what happened before 0:00 to the first. Both also show the buildings as they stood at the end of the last ten minutes switched on. The two maps stand side by side, their pictures on one line, at most 560 px (or 62% of the window's height) wide.
  - Death playback, folded away until opened: a list of the deaths (of the part of the game chosen for the maps), and for the chosen death a map that plays the 20 seconds before it, at the game's speed or twice as fast (a switch beside the slider), with every hero's position and the wards standing at each second. Positions come once a second; between them a hero moves on a curve through its positions (Catmull-Rom), and a move of more than 8 cells in a second (teleport, blink, respawn) is shown as a jump. An unfolded fight has the same playback for the whole fight, always shown. Both playbacks also show the towers, barracks and Ancients: filled while standing, an empty outline from the second they fall (fall times from `buildings`; positions are fixed in MiniMap.svelte, fitted from where melee heroes stand when hitting each building; every map of the match page draws them). The parser output has no creep positions, so creeps are not shown.
  - Teamfight list: time, the net worth swing as a bar, deaths and damage per team, who took part. Only fights that start at 10:00 or later are listed; the `teamfights` table and the fight metrics still hold the earlier ones. A click unfolds a fight: the net worth and XP swing (what Radiant gained minus what Dire gained) beside the damage, healing, net worth and XP gained per hero, and under them, side by side, a map of the part of the map where heroes died with their icons and the fight's playback. That map also shows the wards: a light mark for a ward standing when the fight started, a dark mark for one standing when it ended, so a ward that lasted through the fight is a dark mark on a light one.
- Matches without a parsed replay show the scoreboard, say that no replay is available, and have a button that requests it (the `POST` above). That is the way to a replay of a match older than the 90 days the poller covers.

**Done when**

- `uv run pytest` passes. Each derivation is tested against the fixture replay with hand-checked expected values: last hits at 10:00 for one player, number of teamfights, number of observer wards, lane for one player.
- Running `dotanalyst recompute` twice yields identical row counts in every derived table.
- `curl http://localhost:8000/api/matches/<parsed match_id>` returns per-minute series for 10 players.
- The match page for a parsed match renders the net worth chart and the ward map.

## Milestone 5 — Custom metrics, trends and group view

The `metrics` table holds one row per player, parsed match and metric: `match_id`, `player_slot`, `name`, `value`. A metric that does not apply to a player in a match (no lane opponent, no observer placed) has no row, so averages only cover matches where the number means something. First definitions, to be tuned:

- **Lane CS differential** — `lane_cs_diff`: last hits at 10:00 of the player's side of their lane, summed, minus the enemies' in that lane; `lane_nw_diff`: the same for net worth. Both players of a lane get the same value; a jungler has none.
- **Vision habits** — `obs_placed`, `sen_placed`, `wards_destroyed` (enemy wards of either kind), `obs_lifetime` (mean seconds an own observer stood; one still standing at the end is left out).
- **Fight participation** — `fight_participation` (share of the match's teamfights the player took part in), `kill_participation` ((kills + assists) / team kills, from the Web API scoreboard), `deaths_outside_fights`.

Each metric is one Python function in `dotanalyst/metrics.py`. It takes the match as `GET /api/matches/{match_id}` returns it and a player slot, and returns a number or nothing. A new metric is one function, one test, one label in `frontend/src/lib/api.ts`, then `recompute`. The poller computes the metrics together with the other replay stats.

- `GET /api/metrics?metric=<name>&account_id=<id>` returns the per-match values, oldest first. It takes the same date, mode and lobby filters as the other views; an unknown metric is a 404.
- `GET /api/metric-averages?account_id=<id>` returns every metric's average and the number of matches behind it.
- **Trends page** — pick a metric; one line per tracked account on a time axis. Each point is the average of that match and up to 19 parsed matches before it. A table gives each account's overall and last-20 average.
- **Group page** — win rate together for each pair of tracked accounts (all stored matches), and each metric's average per account (parsed matches).

Known limit: the lane differences describe the lane, not the player, and a lane of two against one compares two heroes' totals with one hero's. (Until November 2026 they compared the player with one enemy, the one in the lane with the most last hits, which made every support's numbers strongly negative.)

**Done when**

- `uv run pytest` passes, with each metric function tested on the fixture replay against values worked out by hand.
- `curl "http://localhost:8000/api/metrics?metric=lane_cs_diff&account_id=<id>"` returns one value per parsed match in which the account had a lane opponent.
- The Trends page renders the rolling line for two accounts at once, and the Group page shows the pair win-rate table.

## Teams: scouting a league team (November 2026)

For preparing a tournament match: what do other teams ban against this team, and does the team pick those heroes when they are left open? Built from drafts and scoreboards. The replay of a league game younger than 90 days is downloaded by the poller (since 2026-11-16), an older one only when asked for on the site: the wards and the first moves below need it.

- **Which games**: the tournaments in the `leagues` table. A new database has none; they are added by league id on the Tournaments page (since 2026-11-18; before, a list in `steam.py` gave a new database three seasons of one league).
- **Fetching**: the button in the top bar (see below) or `dotanalyst sync-leagues`, and every poll (since 2026-11-16). `GetMatchHistory` with `league_id` lists a league's games, each with both team ids; every game not stored yet is fetched once through `GetMatchHistoryBySequenceNum`, like an account's match. The first run took half an hour (1,130 games); a later run only fetches new games. The players' Steam names come last, from `GetPlayerSummaries`, 100 per request.
- **Facts about the league list**: Steam has no query for a team's games, only for a league's. The list is paged by series, about 40 games a page, and `results_remaining` reaches 0 with games still to come, so pages are read until one is empty. Checked against dota2.com's `GetLeagueData`, which lists every series of a league without a key: all 198 games of one season came back, and 423 of 424 of another.
- **Known limit**: the list reaches back 500 games per league and no further, whatever `start_at_match_id` says. A season of 561 games lost its oldest 67 (its first weeks) this way. Asking with `account_id` of a player next to `league_id` does list that player's older league games; that route is not built.
- **Teams page** (`#teams`): every team with a game in those leagues, with games, wins and last game, and a name search.
- **Team page** (`#team/<team_id>`):
  - Heroes in their drafts, one sortable table: games played, win rate, banned against them, picked by the enemy team, open, picked when open. A hero is open in a game when neither side banned it and the enemy did not pick it. Counts come with their share of the team's games, as "5 (17%)"; the two rates are percentages alone. The first 15 rows show, the rest on request.
  - Players: everyone who played for the team. A player unfolds into a profile: per hero the games, the win rate and the averages of a game (K / D / A, last hits, GPM, XPM), and a heatmap of the player's wards from the games whose replay is parsed.
  - First moves: a map of where the team's five heroes walked from the start of the pre-game (−1:30) to 0:30 in their last 5 games, one colour per game. Buttons show and hide a game, a slider moves the clock. The positions come from `GET /api/matches/{match_id}/positions`. A button requests the replays that are missing, one after the other.
  - Games, newest first: season, opponent (a link to that team), side, result, their picks, the bans against them, their own bans, and whether the replay is parsed. The date opens the game as a match page, where a game without a replay has the button that requests it.
- Picks are read from the ten players of a game, bans from `picks_bans`. A team's name is the newest one Steam sent that is not empty.

Not built: a season filter, fetching the replays of league games older than 90 days without being asked.

## The check button (November 2026)

The top bar ends in a button that fetches now instead of in the step's next round. The page shows what was found and loads its data again.

- On a team page it reads "Refresh": `POST /api/teams/refresh` runs `sync-leagues`, about 50 seconds, then asks for the team's players' games. The other tournament pages have no button (December 2026): the poller fetches their games.
- Everywhere else it reads "Check for new games": `POST /api/refresh` runs the accounts step once (new matches of every account). It answers with the new matches and how many matches still have no replay; the downloads step fetches those on its own (since 2026-11-20; before, it ran a whole poll including the replays).
- Each check shares a lock with the step that does the same work, so the two never fetch at the same time; a check started during that step's round waits for it.

## Queue page, for debugging (November 2026)

`#queue` (`GET /api/queue`, reloaded every 5 seconds while open) shows what the poller does with replays:

- Which steps are at work now, what each is doing, since when, and how far it is. For each step what it did last, what it plans, and why some of it waits.
- Whether the parser answers on port 5600, and where replay salts come from.
- How many `.dem` files in the Dota client folder are waiting to be parsed or are still being written.
- The number of matches in each replay state, and how many parsed matches have no stats yet.
- The queue: every match whose replay the poller still wants, in the order it will take them, each with its last message. That is every pending match, and every never-tried match from the last 90 days.
- The last 100 events: replays parsed, replays not there yet (no salt, or Valve has no file), download and stats errors.

The events and what each step did last are kept in memory only: a restart empties them, and nothing about them is stored per match.

## Background progress (November 2026)

Every page shows a bar under the header: replays parsed out of the replays parsed or still wanted, how many are being downloaded and parsed now, and whether a poll runs or when the next one is due. Hovering it (or focusing it with the keyboard) opens an overview: the replays under way, a bar per step of the running poll, a bar per tracked profile and per tracked tournament. It reads `GET /api/progress` every 3 seconds. In the match lists of the profile and team pages the Replay column shows a spinner for a replay being fetched now and "Waiting" for one the poller still wants.

## Design and profile page (November 2026)

- **Look**: dark only. The page is slate; the two strong colours are the teams, Radiant green (`--radiant`) and Dire red (`--dire`), and wins and losses use the same green and red. Colour blindness is deliberately not considered. All colours are CSS variables in `frontend/src/app.css`; charts read them through `Chart.svelte`.
- **Font**: Archivo, one variable file in `frontend/public/fonts/` (SIL Open Font License, licence text beside it). No request leaves the machine for it.
- **Profile page** (first tab, for the selected account, after the shared filters): the last 25 or 100 matches.
  - A wheel: inner ring the role, outer ring the heroes played in it, tinted by win rate. The role is the lane seen from the player's side (Radiant's safe lane is bottom, Dire's is top), so it exists only for matches with a parsed replay.
  - The most played heroes with win rate and average K / D / A.
  - One column per match: the lane's net worth lead at 10:00 (`lane_nw_diff`) as a bar, and the result.
  - Win rate; lanes won, even (within 500 net worth) and lost; share of ranked matches; share of matches with another tracked account on the team. Steam's match data does not say who queued together, so there is no party share.
  - A heatmap of the wards placed in those matches (since November 2026), with buttons for observers, sentries, and the games played as Radiant or as Dire. `GET /api/wards` returns every ward of the account for the shared filters, each with its match, kind, place and side.
- `GET /api/matches` carries what the profile needs per match: `radiant`, `lane`, `lane_nw_diff`, `with_tracked`.

## Risks

- **High-rank accounts**: their matches may be missing from `GetMatchHistory`. If a tracked account is affected, the fallback is OpenDota's player match list; that is a spec change, not a silent workaround.
- **Private accounts**: a friend who has not enabled "Expose Public Match Data" yields nothing. `status` shows which accounts are affected.
- **OpenDota dependency**: if it stops returning salts, replays still arrive through the Dota client folder. It already has no salt for some matches; those end as `unavailable`.
- **Server not running for more than 90 days**: matches that age past the download window are skipped; basic stats are not lost. Raising `MAX_AGE_DAYS` (up to about 100) brings them back while Valve still has the files.
