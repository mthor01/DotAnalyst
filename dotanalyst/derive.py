"""Stats computed from a match's raw replay log. Everything here can be thrown away and rebuilt with `recompute`."""
import gzip
import json
import re
from collections import Counter
from collections.abc import Callable
from itertools import product
from math import hypot
from pathlib import Path

from sqlalchemy import delete, insert, inspect, select, update
from sqlalchemy.orm import Session

from . import queries
from .db import (
    DATA, TABLES, AbilityUpgrade, Ban, Building, Death, Talent, Derived, Lane, Match, MatchPlayer, Metric, PlayerMinute, PlayerTotal, Purchase,
    Recipe, Teamfight, TeamfightPlayer, Tormentor, Ward, WisdomRune,
)  # fmt: skip
from .metrics import METRICS

USED = {
    "interval", "player_slot", "death_tick", "obs", "sen", "obs_left", "sen_left",
    "DOTA_COMBATLOG_DEATH", "DOTA_COMBATLOG_DAMAGE", "DOTA_COMBATLOG_HEAL", "DOTA_COMBATLOG_PURCHASE",
    "DOTA_ABILITY_LEVEL", "CHAT_MESSAGE_RUNE_PICKUP", "CHAT_MESSAGE_MINIBOSS_KILL",
    "ranked_ban", "creep",  # our parser's own events, see packaging/parser/DotAnalystExtras.java
}  # fmt: skip
# the two lotus pools, in map cells: where heroes stood at the moment three lotuses became a great one (240 replays)
LOTUS_POOLS = ((70.3, 161.3), (186.0, 93.5))
LOTUS_REACH = 3  # cells: the game's 350 units, and a little more because positions come once a second
LOTUS_EVERY, LOTUS_MOST = 180, 6  # a pool grows one lotus every three minutes and holds six
LOTUS_GREAT, LOTUS_GREATER = 2100, 3600  # from 35:00 it grows great lotuses (worth three), from 60:00 greater (six)
TREADS_STAT = {"belt_of_strength", "boots_of_elves", "robe"}
ATTRIBUTES = "special_bonus_attributes"  # named like a talent, but a skill point
PULL_GAP = 25  # seconds without a kill between lane creeps and neutral creeps (or a stop beside them) that end a pull
PULL_LEAD = 30  # how long before the first such kill (or stop) the puller drew the camp
PULL_STILL = 0.5  # cells: a lane creep that moved no more in a second has stopped, to attack
PULL_REACH = 5  # cells: a ranged lane creep's attack range (500 units), and a little more
PULL_NEAR = 15  # cells: how near where the wave stopped the puller hit the camp
GATE_CHANNEL = 4  # seconds a twin gate's channel takes; one that ends sooner was cancelled
GATE_MODIFIER = "modifier_twin_gate_warp_channel"
FIGHT_GAP = 15  # seconds without a death that end a fight; also how long before the first death it starts
FIGHT_DEATHS = 3
FIGHT_REACH = 127 / 3  # cells: a third of the map; deaths further apart are separate pick-offs, not one fight
LANING_END = 600
LANE_SPLIT = {"top": 2, "mid": 1, "bot": 2}  # every team is put in lanes like this: no trilanes, no junglers
WISDOM_RUNE = 8  # the rune kind in a pick-up message
# the two wisdom runes, in map cells: where heroes stood picking them up (388 pick-ups in 40 replays). Each side's
# rune is the one in its half of the map
WISDOM_SPOTS = {"radiant": (65.9, 134.6), "dire": (191.3, 118.8)}
WISDOM_EVERY = 420  # both appear at 7:00 and every seven minutes after
WISDOM_REACH = 10  # cells around a rune within which a hero counts as being there for it
WISDOM_BEFORE, WISDOM_WAIT = 20, 30  # seconds before it appears, and after when nobody takes it, that count
# towers, barracks and the Ancient; the filler buildings in the bases are left out
BUILDING = re.compile(r"npc_dota_(good|bad)guys_(tower\d\w*|(melee|range)_rax_\w+|fort)")


def read_log(path: Path) -> list[dict]:
    with gzip.open(path, "rt", encoding="utf-8") as lines:
        # of the many buff events only the twin gate channel is needed
        return [e for e in map(json.loads, lines) if e["type"] in USED or e.get("inflictor") == GATE_MODIFIER]


def positions(path: Path, start: int, end: int) -> list[dict]:
    """Where each hero was at every second from `start` to `end`. Not a derived table: ten rows a second for every
    match is too much to store for a view that is rarely opened, so this reads the raw log when asked."""
    player_slot, found = {}, []
    with gzip.open(path, "rt", encoding="utf-8") as lines:
        for line in lines:
            if '"interval"' not in line and '"player_slot"' not in line:
                continue  # parsing only these lines is what keeps this fast
            e = json.loads(line)
            if e["type"] == "player_slot":
                player_slot[int(e["key"])] = e["value"]
            elif e["type"] == "interval" and start <= e["time"] <= end and e.get("x") is not None:
                found.append(e)
    return [
        {"time": e["time"], "player_slot": player_slot[e["slot"]], "x": e["x"], "y": e["y"], "alive": e.get("life_state") == 0}
        for e in found
        if e["slot"] in player_slot
    ]  # fmt: skip


class Log:
    """The events of one match plus the lookups every derivation needs. `slot` is the replay's 0-9 player index."""

    def __init__(self, events: list[dict]):
        self.events = events
        self.player_slot: dict[int, int] = {}  # slot -> player_slot (0-4 Radiant, 128-132 Dire)
        self.hero_slot: dict[str, int] = {}  # combat log name -> slot
        self.at: dict[tuple[int, int], dict] = {}  # (time, slot) -> that second's interval
        self.end = 0
        for e in events:
            if e["type"] == "player_slot":
                self.player_slot[int(e["key"])] = e["value"]
            elif e["type"] == "interval":
                self.at[e["time"], e["slot"]] = e
                self.end = max(self.end, e["time"])
                if e.get("hero_id") and e.get("unit"):
                    # CDOTA_Unit_Hero_ShadowDemon is npc_dota_hero_shadowdemon or npc_dota_hero_shadow_demon
                    # in the combat log, depending on the hero; register both spellings
                    name = e["unit"].removeprefix("CDOTA_Unit_Hero_")
                    self.hero_slot["npc_dota_hero_" + name.lower()] = e["slot"]
                    self.hero_slot["npc_dota_hero" + "".join("_" + c.lower() if c.isupper() else c for c in name)] = (
                        e["slot"]
                    )

    def radiant(self, slot: int) -> bool:
        return self.player_slot[slot] < 128

    def lead(self, time: int) -> int:
        """Radiant's net worth minus Dire's at that second."""
        return sum(
            e["networth"] * (1 if self.radiant(slot) else -1)
            for slot in self.player_slot
            if (e := self.at.get((time, slot))) and e.get("networth") is not None
        )

    def near(self, time: int, slot: int, x: float, y: float, reach: float) -> bool:
        """Whether the hero was alive within `reach` cells of (x, y) at that second."""
        e = self.at.get((time, slot), {})
        return e.get("x") is not None and e.get("life_state") == 0 and hypot(e["x"] - x, e["y"] - y) <= reach

    def hero_hits(self):
        """(time, attacker slot, victim slot, damage) for each hit by a hero on an enemy hero."""
        for e in self.events:
            if e["type"] == "DOTA_COMBATLOG_DAMAGE" and e.get("targethero") and not e.get("targetillusion"):
                attacker, victim = self.hero_slot.get(e.get("sourcename")), self.hero_slot.get(e.get("targetname"))
                if attacker is not None and victim is not None and self.radiant(attacker) != self.radiant(victim):
                    yield e["time"], attacker, victim, e["value"]

    def hero_heals(self):
        """(time, healer slot, healed slot, amount) for each heal by a hero on another hero of its team. What a hero heals itself
        (regeneration, lifesteal) is left out: it says how the hero lasted, not what it did for the team."""
        for e in self.events:
            if e["type"] == "DOTA_COMBATLOG_HEAL" and e.get("targethero") and not e.get("targetillusion"):
                healer, healed = self.hero_slot.get(e.get("sourcename")), self.hero_slot.get(e.get("targetname"))
                if None not in (healer, healed) and healer != healed and self.radiant(healer) == self.radiant(healed):
                    yield e["time"], healer, healed, e["value"]


def lotuses(log: Log) -> list[tuple[int, int, int]]:
    """(time, slot, lotuses) for each lotus a hero collected; a great or greater one counts as the lotuses it is worth.

    The replay has no event for it, so the pools' rules (since 7.38) are played through against the positions: a
    hero standing at a pool takes its lotuses one after another. Checked on 240 replays against the lotuses each
    hero ate or still had at the end: equal for 7 heroes in 10, within one for 9 in 10.
    """
    # shortcut: of two heroes at a pool the one there longer gets the lotus, a lotus handed to an ally stays with
    # the hero who collected it, and Turbo's faster pools are not known here. Use a pick-up event if the parser
    # ever reports one
    found = []
    for x, y in LOTUS_POOLS:
        stock: list[int] = []
        there = Counter()  # slot -> seconds in a row it has stood at the pool, alive
        for time in range(log.end + 1):
            if time and time % LOTUS_EVERY == 0 and len(stock) < LOTUS_MOST:
                stock.append(6 if time >= LOTUS_GREATER else 3 if time >= LOTUS_GREAT else 1)
            for slot in log.player_slot:
                e = log.at.get((time, slot), {})
                near = e.get("x") is not None and e.get("life_state") == 0
                there[slot] = there[slot] + 1 if near and hypot(e["x"] - x, e["y"] - y) <= LOTUS_REACH else 0
            for slot, seconds in there.most_common(1):
                if stock and seconds >= 2:
                    found.append((time, slot, stock.pop(0)))
    return found


def pulls(log: Log) -> list[tuple[int, int]]:
    """(time, slot) for each camp a hero pulled into the lane creeps of its team.

    The replay has no event for it. Our parser writes where creeps are (creep lines): a pull is a wave that stops
    beside neutral creeps that left their camp, credited to the hero of its team who last traded hits with a neutral
    creep nearby in the 30 seconds before. Logs parsed before that have no creep lines: there a pull shows as lane
    creeps and neutral creeps killing each other, credited to that hero wherever they were.
    """
    kills, drew = [], []  # (time, the lane creeps are Radiant's) and (time, slot of a hero that hit a camp or was hit)
    for e in log.events:
        names = e.get("attackername") or "", e.get("targetname") or ""
        if not any(name.startswith("npc_dota_neutral_") for name in names):
            continue
        lane = [name for name in names if name.startswith("npc_dota_creep_")]
        # a neutral creep a hero has taken over fights lane creeps too: its source is the hero
        owned = e.get("sourcename") in log.hero_slot or e.get("targetsourcename") in log.hero_slot
        if e["type"] == "DOTA_COMBATLOG_DEATH" and lane and not owned:
            kills.append((e["time"], "goodguys" in lane[0]))
        elif e["type"] == "DOTA_COMBATLOG_DAMAGE":
            drew += [(e["time"], log.hero_slot[name]) for name in names if name in log.hero_slot]
    if (stops := _stops(log)) is not None:
        found, last = [], {}  # last: is Radiant -> when its lane creeps last stood beside neutral creeps in a pull
        for time, radiant, x, y in stops:
            if radiant in last and time - last[radiant] < PULL_GAP:
                last[radiant] = time  # the same pull goes on
                continue
            pullers = [
                slot for at, slot in drew
                if time - PULL_LEAD <= at <= time and log.radiant(slot) == radiant and log.near(at, slot, x, y, PULL_NEAR)
            ]  # fmt: skip
            if pullers:  # no hero of the team near: the wave is fighting a hero or creeps beside a camp, no pull
                found.append((time, pullers[-1]))
                last[radiant] = time
        return found
    # shortcut: logs without creep lines. A wave that walks into a camp the enemy pulled counts for whoever of its own
    # team hit a neutral creep just before, and nobody is credited when no hero of the team did
    found, last = [], {}  # last: is Radiant -> when its lane creeps and a camp last killed each other
    for time, radiant in sorted(kills):
        if radiant not in last or time - last[radiant] >= PULL_GAP:
            pullers = [slot for at, slot in drew if time - PULL_LEAD <= at <= time and log.radiant(slot) == radiant]
            if pullers:
                found.append((time, pullers[-1]))
        last[radiant] = time
    return found


def _stops(log: Log) -> list[tuple[int, bool, float, float]] | None:
    """(time, Radiant's, x, y) for each second a lane creep stood still within attack range of a neutral creep out of
    its camp, from the creep lines. None when the log has none: it was parsed before our parser wrote them."""
    lane, neutral = {}, {}  # (time, handle) -> (team, x, y); time -> [(x, y)]
    for e in log.events:
        if e["type"] == "creep" and e["unit"] == "lane":
            lane[e["time"], e["ehandle"]] = e["team"], e["x"], e["y"]
        elif e["type"] == "creep":
            neutral.setdefault(e["time"], []).append((e["x"], e["y"]))
    if not lane and not neutral:
        return None
    stops = []
    for (time, handle), (team, x, y) in lane.items():
        before = lane.get((time - 1, handle))
        if (
            before and hypot(x - before[1], y - before[2]) <= PULL_STILL
            and any(hypot(x - nx, y - ny) <= PULL_REACH for nx, ny in neutral.get(time, ()))
        ):  # fmt: skip
            stops.append((time, team == 2, x, y))  # team 2: Radiant
    return sorted(stops)


def twin_gates(log: Log) -> list[tuple[int, int]]:
    """(time, slot) for each trip a hero made through a twin gate: a warp channel that lasted its full time."""
    started, found = {}, []
    for e in log.events:
        slot = log.hero_slot.get(e.get("targetname"))
        if slot is None or e.get("inflictor") != GATE_MODIFIER:
            continue
        if e["type"] == "DOTA_COMBATLOG_MODIFIER_ADD":
            started[slot] = e["time"]
        elif e["type"] == "DOTA_COMBATLOG_MODIFIER_REMOVE" and slot in started:
            if e["time"] - started.pop(slot) >= GATE_CHANNEL:
                found.append((e["time"], slot))
    return found


def minutes(log: Log) -> list[dict]:
    collected, pulled, heals, hits = lotuses(log), pulls(log), list(log.hero_heals()), list(log.hero_hits())
    gated = twin_gates(log)
    rows = []
    for slot, player_slot in sorted(log.player_slot.items()):
        for minute in range(log.end // 60 + 1):
            e = log.at.get((minute * 60, slot))
            if e:
                rows.append(
                    {
                        "player_slot": player_slot, "minute": minute, "gold": e["gold"], "xp": e["xp"],
                        "net_worth": e["networth"], "last_hits": e["lh"], "denies": e["denies"],
                        "hero_damage": e.get("hero_damage", 0),
                        "damage_taken": sum(n for time, _, victim, n in hits if victim == slot and time <= minute * 60),
                        "healing": sum(n for time, who, _, n in heals if who == slot and time <= minute * 60),
                        "camps_stacked": e.get("camps_stacked", 0),
                        "camps_pulled": sum(who == slot and time <= minute * 60 for time, who in pulled),
                        "lotuses": sum(n for time, who, n in collected if who == slot and time <= minute * 60),
                        "twin_gates": sum(who == slot and time <= minute * 60 for time, who in gated),
                    }  # fmt: skip
                )
    return rows


def totals(log: Log) -> list[dict]:
    """Each player's end-of-game numbers (see PlayerTotal): the last interval's own counts, and the healing and
    damage taken of `minutes` over the whole log."""
    heals, hits = list(log.hero_heals()), list(log.hero_hits())
    last = {slot: e for (_, slot), e in sorted(log.at.items())}  # the latest interval of each slot
    return [
        {
            "player_slot": player_slot, "stuns": round(last[slot].get("stuns", 0), 1),
            "tower_damage": last[slot].get("tower_damage", 0), "runes": last[slot].get("rune_pickups", 0),
            "healing": sum(n for _, who, _, n in heals if who == slot),
            "damage_taken": sum(n for _, _, victim, n in hits if victim == slot),
        }  # fmt: skip
        for slot, player_slot in sorted(log.player_slot.items())
        if slot in last
    ]


def purchases(log: Log, recipes: dict[str, list[str]]) -> list[dict]:
    """Every purchase. The log reports a finished item as a purchase too, at the moment its parts come together;
    `recipes` (item -> components) then tells which earlier purchases it used up."""
    rows = [
        {
            "player_slot": log.player_slot[log.hero_slot[e["targetname"]]],
            "time": e["time"],
            "item": e["valuename"].removeprefix("item_"),
            "built_at": None,
        }
        for e in log.events
        if e["type"] == "DOTA_COMBATLOG_PURCHASE" and e.get("targetname") in log.hero_slot and e.get("valuename")
    ]
    for built in rows:
        for component in recipes.get(built["item"], ()):
            # the recipe list names one of the three items Power Treads can be built with
            wanted = TREADS_STAT if built["item"] == "power_treads" and component in TREADS_STAT else {component}
            parts = [
                r for r in rows
                if r is not built and r["player_slot"] == built["player_slot"] and r["item"] in wanted
                and r["built_at"] is None and r["time"] <= built["time"]
            ]  # fmt: skip
            if parts:  # none when an ally bought the part
                max(parts, key=lambda r: r["time"])["built_at"] = built["time"]
    return rows


def ability_upgrades(log: Log) -> list[dict]:
    """Every skill point in the order it was spent, talents (special_bonus_*) among them."""
    rows = []
    listed: dict[int, int] = {}  # slot -> the second the hero appeared
    own: dict[int, dict[str, int]] = {}  # slot -> the abilities listed then, in order: its own, talents among them
    last: dict[int, tuple] = {}  # slot -> (second, level) of its last skill point, and its row
    spent, talents = Counter(), Counter()
    for e in log.events:
        slot = log.hero_slot.get(e.get("targetname")) if e["type"] == "DOTA_ABILITY_LEVEL" else None
        if slot is None:
            continue
        # at the second a hero appears the log lists all its abilities, the innate ones at level 1: not a build
        if e["time"] == listed.setdefault(slot, e["time"]):
            own.setdefault(slot, {}).setdefault(e["valuename"], len(own[slot]))
            continue
        # not its own: a spell Rubick stole, an outpost, a lamp, a twin gate
        if e["abilitylevel"] < 1 or e["valuename"] not in own[slot]:
            continue
        level = log.at.get((e["time"], slot), {}).get("level") or 0
        talent = e["valuename"].startswith("special_bonus_") and e["valuename"] != ATTRIBUTES
        if talent:
            talents[slot] += 1
            level = max(level, 5 + 5 * talents[slot])  # a hero picks its nth talent at level 5 + 5n at the earliest
        else:
            # abilities that level with another (Onslaught Release, the three Shadowrazes) take no point of their own;
            # the hero lists the main one first
            point = e["time"], e["abilitylevel"]
            if slot in last and last[slot][0] == point:
                row = last[slot][1]
                row["ability"] = min(row["ability"], e["valuename"], key=own[slot].__getitem__)
                continue
            # one point per hero level; more is an ability that Aghanim's Scepter or Shard gave. The interval's level
            # can lag a level-up by a few seconds.
            # shortcut: one bought while a point is unspent takes that point's place, rare; checking items would fix it
            soon = [log.at[t, slot].get("level") or 0 for t in range(e["time"], e["time"] + 6) if (t, slot) in log.at]
            if soon and spent[slot] >= max(soon):
                continue
            spent[slot] += 1
            level = max(level, spent[slot])
        row = {
            "player_slot": log.player_slot[slot], "time": e["time"], "ability": e["valuename"],
            "level": e["abilitylevel"], "hero_level": level or None,
        }  # fmt: skip
        rows.append(row)
        if not talent:
            last[slot] = point, row
    return rows


def talent_trees(log: Log) -> list[dict]:
    """Each hero's eight talents, from the abilities it lists as it appears: in slot order, two a tier from level 10
    up, the one the game's tree shows on the right first. A hero that lists other than eight gets none."""
    first: dict[int, int] = {}  # slot -> the second the hero appeared
    listed: dict[int, list[str]] = {}
    for e in log.events:
        slot = log.hero_slot.get(e.get("targetname")) if e["type"] == "DOTA_ABILITY_LEVEL" else None
        if slot is None or e["time"] != first.setdefault(slot, e["time"]):
            continue
        name = e["valuename"]
        if name.startswith("special_bonus_") and name != ATTRIBUTES and name not in listed.setdefault(slot, []):
            listed[slot].append(name)
    return [
        {"player_slot": log.player_slot[slot], "ability": name, "level": 10 + 5 * (i // 2), "left": i % 2 == 1}
        for slot, names in listed.items()
        if len(names) == 8
        for i, name in enumerate(names)
    ]


def fights(deaths: list[dict]) -> list[tuple[int, int, list[dict]]]:
    """(start, end, its deaths) of each teamfight: at least FIGHT_DEATHS deaths, each less than FIGHT_GAP after the
    one before and at most FIGHT_REACH cells from every other. Fights in different places can overlap in time."""

    def near(a: dict, b: dict) -> bool:  # a death without a position cannot be ruled out
        return a["x"] is None or b["x"] is None or hypot(a["x"] - b["x"], a["y"] - b["y"]) <= FIGHT_REACH

    groups: list[list[dict]] = []
    for death in sorted(deaths, key=lambda d: d["time"]):
        group = next((g for g in groups if death["time"] - g[-1]["time"] < FIGHT_GAP and all(near(death, d) for d in g)), None)
        if group is None:
            groups.append([death])
        else:
            group.append(death)
    return [(g[0]["time"] - FIGHT_GAP, g[-1]["time"] + FIGHT_GAP, g) for g in groups if len(g) >= FIGHT_DEATHS]


def deaths(log: Log) -> list[dict]:
    """One row per scoreboard death. The combat log also reports deaths that do not count (Aegis, reincarnation,
    clones), so it only supplies the killer."""
    killers = {}
    for e in log.events:
        if e["type"] == "DOTA_COMBATLOG_DEATH" and e.get("targetname") in log.hero_slot:
            killers[e["time"], log.hero_slot[e["targetname"]]] = log.hero_slot.get(e.get("sourcename"))
    ticks = [e for e in log.events if e["type"] == "death_tick" and e["slot"] in log.player_slot]
    rows = []
    for e in ticks:
        time, slot = e["time"], e["slot"]
        where = log.at.get((time, slot), {})
        # the two streams can land on neighbouring seconds
        killer = next((killers[t, slot] for t in (time, time - 1, time + 1) if (t, slot) in killers), None)
        rows.append(
            {
                "player_slot": log.player_slot[slot], "time": time, "x": where.get("x"), "y": where.get("y"),
                "killer_slot": None if killer is None else log.player_slot[killer],
                "in_teamfight": False,
            }  # fmt: skip
        )
    for _, _, members in fights(rows):
        for death in members:
            death["in_teamfight"] = True
    return rows


def teamfights(log: Log, death_rows: list[dict]) -> tuple[list[dict], list[dict]]:
    """Fights, and for each fight one row per player. A player took part by trading damage with an enemy hero at the
    fight or dying in it. A hit or heal is the fight's when the hero it landed on stood at most FIGHT_REACH cells from
    one of the fight's deaths: a trade in another lane in the same seconds is not."""
    hits, heals = list(log.hero_hits()), list(log.hero_heals())
    fight_rows, player_rows = [], []
    for n, (start, end, members) in enumerate(fights(death_rows)):
        fight_rows.append({"n": n, "start": start, "end": end, "deaths": len(members)})
        places = [(d["x"], d["y"]) for d in members if d["x"] is not None]

        def here(time: int, slot: int) -> bool:  # without a position it cannot be ruled out
            e = log.at.get((time, slot), {})
            return not places or e.get("x") is None or any(hypot(e["x"] - x, e["y"] - y) <= FIGHT_REACH for x, y in places)

        dealt, healed, involved = Counter(), Counter(), set()
        for time, attacker, victim, damage in hits:
            if start <= time <= end and here(time, victim):
                dealt[attacker] += damage
                involved |= {attacker, victim}
        for time, healer, target, amount in heals:
            if start <= time <= end and here(time, target):
                healed[healer] += amount
        died = Counter(d["player_slot"] for d in members)  # a pick-off elsewhere in the same seconds is not this fight's
        for slot, player_slot in sorted(log.player_slot.items()):
            # the window can reach past the last second of the game
            before, after = log.at.get((start, slot)), log.at.get((min(end, log.end), slot))
            player_rows.append(
                {
                    "n": n, "player_slot": player_slot, "damage": dealt[slot], "healing": healed[slot],
                    "deaths": died[player_slot], "took_part": slot in involved or died[player_slot] > 0,
                    "net_worth_gain": after["networth"] - before["networth"] if before and after else 0,
                    "xp_gain": after["xp"] - before["xp"] if before and after else 0,
                }  # fmt: skip
            )
    return fight_rows, player_rows


def wards(log: Log) -> list[dict]:
    rows = []
    standing = {}  # (type, ehandle) -> its row; an entity handle is reused once the ward is gone
    for e in log.events:
        kind = e["type"][:3]
        if e["type"] in ("obs", "sen") and e.get("slot") in log.player_slot:
            row = {
                "player_slot": log.player_slot[e["slot"]], "type": kind, "x": e["x"], "y": e["y"],
                "placed": e["time"], "removed": None, "killed": False, "killed_by": None,
            }  # fmt: skip
            rows.append(row)
            standing[kind, e["ehandle"]] = row
        elif e["type"] in ("obs_left", "sen_left") and (kind, e["ehandle"]) in standing:
            row = standing.pop((kind, e["ehandle"]))
            row["removed"] = e["time"]
            # a ward that runs out is reported with one of the owner's team as attacker
            attacker = log.hero_slot.get(e.get("attackername"))
            owner_is_radiant = row["player_slot"] < 128
            if attacker is None:
                row["killed"] = bool(e.get("attackername"))  # a creep or a building
            elif log.radiant(attacker) != owner_is_radiant:
                row["killed"], row["killed_by"] = True, log.player_slot[attacker]
    return rows


def buildings(log: Log) -> list[dict]:
    """When each tower, barracks and Ancient fell, in that order."""
    return [
        {"name": e["targetname"].removeprefix("npc_dota_"), "time": e["time"]}
        for e in log.events
        if e["type"] == "DOTA_COMBATLOG_DEATH" and BUILDING.fullmatch(e.get("targetname") or "")
    ]


def tormentors(log: Log) -> list[dict]:
    """Each Tormentor killed: which side killed it, how many of the other side were dead then, and the lead.
    The game's own message names the side (2 Radiant, 3 Dire); the combat log names a summon when one landed the blow."""
    rows = []
    for e in log.events:
        if e["type"] == "CHAT_MESSAGE_MINIBOSS_KILL" and e.get("value") in (2, 3):
            radiant = e["value"] == 2
            dead = [s for s in log.player_slot if log.radiant(s) != radiant and log.at.get((e["time"], s), {}).get("life_state") in (1, 2)]
            rows.append({"time": e["time"], "radiant": radiant, "enemies_dead": len(dead), "radiant_lead": log.lead(e["time"])})
    return rows


def wisdom_runes(log: Log, death_rows: list[dict]) -> list[dict]:
    """Each wisdom rune that appeared: who took it, how many heroes of each side came for it and died at it, and the
    lead then.

    A hero came for it when it was alive within WISDOM_REACH cells of the rune from 20 seconds before it appeared
    until it was taken, or for 30 seconds when nobody took it before the next one appeared. A hero died at it when
    it died within WISDOM_REACH cells in that time or the FIGHT_GAP seconds after.
    """
    picks = [e for e in log.events if e["type"] == "CHAT_MESSAGE_RUNE_PICKUP" and e.get("value") == WISDOM_RUNE]
    rows = []
    for time in range(WISDOM_EVERY, log.end + 1, WISDOM_EVERY):
        for rune, (x, y) in WISDOM_SPOTS.items():
            taken = next(
                (e for e in picks if time <= e["time"] < time + WISDOM_EVERY and e.get("player1") in log.player_slot
                 and log.near(e["time"], e["player1"], x, y, WISDOM_REACH)),
                None,
            )  # fmt: skip
            until = taken["time"] if taken else time + WISDOM_WAIT
            came = {s for s in log.player_slot for t in range(time - WISDOM_BEFORE, until + 1) if log.near(t, s, x, y, WISDOM_REACH)}
            died = [
                d["player_slot"] < 128 for d in death_rows
                if time - WISDOM_BEFORE <= d["time"] <= until + FIGHT_GAP and d["x"] is not None
                and hypot(d["x"] - x, d["y"] - y) <= WISDOM_REACH
            ]  # fmt: skip
            rows.append(
                {
                    "time": time, "rune": rune, "radiant_heroes": sum(map(log.radiant, came)),
                    "dire_heroes": sum(not log.radiant(s) for s in came),
                    "radiant_deaths": died.count(True), "dire_deaths": died.count(False),
                    "taken_by_radiant": None if taken is None else log.radiant(taken["player1"]),
                    "radiant_lead": log.lead(time),
                }  # fmt: skip
            )
    return rows


def zone(x: float, y: float) -> str | None:
    """Part of the map a position belongs to. Coordinates are replay cells: about 64-191, Radiant base bottom left."""
    if (x < 96 and y < 96) or (x > 160 and y > 160):
        return None  # a base says nothing about the lane
    if abs(x - y) < 14:
        return "mid"
    if y > x:
        return "top" if x < 96 or y > 160 else "jungle"
    return "bot" if y < 96 or x > 160 else "jungle"


def split(seconds: dict[int, Counter]) -> dict[int, str]:
    """One team's lanes: of all ways to put its players in LANE_SPLIT, the one where they together spent the most
    seconds in their own lanes. A support that went from one side lane to the other lands in one of them, not in a
    trilane."""
    players = list(seconds)
    fits = (lanes for lanes in product(LANE_SPLIT, repeat=len(players)) if all(lanes.count(k) <= n for k, n in LANE_SPLIT.items()))
    best = max(fits, key=lambda lanes: sum(seconds[p][lane] for p, lane in zip(players, lanes)))
    return dict(zip(players, best))


def lanes(log: Log) -> list[dict]:
    """Lane = where the player spent the first ten minutes, with each team split 2-1-2 (see split)."""
    seconds = {slot: Counter() for slot in log.player_slot}
    for (time, slot), e in log.at.items():
        if 0 <= time <= LANING_END and e.get("x") is not None and slot in seconds:
            seconds[slot][zone(e["x"], e["y"])] += 1
    for counted in seconds.values():
        del counted[None]
    lane = {}
    for radiant in (True, False):  # a player who never left the base stays without a lane
        lane |= split({slot: c for slot, c in seconds.items() if c and log.radiant(slot) == radiant})
    return [{"player_slot": player_slot, "lane": lane.get(slot)} for slot, player_slot in sorted(log.player_slot.items())]


def derive(events: list[dict], recipes: dict[str, list[str]] | None = None) -> dict[type, list[dict]]:
    log = Log(events)
    death_rows = deaths(log)
    fight_rows, fight_player_rows = teamfights(log, death_rows)
    return {
        PlayerMinute: minutes(log),
        PlayerTotal: totals(log),
        Purchase: purchases(log, recipes or {}),
        AbilityUpgrade: ability_upgrades(log),
        Talent: talent_trees(log),
        Death: death_rows,
        Teamfight: fight_rows,
        TeamfightPlayer: fight_player_rows,
        Ward: wards(log),
        Building: buildings(log),
        Ban: [{"hero_id": e["hero_id"], "time": e["time"]} for e in log.events if e["type"] == "ranked_ban"],
        Lane: lanes(log),
        Tormentor: tormentors(log),
        WisdomRune: wisdom_runes(log, death_rows),
    }


def store_parties(session: Session, match_id: int, opendota_dir: Path) -> None:
    """Copy OpenDota's party size of each player onto the scoreboard, when its answer for the match is stored (it
    is kept for the replay salt). The replay itself does not say who queued together."""
    stored = opendota_dir / f"{match_id}.json.gz"
    if not stored.exists():
        return
    for p in json.loads(gzip.decompress(stored.read_bytes())).get("players", []):
        session.execute(
            update(MatchPlayer)
            .where(MatchPlayer.match_id == match_id, MatchPlayer.player_slot == p["player_slot"])
            .values(party_size=p.get("party_size"))
        )


def derive_match(session: Session, match_id: int, raw_dir: Path = DATA / "raw") -> None:
    """Replace one match's derived rows."""
    store_parties(session, match_id, raw_dir.parent / "opendota")
    recipes = {r.item: r.components for r in session.scalars(select(Recipe))}
    rows = derive(read_log(raw_dir / f"{match_id}.jsonl.gz"), recipes)
    for model in TABLES:
        session.execute(delete(model).where(model.match_id == match_id))
        if rows.get(model):
            session.execute(insert(model), [{"match_id": match_id, **row} for row in rows[model]])
    # metrics read the rows just written, together with the scoreboard, in the shape the API serves
    match = queries.match(session, match_id)
    values = [
        {"match_id": match_id, "player_slot": lane["player_slot"], "name": metric.__name__, "value": value}
        for lane in match["lanes"]
        for metric in METRICS
        if (value := metric(match, lane["player_slot"])) is not None
    ]
    if values:
        session.execute(insert(Metric), values)
    session.commit()


def recompute(
    session: Session, raw_dir: Path = DATA / "raw", on_match: Callable[[], None] | None = None
) -> tuple[int, list[str]]:
    """Rebuild every match's derived rows from the raw logs, newest first. Returns (matches done, what went wrong).
    on_match is called after each match, done or not, for the settings page's count."""
    bind = session.get_bind()
    # only a table whose columns changed starts empty; the others keep each match's old rows until it is redone, so
    # the site stays filled during the hour this takes. shortcut: compares column names only, a changed type or key
    # needs the table dropped by hand
    found = inspect(bind)
    changed = [
        table for table in Derived.metadata.sorted_tables
        if found.has_table(table.name) and {c["name"] for c in found.get_columns(table.name)} != set(table.columns.keys())
    ]  # fmt: skip
    Derived.metadata.drop_all(bind, tables=changed)
    Derived.metadata.create_all(bind)
    done, problems = 0, []
    parsed = select(Match.match_id).where(Match.replay_state == "parsed").order_by(Match.start_time.desc())  # recent first
    for match_id in session.scalars(parsed).all():
        try:
            derive_match(session, match_id, raw_dir)
            done += 1
        except (OSError, ValueError, KeyError) as error:  # a missing or damaged log must not stop the rest
            session.rollback()
            problems.append(f"match {match_id}: {error!r}")
        if on_match:
            on_match()
    return done, problems
