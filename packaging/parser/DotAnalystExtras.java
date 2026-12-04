package opendota;

import skadistats.clarity.model.Entity;
import skadistats.clarity.processor.entities.OnEntityCreated;
import skadistats.clarity.processor.entities.OnEntityDeleted;
import skadistats.clarity.processor.entities.UsesEntities;
import skadistats.clarity.processor.reader.OnTickStart;
import skadistats.clarity.processor.runner.Context;

import java.util.ArrayList;
import java.util.HashMap;
import java.util.List;
import java.util.Map;

/**
 * DotAnalyst's additions to odota's parser, kept apart from its code: packaging\build_parser.ps1 copies this file
 * next to Parse.java and hands it to clarity's runner together with Parse, so each replay goes through both. Its
 * lines go out through Parse.output, the same way and with the same clock as Parse's own.
 */
public class DotAnalystExtras {
    private final Parse parse;
    private Entity rules; // the game rules proxy
    private int rankedBans = 0; // given so far
    private final Map<Integer, Entity> lane = new HashMap<>(); // lane creeps by handle
    private final Map<Integer, Entity> neutrals = new HashMap<>(); // neutral creeps by handle
    private final Map<Integer, float[]> spawns = new HashMap<>(); // where each neutral creep was first seen
    private Integer creepsAt; // the second creep lines were last written for
    static final float LEFT = 2, NEAR = 8; // map cells: a neutral creep this far from its spawn; a lane creep this near it

    public DotAnalystExtras(Parse parse) {
        this.parse = parse;
    }

    @OnEntityCreated(classPattern = "CDOTAGamerulesProxy")
    public void onRulesCreated(Context ctx, Entity e) {
        rules = e;
    }

    @OnEntityDeleted(classPattern = "CDOTAGamerulesProxy")
    public void onRulesDeleted(Context ctx, Entity e) {
        if (rules == e) rules = null;
    }

    @OnEntityCreated(classPattern = "CDOTA_BaseNPC_Creep_(Lane|Siege)")
    public void onLaneCreepCreated(Context ctx, Entity e) {
        lane.put(e.getHandle(), e);
    }

    @OnEntityCreated(classPattern = "CDOTA_BaseNPC_Creep_Neutral")
    public void onNeutralCreated(Context ctx, Entity e) {
        neutrals.put(e.getHandle(), e);
    }

    @OnEntityDeleted(classPattern = "CDOTA_BaseNPC_Creep_(Lane|Siege|Neutral)")
    public void onCreepDeleted(Context ctx, Entity e) {
        lane.remove(e.getHandle());
        neutrals.remove(e.getHandle());
        spawns.remove(e.getHandle());
    }

    /** Where a unit stands, in map cells as odota's interval lines give heroes; null when it has no position. */
    private float[] place(Entity e) {
        Integer cx = parse.getEntityProperty(e, "CBodyComponent.m_cellX", null);
        Integer cy = parse.getEntityProperty(e, "CBodyComponent.m_cellY", null);
        Float vx = parse.getEntityProperty(e, "CBodyComponent.m_vecX", null);
        Float vy = parse.getEntityProperty(e, "CBodyComponent.m_vecY", null);
        return cx == null || cy == null || vx == null || vy == null ? null : new float[] {cx + vx / 128, cy + vy / 128};
    }

    private boolean alive(Entity e) {
        Integer state = parse.getEntityProperty(e, "m_lifeState", null);
        return state != null && state == 0;
    }

    private void creepLine(String unit, Entity e, float[] at) {
        Entry line = new Entry(parse.time);
        line.type = "creep";
        line.unit = unit;
        line.team = parse.getEntityProperty(e, "m_iTeamNum", null);
        line.ehandle = e.getHandle();
        line.x = at[0];
        line.y = at[1];
        parse.output(line);
    }

    /**
     * Once a second: a creep line (unit lane or neutral, team, ehandle, x, y) for each living neutral creep at least
     * LEFT cells from where it was first seen, and each living lane creep within NEAR cells of one of those. What
     * dotanalyst/derive.py's pulls are worked out from. Needs odota's entity filter off (dotanalyst/parser.py): it
     * leaves creeps out otherwise.
     */
    private void creeps() {
        if (parse.time == null || parse.time.equals(creepsAt)) {
            return;
        }
        creepsAt = parse.time;
        List<float[]> away = new ArrayList<>();
        for (Map.Entry<Integer, Entity> n : neutrals.entrySet()) {
            float[] at = place(n.getValue());
            if (at == null || !alive(n.getValue())) {
                continue;
            }
            float[] spawn = spawns.computeIfAbsent(n.getKey(), k -> at);
            if (Math.hypot(at[0] - spawn[0], at[1] - spawn[1]) >= LEFT) {
                creepLine("neutral", n.getValue(), at);
                away.add(at);
            }
        }
        if (away.isEmpty()) {
            return;
        }
        for (Entity e : lane.values()) {
            float[] at = place(e);
            if (at != null && alive(e) && away.stream().anyMatch(n -> Math.hypot(at[0] - n[0], at[1] - n[1]) <= NEAR)) {
                creepLine("lane", e, at);
            }
        }
    }

    /**
     * Ranked All Pick keeps its bans in m_vecNewBannedHeroes: 16 as the draft starts, then any hero two players
     * picked at once. odota's draft code reads only the older ban slots, which ranked games leave empty, and Steam's
     * answer lists only some of the 16: each one becomes a ranked_ban line (hero_id, value = the pick phase), see
     * dotanalyst/derive.py.
     */
    @UsesEntities
    @OnTickStart
    public void onTickStart(Context ctx, boolean synthetic) {
        creeps();
        Integer state = parse.getEntityProperty(rules, "m_pGameRules.m_nGameState", null);
        if (state == null || state != 2) { // 2: hero selection
            return;
        }
        Number bans = parse.getEntityProperty(rules, "m_pGameRules.m_vecNewBannedHeroes", null);
        for (int i = rankedBans; bans != null && i < bans.intValue(); i++) {
            Number hero = parse.getEntityProperty(rules, "m_pGameRules.m_vecNewBannedHeroes.%i", i);
            if (hero == null || hero.intValue() <= 0) {
                break;
            }
            Entry ban = new Entry(parse.time);
            ban.type = "ranked_ban";
            ban.hero_id = hero.intValue();
            Number phase = parse.getEntityProperty(rules, "m_pGameRules.m_nAllDraftPhase", null);
            ban.value = phase == null ? null : phase.intValue();
            parse.output(ban);
            rankedBans = i + 1;
        }
    }
}
