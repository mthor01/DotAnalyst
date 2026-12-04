# How DotAnalyst works things out

Steam and the replay parser hand over raw facts: a scoreboard, and a log of events and positions. Everything else on the site is worked out from those by rules written in this project. This file records each of those rules as it stands today: what it reads, what it decides, the numbers it uses, and where it is known to be wrong.

It is checked with every change and updated when a rule changes (see [CLAUDE.md](CLAUDE.md)). What the site is and how it is built is in [SPEC.md](SPEC.md); which data exists at all is in [STATS.md](STATS.md).

Terms used below:

- **Slot**: a player's place in the match. Player slots 0–4 are Radiant, 128–132 are Dire.
- **Map cell**: the unit of replay positions. The map runs from about cell 64 to cell 191 in both directions, with the Radiant base bottom left.
- **Interval**: the line the parser writes once a second for every player, with position, gold, experience, level and more.
- **Combat log**: the parser's lines for damage, heals, deaths and purchases, each naming a source and a target.
- **Game clock**: seconds, 0 at the horn. The heroes appear at −89.

## From the replay

All of this is in `dotanalyst/derive.py` and is stored in the derived tables. `dotanalyst recompute` builds them again match by match, newest first, so a changed rule reaches old matches by running it. A match keeps its old rows until it is redone, so the site stays filled while it runs (about an hour for 2,300 matches); only a table whose columns changed is thrown away first.

**Missing events.** A Dota patch can make the parser stop giving an event without any error, and a stat then goes quietly empty. Each parse is checked for the events the stats are worked out from that every parse of a whole game has (at least 298 of 300 measured: intervals, deaths, damage, healing, purchases, buffs, skill points, observer and sentry wards, rune pickups) and, in All Pick (game mode 22, ranked or not), `ranked_ban`. One that the last 3 parses in a row lacked (`MISSING_STREAK`; a very short game can lack wards or runes) is named once in the log (`replay.missing_events`). The count is kept in memory and starts again after a restart.

### Lane of a player

Read from: the position in every interval from 0:00 to 10:00.

Each second counts for the zone the hero stands in. Each team is then split 2 top, 1 mid, 2 bot (`LANE_SPLIT`): of the 30 ways to put its five players in these lanes, the one where they together spent the most seconds in their own lane (`derive.split`). A team whose players' most-visited zones are already 2-1-2 keeps exactly those lanes.

| Zone | Where (x, y in map cells) |
|---|---|
| No vote | In a base: both x and y below 96, or both above 160 |
| Mid | x and y less than 14 apart |
| Top | Above the diagonal (y > x) and at the map's edge: x below 96 or y above 160 |
| Bottom | Below the diagonal and at the map's edge: y below 96 or x above 160 |
| Jungle | Everything else: counts for no lane |

A player who never left the base has no lane.

Why the split: taking each player's most-visited zone on its own gave 3 heroes in one lane for 101 of 6,360 teams (December 2026). In almost all of them the third was a support (3-21 last hits at 10:00) that spent only 30-50% of the ten minutes there, mostly in the other side lane for the rest; and three heroes' gold against two made the lane stats meaningless. With the split, a lane is always 2 against 2 or 1 against 1. Since December 2026: before it, those 101 teams had trilanes and 18 had a jungler.

Known limits: a real trilane or jungler is put in a lane anyway (a support moves to the lane it spent its other seconds in); a support that roamed is counted in the side lane where it spent more seconds.

### Teamfights

Read from: the `death_tick` events (the deaths that count on the scoreboard).

Deaths belong to one group when each comes less than 15 seconds after the group's last death and lies at most a third of the map (127 / 3 ≈ 42 cells) from every death already in it. A death that fits no group starts its own, so a fight and a pick-off in another lane in the same seconds are kept apart, and fights in different places can overlap in time. A death without a position fits any group. A group of 3 or more deaths is a teamfight. Its window starts 15 seconds before the first death and ends 15 seconds after the last (`FIGHT_GAP`, `FIGHT_REACH`, `FIGHT_DEATHS`). Since December 2026: before that, deaths in three lanes at once made a fight.

A hit or heal belongs to the fight when it lands inside the window on a hero standing at most a third of the map (`FIGHT_REACH`, the same distance as for the deaths) from one of the fight's deaths, in the second it lands. So heroes trading hits in another lane during the fight are not part of it. Since December 2026: before that, everything inside the window counted, wherever it happened.

Known limits: the position counted is the one of the hero hit, not of the one hitting, so a global spell cast from far away onto the fight counts. A hero without a position in that second, or a fight whose deaths have none, cannot be ruled out and counts.

Per fight and player:

- **Took part**: dealt damage to an enemy hero at the fight, took damage there from one, or died in the fight.
- **Damage**: the combat log's damage of the hero on enemy heroes at the fight. Illusions as targets are left out.
- **Healing**: as under "Healing" below, on allies at the fight.
- **Net worth and experience gained**: the value at the end of the window minus the value at its start. Net worth is used, not gold earned, so that gold lost by dying or spent on a buyback counts.

The site lists only fights that start at 10:00 or later (`FIGHTS_FROM` in `Match.svelte`): three deaths before that are a skirmish in a lane. The table and the fight metrics hold all of them.

### Deaths

Read from: `death_tick` for the death itself, the combat log for the killer, the interval of that second for the place.

The combat log reports deaths that do not count (Aegis, reincarnation, clones: up to 18 extra in a match), so it only supplies the killer: the source of a combat-log death of the same hero in the same second, the one before or the one after. A death without such a line, or with a source that is not a hero, has no killer.

A death is "in a teamfight" when it is one of a fight's deaths (see Teamfights), not merely inside its window. The fight's map on the Teamfights tab shows the deaths in a teamfight inside its window: two fights in different places at the same time would each show the other's deaths too.

Checked: `death_tick` equals the scoreboard for all 690 players of 69 replays.

### Wards

Read from: `obs` and `sen` (placed), `obs_left` and `sen_left` (gone).

The parser always names an attacker when a ward goes. If the attacker is a hero of the owner's team, the ward ran out. If it is an enemy hero, that hero destroyed it. Any other attacker (a creep, a building) also counts as destroyed, with nobody credited. A ward without a "left" line stood to the end.

### Lotuses collected

Read from: positions only. The parser reports who eats a lotus, not who picks one up, so the pools' rules (since patch 7.38) are played through against the hero positions.

- The two pools are at cells (70.3, 161.3) and (186.0, 93.5): where heroes stood whenever three lotuses merged into a great one, over 240 replays.
- A pool grows one lotus every 180 seconds and holds 6 at most.
- A lotus that grows from 35:00 on is a great lotus and counts as 3. From 60:00 on it is a greater lotus and counts as 6.
- A living hero within 3 cells of a pool for 2 seconds in a row takes one lotus each second, the oldest first. Of several heroes there, the one who has stood there longest takes it.

Checked on 240 replays against the lotuses each hero ate or still held at the end: equal for 7 heroes in 10, within one for 9 in 10.

Known limits: two heroes at a pool (only the one there longer gets lotuses), a lotus handed to an ally (stays with the collector), and Turbo, whose pools grow twice as fast. The pool positions were measured before 7.42's terrain changes.

Shown as experimental (`lib/Experimental.svelte`, since November 2026): the rule is to be reworked.

### Camps pulled

Read from: our parser's creep lines (where creeps are), the combat log's hits between heroes and neutral creeps, and the heroes' positions.

The replay has no event for a pull. The combat log has no hits between creeps either, only their deaths. So our parser writes where creeps stand, once a second (`packaging/parser/DotAnalystExtras.java`):

- every living neutral creep at least 2 cells from where it was first seen, that is out of its camp;
- every living lane creep within 8 cells of such a neutral creep.

This needs odota's entity filter off (`-Dopendota.entityFilter=false` in `parser.py`), which otherwise leaves creeps out. That makes a parse about a fifth slower (4.5 s to 5.3 s for a 59-minute game) and adds about 5,600 lines to it.

A pull is a wave that stops beside neutral creeps out of their camp:

- A lane creep has stopped when it moved at most 0.5 cells since the second before (`PULL_STILL`). It stands beside a neutral creep when one is within 5 cells, a ranged creep's attack range (`PULL_REACH`).
- Such stops by the same side's lane creeps less than 25 seconds apart are one pull (`PULL_GAP`).
- The pull counts for the hero of the lane creeps' team who last traded hits with a neutral creep in the 30 seconds before the first stop (`PULL_LEAD`), standing within 15 cells of it at that hit (`PULL_NEAR`).
- Without such a hero there is no pull. That leaves out a wave fighting an enemy hero beside a camp he is farming.

Checked by hand on one 59-minute game, against the kill rule below for the first 15 minutes:
- Both rules found six of the same pulls.
- Positions found two more where a hero last-hit the neutral creeps before a lane creep could.
- Positions credited a different hero three times. Each time it was the hero who drew the camp, not one far away.
- Positions dropped a kill-rule pull credited to a hero 50 cells from the fight.

Logs parsed before the creep lines keep the kill rule. There a pull shows as lane creeps and neutral creeps killing each other:
- Such kills less than 25 seconds apart are one pull.
- It counts for the hero of the lane creeps' team who last traded hits with a neutral creep in the 30 seconds before its first kill, wherever that hero stood.
- A neutral creep that a hero has taken over is left out of both rules: it fights lane creeps without any pull.

Known limits:
- Positions come once a second, so a pull that ends within two seconds is missed.
- A hero who draws a camp and farms it beside their own pushed wave gets a pull.
- With the kill rule, a wave that walks into a camp the enemy pulled counts for whoever of its own team hit a neutral creep just before.

Not checked against anything else: no other source records pulls.

Shown as experimental (`lib/Experimental.svelte`, since November 2026) wherever it appears, the match page's laning table and the profile's Laning tab: the rule is to be reworked.

### Twin gates

Read from: the combat log's buff events. A hero who starts a twin gate warp gets the buff `modifier_twin_gate_warp_channel`; it ends when the channel finishes and the hero is moved, or sooner when they cancel or are stunned.

- A trip counts when the buff stood at least 4 seconds (`GATE_CHANNEL`), at the second it ended. In 60 replays the 470 buffs lasted 0 s ×15, 1 s ×20, 2 s ×11, 3 s ×7 and 4 s ×417, so nothing sits between a cancelled channel and a full one.
- The `twin_gate_portal_warp` ability event is not used: it marks the start of a channel, cancelled ones included.
- `player_minute.twin_gates` holds the trips up to each minute.

Known limit: a channel that ends in the same second as a stun after 4 seconds counts, although the hero may not have been moved.

### Healing

Read from: the combat log's heals whose source and target are both heroes. Illusions as targets are left out.

A heal counts when the healer and the healed hero are on the same team and are **not the same hero**. What a hero heals itself (regeneration from items, lifesteal) is not counted, since November 2026: it says how the hero lasted, not what it did for the team.

`player_minute.healing` is the sum up to each full minute; `teamfight_players.healing` the sum inside a fight's window.

Known limit: a heal from a summoned unit is not credited to its owner.

### Hero damage per minute

Not worked out: `player_minute.hero_damage` is the replay's own running count from the interval of each full minute. The damage inside a teamfight is added up from the combat log instead (see Teamfights), so the two do not have to agree.

`player_minute.damage_taken` is worked out: the combat log's damage hits on the player's hero by an enemy hero (not an illusion target, attacker credited as for teamfights) up to that minute, after armour and resistances. On the sample replay a side's total dealt by this count equals the other side's total taken, and a hero's dealt damage matches the replay's own `hero_damage`.

### Camps stacked

Not worked out: the replay's own count from the interval.

### Purchases and what they were built into

Read from: the combat log's purchases, and the `recipes` table (item → components, from dotaconstants).

The log reports a finished item as a purchase of its own at the moment its parts come together. For each such item, every component of its recipe uses up the newest earlier purchase of that component by the same player that is not used up yet; that purchase gets `built_at`, the time of the finished item.

Power Treads take a Band of Elvenskin or a Robe in the place of the listed Belt of Strength.

Known limit: a part an ally bought is not found, so the part of the buyer stays an item of its own.

### Skill points

Read from: `DOTA_ABILITY_LEVEL` events.

- At the second a hero appears, the log lists all its abilities and talents, in slot order. That list is not a point spent, but it says which abilities are the hero's own. Any other ability is skipped: a spell Rubick stole, an outpost, a lamp, a twin gate. So is any line with a level below 1.
- Abilities that level together, in the same second at the same level, are one point: the three Shadowrazes, Onslaught and its Release, Fire Spirits and their Launch. The point keeps the ability the hero listed first, the main one.
- An ability named `special_bonus_*` is a talent, except `special_bonus_attributes`, which is a point put into the attributes and shown as a skill point. A talent costs no point of its own.
- A hero gets one point per level. A point beyond the hero's level is an ability that Aghanim's Scepter or Shard gave (Rock Throw, Ice Spire, Fireball) and is skipped. The interval's level can lag a level-up by a few seconds, so the highest level of that second and the 5 after it counts.

The hero's level beside each point is the level in the interval of that second, but at least the number of points spent so far; beside the nth talent, at least 5 + 5n.

Known limit: an ability from Aghanim's or Shard that comes while the hero still has a point unspent takes that point's place in the list. Checking the items bought would fix it; it is rare.

### Talent tree (match page, Builds)

Read from: the abilities a hero lists at the second it appears (see Skill points), stored in `talents` since December 2026.

- The list holds the hero's eight talents in slot order, two a tier from level 10 to 25. Of each two, the first is the one the game's tree shows on the right and the second the one on the left: checked against Ursa's tree in the game (December 2026). A hero that lists other than eight talents gets no tree.
- A talent is taken when a skill point was spent on it (see Skill points). The tree is drawn as the game draws it: level 25 on top, the left talents right-aligned against the tier numbers down the middle, the taken ones bright and the rest grey, a tier's number ringed when one of its two was taken. Hovering a talent gives the level and time it was taken. The attribute bonus is not part of the tree: its points are in the skill points beside it.

A match derived before December 2026 has no `talents` rows until Settings' recompute runs; until then it shows the taken talents as a list.

### Buildings

Read from: the combat log's deaths of units named `npc_dota_goodguys_…` or `npc_dota_badguys_…` that are a tower, a barracks or the Ancient. The filler buildings in the bases are left out.

The two tier-4 towers of a side share one name. The first of them to fall is drawn as the one listed first in `MiniMap.svelte`; the log does not say which it was.

### Tormentors

Read from: `CHAT_MESSAGE_MINIBOSS_KILL`, the game's own message, whose `value` names the side that killed it (2 Radiant, 3 Dire). The combat log is not used: it names a summon or an illusion when one landed the blow.

- **Enemies dead:** heroes of the other side whose life state is dying or dead (1 or 2) in the interval of that second.
- **Lead:** Radiant's net worth minus Dire's in the interval of that second (`Log.lead`).

### Wisdom runes

Read from: `CHAT_MESSAGE_RUNE_PICKUP` with `value` 8, and the positions of the intervals. The replay has no event for a rune appearing, so a rune is assumed at each spot every 7:00 of game time (`WISDOM_EVERY`), from 7:00 to the end. The two spots are fixed (`WISDOM_SPOTS`, in replay cells): the one in Radiant's half and the one in Dire's.

- **Taken:** the first wisdom pickup from the rune's time until the next rune's, by a hero alive within 10 cells (`WISDOM_REACH`) of that spot then. A rune nobody picked up stays untaken.
- **Heroes who came:** every hero alive within 10 cells of the spot at any second from 20 seconds before the rune (`WISDOM_BEFORE`) until its pickup, or for 30 seconds (`WISDOM_WAIT`) when nobody took it.
- **Lead:** Radiant's net worth minus Dire's at the second the rune appeared.
- **Deaths at the rune:** every scoreboard death (see *Deaths*) within 10 cells of the spot, from 20 seconds before the rune until 15 seconds (`FIGHT_GAP`) after its pickup, or after the 30 seconds when nobody took it. The extra 15 seconds catch the fight that follows a pickup. A death without a position does not count.

Known limits: a hero who passes the spot in those seconds counts as coming for the rune. The 10 cells are a guess at "at the rune", not checked against how teams play it.

### Positions

Not stored. `positions()` reads the intervals of a time span from the raw log when a page asks (`GET /api/matches/{id}/positions`): ten rows a second for every match would be too much to keep for views that are rarely opened.

## Metrics

One function each in `dotanalyst/metrics.py`, stored per player and match in `metrics`. A metric that does not apply has no row, so averages cover only the matches where the number means something.

| Metric | Rule |
|---|---|
| `lane_cs_diff`, `lane_nw_diff`, `lane_dn_diff` | Last hits (net worth, denies) at 10:00 of all heroes of the player's side in the player's lane, minus the same sum of the enemies in that lane. No value for a jungler, for a lane without enemies, or in a match shorter than 10 minutes. Both players of a lane get the same value |
| `last_hits_at_10`, `denies_at_10`, `net_worth_at_10`, `xp_at_10`, `damage_at_10`, `damage_taken_at_10` | The player's own number in the 10:00 minute row (`hero_damage`, `damage_taken`). No value in a match shorter than 10 minutes |
| `lane_damage_at_10`, `enemy_lane_damage_at_10` | Hero damage by 10:00 summed over the player's side in the player's lane, and over the enemies in that lane. Same lanes and same gaps as `lane_nw_diff`. The enemies' damage counts on any hero of the player's side, so a rotating mid or support taking hits in the lane counts too |
| `kills_by_10`, `deaths_by_10` | The player's kills and deaths before 10:00, from the deaths list. No value in a match shorter than 10 minutes |
| `obs_placed`, `sen_placed` | Wards of that kind the player placed |
| `obs_bought`, `sen_bought` | Wards of that kind the player bought (`ward_observer`, `ward_sentry` purchases). A `ward_dispenser` purchase is the game merging or splitting wards already bought and is not counted. Known limit: wards a teammate bought and handed over count for the buyer, not the one who placed them |
| `wards_destroyed` | Enemy wards of either kind the player destroyed |
| `obs_destroyed`, `sen_destroyed` | Enemy observers (sentries) the player destroyed: wards of that kind whose `killed_by` is the player's slot |
| `obs_lifetime` | Mean seconds the player's observers stood. One still standing at the end is left out |
| `camps_pulled_by_10` | Camps pulled before 10:00: the player's number in the 10:00 minute row. No value in a match shorter than 10 minutes. Lotuses collected (`player_minute.lotuses`) and twin gate trips (`player_minute.twin_gates`) are stored but not a metric |
| `camps_stacked` | Camps stacked in the whole match: the player's replay count (see Camps stacked) in the last whole minute row, so a stack in the final partial minute is missed. No value without a minute row |
| `fight_participation` | Share of the match's teamfights the player took part in |
| `kill_participation` | (kills + assists) / kills of the team, from the scoreboard |
| `deaths_outside_fights` | Deaths that are not one of a teamfight's deaths (see Deaths): a pick-off elsewhere during a fight counts |

Known limit: the lane differences describe the lane, not the player, and a lane of two against one compares two heroes' sums with one hero's.

## From the scoreboards

In `dotanalyst/queries.py`. Nothing here is stored; it is counted on each request.

### Filters: tournament, replays and dates

A team page takes a tournament (the Tournament dropdown, `season` in `App.svelte`), account pages lobby, mode and replays. The Profile and the Player comparison show no Tournament dropdown: they take every game the other filters keep (the API still reads `league_id` on account requests). The panel has no time filter (taken out in December 2026): the Matches count already limits how far back a page looks.

- **Dates:** the API still takes `date_from` and `date_to`, which the Overview's trend and the activity calendar set themselves. They are local days and both count: from 1 Nov to 3 Nov is all of the 1st to the end of the 3rd (`between` in `queries.py`).
- **Replays:** All matches, or Parsed only (`parsed=true`: `replay_state` is `parsed`, in `conditions`). It is one of the shared filters, so it applies before Matches: Parsed only with 100 is the newest 100 parsed matches, not the parsed ones among the newest 100.
- **Tournament** is one of the tracked tournaments (see Tracked tournaments). A match belongs to it when `league_matches` has it under that league id, so on an account page a tournament shows only league games the account itself played.
- A known team without a game in the filters gets an empty page, not "unknown team".
- The season is the team pages' own: the account pages send no `league_id`. It is kept until the page reloads.

### Played with a tracked account

Steam's data does not say who queued together. A match counts as "with tracked players" when another active tracked account was on the same team.

### Adding a profile (Add profile in the header)

`POST /api/accounts` takes the Dota account id (the friend id) or the 64-bit Steam id; a number of at least `STEAM_ID_BASE` (76561197960265728) is a Steam id and has that subtracted. What is left must lie between 0 and the anonymous id (`ANONYMOUS`, 4294967295), both excluded, or the answer is 422. The browser sends the id as text, as a Steam id is too long for a JavaScript number. An account tracked before and removed is tracked again with its stored matches. The account's Steam picture and, when it has no name, its Steam name (`personaname`) are asked for at once (`store_avatars`, up to 100 accounts per call), so the account picker in the profile's heading shows them right away (the picker is the page's own list, not a native dropdown, so that each account has its picture beside its name; the main profile from the settings is first, marked "main", the others follow in the server's order); if Steam does not answer, the poller asks again on its next round. The matches are not fetched at once: the poller reads them on its next round. Add frequent teammates does the same for every player it adds.

The match page's scoreboard shows each player's name after the hero: the account's label, else its Steam name. A tracked player's name links to their profile (`#account/{id}`); any other player with an account gets a + button that adds them as above. The Steam names of a match's players are asked for once, when the match is first opened (`store_names`), and kept in the player names table; a player Steam has no profile for is asked again at every opening. Anonymous players show as Anonymous.

### Frequent teammates (Teammates tab, Add frequent teammates)

`frequent_teammates` in `queries.py`: every player on the account's team in at least 10 (`TEAMMATE_GAMES`) of its newest 500 (`TEAMMATE_MATCHES`) stored matches, whatever the page's filters. Anonymous players are left out. The button tracks those not tracked yet, as Add profile does, and says how many it added.

Known limits: only stored matches count, so an account added a minute ago has none until the poller has read them; a player with a hidden account in some games counts only the games where it was public.

### Solo or party

Whether the player queued alone or with others (`_parties` in `queries.py`, the `party_size` of a match row, 1 for solo), which the Queue filter of the filter panel keeps:

1. **OpenDota's party size** where it is known: above 1 is a party, and the Matches tab shows that size. Its answer is only stored for matches whose replay came through OpenDota (for the replay salt); `store_parties` in `derive.py` copies it onto `match_players.party_size` when the match is derived.
2. **Otherwise a guess**: a party when a teammate with a public account was on the player's team in at least 5 (`PARTY_TOGETHER`) of all stored matches; the size shown is 1 plus those regular teammates, so it is a floor (a party member with a hidden account, or one met fewer than 5 times, is not counted). Checked against the matches with a known party size, 3 to 5 gave 87–100 % right, and 5 called no solo match a party.

Known limits: a party of players with hidden accounts looks solo to the guess; someone met often by chance in solo queue makes those matches look like a party; the count is over every stored match, so a filter on time does not change who counts as a regular teammate.

### Position 1–5 of a player

Every row of an account's match list carries the player's position, 1 (carry) to 5 (hard support), worked out per team on each request (`positions` in `queries.py`).

- **Lane** is the lane from the replay (see Lane of a player), seen from the team's side: the safe lane is bottom for Radiant and top for Dire.
- **Farm** is the scoreboard's last hits at the end of the match; equal last hits go by net worth.
- The safe lane's most farmed player is 1 and its least farmed 5, the mid is 2, the off lane's most farmed 3 and least farmed 4. A player alone in the safe or off lane gets only the first of those (1 or 3).
- Everyone else with a lane (a jungler, a roamer, a third player in a lane) takes the positions still open, the most farmed the lowest.
- A player without a lane (a lane the replay could not tell, every player of a match without a parsed replay) gets no position: the farm order alone guessed wrong too often. Such a match shows no position icon, the Role filter leaves it out, and the profile's role wheel counts it as "No replay".

Checked: the 7 tracked accounts' matches give each account one or two clear main positions; for the parsed ones, supports come out 4 and 5 and cores 1 to 3 (November 2026).

Known limits: most matches have no parsed replay and so no position until the poller parses it. With a replay, a support who lanes alone and a core who jungles take the open places by farm, which can swap 4 and 5 with 1 or 3.

### Tracked tournaments (Tournaments page)

The tracked (subscribed) tournaments are the `leagues` table, league id to name. A new database tracks none. Subscribe on the tournament browser (Home's search, Explore, a tournament page) or by league id on Home; the name is the catalog's, else OpenDota's (`/leagues/{id}`), or "League {id}" when OpenDota has none or does not answer. The league sync reads every tracked tournament, so a new one is read in full on the poller's next round for league games, up to Steam's newest 500 games of a league.

Unsubscribing (the tournament browser, Home's Your tournaments, or Settings, Accounts) deletes its row in `leagues`: its games are no longer read from Steam, and those not yet copied into `matches` are not copied, so no more of its replays are downloaded. Its stored games, their replays and the team pages built from them stay; adding it again reads it in full.

Home is the first tab of the Tournaments page (`#tournaments`; the older `#tournaments/subscribed` and `#tournaments/search` land there too), Explore of your tournaments: see Home below. Its search box searches every league (see Tournament browser): anything typed, or a tier, status or sort other than Last game picked, shows the search results in place of the overview. The Teams tab of the page is the League teams list.

### Tournament browser (Tournaments page: Home's search, Explore, tournament page)

The browser finds any league, pro or amateur, without knowing its id. It works on `league_catalog` (`catalog.py`), a row per league, filled from three sources:

| What | Source | When |
|---|---|---|
| Every league: id, name, tier | OpenDota `/api/leagues` (about 10,400 leagues) | the `catalog` poll step, once a day (`STALE`) |
| Games, first and last game of the pro leagues | one OpenDota explorer query over its pro matches of the last 365 days (`ACTIVITY_DAYS`) | with the list |
| Leagues playing right now, amateur ones too | Steam `GetLiveLeagueGames` | the `live` poll step, every 5 minutes |
| Prize pool, Liquipedia tier, dates, place, page | Liquipedia, one search for `insource:"leagueid=<id>"` with the page's wikitext (`liquipedia.py`) | see below |

OpenDota's tier "excluded" is where most amateur leagues are; OpenDota has no games of them, only their name. The refresh adds and updates rows and never deletes one, so a league seen live that the list lacks keeps its row ("League <id>").

- **Status**: *live* when seen in Steam's live list in the last 15 minutes (`LIVE_MINUTES`); else *finished* once Liquipedia's end date has passed, whatever its last game; else *unknown* when it has no game and Liquipedia's start date is still ahead (not begun, so never among the biggest); else *active* when its last game is at most 30 days old (`ACTIVE_DAYS`), *finished* when older, *unknown* without a date. Liquipedia's end date stands in for the last game when no game date is known.
- **Explore**: see Explore below. Its *Biggest of the last 30 days* are the live and active leagues by Liquipedia tier (1 first, none last), then prize pool, then games, at most 20 (`BIG`). An amateur league gets dates and games only when it is opened or subscribed, so before that it ranks by nothing and comes last.
- **Search** (`/api/catalog`): the name holds the text, any case, `%` and `_` taken literally; tier premium, professional or amateur (amateur, excluded or none); a status; sorted by last game, games, prize pool (unknown last), newest (highest id) or name; ties keep the newest first. 50 a page.
- **Liquipedia**: asked about every league in Explore and every subscribed league by the `catalog` step, then about leagues with a page asked before regions were read, then about the 50 newest premium or professional leagues with no game that were never asked, or missed over a day ago (`NEWCOMERS`, `MISS_RETRY_HOURS`, for Starting soon), at most 30 a round in all (`LOOKUPS`), and about a league whose page is opened; again only after 7 days (`RECHECK_DAYS`) and only while it plays; a miss is kept as well (`lp_checked`). Liquipedia's search lags behind a page's edits, so a new league's lookup can miss a page that already names its id: such a newcomer is asked again once a day until it has a page or a game, and a league without a page that the kept tournament list names by `leagueid` takes the list's page and infobox instead, with no request (`liquipedia.adopt`, every `catalog` step). Requests are 2 seconds apart and send `User-Agent: DotAnalyst/<version> (+https://github.com/mthor01/DotAnalyst)` and gzip, as Liquipedia's terms ask. The infobox gives `liquipediatier`, `prizepoolusd` ("$50,000" or "TBA" read as written, a non-number as none), `sdate`, `edate` (only full YYYY-MM-DD dates), the place from `city`, `country` and `type=Online`, and the region (see Explore). A league can be matched to a page that only mentions its id; a page whose event ended over 30 days before the league's first known game (`MISMATCH_DAYS`; an amateur league's games are known once its page is opened, so else when Steam last saw it live) is another event that used the same league id and is kept as a miss (FACEIT's lobby league once hosted a two-day open qualifier whose page names its id), and a page kept before this rule that breaks it is asked again; the tournament page links the page it used. The page credits Liquipedia (CC BY-SA 3.0).
- **Tournament page** (`#league/<id>`, `league_page.py`): a subscribed league shows its stored games; their series ids come from Steam's history list of the league (stored games have none), up to 5 requests. Any other league gets a preview: OpenDota's games and teams of the league when it has any; else, with a Steam key, Steam's history list (up to 5 pages of 100) and the details of its newest 20 games (`STEAM_DETAILS`) for team names and results. The preview is kept as `data/leagues/<id>.json` and fetched again only after 6 hours (`PREVIEW_HOURS`) and only while the league plays; a finished league's never. Preview games never go into `league_matches`. Opening a page updates the league's games, first and last game in the catalog.
- **Series**: games grouped by series id (a game without one is a series of its own); the first team is the first game's Radiant; the score counts games with a known result, each game's sides told by team id, or by name when the first team has no id (amateur teams often have none); Bo1/Bo3/Bo5 from `series_type` 0/1/2.
- **Team records** count only games with a known result: the older games of an amateur preview, without details, list the teams but give them no record ("–"). OpenDota's teams add rating and logo; a team without one gets the logo noted for its team id in `data/team_logos.json`, from any tournament (one subscribed before, a live game, another page). A page load never asks Steam for a logo: the poller's `leagues` step does (`poll.league_logos`), for the teams of every stored league game, subscribed now or before: each team's newest logo (`radiant_logo`/`dire_logo`), the teams of the newest games first, at most 30 not asked before a round (`LOGOS_PER_ROUND`, a second each, through `steam.team_logo`, every answer kept in `data/logos.json`). It runs after a round that stored new league games, while the last one left some, and else once a day (`LOGO_HOURS`), so a team's new logo shows once a game with it is stored. A team whose logo is not noted yet shows none until then; a logo that does not load is hidden. The team page's logo comes from `team_logos.json` the same way.

### Home (Tournaments page)

Explore of your tournaments, from what is kept only (`GET /api/home`, `explore.home`), so it costs no request either:

- **Live now**: your tournaments' games among the kept live games, as on Explore.
- **Coming up in the next 7 days** (`HOME_DAYS`): the Liquipedia upcoming matches of your tournaments that have a page (their structures are kept, see Explore), both teams named, soonest first, at most 20. A tournament without a Liquipedia page lists none.
- **Recent results**: your tournaments' stored games of the last 7 days as series, by the rules of Explore's Recent results, newest first, at most 20. Steam's game details have no series; the league sync keeps the series id and type of its history list with each new game (`series_id`, `series_type` in `raw_json`). A game stored before that has neither: the same two teams within 6 hours are one series of a length not known, shown once its last game ended over 3 hours ago.
- **Your tournaments**, beside the matches: a row each, live first, then by last game; its button subscribes and unsubscribes.
- **Your teams**, under them: the teams followed with Follow on a team page or in Teams (`FOLLOWED_TEAMS` in .env, team ids in the order followed), each with its name and logo (`team_logos.json`, else its name in its newest stored game), a Live link while one of its games is in the kept live games (any league's), its **next** match (the first upcoming Liquipedia match of the next 7 days it plays, from Explore's tournaments and yours, matched by team id through the logos' names) and its **last** series (the newest finished series of the last 7 days it played, from OpenDota's recent pro games and the stored games, won or lost and the score).

Each is a block that can be hidden in Settings. With no tournament subscribed and no team followed, Home points to its search and to Explore.

When a followed team's game shows up in the `live` step's look at Steam (every 5 minutes, so up to 5 minutes late), the tray icon says so once per game (`poll.tell_followed`: "OG vs Team Liquid is live, game 2"), unless Settings turned it off (`NOTIFY_LIVE`, on by default). The games told of are kept in memory: after a restart a game still running is told of again. A game seen while turned off is not told of when it is turned on. Only the app running in the tray shows them: run from source or with its window only, there is no tray icon.

### Explore (Tournaments page)

Explore never asks anyone while it loads: `GET /api/explore` (`explore.py`) is built from what the poller keeps, the catalog and the kept Liquipedia structures, so it answers at once and costs no request.

What the poller keeps for it:

| What | From | When | Kept in |
|---|---|---|---|
| Live league games | Steam `GetLiveLeagueGames`, the `live` step's own look | every 5 minutes | `data/explore/live.json` |
| Recent results | OpenDota `/api/proMatches`, the last 100 pro games | the `catalog` step, at most every 10 minutes (`RESULTS_SECONDS`); a failed request keeps the old ones | `data/explore/results.json` |
| Team logos | Steam's logo of a live team (at most 10 not asked before a round, `LOGOS_PER_ROUND`), of the teams of stored league games (see Team records), and every tournament page's teams | with the live step, the `leagues` step, and when a tournament page loads (no request) | `data/team_logos.json`, team id to name and logo |
| Upcoming and ongoing tournaments, also those without a Dota league id yet | Liquipedia's sidebar list (`Liquipedia:Tournaments`, its *Upcoming* and *Ongoing*), then the infoboxes of its pages in one request (`liquipedia.fetch_list`): name, tier, prize pool, dates, place, region, `leagueid` once set | the `catalog` step, every 6 hours (`LIST_HOURS`), 2 requests; a failed request keeps the old list; a page without an answer is left out | `data/explore/lp_tournaments.json` |
| Brackets, upcoming matches, winners | Liquipedia's page source (see Liquipedia brackets and groups) for each followed tournament | the `catalog` step, at most 15 a round (`STRUCTURES`), your tournaments first (Home), then Explore's, live first | `data/leagues/<id>.lp.json` |

**Followed tournaments** (whose structure is kept): a Liquipedia page and tier 1 to 3, and either playing (live or active, and Liquipedia's end date not passed), starting within 14 days (`SOON_DAYS`), or ended within 30 days (`FINISHED_DAYS`). Live first, then tier, then prize pool. Your tournaments with a Liquipedia page are kept as well, whatever their tier, for Home. A structure is read when none is kept, when Liquipedia's page changed, or after 6 hours while the tournament plays; never again once it is over: its end date has passed, or its last game is over 30 days old.

**Sections**, each a block that can be hidden in Settings. Live now runs across the page; under it the matches (Upcoming matches, Recent results, rows under a heading per day in the viewer's time) are on the left and the tournaments (Upcoming tournaments, Recently finished) on the right, one under the other on a narrow screen; then the calendar and Biggest. Home is laid out the same way.

- **Live now**: the kept live games when the look is at most 15 minutes old (`LIVE_MINUTES`), by the league's Liquipedia tier, then prize pool, then the longest running game. A team Steam sends no name for shows as Radiant or Dire; a logo comes from `team_logos.json` by team id.
- **Upcoming matches**, the next 24 hours (`UPCOMING_HOURS`): the followed tournaments' upcoming matches (Liquipedia's, see Upcoming there) starting between now and 24 hours ahead with both teams named, soonest first, at most 20 (`SHOWN`). A logo is found by the team's name, any case. Each says its **stage** (a Swiss round as `Group Stage, round 3`, a group's title, a bracket round's name), read with the structure (`lp_structure.structure`), and in a Swiss stage or group each team's **record** so far in it, matches (series) won and lost (`lp_structure.records`): a game Liquipedia names only by its id gets its winner from the league's games we know (`games_of`: stored, and the tournament page's preview), and Liquipedia's aliases of a team count as one by Dota team id (`identify` on those games, and the known team names). A bracket match has no record. Home and the tournament page's Upcoming show the same.
- **Recent results**: the kept pro games as series, newest end first, at most 20. One series is the games of one series id; a game without one joins the same league's same two teams within 6 hours (`SERIES_GAP`), unless it is a Bo1, which stands alone. Best of from the largest `series_type` (0/1/2 to Bo1/3/5); not known when no game has one (Home's games stored before the series was kept), and then the same teams within 6 hours are one series. A series is shown once a team won more than half its Bo, or once its last game ended over 3 hours ago (`DONE_AFTER`), whatever the score; one still being played is left out. A result opens the series window (see Series games).
- **Calendar**: tier 1 to 3 tournaments from 14 days back to 60 days ahead (`CALENDAR_BACK`, `CALENDAR_AHEAD`), a bar from start to end, Liquipedia's listed ones too (below). Start: Liquipedia's start date, else the first game. End: Liquipedia's end date, else the last game once the league is finished; with neither the bar runs to today and fades out (still playing). Bars that do not overlap, 2 days apart at least, share a row.
- **Upcoming tournaments**: any league whose Liquipedia start date is between today and 60 days ahead (`AHEAD_DAYS`), and the *Upcoming* of Liquipedia's list in that time, soonest first. A listed tournament is one of our leagues when its `leagueid` is, else when its page is that league's Liquipedia page; one that is neither is shown from the list alone (no league page and no subscribing until it has a league id; its name links to Liquipedia). Our league's missing dates are taken from the list for the calendar. The list is Liquipedia's own choice of notable tournaments, so a smaller one shows only once it has a league id.
- **Biggest of the last 30 days**: see Tournament browser.
- **Recently finished**: the followed tournaments whose end date has passed, latest end first, with their winner (below). The card says Finished whatever the catalog status says (a league stays active 30 days after its last game).

**Winner**: the team in Liquipedia's prize pool slot of place 1 (`place=1` or `1-…`). Modern pages import their prize pool (`{{TeamPrizePool|import=true}}`) and leave the slots empty, so else the winner of the bracket final: the layout's `root`; else, when a layout has none, the one match that feeds no other (the reset left out); with several roots (a qualifier layout sending several teams on) there is no final and no champion. A played bracket reset is the final instead. With several brackets the latest final counts. A final Liquipedia has not decided is decided from the games we know (stored, the tournament page's preview, the recent results) by its maps' match ids; else the winner is not known.

**Region**: from the infobox's `region=`, else its `country=`, each read as a region or a country, into Europe, CIS, China, SEA, North America, South America, MENA or International; none when neither says. A page asked before regions were read is asked again (before newcomers, at most 30 lookups a round in all), so the region filter fills over a few rounds.

**Filters**: tier (1, 2, 3, lower), the regions present, and online or LAN (Liquipedia's `type=Online`), each section filtered alike; Tier 1 until other filters are picked; kept in the browser (`localStorage`), so they stay for this browser only.

### Tournament rosters (tournament page, Teams)

Liquipedia's participant list when the league has a page (see Liquipedia brackets and groups); else, for a subscribed league, the players seen playing for the team in its stored games (`league_stats.played_rosters`), with their stored Steam name and picture and games played, most games first, anonymous ones left out. A stand-in who played once is listed too.

### Liquipedia brackets and groups (tournament page, Overview and Teams)

For a league with a Liquipedia page, its page source is read (`lp_structure.py`), never Liquipedia's rendered HTML:

- **Bracket**: a `{{Bracket|Bracket/<layout>|…}}` lists its matches as `R1M1`, `R1M2`, … The layout page (`Template:Bracket/<layout>` on Liquipedia's commons wiki) says which slots feed each match (`toupper`, `tolower`), which is the final (`root`) and each round's header code. Slots after a header starting `!l` are the lower bracket until one starting `!u`. A round is named by the page's own `R<r>M<m>header=`, else by its code (`!u1!` Grand Final, `!u2!` Upper Bracket Final, `!u3!` Semifinals, `!u4!` Quarterfinals, `!l2!` Lower Bracket Final, `!l3!` Semifinal, `!l4!` Quarterfinals, `!lx!N`/`!ux!N` Round N), an unknown code as "Round <r>". A slot the page has not filled yet is drawn empty (TBD). The bracket reset shows only once played. Drawn: one column per round, each match at the mean height of the matches of its own section that feed it, and a round's matches in the order of those heights, so no two lines cross (Liquipedia lists a round's slots in its own order, which may not be the tree's); a match fed by none goes in list order below the one above it.
- **A match**: the two `{{TeamOpponent|<name>}}` (empty or TBD is no team), `date=` read with its `{{Abbr/<zone>}}` (a table of about 30 zones; an unknown one is read as UTC; a day without a time is its noon), its Dota match ids (`matchid<k>` belongs to `map<k>`), the maps (`finished=skip` dropped). Winner: the match's own `winner=`, else a team that won more than half of its listed maps. Best of: the match's `bestof=`, else the number of maps listed, skipped ones too (a Bo3 lists three).
- **Match pages**: newer Liquipedia pages leave a bracket or match list slot empty (`|R1M1={{Match}}`, `|M1={{Match}}`) and keep the match on a page of its own, `Match:ID <bracket id> R01-M001` or `Match:ID <list id> 0001`, as `{{MatchPage}}`. Its games are `{{ApiMap|matchid=<id>}}` with no winner (`reversed=true`: the first team was Dire). Those pages are read with the event page, 50 to a request; who won each such game comes from our games of the league (stored, or the preview's), when the page is shown; series scores, winners and group tables are worked out after that. A game we do not have stays without a winner, and its match shows no score.
- **Groups**: each `{{GroupStandings}}` gives its members and is titled by the heading above it (`{{Stage|Playoffs}}` read as Playoffs). Its table is worked out from the match lists (`{{Matchlist}}`) on the same page and on the page its `stages=` names, from matches between two members only, so a playoff meeting does not count. Team names match in any case. Order: series won, series lost, map difference, name. Tiebreakers set by hand on Liquipedia are ignored, and tiebreaker matches between two members count like group matches (known limits).
- **Swiss stages**: each `{{SwissStandings}}` names a match list per round by its id (`round1={{Round|matchgroups=<id>}}`, the `{{Matchlist|id=<id>}}` often on a stage page such as `Group Stage Round 1-3`), and is titled by the heading above it, `Standings` skipped (`lp_structure.swiss_rows`). Per team: matches won and lost, games won and lost and the game win rate (both from decided matches only, so a series under way shows only in its round), and its Buchholz: the match wins of every opponent it has played in a decided match. Each round shows the opponent with the score, green won, red lost, grey not decided (– before a game). Ranked by the page's `tiebreakers=` in order (`matchscore`: most won, fewest lost; `buchholzpoints`; `gamewinrate`; `gamediff`; another name is skipped; with none the first three), then name; teams equal on all of them share a rank. `bg=1-8=up,9-24=down` colours each place's edge, green up and red down. Liquipedia's aliases of one team (`IC x Insanity`, `Inner Circle x Insanity`) are one row when they get the same Dota team id; a page name's disambiguation (`RISE (team)`) is left out of every team's name. Known limits: placements, seeding and hand-set tiebreakers are ignored; without a Dota team id two aliases stay two rows.
- **Upcoming**: matches with both teams named, no map played and a date at most 12 hours past (`STALE`), soonest first, at most 10.
- **Rosters**: `{{TeamParticipants}}`, per team each `{{Person}}` with its role and whether it is a stand-in (`status=sub`).
- **Fetching**: the subpages are listed (`list=allpages`); the event page and its direct subpages, `Statistics` left out (`NOT_STAGES`; `prizepool` is read for the winner), are read in one request (at most 50 pages, `MAX_PAGES`). A subpage with an infobox of its own is another tournament, a qualifier, unless its `leagueid` is this league's. Missing layouts are read in one request from commons and kept forever in `data/leagues/brackets.json`. The result is kept as `data/leagues/<id>.lp.json` with a format version (`VERSION`; one of another version is read again), read again after 6 hours (`STRUCTURE_HOURS`) while the league plays and never once it is finished (for Explore: once Liquipedia's end date has passed); a failed request keeps the old one; another Liquipedia page found for the league starts afresh. So a first look costs 3 requests, 2 seconds apart (one more per 50 match pages), and a refresh 2. Upcoming matches are worked out when the pages are read, so one can stay listed up to 6 hours after it started.
- **Order of the phases** on the Overview: each bracket and group gets `start`, the time of its first dated match, and `played`, whether any of its matches began (a winner, or a map with a winner or a Dota match id) (`lp_structure.phases`, on each page load). A phase has begun when it is `played` or its `start` is past. The begun ones come first, the newest `start` first, so the phase under way is on top and the oldest at the bottom; the ones still to come follow, the soonest first. Without times Liquipedia's order decides, groups before brackets (the page lists them that way). Groups that end up next to each other share one grid, in Liquipedia's order. Known limit: a group stage played after a bracket stage, with no dated matches, is placed as if it came first.
- **Which Dota team**: a Liquipedia name gets the Dota team id of a played map whose match id is among the page's games (`team1side` says which side the first team was), else of the league's team with that name in any case, else none (no logo, no link).

### Tournament calendar (tournament page, Overview)

A month grid, Monday first, of the league's series: each played one (see Series) on the day its first game started, with both teams' logos (initials, or a name of up to 5 letters, without one), the score and the loser's logo dimmed; and Liquipedia's upcoming matches (at most 10, see Upcoming above) at their start time. Days are local. It opens on the month of today while the tournament runs, else the nearest of its first and last month, and the arrows move between those months. A month shows only the weeks from the first with a series to the last. A played series opens the Games tab with it unfolded. Under 700 px wide it is a list of the days with series. Known limit: Liquipedia's matches further ahead than the next 10 are not on it.

### Tournament games (tournament page, Games)

The Series table: every series, newest first, with both teams' logos next to the score. A series unfolds (a click on its row) into its games, first first: the games of its series id, or the one game a series without an id is; each with both teams, the kills and Open match (OpenDota for a league not subscribed). A game of a subscribed league unfolds again into the match's scoreboard and draft (the match page's brief view, as on a team page). Latest games lists the newest 50 games with the same logos.

### Series games (tournament page, a bracket match)

A bracket match with a game played opens a window with its games, in Liquipedia's map order: each game with a Dota match id or a winner (a game Liquipedia gives only a winner for shows that, without draft or link, and asks the server for nothing): each game's winner, length, five picks a side and, on request, the bans; a game opens on the match page (subscribed league) or OpenDota (any other). `GET /api/drafts?ids=…` (at most 7, `MAX_DRAFTS`) gives each game from its stored row, else from OpenDota's match, kept in `data/opendota/` as the poller keeps it (only an answer with a replay salt, so never asked twice) and paced with every other OpenDota call. Picks and bans come from `picks_bans` in draft order; a game without a draft (All Pick) takes its players' heroes, Radiant slots below 128. Which side each team played: by the first team's Dota team id, else by Liquipedia's side of the map, else Radiant. The winner: Liquipedia's (or ours, see Match pages), else the game's own result. A game OpenDota does not have shows "No draft".

### Tournament live series (tournament page, Overview)

While the catalog has the league as live (seen in Steam's live list in the last 15 minutes) and there is a Steam key, each load of its page asks Steam `GetLiveLeagueGames` for the league (one request, not kept): per game the two teams, the series score (`radiant_series_wins`, `dire_series_wins`, 0 when Steam leaves them out), best-of from `series_type`, and the clock and kills when Steam sends a scoreboard. Steam's answer can list other leagues' games; they are left out. A failed request shows no live games.

### Live game (live game page, #live/<match id>)

A live card (Home, Explore, a tournament page) leads to the game's own page. Each card also says **drafting** while Steam's clock stands at 0, shows the **net worth lead** (the sum of each side's `net_worth` in Steam's scoreboard, Radiant minus Dire; a bar from the middle toward the side ahead, full at 20,000) and a **Watch** link: the event's `twitch=` channel from its Liquipedia infobox (any page of the kept structure, the first one found), as `https://www.twitch.tv/<channel>`; no channel, no link.

The page asks `GET /api/live/<match id>` every 15 seconds while it is open; the server asks Steam `GetLiveLeagueGames` for that match at most every 15 seconds (`live.FRESH`) whoever looks, and keeps nothing on disk. It shows:
- the score in kills, the clock (or Drafting), series, towers and barracks standing (the set bits of `tower_state`, out of 11, and `barracks_state`, out of 6), and Steam's stream delay (`stream_delay_s`): Steam's numbers run that far behind the game, like the stream;
- per side each player's hero, name (Steam's list of players by account id and side; else the hero's), level, K/D/A, last hits and denies, GPM and XPM, net worth, items, and the seconds until a dead hero respawns;
- the heroes alive on the minimap, from `position_x`/`position_y` (world units, -16384 to 16384, made map cells by `(p + 16384) / 128`);
- the net worth lead over time: one point per look whose clock moved on, kept in memory while someone looks (a game not looked at for an hour is forgotten), so the chart starts when the page was first opened;
- the draft: Steam lists each side's picks and bans but not their order, so it is shown as bans then picks, not turn by turn.

Once Steam no longer lists the game it is over: the page links to its match page when the league is subscribed, else to OpenDota. A failed look keeps showing the last answer.

### Tournament standings (tournament page)

Every league with games gets a table worked out from its series (`league_stats.standings`): series won and lost, maps won and lost. Order: most series won, fewest series lost, best map difference, then name. A series with no game of known result counts for nobody. Liquipedia's group tables, where it has them, come from its own matches instead (see Liquipedia brackets and groups).

### Tournament hero stats (tournament page, subscribed leagues)

From the drafts (`picks_bans`) of the league's stored games (`league_stats.heroes`): picks, wins (a pick wins when its side won), bans, and *contested* = (picks + bans) / the games that have a draft. A game without a draft (an all-pick lobby) counts for no hero and is not in the denominator. Most contested first, then most picks. An unsubscribed league has no drafts: the page asks to subscribe.

### Tournament player stats (tournament page, subscribed leagues)

Per player of the league's stored games (`league_stats.players`), anonymous ones left out: games, wins, per-game averages of kills, deaths, assists, GPM, XPM, last hits and hero damage (1 decimal), KDA = (kills + assists) / deaths on the totals (deaths at least 1), the team it played the most games for, and its three most played heroes. Names and pictures are the stored Steam names. Most games first.

### Head-to-head (tournament page, subscribed leagues)

`/api/teams/{a}/vs/{b}` (`league_stats.head_to_head`): every stored league game between the two teams, of any subscribed league, not only the one on screen, as one event often has a single meeting. Games won by each, and their series, newest first. Stored games carry no series id, so a series is the games of one league with less than 6 hours (`SERIES_GAP`) between consecutive ones: two series played back to back the same day merge (known limit).

### League teams

Built from the drafts and scoreboards of the league games (`league_matches`).

- **Picks** are the heroes of a side's five players, so a game without a recorded draft still has them. **Bans** come from the draft (`picks_bans`).
- Per hero and team, each game falls into exactly one of four cases: banned against them, banned by them, picked by the enemy team, or **open**. So a hero is open when neither side banned it and the enemy did not pick it. (Until November 2026 a hero the enemy picked counted as open.)
- **Games played** is the number of games the team picked the hero, **win rate** the share of those it won, and **picked when open** is games played divided by games open.
- A team's **name** is the newest one Steam sent that is not empty.
- A team's **logo** is the `radiant_logo` / `dire_logo` of its newest league game where it is not 0, whatever the filters. That number is a Steam UGC id; Steam's `GetUGCFileDetails` turns it into the image's address. Each answer, an address or Steam's 404 for an unknown id, is kept in `data/logos.json` and never asked for again; a failed request is asked again on the next page load. Without a Steam key or an answer the page shows no logo.
- A **player's averages on a hero** are the plain means of kills, deaths, assists, last hits, GPM and XPM over the player's league games for this team on that hero.
- A **player's wards** are those of the player's games for this team whose replay is parsed, and those of the player's matches outside the league that have a parsed replay, within the season filter. Refresh on the team page marks its players (`replays_wanted` on their game list); from then on each round of the usual-games step turns up to 10 of their usual games from the last 90 days that are not stored yet into matches, newest first, from OpenDota's answer (kept in `data/opendota/`, so the replay download asks no second time), and their replays are fetched like any other. A game OpenDota does not know is not asked for again until the poller restarts. Under a marked player's map, the page says how many of their usual games from the last 90 days still wait for a replay (`usual_waiting`); older usual games are never fetched, as Valve drops replays after about 100 days and the queue would never end. Each ward says whether it came from a league game, for the heatmap's "Tournament games / Usual matches" dropdown.
- The **team's wards** (the map on the General tab) are every player's wards from the team's league games whose replay is parsed, without their usual matches; the games the slider's share is taken of are those parsed league games.
- **Tormentor**, **wisdom runes** and **roles in their draft** only count the team's league games whose replay is parsed. They are seen from the team's side, so a lead is the team's net worth minus the enemy's.
  - **Tormentor:** only each game's first Tormentor (the earliest kill) counts. Per game: when it fell, which side took it, how many of the other side's heroes were dead at that moment, and the net worth lead of the side that took it. The General tab splits them into the ones the team took and the ones the enemy took, each with its averages, so "lead" there is the taker's lead.
  - **First blood:** the first hero death of the game that is not a deny (killer on the dead hero's own side). The side that did not lose the hero gets it, so a hero killed by creeps, a tower or neutrals gives first blood to the other side. The percentage is over the parsed games.
  - **Lanes:** each side's net worth and experience summed per physical lane (top, mid, bottom) at 10:00 (`LANE_MINUTE`), with the lanes of *Lanes* above; jungle and roaming heroes count to none. A lane counts in a game only when both sides had a hero in it. The team's safe lane is bottom as Radiant and top as Dire, the off lane the other one. Per lane the page shows how many games counted, how many the team was ahead in net worth (lead above 0), and the average net worth and experience lead.
  - **Wisdom runes:** split into the rune in the team's half and the one in the enemy's. The team **contested** a rune when at least one of its heroes came to it (see *Wisdom runes* above). Heroes and lead are averaged over the contested ones; taken counts every rune the team picked up. **Kills** and **deaths per game** are the enemy's and the team's deaths at the rune, summed over every rune of that half, contested or not, and divided by the parsed games.
  - **Roles in their draft:** the team's picks from `picks_bans` in draft order, 1st to 5th. Each hero is matched to the team's player on it, and the count goes to that player's position in the game (*Position 1–5 of a player*). In Captains Mode a team picks once in the first phase, three times in the second and once in the last (checked on the stored drafts, November 2026). A game without a recorded draft adds nothing.

### Main stack and stand-ins (team page, Overview tab)

- **Main stack:** the five players who played in the most of the team's newest 10 league games (`RECENT` in `queries.py`) shown on the page, so the season filter applies. A tie goes to the player whose latest game for the team is newer. Only players in at least one of those 10 games can be in it, so a team with fewer than five such players shows a smaller stack.
- **Stand-ins:** every other player who played for the team in the filtered games within the last 3 months (`STAND_IN_MONTHS` in `Team.svelte`, counted back from today, not from the team's last game), newest last game first.
- **Historical players:** the other players whose last game for the team in the filtered games is older than that, in the same order. A team that has not played for 3 months has only historical players.
- **Position:** every player of the page, stack, stand-ins and historical players alike, shows the position 1–5 they took most often for the team in the filtered games (`team` in `queries.py`). Per game it is the replay's position where the game is parsed (see Positions), else `positions` (see Position 1–5 of a player) over the team's five, with the lane from OpenDota's `lane_role` where the league answer has one (none of the stored league answers had one in November 2026, so in practice only parsed games count). Equal counts go to the position of the player's newest game; a player with no game of known position shows none.
- Each member's bar fills one step per game of those 10 they played. Per player the page also shows all their games for the team and their three most played heroes.
- **Pictures:** the Steam profile picture (`avatarmedium` of `GetPlayerSummaries`), kept in `player_names.avatar`. The league sync asks for it together with a new player's name, and once for players whose name was stored before pictures were (`avatar` still NULL). `""` means Steam sent no picture or has no profile for the id, and the player is not asked again. Without a picture, a tracked account's own picture is used, else the name's first letter.
- **Links:** a player who is a tracked account opens that account's profile on this site (`#account/<id>` picks the account, then becomes `#profile`). Anyone else opens their OpenDota page in a new tab.
- The Overview's other numbers: the record overall and per side, the first blood share (as on the General tab, over parsed games), and the results of the newest 10 games, oldest to newest.

### A league player's games outside the league

Shown on the team page under each player, as the same role wheel as a profile's (`dotanalyst/opendota.py`).

- **Source:** OpenDota's list of the player's matches (`/players/{id}/matches`), basic numbers only: hero, side, result, K/D/A, mode, lobby and OpenDota's `lane_role`. The replays of these games are never downloaded or parsed; the poller only wants replays of league games and of tracked accounts' matches.
- **Which games:** the newest 100 (`GAMES`) of the 150 asked for (`ASKED`), after leaving out practice and tournament lobbies (lobby type 1 and 2, league games of any league) and any match stored in `league_matches`. A row without an integer match id, start time, hero and slot, or a true/false result, is dropped.
- **Role:** `lane_role` 1 is the safe lane, 2 mid, 3 the off lane, 4 jungle. OpenDota has it only for games it parsed itself; the others count as "lane unknown".
- **When:** by the players step of the poller (see Poll steps below), for every player not asked for yet, those of the newest league games first. OpenDota's calls of every step share one pacer (`pace` in `opendota.py`): one a second, its limit of 60 a minute, whichever thread calls. A player is asked for once and never again, so the list does not grow with the player's later games. A private match history gives an empty list, which still counts as asked. A failed answer stops the round; the player is asked again in the step's next round, 10 seconds later. The Refresh button on a team page first checks for new league games, then asks at once for every player of that team not asked for yet (`refresh_players` in `poll.py`); players already asked for are not asked again.
- The season filter does not apply to these games.

### League games as matches

A league game starts out in `league_matches` only; its match page is built from the answer Steam gave for it. It is copied into `matches` when it is younger than 90 days (the settings' replay age, `max_age_days` in `replay.py`; 30 until 2026-11-20) and its tournament is still tracked (by the leagues step, right after the league sync stores the game, so the poller downloads its replay and computes its stats like any match's; a newly subscribed tournament is read one Steam request a game, up to 500 of them, and its replays start while that backfill goes on instead of after it. The step checks once more after the sync, for games stored before or before the download window grew) or when its replay is asked for (the button on its page, or under "First moves" on a team page). From then on it is a match like any other. No tracked account plays in it, so it joins no account's stats: those only count rows where the account itself played.

### Replay queue (Queue page)

The queue is every match the poller still wants a replay for: `pending`, or `none` and younger than 90 days (`wanted` in `poll.py`, the same condition the poller uses). Each match's next try is now if it was never tried, else 10 seconds (`RETRY_SECONDS`) after its last try, and never earlier than now. The downloads step looks for due matches every 10 seconds too, so a waiting match is tried again about every 20 seconds; for a match without a known salt, each try costs one OpenDota call (the pacer keeps all of them under 60 a minute). The matches due now come first, in the order the downloads step takes them (`due`): profile by profile, the main profile's first, then the other tracked profiles by id (`profile_order` in `steam.py`; nothing records when a profile was added), and last the matches of no tracked profile (league and usual games). A match two profiles share goes with the one that comes first. Within each, never-tried ones come first, then the newest. The rest follow by next try. The downloads step takes them one at a time (`WORKERS`), so one profile's history is through before the next begins; each time one finishes, the next due match takes its place, including one that became due meanwhile, so a new match of the main profile goes ahead of another profile's backlog.

The bar in the header counts this server run only: replays the folder and downloads steps parsed since the server started (`session_parsed`, a running round's included) out of those plus the replays still waiting. So it starts empty at each start instead of near full with a long history, and fills as the backlog goes. It has no text beside it; the count is in its overview on hover and in its label for screen readers.

A replay that is not there yet is put down to one of two causes. "Valve has no file for it" means a salt is known, from the second Steam account or from a cached OpenDota answer. "No salt" means neither source knew the match.

The Whose column names the tracked accounts that played the match (their label and Steam picture), the checked league players it is a usual game of (their stored name, or their id when none is stored), and the tournament it was played in (its tracked name, or "League {id}") (`whose` in `poll.py`).

### Parsing a replay again (match page)

A parsed match's header has "Parse the replay again" (`POST /api/matches/{id}/reparse`, `reparse` in `poll.py`, since December 2026): it downloads the replay once more and reads it with the parser as it is now, for what a newer parser reads (the 16 bans of a ranked game, see Draft). Only then is a stored replay fetched again, one match at a time and only by hand. The stored log is replaced only by a whole new one and the stats are then computed anew; when Valve no longer has the replay (about 100 days) or the new output is incomplete, the match stays as it was. Like Request replay, it leaves a match a poll step is working on alone (`claim`).

### Poll steps (Queue page)

The poller is ten steps, in `STEP_FUNCS` in `poll.py`: new matches of the accounts, new league games, usual games of checked players, replays in the Dota client folder, replay ids (salts) from Valve, replay downloads and parsing, game lists of league players, stats of parsed matches, and for the tournament browser the leagues playing now (`live`, every 5 minutes) and the tournament list with its Liquipedia lookups (`catalog`, every 10 minutes; OpenDota's list itself once a day). A single run of every step (`poll_once`, the `poll` command) leaves out those last two: they only serve the site. Since 2026-11-20 each runs on a thread of its own (`start`, called when the server starts), side by side, none waiting for another: a round does all the work the step finds, then the step looks again 10 seconds (`LOOP_SECONDS`) after that round ended; the two steps that ask Steam for new games wait the settings' interval instead, when it is longer (`wait_after`). While the poller is paused in the settings, every step only waits. So downloads start right after a restart, while the accounts step is still reading Steam, and a match the accounts step stores is picked up by the downloads step within 10 seconds. Before, one poll ran the steps in order every minute.

- **Rules that keep the steps apart.** Each round has its own database session and HTTP client. A match a step downloads, parses or computes is claimed in `WORKING` (`claim` / `release`): another step, or the site's Request replay, leaves a claimed match alone. Each step and the button that does the same work by hand (`refresh`, `refresh_leagues`, `refresh_players`) share a lock, so they never run at once. SQLite lets one writer at a time; a step waits up to 30 seconds for another's write (`timeout` in `db.py`).
- **Rate limits across threads.** OpenDota's calls share one pacer, one a second; Steam's calls share another (`pace` in `steam.py`), one a second. `salts.json` is written to a temporary file and swapped in whole, since the downloads step reads it while the salts step writes it.
- **Accounts:** Steam is asked for the main profile's new matches first, then the other profiles' in the same order as the replays (`profile_order`). Event games (lobby type 12, game mode 19, the limited-time event modes) are left out: their replays are nowhere to be had, so they waited in the queue forever, and each try cost an OpenDota call whose 429 also stopped the round's other downloads. Steam's history gives the lobby type, so they are skipped before their details are asked for, and they count as read when a quick sync decides whether to read the next page. Each sync first deletes the event games stored before this rule (`drop_events`: the match and its players; they never had a replay or stats). The usual games of checked league players leave them out too (`usual_waiting`, from the lobby type OpenDota gives).
- **Downloads:** every due match (see the replay queue above), one at a time (`WORKERS`) on a worker thread that touches no database; the step's own thread records each result. One, not more: Valve's replay servers are Google's CDN in front of storage, and it cuts off a download it passes straight through from storage once it runs past about 45 to 80 s (measured November 2026, at about 0.5 MB/s per download). Parallel downloads share the line, so each runs longer and more of them get cut. The Queue page shows the download under way and the last 10 that ended, each with its speed in compressed MB/s and whether it was cut off (kept in memory only). A download Valve cuts off midway (`RemoteProtocolError`, `ReadError`; about half of them in November 2026) only puts that match back to pending for its retry, and the freed worker takes the next match. Any other server or disk error cancels the downloads not yet started; they wait for the next round. A due match whose complete replay is in the Dota client folder is left to the folder step.
- **Salts:** the second Steam account is asked for at most 10 (`SALTS_PER_POLL`) due matches a round whose salt neither it nor OpenDota gave yet, since Valve allows it about 100 a day. Each match is asked for once a run (`ASKED`, in memory), whatever the answer, so a failing login does not cost a try every 10 seconds; the downloads step asks OpenDota for the rest.
- **Stats:** a match whose stats fail is skipped until the server restarts (`NO_STATS`), so it is not retried every 10 seconds.
- `poll_once` runs the eight steps once, one after another, on the caller's thread; the tests use it.

The Queue page lists the steps with:

- **Activity**: a step with work right now is marked "running", with what it does, since when, and how far it is (`RUNNING`, which each step fills while it works and empties when its round ends). The downloads step names the match under way, and its "x of y" is parsed this round of parsed + under way + still due: one that fails or has no replay yet drops out of y. Otherwise when its last round ended (`CHECKED`, set whether the round had work or not) and when the next one starts, 10 seconds after that.
- **Planned**: a bare count of what the step's next round would do, counted now with the poller's own conditions ("12 replays, 1 waiting for a retry"; "off: no STEAM_API_KEY" or "off: no STEAM_ALT_USER" for a step that cannot run). Salts count the due matches Valve was not asked for yet and that have no salt from Valve or OpenDota.
- **Finished**: what the step's rounds finished since the server started (`FINISHED`: `run_step` adds what each round returns; in memory, so 0 after a restart), plus what the round running now has finished so far. Without that, the downloads step, whose one round takes every due match one by one and so can run for hours, would show 0 until its round ends.

The page no longer says why planned work waits (usual games OpenDota did not know, failed stats, old matches left alone, the next retry); the parser being down shows in the Poller card above, and each match's next try in the replay queue.

Known limits: with nothing to do each step still reads the database every 10 seconds, and the accounts and leagues steps ask Steam (about one call per account and per league, paced to one a second). A match stored by the accounts and leagues steps at the same moment can fail one of them with a duplicate key; it is logged and the next round goes on.

Known limit: the league players' count walks every league game on each refresh of the page (about 0.2 s on 2000 games).

### Background progress (bar in the header, Replay column)

`progress` in `poll.py`, behind `GET /api/progress`, which every page reads every 3 seconds. A replay counts as **waiting** under the same condition as the queue (`wanted`: `pending`, or `none` and younger than 90 days), and as **parsed** when its state is `parsed`. Replays the poller gave up on (`unavailable`, `failed`, or `none` older than 90 days) count in neither, so the bar can reach 100 % while such matches remain. The bar shows parsed out of parsed plus waiting over all matches. It is a small bar with its count, at the right end of the header beside the page's reload button; clicking it opens the Queue page, which has no tab of its own. Hovering it (or keyboard focus) opens an overview that adds:

- one bar per **active** tracked account, counting the matches it played in (through `match_players`);
- one bar per tracked tournament, counting its games that are already in `matches` (through `league_matches`). League games still only in `league_matches` are counted in no bar;
- one line per step with work right now (`RUNNING`): a bar with done / total when the step counts its work (usual games, folder replays, downloads, players, stats), else what it is doing.

`WORKING` holds the match ids a step is downloading, parsing or computing right now (`claim` adds the id, `release` removes it when the job ends, failed or not). The Replay column of the match lists shows a spinner ("Parsing…") for those, "⏳ Waiting" for the other wanted ones, "Parsed", or "–". On the team page a league game not yet in `matches` has no state; it counts as waiting while it is younger than 90 days, since the leagues step copies it in within 10 seconds.

Known limit: a list loaded before a replay finished keeps its old state for that row ("Waiting" again once the spinner stops) until the page is reloaded; only the bar and the spinner follow live.

### Storage (Queue page)

`storage` in `poll.py` adds up the size of every file in the data folder by its top-level part: `raw` is the parser output, `dotanalyst.db` with its `-wal` and `-shm` files the database, `opendota` and `steam` the cached API answers, `tmp` the replays being fetched, `leagues` the tournament previews (`<id>.json`), their Liquipedia brackets and groups (`<id>.lp.json`) and the bracket layouts (`brackets.json`); anything else is Other. Sizes are shown in binary units (1 GB = 2³⁰ bytes), as the file manager counts them. The parts always come in that order with their fixed colour, an empty part included in the table but left out of the donut.

## On the site

Rules that live in the frontend (`frontend/src`), applied to what the API sends.

### Role (Profile)

The lane seen from the player's side: Radiant's safe lane is bottom and Dire's is top, the other side lane is the off lane; mid and jungle are themselves. A match without a parsed replay has no role.

The filter panel right of the page (above it on narrow screens, `App.svelte`) holds every filter, and every tab of the Profile and the Player comparison takes all of them. Role keeps only the matches the account played in one position, or in the cores (1–3) or the supports (4–5) together (see Position 1–5 of a player); Queue keeps solo or party matches (see Solo or party); Hero keeps the matches in which the account played that hero (its own `hero_id`, `conditions` in `queries.py`; whoever else played it does not count); it is an All heroes button over a grid of hero icons, only the heroes the account played in its stored matches whatever the other filters, most played first (`played_heroes` in `queries.py`, sent with `/api/accounts`), and on the Player comparison those of every tracked account (the first account's order, then the heroes only the others played); a search box above it narrows the grid to the heroes whose name contains the text, in any case; the grid scrolls past about five rows so the panel stays on the screen, and a picked hero that the next account never played falls back to All heroes; Matches keeps the 25, 100 or 500 newest, or all; Replays keeps all matches or only those with a parsed replay (see Filters: tournament, replays and dates). The page sends them as `parsed`, `position`, `party` and `last`; the server applies `parsed` with the other shared filters, then `position`, `party` and `last` in that order (`narrowed` in `queries.py`), so the newest 100 are the newest 100 of that role and queue. A team page takes only the tournament (it has no Hero filter). The panel's top line says how many matches the filters select and how many of them have a parsed replay (on a team page: its games); the Player comparison has two accounts and shows no count. On a wide screen the panel starts level with the page under its tabs (measured in `App.svelte`, so it follows the profile's title) and stays in view while scrolling. On the Overview hero table and the Heroes tab the match count draws a bar beside the number, full for the most played hero of the table. A row of the Overview hero table opens the Heroes tab with that hero unfolded. The Heroes tab sums the same matches the Matches tab lists, per hero, in the page (`Heroes.svelte`): games, win rate, average K / D / A, GPM, XPM, LH / DN and duration, the positions played (by how often, from the position each match row carries), and when it was last played (today, yesterday, N days ago, a date past 30 days). Every column but Hero and Roles sorts; a tie goes to the hero with more games, so 3 of 3 won ranks above 1 of 1. The At least 1+ / 5+ / 10+ buttons hide heroes with fewer games. A row unfolds wherever it is clicked, into the hero's most common items (the final six slots of each match, an item counted once per match, the eight most frequent with how many of its games had them) and every match on that hero, newest first, in the Matches tab's table: each of them unfolds into the match too. That list has no day groups, since one hero's matches are too few for them. A row of the Matches tab, and a game on a team page, unfolds into the match wherever it is clicked, except on its links and buttons; the Open match button at its right end opens the match page (the same button, `a.open` in app.css, ends every list of matches: Matches, Heroes, best and worst lanes, a team's games, a tournament's games, the openings map's game list).

The Matches tab (`Matches.svelte`) lists the filtered matches 50 at a time, with a button for 50 more; a new set of matches starts again at 50. A header click sorts by that column (date, K/D/A by (kills + assists) / deaths with at least 1 death, GPM, XPM, last hits, duration), a second click turns the order round. In date order the rows fall under a header per local day (Today, Yesterday, then the date) with that day's wins and losses, counted over all the selected matches of the day, not only the shown ones; the row then shows the time of day. Beside the hero, the position icon (see Position 1–5 of a player); Party shows the party size (see Solo or party), highlighted when a tracked player was on the team. Items are the six slots in one line, empty ones kept, then the neutral item. Parse is the replay's state: parsed, being parsed, queued, failed, expired (Valve no longer has the replay), or not fetched (the match page can still ask for it).

A lane counts as won or lost when `lane_nw_diff` is beyond ±500 net worth, and as even inside that (`EVEN` in `api.ts`).

The role wheel (`RoleWheel.svelte`) gives each position 1–5 (see Position 1–5 of a player) its share of the middle ring, and the matches without a position a grey "No replay" part (clicking it sets no filter); on a team page the middle ring is the lanes instead. The outer ring gives each hero its share of all the matches, once, whatever roles it was played in, most played first, tinted green when at least half were won and red otherwise. A slice gets the hero's icon at radius 78, 15 units across, smaller where the slice's arc at the icon's inner edge is shorter (with 1 unit to spare), and none under 3 units; the grey "+N" label needs an arc of 17 units at radius 78. Heroes whose slice would be narrower than 5 units at the outer edge (radius 97, about 0.8% of the matches; 4 or fewer of 500), so thin that it reads as a gap, merge into one grey slice at the end labelled "+N", whose tooltip lists them; a single such hero keeps its own slice. Clicking a part of the middle ring folds the wheel in 0.7 s (cubic in-out, at once with reduced motion) until that part fills the middle ring: every part's share moves in a straight line from what is drawn now to its share with the new pick, so the old pick folds while the new one unfolds, straight from one part to another, and a pick made mid-way starts from where the wheel is. The outer ring fades out over the first half and back in over the second with only that part's heroes, under the same rule. The number in the centre then counts that part's matches, still with "matches" under it (the role shows in the ring); the "Show all roles" button below the wheel folds it back. The button is always there, only hidden while the whole wheel shows, so the card keeps its height when it comes and goes. On the profile the middle ring and the filter panel's Role are one choice: a click sets the Role filter, and setting Role (one position, Cores or Supports, which zoom over their range together) turns the wheel the same way. The rings there come from the matches without the Role filter (a second request, the same filters minus `position`), so every role stays on the wheel; the centre count and the zoomed outer ring come from the filtered matches. A picked role with no matches in that unfiltered set leaves the middle ring as it is.

The wheel has no legend (on the profile and on team pages): each part of the middle ring carries its role's icon instead (`public/roles`: a sword for pos 1, a bow for pos 2, a shield for pos 3, a hand with a flame for pos 4, a hand with sparkles for pos 5; on team pages the safe, mid and off lane take the pos 1, 2 and 3 icons, the jungle shows two trees and an unknown lane a "?"). An icon is 16 units across, smaller where the part's arc at radius 38 (the icon's inner edge) is shorter, less 2 units of margin, and left out under 6. Each part's and hero's numbers are in its hover title. The wheel is at most 380 px wide.

### Form (Profile)

The Overview cell "Form", right of Activity: the newest 15 of the filtered matches (`FORM` in `Profile.svelte`) as the icons of the heroes played, oldest first, in one row in the middle of the cell's height, each over a disc, a green "W" won and a red "L" lost, and each a link to its match page. The header counts the wins and losses of the matches shown ("6 W 9 L").

### K / D / A (Profile)

The Overview card in the top row: the mean kills, deaths and assists over the filtered matches. The top row shows only the numbers, with no line under them; the lanes card names its rule (even is within ±500 net worth at 10:00) when hovered.

### Activity (Profile)

On the Overview tab: the account's games per day over the last 6 months, one square per day and a column per week from Monday (the first column starts on the Monday of the week 6 months ago). Every filter of the panel counts except Matches and Time: the calendar asks for its own matches (`/api/matches` without `last`, from its first Monday on), so it always shows the whole 6 months, while role, queue, lobby, mode and hero still narrow it. A day with games gets a circle whose area is in proportion to its games (the busiest day 81 % of its cell's width across, at least 30 %) and whose colour is its win rate: yellow (`--series-4`) at 50 %, mixed in OKLab towards red (`--dire`) below it and green (`--radiant`) above it, in proportion to the distance from 50 %: full red at 25 % or less, full green at 75 % or more. Days are the browser's local days. When the filters change, each circle grows, shrinks and changes colour in 0.45 s, a week column 12 ms after the one left of it, so the change sweeps from the oldest week to the newest (at once with reduced motion). The cell sits under the role wheel and is as wide (the Overview's two columns share 9 : 11). The day cells are square and share the cell's whole width (the page's max width keeps them near 20 px), 7 px at least; the circle's size is a share of the cell's width. Where 7 px cells still don't fit, the calendar scrolls and opens at its newest week. Every second weekday is labelled (Mon, Wed, Fri, Sun).

### Ward heatmap (Profile, team players, Player comparison)

`lib/WardHeat.svelte`. A density heatmap of the wards the controls let through: one set of buttons picks both kinds or one (observers yellow, sentries blue), another both sides or one (as Radiant green, as Dire red), both and both at first. A timeline under the map has a toggle per ten minutes the wards were placed in (0–10 … 30–40, and 40+; a ward placed before the horn counts to 0–10), all on at first, any number on at once, and one button that turns them all on, or all off when they all are on. A dropdown keeps wins, losses or both (whether the warding player's side won that game). On a team player's map a further dropdown picks tournament games, usual matches or both. Observers and sentries are two separate pictures, sentries drawn on top: every ward adds a Gaussian hill with σ = 1.5 map cells (wards on one spot run into one hill, wards a few cells apart stay apart) to its kind's grid of half cells. The height h is coloured at √(h / highest h of that kind), observers along a ramp from dark red through orange and yellow to near white, sentries from dark blue through light blue to near white, so a spot warded once stays visible beside one warded thirty times; below h = 0.05 the map shows through, and up to h = 0.3 the colour fades in. The map under it is darkened. Hovering a 2-cell square tells how many observers and sentries were placed in it, and in how many of the chosen games. The profile's map covers the matches the profile shows (the last 25, 100 or 500, 100 at first, of the role picked).

A horizontal slider under the timeline, the "Quantity filter" (its tooltip gives the exact rule), keeps only the 2-cell squares warded in at least its share of the chosen games, from 0 % (every warded spot) to 50 % in steps of 1 %: a square counts each game once, however many wards went into it. The chosen games are the parsed games of the sides the buttons pick and the result the wins/losses dropdown picks (and, on a team player's map, of the tournament/usual dropdown), games without any ward included; the timeline picks wards, not games, so it does not change how many games there are. The profile passes its parsed matches, a team player their parsed games (`parsed` in the team endpoint). Known limit: the squares are a fixed grid, so a spot warded on both sides of a square's edge is split between two squares and can fall below a share that it passes as one.

### Player comparison

`Compare.svelte`. Two accounts side by side, each under its profile picture and name; the name is a dropdown that picks another tracked account. Down the middle run the stats, each account's number on its side: matches, win rate, kills, deaths, assists, gold and experience per minute (means over every match the filters keep), parsed matches, and the means of the Metrics (over each account's parsed matches). Of the two numbers the better is green and the worse red; less is better for deaths and deaths outside teamfights, more for the rest. Two numbers that show the same, a missing one, and the two counts (matches, parsed matches) stay uncoloured. Under them the line of how often the two were on the same team counts every stored match. Then the two accounts' ward heatmaps (see Ward heatmap), each over its parsed matches, the first account's on the left and the second's on the right, with one control panel between them: the side and kind buttons, the result dropdown, the timeline, the quantity filter and the "?" that explains the map. There is no colour legend: the kind buttons carry the colours. The maps show only the picture and their ward counts; the panel and a zoom or pan on either map apply to both. Under 1200 px wide the panel sits above the two maps. Known limit: a stat is better or worse without regard to the role, so a support's lower gold per minute shows red beside a core's.

### First moves (team page)

`lib/Openings.svelte`. For the team's 6 newest games on one side (`GAMES`; a button above the map switches between Radiant and Dire, at first the side of their newest game), the positions of its five heroes from −1:30 to 0:30, read from each game's raw log, drawn as one line per hero. Buttons beside the map switch each game on and off, or all of them on again. A step of more than 8 cells in a second is a teleport and breaks the line. A game without a parsed replay is not drawn.

### Map geometry

`lib/MiniMap.svelte`. The map image covers cells 64 to 191, so a position sits at x − 64 from the left and 191 − y from the top, in cells. Positions outside are drawn on the edge. Checked by laying the hero positions of 30 replays over the image.

Buildings are drawn at fixed places: for each, the centre of the circle melee heroes stand on while hitting it, fitted over 228 replays.

On the overview map of a match, a hero is drawn on its lane at the place laners of its side usually stand (the median over 60 replays, `LANE_SPOTS` in `Match.svelte`), not where it was.

A close-up (a fight, a death) shows the square that holds its places with 8 cells of room around them, at least 48 cells wide.

### Playback

`lib/Playback.svelte`. All ten heroes and the wards standing at that moment are always drawn; there is no side filter. Positions come once a second. Between them a hero moves on a Catmull-Rom curve through its positions; a move of more than 8 cells in a second (teleport, blink, respawn) is shown as a jump.

### Map tab (match page)

The wards map and the deaths map each have buttons that pick both sides or one; the wards map also both kinds or one. The deaths map has a row of the ten heroes' icons, and All: a hero picked shows only that hero's deaths. Above both, one timeline: a button per ten minutes of the game, switched on and off one by one, and All on / All off (no dropdown since December 2026). A ward counts in the ten minutes it was placed, a death in those it happened; before 0:00 counts as 0–10. The buildings are drawn as they stood at the end of the last ten minutes switched on (the whole game when all are on or none). The two pictures stand on one line however many controls each has above it.

### Player details (match page, General)

With a replay, a click on a scoreboard row (or its arrow at the end) unfolds the player's numbers the table has no room for, in three lists:

- Fighting: kill participation (kills and assists of the team's kills, as on the profile), teamfights taken part in of those listed on the Teamfights tab (from 10:00, see Teamfights), deaths in a teamfight of all deaths, stun duration, healing of allies, damage taken from heroes.
- Farming: lane (see Lanes), last hits and denies at 10:00 (or the last minute of a shorter game), camps stacked at the last full minute, tower damage.
- Vision and map: observers and sentries placed, enemy wards destroyed (wards of the other side with the player as `killed_by`), runes picked up.

Stun duration, tower damage and runes are the replay's own counts from each hero's last interval (`stuns`, `tower_damage`, `rune_pickups`). Healing and damage taken are those of `player_minute` (see Healing, Damage taken) over the whole log, not only to the last full minute. All five are stored in `player_totals` (`derive.totals`) since December 2026; an older match shows a dash for them until its stats are recomputed. Known limit: the replay's stun count is the game's own, so what counts as a stun (a root, a hex, a slow) is the game's choice, not ours.

### Builds (match page)

A row per hero. Folded, its summary: the items in the six slots at the end of the match (the player's `items`), ordered by the time each was last bought by that player and shown with it, items never bought (picked up or given) after them, empty slots last, then the neutral item (never bought, so no time); the first 10 skill points, talents not counted, with the hero's level under each (see Skill points); and the talent tree (see Talent tree), or for a match without the hero's talents stored, the talents taken with the level each was taken at. Unfolded, the rest of the build: every item in the order it was bought, the starting items (before 0:00) first, each with its time; and every skill point.

In the list of items bought, consumables, wards and recipes are left out (`UNLISTED` in `Match.svelte`). A part bought after 0:00 that was built into a bigger item within 60 seconds is left out too, so a finished item does not sit on a pile of its parts.

### Draft (match page)

The match's `picks_bans` from Steam's answer, in draft order, so it is there with or without a parsed replay, and missing in modes without a draft (no picks or bans recorded). Only Captains Mode gets a Draft tab; other modes show the pick order on the General tab, under the scoreboard. In Captains Mode it is drawn as the game draws it: Radiant's heroes on the left, Dire's on the right, the turn numbers down the middle, bans smaller and grey. A turn shares its row with the next when the next is the other side's and of the same kind (two bans, or two picks), as the game pairs them. An unfolded game on the team page shows the same draft right of the scoreboard, with "Them" and "Enemy" under the side names; the two boxes are made as tall as the taller one and the draft spreads its rows over that height.

Outside Captains Mode (since December 2026) the General tab shows a row of boxes: the bans, struck through, then one box per pick phase with Radiant's picks left and Dire's right, each with a bar in its side's colour.

- **A pick nobody plays is a ban.** When two players pick the same hero at once, the game bans it; Steam still lists it as one side's pick. (Match 9112578199: Witch Doctor.) In any mode, Captains Mode included, such a pick is drawn as a ban.
- **Bans.** A ranked All Pick game bans 16 heroes as the draft starts, chosen from the players' ban lists and the heroes often banned at their rank, then any hero picked twice. Steam's answer lists only some of them (5 to 8 of the 16 in the stored games). The replay keeps them all in the game rules' `m_vecNewBannedHeroes`, which odota's parser does not read (it reads the older `m_BannedHeroes` slots, which ranked games leave empty): our addition to the parser (`packaging/parser/DotAnalystExtras.java`, which `packaging/build_parser.ps1` builds in beside odota's code) gives each entry once as a `ranked_ban` event, stored in `bans`. The draft then takes the replay's bans in their order in place of Steam's; without them (no parsed replay, or a replay parsed before December 2026) Steam's bans come first, then the double picks, and a ranked game says that only some are listed.
- **Pick phases.** Ranked All Pick picks two heroes a side, then two more, then one; Steam lists the picks in that order (after the bans it lists last). So the first four picks are phase 1, the next four phase 2 and the last two phase 3, when that gives each side two, two and one. That held for all 3,823 stored ranked drafts with ten picks that were played (December 2026); 21 more, older games, do not have ten. A draft that does not fall that way is shown as one box of picks.

### You and the pros (Profile, Heroes)

A hero unfolded on the Heroes tab shows the profile's numbers on it (the games of the filters, as the row) above the same numbers of every player on that hero in the stored league games (`GET /api/pros/heroes`, `queries.pro_heroes`): the games of the tournaments you subscribe to, and of those you stopped following, whose games stay. Games and win rate (a player won when its side did, `player_slot` below 128 being Radiant), and the averages of K/D/A, GPM, XPM, last hits and denies over the games; GPM and XPM at least the pros' are green. Then the pros' most common items: the 8 items most often among the final six slots (`item_0` to `item_5` of Steam's details; an item counts once a game), with the games they were in. The pros' side takes no filter. A hero no stored league game has says so.

### Averages (Profile Overview)

`Profile.svelte`, the bottom of the Overview (`SECTIONS`): the profile's averages over the filtered matches, in three cards: Economy (gold and experience per minute, camps stacked), Laning at 10:00 (last hit, net worth and deny difference to the enemy lane) and Fights (kill participation, teamfights taken part in, deaths outside teamfights). Results, kills / deaths / assists and the ward numbers are left out: the Overview's top row and the Warding tab already show them. There is no separate General tab any more; an old `#profile/general` link opens the Overview. The numbers are worked out in the page from the match rows (`/api/matches`), which carry the replay metrics as fields (`ROW_METRICS` in `queries.py`); a replay stat is the mean over the matches that have it, so only parsed ones count.

- **Formats:** counts with one decimal, gold and experience whole, shares as whole percents; the lane differences are signed and green above 0, red below.
- **Hover:** how many matches the number is over, their median and the best and worst single game (for stats that are neither better high nor low: the most and fewest), and the same stat over the matches before.
- **Rough numbers:** a stat over fewer than 10 matches (`FEW`) is dimmed, says so on hover and gets no trend. This mostly hits metrics added after most replays were parsed, until `recompute` fills them.
- **Trend:** the same number of matches as shown, under the same filters, from before the oldest one shown (`date_to` the day before it, `last` = that count), fetched only while the Overview is open. A ▲/▼ with the difference shows under the number when the two round differently and both sides have at least 10 matches with the stat; green when it got better, red when worse, grey for neutral stats. Known limit: the API filters by whole days, so other matches on the day of the oldest one shown are in neither set.

### Ward numbers (Profile)

The Warding tab is a card with three lists on the left and the ward heatmap beside them, and right of the card a box with the map's controls, drawn like the filter panel (`.filterbox` in app.css shares the panel's headings, button rows and dropdowns): Result, Side, Wards, Time, Quantity filter. The controls are a second `WardHeat` (`only="controls"`, bound to the map as on Player comparison). Under 1250 px wide the box goes under the card, its blocks side by side. Under 900 px the card is one column too: the lists, then the map. Only matches with a parsed replay count.

- **Observers:** placed, uptime, dewarded by the enemy.
- **Sentries:** placed, uptime, dewarded by the enemy.
- **Enemy wards destroyed:** observers, sentries.

The rules:

- **Enemy wards destroyed:** the mean of `obs_destroyed` and `sen_destroyed` (see Metrics) over the parsed matches that have it.
- **Placed:** the account's wards of that kind on the profile's map (`/api/wards`), divided by the parsed filtered matches.
- **Uptime:** per match, the mean time the account's wards of that kind stood, from placing (`time` of `/api/wards`) to `removed`, whether they ran out or were destroyed; then the mean over the matches that have one. A match with few wards weighs as much as one with many. A ward still standing at the end (no `removed`) is left out. For observers this is the same rule as `obs_lifetime` (see Metrics), worked out in the page so that sentries get it too without a new metric.
- **Dewarded by the enemy:** per match, the share of the account's wards of that kind with `killed` set, meaning an enemy hero, a creep or a building destroyed them (see Wards); then the mean over the matches in which it placed one, so it is averaged per match like the other numbers. A ward that ran out or stood to the end is not dewarded.

The heatmap's own ward count is hidden here (`counts={false}`), since the lists show it. The heatmap's explanation (`HOW` in WardHeat.svelte) sits behind the intro's "?"; the controls box has none. On Player comparison it sits behind the "?" under the maps, and the box between the maps is the same `.filterbox`.

Known limit: placed, placed in all and dewarded follow only the filters the map follows, not the map's own buttons. They count both sides, wins and losses, and every minute, whatever the buttons pick.

### Teammates (Profile)

The Teammates tab (`Teammates.svelte`) over the filtered matches. With tracked accounts: one card per other active tracked account that was on the account's team (see Played with a tracked account), with its Steam picture, games, win rate as a bar from the 50% line, and Won − lost (wins minus losses, green above 0, red below). Each card has two buttons: View profile, and Compare, which opens the Player comparison of the account and that mate (`#compare/<account>/<mate>`; without ids in the address the comparison starts with the main profile and the next tracked account). The Add frequent teammates button sits under that table (see Frequent teammates). Heroes on my team and against me: two cards, On my team and Against me, each counting only the games in which that hero was on that side (`matchups` in `queries.py`); the win rate is always the account's own. The At least 1+ / 5+ / 10+ / 30+ buttons (5+ to start) hide heroes with fewer games on that side, so a hero can be in one card and not the other. Each card sorts on its own by games or win rate.

### Laning (Profile)

The Laning tab: the means of the 10:00 metrics (see Metrics) over the profile's matches, with the role and count picker above it; a line at its top says so, with the count of matches that have a 10:00 row. One hero is the filter panel's Hero filter, as on every other tab. Two cards of lists, each row a label on the left and its number on the right; only the line at the top names the time, so no title repeats it. The first card holds three lists of equal width (stacked under 700px): Farm, Fights and Lane result vs game result (below). Farm: last hits, denies and net worth at 10:00 and camps pulled before 10:00 (`camps_pulled_by_10`). Fights: kills and deaths before 10:00 and your own hero damage dealt (`damage_at_10`) and taken (`damage_taken_at_10`). The second card puts Your lane vs the enemy lane beside the lane strip: `lane_nw_diff`, `lane_cs_diff` and `lane_dn_diff` (green above 0, red below), your lane's hero damage (`lane_damage_at_10`) and the enemy lane's (`enemy_lane_damage_at_10`). The strip, Net worth lead per match: one column per match shown, oldest on the left, with a bar for `lane_nw_diff` (up when ahead, scaled to the biggest lead, at least 1000) and a dot for the result. Then the best and worst lanes, ranked by `lane_nw_diff`, with `lane_nw_diff` and `lane_cs_diff` in their lead columns. Each mean covers only the matches that have that metric, so a lane stat leaves out jungle games while the farm stats keep them; the count in that top line is of the matches with a 10:00 row.

Best lanes, then worst lanes: single matches, not averages. The matches shown that have the chosen net worth lead are ranked by it; best lanes are the 5 highest, worst lanes the 5 lowest, worst first. With fewer than 10 such matches best lanes take the top half (rounded up) and worst lanes the rest, so no match is in both. Each row gives the date, Your heroes (yours, then `lane_allies`: your team's other heroes in your lane), Enemy heroes (`lane_enemies`: the other team's heroes in it), the result, both leads, `deaths_by_10` and the Open match button. Both hero columns always show the whole lane as portraits; a match without lanes (no replay, or you were outside top, mid and bot) shows only your hero. Both tables share fixed column widths, so their columns line up; a row unfolds into the match (as on the Matches tab) wherever it is clicked, except on Open match, which opens the match page.

### Lane result vs game result (Laning)

How often the game was won after a won, an even and a lost lane: the matches shown that have `lane_nw_diff` fall into won (above +500 at 10:00), even (within ±500) and lost (below −500), the same `EVEN` rule as everywhere, and the list gives a row per kind (Won lane, Even lane, Lost lane): the share of them won as a win-rate bar from the 50% line, then the count ("17 / 41"); a kind with no matches shows a dash. Matches without a lane lead (no replay, jungle, no 10:00 row) are left out.

### Lead charts

A team's lead is Radiant's sum minus Dire's, per minute. The laning table and lane charts use minute 10, or the last minute of a shorter game. The match page's Laning tab names no experience number (December 2026): its lane line gives the net worth lead, its table last hits, denies, net worth, camps and lotuses; the lane charts still draw the experience line. Every lead chart (match page: General on a team page, Graphs, Laning) draws net worth (gold line) and experience (blue line) on one scale, each named at its end, with no fill (since December 2026): above zero Radiant is ahead, as the line under the chart says. One scale works because both leads run to the same tens of thousands.

## Settings (Settings page)

The settings are lines in `.env` beside the Steam key (`settings.py`, written by `save_env`): in the repo's folder from source, in the data folder when installed. The server, the poller and the desktop app read them each time they need them, so a change counts at once, without a restart. A value edited by hand into something a setting does not take counts as its default. `POST /api/settings` checks every value it gets before it keeps any.

| Setting | In `.env` | Default | What it changes |
|---|---|---|---|
| Automatic updates | `AUTO_UPDATE` | on | see Updates |
| Tell when a followed team plays | `NOTIFY_LIVE` | on | a tray message when a followed team's game goes live, see Home (Tournaments page) |
| Download speed cap | `DOWNLOAD_LIMIT_KBPS` | 0, no cap | KB per second over all replay downloads together |
| Pause fetching | `POLL_PAUSED` | off | every poll step only waits; Check for new games still works |
| Look for new games every | `CHECK_SECONDS` | 10 s | the accounts and leagues steps, 10 s to a day |
| Download replays younger than | `REPLAY_MAX_AGE_DAYS` | 90 days | 1 to 100: Valve keeps replays about 100 days |
| Main profile | `MAIN_ACCOUNT` | none | the account the site opens with, first in the comparison |
| Second Steam account | `STEAM_ALT_USER`, `STEAM_ALT_PASSWORD` | none | see Replay ids from Valve; the password is never sent back to the page; only a run from source offers it, since the installed program has neither the script nor Node.js |
| Dota replay folder | `DOTA_REPLAY_DIR` | Steam's folder | absent: Steam's own folder, empty: none, else that folder |
| Hidden parts | `HIDDEN` | none | see Design |

**Download speed cap**: every chunk of every download takes its turn on one schedule (`Throttle` in `replay.py`): a chunk of n bytes moves the schedule n / cap seconds on, from now or from where it was if that is later, and its download waits until then before it reads on. So four downloads together keep under the cap, and a cap that was idle saves up no allowance for a burst later. The reader waiting is what slows Valve's server too, through TCP. The cap is read at every chunk, so a change counts during a download.

**Start with Windows** (installed program only) writes or removes the same `Run` value the setup writes.

**Removing a tracked account** sets it inactive, like `remove-account`: no new matches are fetched for it and it leaves the account picker, but its matches and replays stay, and Add profile brings it back with them. If it was the main profile, there is none after.

**Removing old parser output** deletes `data/raw/<match id>.jsonl.gz` of every match that started more than the chosen number of days ago. The match keeps its replay state (`parsed`), so its replay is never downloaded again, and its stats stay. What needs the file stops working for that match: the match page's replay map (Playback), and recomputing, which skips it and keeps its old rows (`derive_match` reads the log before it deletes anything).

**Recompute stats** runs `recompute` (the `recompute` command) on a thread of the server; the page shows how many of the parsed matches are done. Only one runs at a time. The poller goes on meanwhile.

**Storage** is the Queue page's (`storage`).

**Restart server** (General) shows only for a server run with uvicorn from a shell (`uv run uvicorn dotanalyst.api:app`): uvicorn's Ctrl+C handler is then a method of its server (`restart.running_server`); the desktop app runs uvicorn on a thread, which handles no signal, so it has no such button. `POST /api/restart` sets the server's `should_exit` (the graceful stop of Ctrl+C, so the poller and a parser it started stop too) and registers, for when the process ends, its own command line again (`sys.executable` and `sys.orig_argv` without its first entry: uvicorn's launcher gives `sys.argv[0]` without its .exe), run in the same console and waited for: the terminal keeps the new server, its output and Ctrl+C. It gets the environment from before `.env` was read, so a changed `.env` counts. `GET /api/settings` sends `server_pid`, the process id (null when it cannot restart); the page reloads once another process answers, and gives up after 2 minutes. Known limit: each restart leaves the old process waiting under the new one until that ends.

**Main profile**: at start the site opens the main profile, else the one picked last in this browser, else the first tracked one. The DotAnalyst logo always leads to the main profile's Overview (`#profile`), whichever account was shown; without a main profile it keeps the account shown. The player comparison starts with the main profile on the left (else the first tracked one) and the next tracked one on the right.

### First start and tour

**Setup** (`lib/Setup.svelte`): the page covers itself with a setup form when, on load, the server has no Steam Web API key (`steam_key` of `GET /api/settings` is false); the installer asks for neither key nor account, only the data and Dota replay folders. It asks for the key (32 hex digits, `POST /api/settings/steam-key`) and the main profile (a friend id or Steam id, `POST /api/accounts`, then `main_account`), both required: without a key nothing new is fetched, and the tour runs on the profile. A run from source (`start_with_windows` is null) also offers the second Steam account, optional; the installed app cannot run its script (it needs Node.js). Saved, it asks Steam for the profile's matches at once (`POST /api/refresh`, not at the poller's next round) and waits for the replays of its newest 25 (`GET /api/matches?account_id=&last=25` every 3 s): a bar counts those ready, as the replay column does (`replaySign`): parsed, failed, gone from Valve, or older than `max_age_days`, which the poller no longer fetches. The goal is 25, or fewer once the history is stored and shorter. With all of them ready (0.8 s later, so the full bar shows) it opens the profile and starts the tour; a link opens it at once without waiting, and a profile Steam gives no matches for (a private match history) says so with a button to open it anyway. The poller takes the main profile's replays first (see Replay queue), so the wait is about half a minute to a minute per replay. Known limit: the key's format is checked before saving, and whether Steam takes it only by the refresh; a refusal (mostly a mistyped key) goes back to the form with Steam's error, and sending it again is safe (adding a tracked profile again changes nothing).

**Tour** (`lib/Tour.svelte`): 17 steps, each opening its page and pointing at its parts, which are cut out of the dimmed page (one hole each in an SVG mask) and ringed. Their texts stay short and plain, without colons or semicolons. In order: the whole Overview, and that the filters decide which matches count; the filters with the profile's tab bar, as they work on every tab; click Matches (then the whole tab is lit); click the newest match to unfold it (then the row and its scoreboard are lit as one box); Open match, shown on its own and not followed; click Teammates (then the whole tab: how you do with your usual teammates, and which heroes you do well with or against); click Add frequent teammates; Add profile, with the profile switcher beside it; click Player comparison in the top bar (then the whole page, and that the main profile's data comes first, so it may need a wait); that stats wait for each replay, which takes a while for a new player, after which each new game shows up soon after it is played, and that replays older than the `max_age_days` setting are not downloaded; hover over the progress bar (its overview then stays open; a click on it would open the Queue page, skipped); click ↻, as pages only show new data after a tab change or a reload; click Tournaments in the top bar (then the whole Home tab, empty for a new user); click Explore (then the whole tab); subscribing (the first Subscribe button of a tournament not subscribed yet); click Home again (then the whole tab, now with the subscribed tournaments); and the end, at the Settings button, which starts it again. Ten steps ask the user to do something, and their Next waits until it is done, then their text says what happened and the step may light other parts instead (`thenAt`, one box around all of them). While a step waits, the mouse reaches its part through a hole cut in the click blocker (a clip-path); once done the blocker is whole again. Clicks on a step's skip parts are stopped before they reach the page (the links in the match row, so Open match is not followed). When the part is not there (a fresh profile has no matches and no tabs yet, a part hidden in Design), Next does not wait. A step's part is the first of its selectors found with a size, followed every frame as the page loads or scrolls; with none the card is centred. The card goes below the parts, else above, left, right, else at the window's bottom. Other clicks outside the card are caught; Esc ends the tour, the arrow keys step (right only once a step's action is done). It runs only after the setup, and from Settings > General > Start the tour.

**Example player** (`example_player` in `queries.py`, `GET /api/accounts/{id}/example`): as the tour starts it asks for the untracked player in the most of the main profile's stored matches, on either team (anonymous players and tracked profiles left out; a tie goes to the lower id). While the tour runs and the main profile is the only tracked one (Add frequent teammates found nobody), the comparison lists that player as "Example player" and shows it beside the main profile; the tour does not mention it. With another profile tracked, the comparison shows that one as usual. Nothing is tracked or fetched for the example: its numbers come from the matches already stored, those it played with or against the main profile. Ending the tour drops it, and a comparison showing it is built anew with its usual pair. Tracking it for the tour and removing it afterwards would have fetched its whole recent history and left its replays waiting in the queue, as untracking keeps a profile's stored matches.

### Design

The Design tab hides parts of the site: a page, a tab, a block on a tab, or a filter of the filter panel. Each part has a dotted id (`profile.laning.versus`, `team.general.blood`, `filters.role`; the list is `DESIGN` in `settings.svelte.ts`), and `HIDDEN` holds the hidden ids joined by commas. The elements of a part carry `data-block="<id>"`, and the app adds a style rule that hides `[data-block="<id>"]` and every `[data-block^="<id>."]`, so hiding a tab hides all its blocks. Where a part has no element of its own (the team page's blocks), a `display: contents` wrapper carries the mark without changing the layout.

- A hidden tab gives way to the first shown tab of its page (`shownTab`); the match page leaves hidden tabs out of its tab bar. A hidden page leaves the top bar, and the site opens the first page still shown.
- The team, match and tournament pages are opened from links, so they cannot be hidden as a whole, only their tabs and blocks. The Tournaments tabs keep their ids: `tournaments.list` is the Subscribed tab. The tournament page has four tabs, `#league/<id>[/teams|stats|games]`: Overview (`league.overview`: live, upcoming, bracket, groups), Teams (`league.teams`), Stats (`league.stats`: heroes, players, h2h), Games (`league.games`: series, latest); the facts stay above them (`league.header`). Since 2026-11-26 the series and latest-games tables are `league.games.series` and `league.games.latest`: a hide set on the old `league.series` or `league.games` block no longer applies to them. A match unfolded on another page (Laning's best lanes, a team's games) hides the same blocks as the match page.
- A hidden filter counts as its default: the pages are no longer narrowed by it (Matches counts as 100, the others as all).
- Hiding is only display: what a hidden part needs is still fetched and computed.

## The installed program

What the setup asks and what the installed program does with the answers. `packaging/dotanalyst.iss` writes them under `HKCU\Software\DotAnalyst`; `dotanalyst/app.py` reads them at every start (`installed_settings`).

### Data folder

The program keeps its database (`data\`), `.env`, log and downloaded updates (`update\`) in one folder: `DataDir` from the registry, else `%LOCALAPPDATA%\DotAnalyst` (`home` in `app.py`). The setup asks for it only on a first install: when `DataDir` is not recorded and the default folder already has a `data\` folder (a 0.1.0 install, which recorded nothing), it skips the page and the program keeps using the default folder. Moving the folder later is not offered; the data stays where it was first put. Uninstalling removes the registry key, `DataDir` with it: a reinstall after keeping the data of a folder other than the default proposes the default again, and finds the old data only if the user picks that folder again.

### Replays from the Dota client folder

The folder step reads replays the Dota client already downloaded, so they cost no download (`replay_dir` in `poll.py`):

- `DOTA_REPLAY_DIR` set to a folder: that folder.
- set but empty: off; the step reads no folder.
- not set: Steam's default, `C:\Program Files (x86)\Steam\steamapps\common\dota 2 beta\game\dota\replays` (`REPLAY_DIR`).

The installed program sets `DOTA_REPLAY_DIR` from the registry's `ReplayDir` when the setup recorded one (an empty value means "don't use my replays"); a `DOTA_REPLAY_DIR` in `.env` wins over it. Picking Steam's own folder on the Settings page takes the line out of `.env` and the setup's `ReplayDir` with it: else that answer would fill the gap again at the next start. The setup proposes a folder it finds: Steam's own library (`SteamPath` under `HKCU\Software\Valve\Steam`), else each library listed in `steamapps\libraryfolders.vdf`, the first holding `steamapps\common\dota 2 beta\game\dota\replays`. When none has one, the box starts unticked and the folder field shows Steam's default folder (`Program Files (x86)\Steam\...`): Inno Setup refuses to leave the page over an empty folder field, even an unused one, which stopped every install on a PC without Dota (the CI's among them) until December 2026. Paths are as Steam records them, so they can be in lower case. A silent install (the program's own updates) writes nothing, so the earlier answers stay.

### Start with Windows, tray

The task "Start DotAnalyst with Windows" is ticked by default on a first install, as is "Create a desktop shortcut"; a reinstall offers the choices made last time. It writes the Run value `DotAnalyst` = `"<program>\DotAnalyst.exe" --tray`; unticking it on a reinstall removes the value. A silent reinstall (the in-app update) leaves the value as it is, so a choice made on the Settings page since stays. Started with `--tray`, the program shows only its tray icon. When the Run value exists, closing the window hides it to the tray (a balloon says so, the first time each run) instead of quitting; left-click or "Open DotAnalyst" shows it, Quit ends the program. Without the Run value, closing the window quits as before.

### Taskbar icon

The program sets its own taskbar id, `DotAnalyst.DotAnalyst` (`SetCurrentProcessExplicitAppUserModelID` in `app.py`, before the window), and the setup gives the Start menu and desktop shortcuts the same id (`AppUserModelID` in `dotanalyst.iss`), so a pinned shortcut and the running window are one button; from source, without the id, the window fell under `python.exe` and showed Python's icon.

Explorer keeps the icons it has drawn in memory, keyed by file path, and does not notice when an update replaces the exe at the same path: after updating from 0.1.0 the taskbar kept showing 0.1.0's PyInstaller icon although the exe, the Start menu shortcut and the window all carried the logo (the Start menu is a separate process and was right). The setup therefore ends with Explorer's "icons changed" notice (`ChangesAssociations=yes` in `dotanalyst.iss`, which sends `SHCNE_ASSOCCHANGED`), and new taskbar buttons get the logo. A button that already exists keeps its icon until the window is closed and opened again.

### One instance

At start the installed program asks `POST http://127.0.0.1:8765/api/desktop/show`. If a DotAnalyst answers, that one shows its window and the new start exits, so two pollers never share one database. Anything else on that port, or no answer within 2 seconds, counts as not running.

### Updates

Unless automatic updates are off in the settings (`AUTO_UPDATE=0`, read before each look, so turning them off in the tray skips the next one): at every start, and every 6 hours while it runs (window or tray), the program asks GitHub for the latest release. Every build is published as a pre-release first, which GitHub never gives as the latest: it reaches users only once it was tried and promoted (`.github/workflows/release.yml`). When the latest release is newer than the installed version, it downloads the setup to `update\` and checks it against the release's `.sha256`; a setup kept there from an earlier start that matches is used without downloading it again, and once its version is installed it is deleted. Settings → About's "Check for updates" only shows the newest release; it downloads nothing.

The setup runs silently when the window is closed. In the tray that happens as soon as the window is hidden, or right away if it already is; the setup gets `/TRAY` and starts the program in the tray again afterwards. Not while Windows ends the session (shut down, restart, sign out: `SM_SHUTTINGDOWN`), which closes the window like a user and could cut the setup off: the next start installs it. The setup writes its log to `update\setup.log`.

An update never leaves a program that does not start (0.2.2 could: issue #1). Each version's files are in a folder of their own (`_internal-<version>`, PyInstaller's `contents_directory`). The setup writes the new folder in full, then the exe (Inno Setup writes every file under a temporary name and renames it once whole), and only then deletes the folders of older versions, the plain `_internal` of 0.2.3 and before among them. Cut off at any moment, it leaves the old exe with its whole folder or the new exe with its whole folder (checked by killing the setup at 21 moments of an install). The setup also waits, up to 30 seconds, until the quitting program has fully ended: the program holds the mutex `DotAnalystRunning` while it runs, and Windows lets go of it only when the process is gone. As the program closes, a replay download under way stops (it would keep the process alive until Valve ends the transfer, up to about 80 seconds); that match is fetched again at the next start. A program still running after that is left as it is, and the setup ends without changing anything; the next close tries again. Run by hand, the setup asks to close a running DotAnalyst instead (`CloseApplications`). A folder still in use when it is to go stays until the next update or the uninstall, as do the temporary files of a cut-off setup.

The window keeps its storage between starts (pywebview without private mode, in `%APPDATA%\pywebview`), its HTTP cache included. Up to 0.2.3 the site was served without a `Cache-Control` header, so after an update the window could reuse the old `index.html` for hours and load the old version's scripts from that cache: the update was installed and served, but not shown. Now the page (every file outside `assets/`) is sent with `Cache-Control: no-cache`, so it is checked again on each load (a 304 while unchanged); the files in `assets/` carry a hash of their content in the name and may stay cached. And the program deletes the window's HTTP cache (`EBWebView\Default\Cache`) at each start, which also gets rid of a page kept by an older version; local storage (the picked account) is elsewhere and stays.

### Uninstall

The uninstaller ends a running DotAnalyst and its parser, and removes the program, the Run value and the registry key. It then asks whether to delete the data in the data folder: on Yes it deletes only `data\`, `update\`, `.env` and `dotanalyst.log`, and the folder itself only when nothing else is left in it. The default answer is No, and a silent uninstall never deletes. Dota's own replay folder is never touched.
