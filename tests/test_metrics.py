"""Expected values were worked out by hand from the fixture replay's raw events (see the notes on each test)."""
from pathlib import Path

import pytest
from sqlalchemy import create_engine, func, select
from sqlalchemy.orm import Session

from dotanalyst import metrics, queries
from dotanalyst.db import Account, Base, Derived, Match, MatchPlayer, Metric
from dotanalyst.derive import derive_match

FIXTURES = Path(__file__).parent / "fixtures"
MATCH_ID = 8810606282
DAWNBREAKER, LUNA, LICH, PHOENIX, SHADOW_FIEND = 0, 1, 2, 3, 132
ME = 100
# kills and assists as the replay's last scoreboard shows them; Radiant has 8 kills in total, Dire 28
SCOREBOARD = {0: (2, 1), 1: (1, 0), 2: (1, 4), 3: (3, 3), 4: (1, 3), 128: (4, 7), 129: (3, 11), 130: (3, 7), 131: (9, 4), 132: (9, 2)}  # fmt: skip


@pytest.fixture(scope="module")
def session():
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    Derived.metadata.create_all(engine)
    with Session(engine) as s:
        s.add(Account(account_id=ME))
        for match_id, state in ((MATCH_ID, "parsed"), (7, "none")):
            s.add(
                Match(
                    match_id=match_id, match_seq_num=1, start_time=match_id, duration=911, radiant_win=False,
                    game_mode=22, lobby_type=7, cluster=0, raw_json={}, replay_state=state,
                )
            )
            for slot, (kills, assists) in SCOREBOARD.items():
                s.add(
                    MatchPlayer(
                        match_id=match_id, player_slot=slot, hero_id=1, items=[], kills=kills, assists=assists,
                        account_id=ME if slot == DAWNBREAKER else None,
                    )
                )
        s.commit()
        derive_match(s, MATCH_ID, FIXTURES)
        yield s


@pytest.fixture(scope="module")
def match(session):
    return queries.match(session, MATCH_ID)


def test_lane_differences(match):
    # mid is one against one: at 10:00 Dawnbreaker had 46 last hits and 3188 net worth, Shadow Fiend 93 and 5882
    assert metrics.lane_cs_diff(match, DAWNBREAKER) == 46 - 93
    assert metrics.lane_nw_diff(match, DAWNBREAKER) == 3188 - 5882
    assert metrics.lane_cs_diff(match, SHADOW_FIEND) == 93 - 46
    # top: Phoenix 14 and Legion Commander 38 against Muerta 69 and Rubick 21; a lane's players share its number
    assert metrics.lane_cs_diff(match, PHOENIX) == (14 + 38) - (69 + 21)
    assert metrics.lane_nw_diff(match, PHOENIX) == (2276 + 3138) - (5312 + 2460)
    # bottom: Luna 32 and Lich 5 against Pudge 6 and Pangolier 49
    assert metrics.lane_cs_diff(match, LUNA) == metrics.lane_cs_diff(match, LICH) == (32 + 5) - (6 + 49)
    denies = lambda *slots: sum(metrics.denies_at_10(match, s) for s in slots)  # noqa: E731
    assert metrics.lane_dn_diff(match, DAWNBREAKER) == denies(DAWNBREAKER) - denies(SHADOW_FIEND)
    jungler = {**match, "lanes": [{"player_slot": DAWNBREAKER, "lane": "jungle"}]}
    assert metrics.lane_cs_diff(jungler, DAWNBREAKER) is None
    assert metrics.lane_dn_diff(jungler, DAWNBREAKER) is None


def test_wards_placed(match):
    assert (metrics.obs_placed(match, DAWNBREAKER), metrics.sen_placed(match, DAWNBREAKER)) == (2, 0)
    assert (metrics.obs_placed(match, LICH), metrics.sen_placed(match, LICH)) == (3, 10)
    assert (metrics.obs_placed(match, LUNA), metrics.sen_placed(match, LUNA)) == (0, 1)


def test_wards_bought(match):
    # Lich bought observers at 4:19, 7:35, 9:57 and 14:46; each time the game also logs a ward_dispenser, which is
    # the observer and sentry merging, and at 11:52 one alone, which is the stack splitting: neither is a purchase
    assert (metrics.obs_bought(match, LICH), metrics.sen_bought(match, LICH)) == (4, 10)
    assert (metrics.obs_bought(match, DAWNBREAKER), metrics.sen_bought(match, DAWNBREAKER)) == (2, 1)
    assert (metrics.obs_bought(match, SHADOW_FIEND), metrics.sen_bought(match, SHADOW_FIEND)) == (1, 0)


def test_wards_destroyed(match):
    # Phoenix: Shadow Fiend's observer at -0:43, Rubick's sentries at 1:02 and 1:09, Rubick's observer at 10:46;
    # the two wards "attacked" by Phoenix after the game were Phoenix's own, running out
    assert metrics.wards_destroyed(match, PHOENIX) == 4
    assert metrics.wards_destroyed(match, DAWNBREAKER) == 1  # Rubick's sentry at 13:15
    assert metrics.wards_destroyed(match, LUNA) == 0
    assert (metrics.obs_destroyed(match, PHOENIX), metrics.sen_destroyed(match, PHOENIX)) == (2, 2)
    assert (metrics.obs_destroyed(match, DAWNBREAKER), metrics.sen_destroyed(match, DAWNBREAKER)) == (0, 1)


def test_observer_lifetime(match):
    assert metrics.obs_lifetime(match, DAWNBREAKER) == (360 + 335) / 2  # one ran out, one was destroyed
    assert metrics.obs_lifetime(match, PHOENIX) == (135 + 360) / 2  # the third was still standing
    assert metrics.obs_lifetime(match, LUNA) is None  # placed none


def test_fight_participation(match):
    assert metrics.fight_participation(match, PHOENIX) == 1  # died in each of the four fights
    assert metrics.fight_participation(match, DAWNBREAKER) == 3 / 4  # no damage either way in the first
    assert metrics.fight_participation({**match, "teamfight_players": []}, PHOENIX) is None


def test_laning_at_ten(match):
    # Dawnbreaker's own numbers at 10:00; damage taken is every hit by an enemy hero in the combat log up to 10:00
    assert [f(match, DAWNBREAKER) for f in (metrics.last_hits_at_10, metrics.denies_at_10, metrics.net_worth_at_10)] == [
        46, 1, 3188,
    ]  # fmt: skip
    assert (metrics.damage_at_10(match, DAWNBREAKER), metrics.damage_taken_at_10(match, DAWNBREAKER)) == (2707, 4820)
    # mid alone against Shadow Fiend (4906); top: Phoenix 4195 and Legion Commander 1744 against Muerta 7477 and
    # Rubick 3589
    assert (metrics.lane_damage_at_10(match, DAWNBREAKER), metrics.enemy_lane_damage_at_10(match, DAWNBREAKER)) == (
        2707, 4906,
    )  # fmt: skip
    assert metrics.lane_damage_at_10(match, PHOENIX) == 4195 + 1744
    assert metrics.enemy_lane_damage_at_10(match, PHOENIX) == 7477 + 3589
    # Shadow Fiend killed Dawnbreaker at 2:10, 2:52, 3:37 and 4:13, and Phoenix at 8:54
    assert (metrics.kills_by_10(match, SHADOW_FIEND), metrics.deaths_by_10(match, SHADOW_FIEND)) == (5, 0)
    assert metrics.deaths_by_10(match, DAWNBREAKER) == 4
    short = {**match, "player_minute": [r for r in match["player_minute"] if r["minute"] < 10]}
    assert metrics.xp_at_10(short, DAWNBREAKER) is metrics.kills_by_10(short, DAWNBREAKER) is None  # ended before 10:00



def test_pulls_by_10(match):
    # by 10:00 Legion Commander (slot 4) had pulled once
    assert metrics.camps_pulled_by_10(match, 4) == 1
    assert metrics.camps_pulled_by_10({**match, "player_minute": []}, 4) is None


def test_kill_participation(match):
    assert metrics.kill_participation(match, DAWNBREAKER) == (2 + 1) / 8
    assert metrics.kill_participation(match, SHADOW_FIEND) == (9 + 2) / 28
    assert metrics.kill_participation({**match, "players": []}, DAWNBREAKER) is None


def test_deaths_outside_fights(match):
    assert metrics.deaths_outside_fights(match, DAWNBREAKER) == 5  # six deaths, only the one at 14:03 in a fight
    assert metrics.deaths_outside_fights(match, PHOENIX) == 3  # 1:40, 2:30 and 10:03 (top lane, no fight there)
    assert metrics.deaths_outside_fights(match, SHADOW_FIEND) == 0  # never died


def test_every_metric_is_stored_and_served(session):
    count = dict(session.execute(select(Metric.name, func.count()).group_by(Metric.name)).all())
    assert set(count) == set(metrics.NAMES)
    assert count["kill_participation"] == 10
    assert count["obs_lifetime"] == 6  # the four players who placed no observer have no row

    averages = {r["name"]: r for r in queries.metric_averages(session, queries.conditions(ME))}
    assert averages["obs_lifetime"] == {"name": "obs_lifetime", "average": 347.5, "matches": 1}
    assert len(averages) == len(metrics.NAMES)

    derive_match(session, MATCH_ID, FIXTURES)  # again: rows are replaced, not added
    assert dict(session.execute(select(Metric.name, func.count()).group_by(Metric.name)).all()) == count


def test_camps_stacked(match):
    # the replay's own interval count at 15:00, the last whole minute of the 15:11 match
    assert [metrics.camps_stacked(match, s) for s in (DAWNBREAKER, LUNA, PHOENIX)] == [2, 1, 8]
    assert metrics.camps_stacked({**match, "player_minute": []}, PHOENIX) is None
