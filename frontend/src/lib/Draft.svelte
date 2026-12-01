<script lang="ts">
  import { heroName, heroPortrait } from './constants.svelte'

  type Turn = { hero_id: number; pick: boolean; radiant: boolean | null; n: number }
  /** captains: the draft as the game shows it: Radiant's heroes left, Dire's right, the turn numbers down the middle;
   *  otherwise the bans, then the picks by pick phase. notes: a word under each side's name. wide: a captains draft
   *  laid out left to right, Radiant's turns above Dire's, for a page that has the whole width for it. fewBans: a
   *  ranked game whose bans are Steam's, which lists only some of the 16. */
  let { draft, captains, notes, wide = false, fewBans = false }: {
    draft: { hero_id: number; pick: boolean; radiant: boolean | null }[]; captains: boolean; notes?: [string, string]; wide?: boolean; fewBans?: boolean
  } = $props()
  const bans = $derived(draft.filter((d) => !d.pick))
  /** Ranked All Pick picks in three phases: two heroes a side, two more, then one. Picks that do not fall that way
   *  (another mode, a game without ten picks) stay one list. */
  const phases = $derived.by(() => {
    const picks = draft.filter((d) => d.pick)
    const split = [picks.slice(0, 4), picks.slice(4, 8), picks.slice(8)]
    const fits = picks.length === 10 && split.every((phase, i) => phase.filter((d) => d.radiant).length === (i < 2 ? 2 : 1))
    return fits ? split : [picks]
  })

  const turns = $derived<Turn[]>(draft.map((d, i) => ({ ...d, n: i + 1 })))
  /** A turn shares its row with the next when that is the other side's turn of the same kind (both picks or both
   *  bans), as in the game. */
  const rows = $derived.by(() => {
    const out: Turn[][] = []
    for (let i = 0; i < turns.length; i++) {
      const [a, b] = [turns[i], turns[i + 1]]
      out.push(b && b.radiant !== a.radiant && b.pick === a.pick ? [a, turns[++i]] : [a])
    }
    return out
  })
  const what = (t: Turn) => `${t.n}. ${t.radiant ? 'Radiant' : 'Dire'} ${t.pick ? 'pick' : 'ban'}: ${heroName(t.hero_id)}`
</script>

{#if captains && wide}
  <!-- one column per row of the tall layout: a turn and, when the other side answers in kind, its answer -->
  <ol class="across" aria-label="Picks and bans in draft order" style="--turns: {rows.length}">
    <li class="side radiant">Radiant</li>
    <li class="side dire">Dire</li>
    {#each rows as row, c}
      {#each row as t}
        <li class="turn" class:dire={!t.radiant} class:ban={!t.pick} style="grid-column: {c + 2}">
          <img src={heroPortrait(t.hero_id)} alt={what(t)} title={what(t)} loading="lazy" />
          <span>{t.n}</span>
        </li>
      {/each}
    {/each}
  </ol>
{:else if captains}
  <div class="cm">
    <p class="sides">
      <b class="radiant">Radiant{#if notes}<small>{notes[0]}</small>{/if}</b>
      <b class="dire">Dire{#if notes}<small>{notes[1]}</small>{/if}</b>
    </p>
    <ol aria-label="Picks and bans in draft order">
      {#each rows as row}
        <li>
          {#each row as t, k}
            <img class="hero" class:dire={!t.radiant} class:ban={!t.pick} src={heroPortrait(t.hero_id)} alt={what(t)} title={what(t)} loading="lazy" />
            <span class="n" class:dire={!t.radiant} class:second={k === 1}>{t.n}</span>
          {/each}
        </li>
      {/each}
    </ol>
  </div>
{:else}
  <!-- the bans, then a box per pick phase with Radiant's picks left and Dire's right -->
  <div class="phases">
    <section class="box bans">
      <h4>Bans</h4>
      {#if bans.length}
        <ul aria-label="Banned heroes">
          {#each bans as b}
            <li class="banned"><img src={heroPortrait(b.hero_id)} alt="Banned: {heroName(b.hero_id)}" title="Banned: {heroName(b.hero_id)}" loading="lazy" /></li>
          {/each}
        </ul>
      {:else}
        <p class="muted">No bans</p>
      {/if}
      {#if fewBans}<p class="muted note">Steam lists only {bans.length} of a ranked game's 16 bans; the rest come from the replay, for replays parsed since December 2026.</p>{/if}
    </section>
    {#each phases as phase, i}
      <section class="box">
        <h4>{phases.length > 1 ? `Pick phase ${i + 1}` : 'Picks'}</h4>
        <div class="sides">
          {#each [true, false] as radiant}
            <ol aria-label="{radiant ? 'Radiant' : 'Dire'} picks">
              {#each phase.filter((d) => d.radiant === radiant) as d}
                <li class:dire={!radiant}><img src={heroPortrait(d.hero_id)} alt="{radiant ? 'Radiant' : 'Dire'}: {heroName(d.hero_id)}" title="{radiant ? 'Radiant' : 'Dire'}: {heroName(d.hero_id)}" loading="lazy" /></li>
              {/each}
            </ol>
          {/each}
        </div>
      </section>
    {/each}
  </div>
{/if}

<style>
  /* columns: Radiant's heroes, the turn numbers, Dire's heroes; as tall as its grid row when it has one */
  .cm {
    --box: 60px;
    display: flex;
    flex-direction: column;
    gap: 8px;
    width: fit-content;
    box-sizing: border-box;
    padding: 10px 12px;
    border-radius: 6px;
    background:
      linear-gradient(90deg, color-mix(in srgb, var(--radiant) 20%, transparent), transparent 40%),
      linear-gradient(270deg, color-mix(in srgb, var(--dire) 10%, transparent), transparent 40%),
      var(--surface);
  }
  .across {
    display: grid;
    grid-template-columns: auto repeat(var(--turns), minmax(52px, 1fr));
    gap: 6px 4px;
    overflow-x: auto;
    margin: 0;
    padding: 12px 14px;
    list-style: none;
    border-radius: 6px;
    background:
      linear-gradient(180deg, color-mix(in srgb, var(--radiant) 16%, transparent), transparent 50%),
      linear-gradient(0deg, color-mix(in srgb, var(--dire) 10%, transparent), transparent 50%),
      var(--surface);
  }
  .across .side {
    grid-column: 1;
    align-self: center;
    padding-right: 10px;
    font-size: 13px;
    font-weight: 700;
    letter-spacing: 0.08em;
  }
  .across .radiant {
    color: var(--radiant);
  }
  .across .dire {
    grid-row: 2;
    color: var(--text-2);
  }
  /* Radiant's hero over its number, Dire's number over its hero, so the numbers meet in the middle */
  .turn {
    grid-row: 1;
    display: flex;
    flex-direction: column;
    justify-content: end;
    align-items: center;
    gap: 3px;
    font-size: 11px;
    color: var(--muted);
  }
  .turn.dire {
    grid-row: 2;
    flex-direction: column-reverse;
  }
  .turn img {
    width: 100%;
    aspect-ratio: 16 / 9;
    border: 1px solid var(--axis);
    border-radius: 3px;
    background: #000;
  }
  .turn.ban img {
    width: 75%;
    filter: grayscale(1);
    opacity: 0.55;
  }

  .sides,
  .cm li {
    display: grid;
    grid-template-columns: var(--box) 28px var(--box);
    column-gap: 10px;
  }
  .sides {
    margin: 0;
    font-size: 13px;
    line-height: 1.3;
    letter-spacing: 0.08em;
    text-align: center;
  }
  .sides b {
    display: flex;
    flex-direction: column;
  }
  .sides .radiant {
    color: var(--radiant);
    text-shadow: 0 0 8px color-mix(in srgb, var(--radiant) 60%, transparent);
  }
  .sides .dire {
    grid-column: 3;
    color: var(--text-2);
  }
  .sides small {
    font-weight: normal;
    letter-spacing: 0;
    color: var(--muted);
  }
  .cm ol {
    flex: 1;
    display: flex;
    flex-direction: column;
    justify-content: space-between;
    gap: 3px;
    margin: 0;
    padding: 0;
    list-style: none;
  }
  .hero {
    grid-row: 1;
    grid-column: 1;
    justify-self: end;
    width: var(--box);
    aspect-ratio: 16 / 9;
    border: 1px solid var(--axis);
    border-radius: 3px;
    background: #000;
    box-shadow: 0 1px 3px rgb(0 0 0 / 0.5);
  }
  .hero.dire {
    grid-column: 3;
    justify-self: start;
  }
  .hero.ban {
    width: calc(var(--box) * 0.75);
    align-self: center;
    filter: grayscale(1);
    opacity: 0.55;
  }
  .n {
    position: relative;
    grid-row: 1;
    grid-column: 2;
    justify-self: center;
    align-self: center;
    font-size: 11px;
    line-height: 1;
    color: var(--muted);
  }
  /* in a row of two, the first number sits at the top and the second at the bottom */
  li:has(.second) .n {
    align-self: start;
  }
  li .n.second {
    align-self: end;
  }
  /* a short line joins each number to its hero */
  .n::before {
    content: '';
    position: absolute;
    top: 50%;
    width: 12px;
    border-top: 1px solid var(--axis);
    right: calc(100% + 2px);
  }
  .n.dire::before {
    left: calc(100% + 2px);
    right: auto;
  }

  /* the bans take what width there is, the pick phases only what their two columns need */
  .phases {
    display: flex;
    flex-wrap: wrap;
    gap: 8px;
  }
  .box {
    flex: none;
    padding: 8px 12px 12px;
    border-radius: 6px;
    background: var(--surface);
  }
  .box.bans {
    flex: 1 1 300px;
  }
  .box h4 {
    margin: 0 0 8px;
    font-size: 13px;
    font-weight: 400;
    color: var(--text-2);
  }
  .phases ul,
  .phases ol {
    display: flex;
    flex-wrap: wrap;
    gap: 6px;
    margin: 0;
    padding: 0;
    list-style: none;
  }
  .phases img {
    display: block;
    width: 56px;
    aspect-ratio: 16 / 9;
    border-radius: 3px;
    background: #000;
  }
  /* a ban: grey, struck through from corner to corner */
  .banned {
    position: relative;
  }
  .banned img {
    filter: grayscale(1);
    opacity: 0.55;
  }
  .banned::after {
    content: '';
    position: absolute;
    inset: 0;
    background: linear-gradient(
      to top right,
      transparent calc(50% - 1.5px),
      var(--dire) calc(50% - 1.5px),
      var(--dire) calc(50% + 1.5px),
      transparent calc(50% + 1.5px)
    );
    pointer-events: none;
  }
  .note {
    margin: 8px 0 0;
    font-size: 12px;
  }
  /* Radiant's column, then Dire's; the side as a bar under each hero */
  .sides {
    display: grid;
    grid-template-columns: repeat(2, 56px);
    gap: 10px;
  }
  .sides ol {
    flex-direction: column;
  }
  .sides img {
    border-bottom: 3px solid var(--radiant);
  }
  .sides li.dire img {
    border-bottom-color: var(--dire);
  }
</style>
