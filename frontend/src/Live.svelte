<script lang="ts">
  import { onDestroy } from 'svelte'
  import { clock, get } from './lib/api'
  import Chart, { type Ink } from './lib/Chart.svelte'
  import { heroIcon, heroName, itemIcon, itemName } from './lib/constants.svelte'
  import Draft from './lib/Draft.svelte'
  import LeadBar from './lib/LeadBar.svelte'
  import MiniMap, { mapX, mapY } from './lib/MiniMap.svelte'

  // a live league game (GET /api/live/<id>, live.look): asked again every REFRESH seconds while the page is open
  type Player = {
    hero_id: number; name: string | null; level: number; kills: number; deaths: number; assists: number; last_hits: number
    denies: number; gpm: number; xpm: number; net_worth: number; gold: number; items: number[]; respawn: number; x: number; y: number
  }
  type Side = {
    team_id: number; name: string | null; logo: string | null; towers: number; barracks: number; picks: number[]; bans: number[]
    players: Player[]
  }
  type Game = {
    match_id: number; league_id: number; league_name: string | null; subscribed: boolean; stream: string | null
    radiant: Side; dire: Side; series: [number, number]; best_of: number; duration: number | null
    score: [number | null, number | null]; drafting: boolean; lead: number | null; delay: number | null
    history: [number, number][]; over?: false
  }
  type Over = { match_id: number; over: true }

  let { id }: { id: string } = $props()
  const REFRESH = 15 // live.FRESH: Steam is asked no more often
  let game = $state<Game | null>(null)
  let over = $state(false)
  let error = $state('')

  async function load() {
    try {
      const got = await get<Game | Over>(`live/${id}`)
      if (got.over) over = true
      else game = got
      error = ''
    } catch (e) {
      error = e instanceof Error ? e.message : String(e)
    }
  }
  load()
  const timer = setInterval(() => !over && load(), REFRESH * 1000)
  onDestroy(() => clearInterval(timer))

  const SIDES = ['radiant', 'dire'] as const
  const teamName = (g: Game, s: (typeof SIDES)[number]) => g[s].name ?? (s === 'radiant' ? 'Radiant' : 'Dire')
  const afterGame = $derived(game?.subscribed ? `#match/${id}` : `https://www.opendota.com/matches/${id}`)
  // Steam lists each side's picks and bans, not the order they came in: the bans, then the picks, side by side
  const draft = $derived(
    game
      ? [false, true].flatMap((pick) => SIDES.flatMap((s) => (pick ? game![s].picks : game![s].bans).map((hero_id) => ({ hero_id, pick, radiant: s === 'radiant' }))))
      : [],
  )
  const k = (n: number) => `${(Math.abs(n) / 1000).toFixed(1)}k`

  function leadChart(history: [number, number][]) {
    return (ink: Ink) => ({
      grid: { left: 48, right: 20, top: 12, bottom: 28 },
      xAxis: {
        type: 'value', min: history[0][0], max: history[history.length - 1][0],
        axisLabel: { color: ink.muted, formatter: (v: number) => clock(Math.floor(v)) },
        axisLine: { show: false }, axisTick: { show: false }, splitLine: { show: false },
      },
      yAxis: { type: 'value', axisLabel: { color: ink.muted, formatter: k }, splitLine: { lineStyle: { color: ink.grid } } },
      tooltip: {
        trigger: 'axis',
        formatter: (p: { data: [number, number] }[]) => `<b>${clock(Math.floor(p[0].data[0]))}</b><br>${p[0].data[1] >= 0 ? 'Radiant' : 'Dire'} ahead by ${k(p[0].data[1])}`,
      },
      series: [{
        type: 'line', showSymbol: false, data: history, lineStyle: { width: 2, color: ink['series-1'] }, itemStyle: { color: ink['series-1'] },
        markLine: { silent: true, symbol: 'none', lineStyle: { color: ink.axis, type: 'solid', width: 1 }, label: { show: false }, data: [{ yAxis: 0 }] },
      }],
    }) // prettier-ignore
  }
</script>

{#snippet logo(s: Side)}
  {#if s.logo}<img src={s.logo} alt="" width="40" height="40" />{:else}<span class="nologo"></span>{/if}
{/snippet}

{#if over}
  <p>This game is over. <a href={afterGame}>See how it ended</a>.</p>
{:else if !game}
  <p class={error ? 'error' : 'muted'}>{error || 'Asking Steam for the game…'}</p>
{:else}
  <p class="muted crumbs">
    <span class="dot-live"></span><a href="#league/{game.league_id}">{game.league_name ?? `League ${game.league_id}`}</a><span>Bo{game.best_of} game {game.series[0] + game.series[1] + 1}</span>
    {#if game.stream}<a class="watch" href={game.stream} target="_blank" rel="noreferrer">Watch</a>{/if}
  </p>
  <header class="head">
    <span class="team">{@render logo(game.radiant)}<strong>{teamName(game, 'radiant')}</strong></span>
    <span class="mid">
      <strong class="score">{game.score[0] ?? 0} : {game.score[1] ?? 0}</strong>
      <span class="muted">{game.drafting ? 'Drafting' : game.duration !== null ? clock(Math.floor(game.duration)) : ''}</span>
    </span>
    <span class="team right"><strong>{teamName(game, 'dire')}</strong>{@render logo(game.dire)}</span>
  </header>
  {#if game.lead !== null}<div class="bar"><LeadBar lead={game.lead} /></div>{/if}
  <p class="muted small">
    Series {game.series[0]} – {game.series[1]}. Towers standing {game.radiant.towers} – {game.dire.towers}, barracks {game.radiant.barracks} – {game.dire.barracks}.
    {#if game.delay}Steam shows the game {game.delay / 60 >= 1 ? `${Math.round(game.delay / 60)} minutes` : `${game.delay} seconds`} behind, as the stream does.{/if}
    {#if error}<span class="error">The last look failed ({error}); this is the one before.</span>{/if}
  </p>

  <div class="sides">
    {#each SIDES as s (s)}
      <section class="card board">
        <h3 class={s}>{teamName(game, s)}</h3>
        <table>
          <thead>
            <tr><th>Hero</th><th class="num">Lvl</th><th class="num">K / D / A</th><th class="num">LH / DN</th><th class="num">GPM / XPM</th><th class="num">Net worth</th><th>Items</th></tr>
          </thead>
          <tbody>
            {#each game[s].players as p, i (i)}
              <tr class:dead={p.respawn > 0}>
                <td class="hero">
                  <img src={heroIcon(p.hero_id)} alt={heroName(p.hero_id)} title={heroName(p.hero_id)} width="32" height="32" />
                  <span class="who">{p.name ?? heroName(p.hero_id)}{#if p.respawn > 0}<span class="muted respawn">dead, {p.respawn}s</span>{/if}</span>
                </td>
                <td class="num">{p.level}</td>
                <td class="num">{p.kills} / {p.deaths} / {p.assists}</td>
                <td class="num">{p.last_hits} / {p.denies}</td>
                <td class="num">{p.gpm} / {p.xpm}</td>
                <td class="num">{p.net_worth.toLocaleString('en-GB')}</td>
                <td class="items">{#each p.items as item, j (j)}<img src={itemIcon(item)} alt={itemName(item)} title={itemName(item)} width="30" height="22" />{/each}</td>
              </tr>
            {/each}
          </tbody>
        </table>
      </section>
    {/each}
  </div>

  <div class="lower">
    {#if game.radiant.players.length || game.dire.players.length}
      <section>
        <h3>Map</h3>
        <MiniMap label="Map of where each hero is now">
          {#snippet children(size)}
            {#each SIDES as s (s)}
              {#each game![s].players.filter((p) => p.respawn <= 0) as p, i (i)}
                {@const icon = size * 0.045}
                <g class="onmap {s}">
                  <title>{heroName(p.hero_id)}{p.name ? `, ${p.name}` : ''}</title>
                  <circle cx={mapX(p.x)} cy={mapY(p.y)} r={icon * 0.62} stroke-width={icon * 0.1} />
                  <image href={heroIcon(p.hero_id)} x={mapX(p.x) - icon / 2} y={mapY(p.y) - icon / 2} width={icon} height={icon} />
                </g>
              {/each}
            {/each}
          {/snippet}
        </MiniMap>
      </section>
    {/if}
    <section>
      {#if game.history.length > 1}
        <h3>Net worth lead</h3>
        <p class="muted">Above zero Radiant is ahead, below zero Dire. Kept from when this page was first opened.</p>
        <div class="card chart"><Chart option={leadChart(game.history)} height={240} label="Radiant's net worth lead over Dire while the page was open" /></div>
      {/if}
      {#if draft.length}
        <h3>{game.drafting ? 'Drafting' : 'Draft'}</h3>
        <Draft {draft} captains={false} />
      {/if}
    </section>
  </div>
{/if}

<style>
  .crumbs {
    display: flex;
    align-items: center;
    gap: 6px;
    margin-bottom: 6px;
  }
  .crumbs {
    max-width: none;
  }
  .respawn {
    margin-left: 6px;
  }
  .watch {
    margin-left: auto;
    font-weight: 600;
  }
  .dot-live {
    width: 7px;
    height: 7px;
    border-radius: 50%;
    background: var(--good);
  }
  .head {
    display: grid;
    grid-template-columns: minmax(0, 1fr) auto minmax(0, 1fr);
    align-items: center;
    gap: 18px;
  }
  .team {
    display: flex;
    align-items: center;
    gap: 10px;
    font-size: 18px;
    min-width: 0;
  }
  .team.right {
    justify-content: flex-end;
  }
  .team img,
  .nologo {
    width: 40px;
    height: 40px;
    object-fit: contain;
    flex: none;
  }
  .mid {
    display: flex;
    flex-direction: column;
    align-items: center;
  }
  .score {
    font-size: 30px;
    font-variant-numeric: tabular-nums;
  }
  .bar {
    max-width: 520px;
    margin: 8px auto 0;
  }
  .small {
    font-size: 13px;
  }
  .sides {
    display: grid;
    grid-template-columns: repeat(auto-fit, minmax(560px, 1fr));
    gap: 14px;
    margin-top: 14px;
  }
  .board {
    overflow-x: auto;
  }
  .board h3 {
    margin: 0 0 8px;
  }
  h3.radiant {
    color: var(--radiant);
  }
  h3.dire {
    color: var(--dire);
  }
  .hero {
    display: flex;
    align-items: center;
    gap: 8px;
  }
  .who {
    white-space: nowrap;
  }
  tr.dead .hero img {
    filter: grayscale(1);
    opacity: 0.6;
  }
  .items {
    white-space: nowrap;
  }
  .items img {
    margin-right: 2px;
    border-radius: 2px;
  }
  .lower {
    display: grid;
    grid-template-columns: minmax(300px, 440px) minmax(0, 1fr);
    gap: 24px;
    align-items: start;
  }
  @media (max-width: 900px) {
    .lower {
      grid-template-columns: minmax(0, 1fr);
    }
  }
  .onmap circle {
    fill: var(--page);
  }
  .onmap.radiant circle {
    stroke: var(--radiant);
  }
  .onmap.dire circle {
    stroke: var(--dire);
  }
</style>
