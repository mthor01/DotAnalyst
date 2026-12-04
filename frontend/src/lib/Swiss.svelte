<script lang="ts">
  import type { Snippet } from 'svelte'
  import type { LpSwiss } from './leagues'

  // a Swiss stage from Liquipedia (lp_structure.swiss_rows): the table, then per round the score above the opponent
  let { stage, logo, team }: { stage: LpSwiss; logo: (teamId: number) => string | null; team: Snippet<[number, string | null]> } = $props()

  const rate = (r: number | null) => (r === null ? '–' : `${Math.round(r * 100)}%`)
  const hide = (e: Event) => ((e.currentTarget as HTMLImageElement).style.visibility = 'hidden')
</script>

<div class="card wide">
  <table>
    <thead>
      <tr>
        <th class="num">#</th><th>Team</th><th class="num">Matches</th><th class="num">Games</th>
        <th class="num"><abbr title="Buchholz: the match wins of every opponent played">BH</abbr></th><th class="num">Game %</th>
        {#each { length: stage.rounds } as _, i (i)}<th class="round">Round {i + 1}</th>{/each}
      </tr>
    </thead>
    <tbody>
      {#each stage.rows as r (r.name)}
        <tr class={r.bg ?? ''}>
          <td class="num muted">{r.rank}</td>
          <td>{@render team(r.team_id, r.name)}</td>
          <td class="num strong">{r.matches[0]} – {r.matches[1]}</td>
          <td class="num">{r.games[0]} – {r.games[1]}</td>
          <td class="num">{r.buchholz}</td>
          <td class="num">{rate(r.game_rate)}</td>
          {#each r.rounds as c, i (i)}
            <td class="round">
              {#if c}
                {@const src = c.opponent.team_id ? logo(c.opponent.team_id) : null}
                <span class="cell" title="Round {i + 1}: {c.won === null ? 'against' : c.won ? 'won against' : 'lost to'} {c.opponent.name}{c.score ? ` ${c.score[0]}:${c.score[1]}` : ''}">
                  <span class="score {c.won === null ? 'open' : c.won ? 'won' : 'lost'}">{c.score ? `${c.score[0]}:${c.score[1]}` : '–'}</span>
                  {#if src}<img {src} alt={c.opponent.name ?? ''} width="24" height="24" loading="lazy" onerror={hide} />{:else}<span class="initials">{(c.opponent.name ?? '?').slice(0, 3)}</span>{/if}
                </span>
              {/if}
            </td>
          {/each}
        </tr>
      {/each}
    </tbody>
  </table>
</div>

<style>
  .wide {
    overflow-x: auto;
  }
  /* the places going up and down, as Liquipedia's bg= says */
  tr.up td:first-child {
    box-shadow: inset 3px 0 0 var(--good);
  }
  tr.down td:first-child {
    box-shadow: inset 3px 0 0 var(--critical);
  }
  .strong {
    font-weight: 600;
  }
  th.round,
  td.round {
    text-align: center;
    min-width: 58px;
  }
  .cell {
    display: inline-flex;
    flex-direction: column;
    align-items: center;
    gap: 3px;
  }
  .score {
    font-size: 11px;
    font-weight: 600;
    padding: 0 5px;
    border-radius: 3px;
    background: var(--raised);
    color: var(--muted);
  }
  .score.won {
    background: color-mix(in srgb, var(--good) 30%, transparent);
    color: var(--text);
  }
  .score.lost {
    background: color-mix(in srgb, var(--critical) 30%, transparent);
    color: var(--text);
  }
  .cell img {
    display: block;
    object-fit: contain;
  }
  .initials {
    font-size: 11px;
    color: var(--muted);
    line-height: 24px;
  }
</style>
