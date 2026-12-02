package opendota;

import skadistats.clarity.model.Entity;
import skadistats.clarity.processor.entities.OnEntityCreated;
import skadistats.clarity.processor.entities.OnEntityDeleted;
import skadistats.clarity.processor.entities.UsesEntities;
import skadistats.clarity.processor.reader.OnTickStart;
import skadistats.clarity.processor.runner.Context;

/**
 * DotAnalyst's additions to odota's parser, kept apart from its code: packaging\build_parser.ps1 copies this file
 * next to Parse.java and hands it to clarity's runner together with Parse, so each replay goes through both. Its
 * lines go out through Parse.output, the same way and with the same clock as Parse's own.
 */
public class DotAnalystExtras {
    private final Parse parse;
    private Entity rules; // the game rules proxy
    private int rankedBans = 0; // given so far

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

    /**
     * Ranked All Pick keeps its bans in m_vecNewBannedHeroes: 16 as the draft starts, then any hero two players
     * picked at once. odota's draft code reads only the older ban slots, which ranked games leave empty, and Steam's
     * answer lists only some of the 16: each one becomes a ranked_ban line (hero_id, value = the pick phase), see
     * dotanalyst/derive.py.
     */
    @UsesEntities
    @OnTickStart
    public void onTickStart(Context ctx, boolean synthetic) {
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
