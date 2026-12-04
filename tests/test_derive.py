"""Expected values were read by hand from the fixture replay's raw events, not produced by the code under test."""
import gzip
from collections import Counter
from pathlib import Path

import pytest
from sqlalchemy import create_engine, func, select
from sqlalchemy.orm import Session

from dotanalyst import queries
from dotanalyst.db import (
    AbilityUpgrade, Ban, Base, Building, Death, Derived, Lane, Match, MatchPlayer, PlayerMinute, PlayerTotal, Purchase, Talent, Teamfight, TeamfightPlayer,
    Tormentor, Ward,
    Metric, WisdomRune,
)  # fmt: skip
from dotanalyst.derive import (
    TABLES, WISDOM_SPOTS, Log, derive, fights, positions, pulls, read_log, recompute, store_parties, tormentors, wisdom_runes,
    split, zone,
)

FIXTURES = Path(__file__).parent / "fixtures"
MATCH_ID = 8810606282
DAWNBREAKER, PHOENIX, MUERTA, SHADOW_FIEND = 0, 3, 128, 132  # player slots in the fixture


@pytest.fixture(scope="module")
def rows():
    return derive(read_log(FIXTURES / f"{MATCH_ID}.jsonl.gz"))


def test_per_minute_numbers(rows):
    ten = {r["player_slot"]: r for r in rows[PlayerMinute] if r["minute"] == 10}
    assert len(ten) == 10
    assert (ten[DAWNBREAKER]["last_hits"], ten[DAWNBREAKER]["net_worth"], ten[DAWNBREAKER]["xp"]) == (46, 3188, 3697)
    assert max(r["minute"] for r in rows[PlayerMinute]) == 15  # the game ended at 15:11
    # damage is the replay's own running count; healing is every heal of another hero of the team up to that minute,
    # added up from the combat log. By 10:00 that was one heal: Dawnbreaker's 14 on Lich at 8:57
    assert [(ten[slot]["hero_damage"], ten[slot]["healing"]) for slot in (DAWNBREAKER, PHOENIX, MUERTA)] == [
        (2707, 14), (4195, 0), (7477, 0),
    ]  # fmt: skip
    # damage taken: every hit by an enemy hero up to 10:00 in the combat log; Radiant took what Dire dealt
    assert [ten[slot]["damage_taken"] for slot in (DAWNBREAKER, PHOENIX, MUERTA)] == [4820, 4461, 2589]
    fifteen = {r["player_slot"]: r for r in rows[PlayerMinute] if r["minute"] == 15}
    # Muerta healed only herself (6,812 of regeneration), which does not count. Dawnbreaker healed Lich for 194,
    # Phoenix for 92 and Luna for 135; Legion Commander (slot 4) healed Dawnbreaker twelve times for 24
    assert (fifteen[MUERTA]["hero_damage"], fifteen[MUERTA]["healing"]) == (10667, 0)
    assert [fifteen[slot]["healing"] for slot in (DAWNBREAKER, 4, PHOENIX)] == [421, 288, 28]


def test_stacks_pulls_and_lotuses(rows):
    at = {(r["player_slot"], r["minute"]): r for r in rows[PlayerMinute]}
    assert [at[slot, 10]["camps_stacked"] for slot in (DAWNBREAKER, 1, PHOENIX)] == [0, 1, 6]  # the replay's own count
    # Pulls. Dire's creeps killed kobolds at 2:35, a second after Rubick (slot 129) hit them. Radiant's creeps and
    # the kobolds killed each other from 2:41 to 3:04, Phoenix having hit the camp at 2:30; at 3:40 they killed a
    # creep of the next camp, which Legion Commander (slot 4) was fighting. Muerta pulled at 4:35
    assert [at[PHOENIX, minute]["camps_pulled"] for minute in (2, 3, 10)] == [0, 1, 1]
    assert [at[slot, 10]["camps_pulled"] for slot in (4, 129, MUERTA, 130, 2)] == [1, 1, 1, 0, 0]
    # Lotuses collected. Legion Commander (slot 4) stood at the top pool when its lotuses of 3:00, 9:00 and 12:00
    # were there (from 2:56, 9:25 and 12:30) and ate one at 3:02, 11:53 and 12:54. Muerta took the one of 6:00 at 6:10
    assert [at[4, minute]["lotuses"] for minute in (2, 3, 9, 10, 12, 13, 15)] == [0, 1, 1, 2, 2, 3, 3]
    assert (at[MUERTA, 6]["lotuses"], at[MUERTA, 7]["lotuses"], at[DAWNBREAKER, 15]["lotuses"]) == (0, 1, 0)
    # the bottom pool at 3:00: Lich (slot 2) stood on it and Luna (slot 1) 3 cells away. Luna ate that lotus at 5:56;
    # whether she took it or was handed it the replay does not say, so it counts for the hero on the pool
    assert (at[2, 3]["lotuses"], at[1, 15]["lotuses"]) == (1, 0)
    assert sum(at[slot, 15]["lotuses"] for slot in (0, 1, 2, 3, 4, 128, 129, 130, 131, 132)) == 6



def test_pulls_from_creep_positions():
    """The fixture was parsed before our parser wrote creep lines: a made-up log of two Radiant heroes, Axe (slot 0)
    at the kobold camp and Lion (slot 1) far off in the top lane. A pull is a wave that stops beside neutral creeps
    out of their camp, credited to a hero of its team who hit a neutral creep nearby in the 30 seconds before."""
    events = [{"type": "player_slot", "key": "0", "value": 0}, {"type": "player_slot", "key": "1", "value": 1}]

    def hero(time, slot, x, y):
        unit, hero_id = ("Axe", 2) if slot == 0 else ("Lion", 26)
        events.append({"type": "interval", "time": time, "slot": slot, "unit": f"CDOTA_Unit_Hero_{unit}", "hero_id": hero_id, "x": x, "y": y, "life_state": 0})

    def hit(time, name):
        events.append({"type": "DOTA_COMBATLOG_DAMAGE", "time": time, "attackername": name, "targetname": "npc_dota_neutral_kobold", "value": 20})

    def creep(time, unit, x, y, handle=1, team=2):
        events.append({"type": "creep", "time": time, "unit": unit, "team": team, "ehandle": handle, "x": x, "y": y})

    hero(100, 0, 150, 80)
    hit(100, "npc_dota_hero_axe")  # Axe draws the kobolds
    for time in (104, 105, 106):  # and the wave stops beside them: a pull from 1:45
        creep(time, "neutral", 152, 84, team=4)
        creep(time, "lane", 155, 85)
    hero(195, 1, 90, 160)
    hit(195, "npc_dota_hero_lion")  # Lion hits a camp 60 cells from where the wave stops: no pull of his
    for time in (200, 201):
        creep(time, "neutral", 140, 140, team=4)
        creep(time, "lane", 141, 142)
    hero(295, 0, 150, 80)
    hit(295, "npc_dota_hero_axe")
    for i, time in enumerate((300, 301, 302)):  # a wave that walks past neutral creeps without stopping
        creep(time, "neutral", 152, 84, team=4)
        creep(time, "lane", 150 + 2.5 * i, 86)
    assert pulls(Log(events)) == [(105, 0)]
    # creep lines that show no stop: no pull, not the kill rule of logs without creep lines
    kills = [{"type": "DOTA_COMBATLOG_DEATH", "time": 101, "attackername": "npc_dota_creep_goodguys_melee", "targetname": "npc_dota_neutral_kobold"}]
    assert pulls(Log(events[:2] + events[2:4] + kills + [{"type": "creep", "time": 101, "unit": "neutral", "team": 4, "ehandle": 9, "x": 0, "y": 0}])) == []
    assert pulls(Log(events[:2] + events[2:4] + kills)) == [(101, 0)]


def test_end_of_game_totals(rows):
    """The replay's own counts from each hero's last interval (15:11), and healing and damage taken over the whole log."""
    total = {r["player_slot"]: r for r in rows[PlayerTotal]}
    assert len(total) == 10
    # seconds of stun dealt, tower damage and runes picked up, as the last interval lists them
    assert [(total[s]["stuns"], total[s]["tower_damage"], total[s]["runes"]) for s in (DAWNBREAKER, PHOENIX, MUERTA)] == [
        (2.9, 0, 0), (2.2, 0, 1), (8.7, 559, 2),
    ]  # fmt: skip
    # no hero healed another after 15:00, so the totals are the 15:00 ones (see test_per_minute_numbers)
    assert [total[s]["healing"] for s in (DAWNBREAKER, 4, PHOENIX, MUERTA)] == [421, 288, 28, 0]
    # what one side took is what the other dealt by the replay's own count at the end: Dire 37,721, Radiant 23,632
    assert sum(total[s]["damage_taken"] for s in (0, 1, 2, 3, 4)) == 37721
    assert sum(total[s]["damage_taken"] for s in (128, 129, 130, 131, 132)) == 23632


def test_twin_gates(rows):
    # Lich (slot 2) channelled a twin gate from 12:59 to 13:03, the full four seconds: the only trip of the match, counted from the 14:00 row on
    at = {(r["player_slot"], r["minute"]): r for r in rows[PlayerMinute]}
    assert [at[2, minute]["twin_gates"] for minute in (13, 14, 15)] == [0, 1, 1]
    assert sum(at[slot, 15]["twin_gates"] for slot in (0, 1, 2, 3, 4, 128, 129, 130, 131, 132)) == 1


def test_purchases(rows):
    luna = [(r["time"], r["item"]) for r in rows[Purchase] if r["player_slot"] == 1]
    assert luna[:2] == [(-89, "magic_stick"), (-89, "tango")]
    assert (485, "power_treads") in luna
    assert all(r["built_at"] is None for r in rows[Purchase])  # nothing is known about recipes here


def test_parts_built_into_a_bigger_item():
    recipes = {
        "power_treads": ["boots", "gloves", "belt_of_strength"], "magic_wand": ["magic_stick", "branches", "branches"],
        "maelstrom": ["mithril_hammer", "javelin", "gloves"],
    }  # fmt: skip
    bought = derive(read_log(FIXTURES / f"{MATCH_ID}.jsonl.gz"), recipes)[Purchase]
    luna = [(r["time"], r["item"], r["built_at"]) for r in bought if r["player_slot"] == 1]
    # wand at 3:30 from the stick and both branches of the start; treads at 8:05, with the Band of Elvenskin
    # (boots_of_elves) in the place of the recipe's Belt of Strength
    assert [r for r in luna if r[2] is not None] == [
        (-89, "magic_stick", 210), (-89, "branches", 210), (-89, "branches", 210),
        (168, "boots_of_elves", 485), (331, "boots", 485), (407, "gloves", 485),
    ]  # fmt: skip
    assert (-89, "quelling_blade", None) in luna and (485, "power_treads", None) in luna
    # Muerta bought gloves twice: the pair of 1:47 went into the treads at 3:55, the pair of 10:41 into Maelstrom
    muerta = [(r["time"], r["built_at"]) for r in bought if r["player_slot"] == MUERTA and r["item"] == "gloves"]
    assert muerta == [(107, 235), (641, 827)]


def test_talent_trees(rows):
    """As a hero appears it lists its eight talents, two a tier from level 10 up, the one the game's tree shows on the
    right first (Ursa's tree in the game, December 2026)."""
    muerta = [(r["level"], r["left"], r["ability"]) for r in rows[Talent] if r["player_slot"] == MUERTA]
    assert muerta == [
        (10, False, "special_bonus_unique_muerta_dead_shot_range"), (10, True, "special_bonus_attack_speed_20"),
        (15, False, "special_bonus_unique_muerta_calling_hp_regen"), (15, True, "special_bonus_intelligence_15"),
        (20, False, "special_bonus_unique_muerta_pierce_the_veil_duration"),
        (20, True, "special_bonus_unique_muerta_the_calling_num_revenants"),
        (25, False, "special_bonus_unique_muerta_gunslinger_double_shot_chance"),
        (25, True, "special_bonus_unique_muerta_dead_shot_charges"),
    ]  # fmt: skip
    assert len(rows[Talent]) == 80  # all ten heroes


def test_skill_points(rows):
    spent = [(r["player_slot"], r["time"], r["ability"], r["level"], r["hero_level"]) for r in rows[AbilityUpgrade]]
    # Luna (slot 1): Lunar Blessing, innate and listed at level 1 when she appeared at -1:29, is not a point spent
    assert [r[1:] for r in spent if r[0] == 1] == [
        (-49, "luna_lucent_beam", 1, 1), (106, "luna_moon_glaive", 1, 2), (228, "luna_lucent_beam", 2, 3),
        (400, "luna_moon_glaive", 2, 4), (519, "luna_moon_glaive", 3, 5), (692, "luna_eclipse", 1, 6),
        (795, "luna_moon_glaive", 4, 7),
    ]  # fmt: skip
    # a talent: Muerta's at level 10, four seconds before she put the level's point into The Calling
    assert (MUERTA, 620, "special_bonus_attack_speed_20", 1, 10) in spent
    assert (MUERTA, 624, "muerta_the_calling", 1, 10) in spent
    # Shadow Fiend's three Shadowrazes level together and are one point: 14 points by level 13, a talent among them
    fiend = [r for r in spent if r[0] == SHADOW_FIEND]
    assert len(fiend) == 14 and fiend[0][1:] == (-81, "nevermore_shadowraze1", 1, 1)
    assert [r[2] for r in fiend if r[1] == 108] == ["nevermore_shadowraze1"]
    # Fire Spirits levels with its Launch; the point keeps the one the hero listed first
    assert (PHOENIX, 743, "phoenix_fire_spirits", 4, 7) in spent
    # no other point shares a hero, a second and a level, and nothing that is not the hero's own (twin gates, lamps)
    assert len({r[:2] + r[3:4] for r in spent}) == len(spent)
    assert not [r for r in spent if r[2].startswith(("ability_", "twin_gate"))]


def test_deaths_are_the_scoreboard_deaths(rows):
    assert len(rows[Death]) == 37
    first = rows[Death][0]
    assert (first["player_slot"], first["time"], first["killer_slot"]) == (PHOENIX, 100, MUERTA)
    assert (round(first["x"]), round(first["y"])) == (84, 164)  # top lane, where Phoenix was standing


def test_fight_grouping():
    def at(*deaths):  # (time, x, y)
        return [{"time": t, "x": x, "y": y} for t, x, y in deaths]

    def windows(deaths):
        return [(start, end, len(members)) for start, end, members in fights(deaths)]

    mid = (128, 128)
    assert windows(at((0, *mid), (10, *mid), (20, *mid))) == [(-15, 35, 3)]
    assert windows(at((100, *mid), (114, *mid), (129, *mid))) == []  # the third death comes 15 s after the second: too late
    assert windows(at((5, *mid), (6, *mid))) == []
    # one death in each lane in the same seconds: top, mid and bottom are more than a third of the map apart
    assert windows(at((0, 75, 180), (2, *mid), (4, 180, 75))) == []
    # a fight in mid goes on while someone dies in the bottom lane; it ends 15 s after its own last death
    assert windows(at((0, *mid), (5, 180, 75), (8, 130, 125), (12, 125, 130))) == [(-15, 27, 3)]
    # 40 cells from the first death but 50 from the second: a third of the map from each, not just from one
    assert windows(at((0, 100, 128), (1, 140, 128), (2, 90, 128))) == []
    # a death without a position cannot be ruled out
    assert windows(at((0, *mid), (1, None, None), (2, *mid))) == [(-15, 17, 3)]


def test_teamfights(rows):
    assert [(f["start"], f["end"], f["deaths"]) for f in rows[Teamfight]] == [
        (378, 409, 3), (519, 557, 3), (662, 709, 3), (812, 863, 6),
    ]  # fmt: skip
    # left out as too far away: 6:35 bottom right while three died top; 11:42 in the bottom half while three died top;
    # 9:50 to 10:12, two deaths in the top lane, one 55 cells off in the Radiant jungle and one in the bottom lane
    assert sum(d["in_teamfight"] for d in rows[Death]) == 3 + 3 + 3 + 6
    assert not next(d for d in rows[Death] if d["time"] == 395)["in_teamfight"]
    first = {p["player_slot"]: p for p in rows[TeamfightPlayer] if p["n"] == 0}
    assert len(first) == 10
    assert sum(p["deaths"] for p in first.values()) == 3
    assert first[PHOENIX]["took_part"] and first[PHOENIX]["deaths"] == 1 and first[PHOENIX]["damage"] > 0
    assert not first[DAWNBREAKER]["took_part"] and first[DAWNBREAKER]["damage"] == 0  # was mid, away from it
    # the deaths were top left (85, 150); these four traded hits bottom right (175, 95) in the same seconds
    assert not any(first[slot]["took_part"] or first[slot]["damage"] for slot in (1, 2, 130, 131))


def test_teamfight_healing_and_gains(rows):
    fight = {(p["n"], p["player_slot"]): p for p in rows[TeamfightPlayer]}
    # first fight, 6:18 to 6:49: every heal was a hero healing itself (Muerta 593), so nobody healed anyone
    assert [fight[0, slot]["healing"] for slot in (MUERTA, 130, 4, 2, DAWNBREAKER, 1)] == [0, 0, 0, 0, 0, 0]
    # net worth and experience at 6:49 minus at 6:18; Lich (slot 2) died in it, Pangolier (131) was not near
    assert (fight[0, MUERTA]["net_worth_gain"], fight[0, MUERTA]["xp_gain"]) == (488, 454)
    assert (fight[0, 2]["net_worth_gain"], fight[0, 131]["xp_gain"]) == (38, 0)
    # last fight: Dawnbreaker healed Luna for 135 (and itself for 205, not counted); Phoenix healed Luna for 28
    assert (fight[3, DAWNBREAKER]["healing"], fight[3, PHOENIX]["healing"]) == (135, 28)
    assert (fight[3, 131]["net_worth_gain"], fight[3, 131]["xp_gain"]) == (930, 1487)


def test_wards(rows):
    assert Counter(w["type"] for w in rows[Ward]) == {"obs": 17, "sen": 24}
    expired, dewarded = rows[Ward][0], rows[Ward][1]
    assert (expired["player_slot"], expired["placed"], expired["removed"], expired["killed"]) == (0, -60, 300, False)
    assert (dewarded["player_slot"], dewarded["placed"], dewarded["removed"]) == (SHADOW_FIEND, -56, -43)
    assert (dewarded["killed"], dewarded["killed_by"]) == (True, PHOENIX)


def test_buildings(rows):
    # Dire took three towers and the Ancient; creeps and the filler buildings of the base are not in it
    assert rows[Building] == [
        {"name": "goodguys_tower1_mid", "time": 508},
        {"name": "goodguys_tower1_bot", "time": 611},
        {"name": "goodguys_tower1_top", "time": 806},
        {"name": "goodguys_fort", "time": 911},
    ]


def test_positions():
    """The 20 seconds before Phoenix's first death at 1:40."""
    found = positions(FIXTURES / "8810606282.jsonl.gz", 80, 100)
    assert len(found) == 210  # ten heroes, 21 seconds
    at = {(p["time"], p["player_slot"]): p for p in found}
    assert at[80, PHOENIX] == {"time": 80, "player_slot": PHOENIX, "x": 88.228516, "y": 163.85059, "alive": True}
    assert (at[100, PHOENIX]["x"], at[100, PHOENIX]["y"]) == (83.84253, 164.08154)
    assert (at[100, SHADOW_FIEND]["x"], at[100, SHADOW_FIEND]["y"]) == (126.23926, 129.03516)


def test_zone():
    assert zone(128, 128) == "mid"
    assert zone(80, 150) == "top" and zone(120, 175) == "top"
    assert zone(150, 80) == "bot" and zone(176, 120) == "bot"
    assert zone(110, 140) == "jungle"
    assert zone(74, 78) is None  # Radiant fountain


def test_lanes(rows):
    lane = {r["player_slot"]: r["lane"] for r in rows[Lane]}
    assert (lane[DAWNBREAKER], lane[SHADOW_FIEND], lane[PHOENIX], lane[MUERTA]) == ("mid", "mid", "top", "top")
    for team in (range(0, 5), range(128, 133)):
        assert Counter(lane[slot] for slot in team) == {"top": 2, "mid": 1, "bot": 2}


def test_split():
    """A support that spent its time in both side lanes ends up in the one that is short of a player, not in a trilane."""
    seconds = {
        1: Counter(bot=590), 2: Counter(bot=560), 3: Counter(mid=600),
        4: Counter(top=600), 5: Counter(bot=293, top=129, jungle=99, mid=37),
    }
    assert split(seconds) == {1: "bot", 2: "bot", 3: "mid", 4: "top", 5: "top"}
    assert split({1: Counter(jungle=500), 2: Counter(top=300)})[1] in ("top", "mid", "bot")  # a jungler gets a lane too
    assert split({}) == {}


def test_wisdom_runes(rows):
    """The game ended at 15:11: two spawns. Muerta (Dire) took Radiant's rune at 7:03 with Phoenix standing by."""
    found = {(r["time"], r["rune"]): r for r in rows[WisdomRune]}
    assert set(found) == {(420, "radiant"), (420, "dire"), (840, "radiant"), (840, "dire")}
    lead = {"radiant_lead": -4601, "radiant_deaths": 0, "dire_deaths": 0}  # the nearest death, 394, is 10.5 cells away
    assert found[420, "radiant"] == {"time": 420, "rune": "radiant", "radiant_heroes": 1, "dire_heroes": 1, "taken_by_radiant": False, **lead}
    assert found[420, "dire"] == {"time": 420, "rune": "dire", "radiant_heroes": 1, "dire_heroes": 1, "taken_by_radiant": False, **lead}
    lead = {"radiant_lead": -11765, "radiant_deaths": 0, "dire_deaths": 0}
    assert found[840, "radiant"] == {"time": 840, "rune": "radiant", "radiant_heroes": 1, "dire_heroes": 0, "taken_by_radiant": True, **lead}
    assert found[840, "dire"] == {"time": 840, "rune": "dire", "radiant_heroes": 0, "dire_heroes": 0, "taken_by_radiant": None, **lead}


def test_wisdom_rune_deaths():
    """A made-up log ending at 7:30 in which nobody takes the runes: deaths at Radiant's rune from 20 seconds before
    it appears until 15 seconds after the 30 that count without a pickup."""
    events = [{"type": "player_slot", "key": str(k), "value": v} for k, v in enumerate((0, 128))]
    events += [{"type": "interval", "time": 450, "slot": k, "networth": 0, "life_state": 0} for k in (0, 1)]
    x, y = WISDOM_SPOTS["radiant"]
    deaths = [
        {"player_slot": 0, "time": 400, "x": x + 5, "y": y},  # counts
        {"player_slot": 128, "time": 465, "x": x, "y": y - 9},  # counts
        {"player_slot": 128, "time": 466, "x": x, "y": y},  # too late
        {"player_slot": 0, "time": 399, "x": x, "y": y},  # too early
        {"player_slot": 0, "time": 430, "x": x + 11, "y": y},  # too far
        {"player_slot": 128, "time": 430, "x": None, "y": None},  # no position
    ]
    found = {r["rune"]: (r["radiant_deaths"], r["dire_deaths"]) for r in wisdom_runes(Log(events), deaths)}
    assert found == {"radiant": (1, 1), "dire": (0, 0)}


def test_tormentors():
    """The fixture has none: a made-up log of two heroes a side, with the Dire hero in slot 2 dead at 25:00."""
    events = [{"type": "player_slot", "key": str(k), "value": v} for k, v in enumerate((0, 1, 128, 129))]
    for slot, (networth, life) in enumerate(((5000, 0), (4000, 0), (3000, 1), (2500, 0))):
        events.append({"type": "interval", "time": 1500, "slot": slot, "networth": networth, "life_state": life})
    events += [
        {"type": "CHAT_MESSAGE_MINIBOSS_KILL", "time": 1500, "value": 2, "player1": 0},
        {"type": "CHAT_MESSAGE_MINIBOSS_KILL", "time": 1500, "value": 3, "player1": -1},  # a summon's blow
    ]
    assert tormentors(Log(events)) == [
        {"time": 1500, "radiant": True, "enemies_dead": 1, "radiant_lead": 3500},
        {"time": 1500, "radiant": False, "enemies_dead": 0, "radiant_lead": 3500},
    ]


def test_ranked_bans():
    """The fixture is no ranked game: a made-up log of the parser's ranked bans. The game bans 16 heroes as the draft
    starts and, in a pick phase, a hero two players picked at once."""
    events = [{"type": "ranked_ban", "time": -241, "hero_id": hero, "value": 0} for hero in (50, 77, 54)]
    events.append({"type": "ranked_ban", "time": -219, "hero_id": 30, "value": 1})
    assert derive(events)[Ban] == [
        {"hero_id": 50, "time": -241}, {"hero_id": 77, "time": -241}, {"hero_id": 54, "time": -241},
        {"hero_id": 30, "time": -219},
    ]  # fmt: skip


def test_recompute_is_repeatable_and_feeds_the_match_query():
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    Derived.metadata.create_all(engine)
    with Session(engine) as session:
        for match_id, state in ((MATCH_ID, "parsed"), (1, "parsed"), (2, "none")):  # match 1 has lost its raw log
            session.add(
                Match(
                    match_id=match_id, match_seq_num=1, start_time=0, duration=911, radiant_win=False,
                    game_mode=22, lobby_type=7, cluster=0, raw_json={}, replay_state=state,
                )
            )
        session.commit()

        def counts():
            return [session.scalar(select(func.count()).select_from(model)) for model in TABLES]

        done, problems = recompute(session, FIXTURES)
        assert done == 1 and len(problems) == 1 and "match 1" in problems[0]
        first = counts()
        assert all(n for model, n in zip(TABLES, first) if model not in (Tormentor, Ban))  # the game ended before 20:00; no ranked game
        recompute(session, FIXTURES)
        assert counts() == first

        found = queries.match(session, MATCH_ID)
        assert len({r["player_slot"] for r in found["player_minute"]}) == 10
        assert len(found["deaths"]) == 37 and len(found["teamfights"]) == 4 and len(found["lanes"]) == 10
        assert queries.match(session, 2)["player_minute"] == []
        assert queries.match(session, 3) is None



def test_recompute_keeps_the_rows_it_has_not_redone_and_rebuilds_a_changed_table():
    # the site reads these tables while a recompute runs for an hour: they must not go empty first
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    Derived.metadata.create_all(engine)
    with engine.begin() as c:  # an older shape of lanes, without most of its columns
        c.exec_driver_sql("DROP TABLE lanes")
        c.exec_driver_sql("CREATE TABLE lanes (match_id INTEGER, player_slot INTEGER, PRIMARY KEY (match_id, player_slot))")
        c.exec_driver_sql("INSERT INTO lanes VALUES (1, 0)")
    with Session(engine) as session:
        session.add(
            Match(
                match_id=1, match_seq_num=1, start_time=0, duration=911, radiant_win=False,
                game_mode=22, lobby_type=7, cluster=0, raw_json={}, replay_state="parsed",
            )
        )
        session.add(Metric(match_id=1, player_slot=0, name="old", value=1.0))  # match 1 has no raw log to redo it from
        session.commit()
        recompute(session, FIXTURES)
        assert session.scalar(select(func.count()).select_from(Metric)) == 1
        assert session.scalar(select(func.count()).select_from(Lane)) == 0  # rebuilt in the model's shape


def test_store_parties_copies_opendota_party_sizes(tmp_path):
    opendota_id = 9084835227  # tests/fixtures/opendota_match.json
    (tmp_path / f"{opendota_id}.json.gz").write_bytes(gzip.compress((FIXTURES / "opendota_match.json").read_bytes()))
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    with Session(engine) as s:
        s.add_all(MatchPlayer(match_id=opendota_id, player_slot=slot, hero_id=1, items=[]) for slot in (0, 1, 132))
        store_parties(s, opendota_id, tmp_path)
        store_parties(s, 1, tmp_path)  # nothing stored for it: no error
        assert dict(s.execute(select(MatchPlayer.player_slot, MatchPlayer.party_size)).all()) == {0: 1, 1: 2, 132: 1}
