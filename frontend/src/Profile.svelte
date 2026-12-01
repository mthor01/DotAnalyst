<script lang="ts">
  import About from './lib/About.svelte'
  import { EVEN, clock, get, percent, type Account, type MatchRow, type WardSpot } from './lib/api'
  import { heroIcon, heroName, heroPortrait } from './lib/constants.svelte'
  import Experimental from './lib/Experimental.svelte'
  import Heroes from './Heroes.svelte'
  import Match from './Match.svelte'
  import Matches from './Matches.svelte'
  import Teammates from './Teammates.svelte'
  import RoleWheel, { tally } from './lib/RoleWheel.svelte'
  import WardHeat, { HOW } from './lib/WardHeat.svelte'
  import WinRate from './lib/WinRate.svelte'
  import Count from './lib/Count.svelte'
  import { prefs, shownTab } from './lib/settings.svelte'

  let {
    query,
    account,
    accounts,
    onaccount,
    tab,
    ontracked,
    onshown,
    positions,
    onpositions,
  }: {
    query: string
    account: Account | undefined
    accounts: Account[] // the tracked ones, for the picker in the heading
    onaccount: (id: string) => void
    tab: string
    ontracked: () => void
    onshown: (shown: { games: number; parsed: number } | null) => void // for the filter panel's count
    positions: (1 | 2 | 3 | 4 | 5)[] // the Role filter's
    onpositions: (positions: (1 | 2 | 3 | 4 | 5)[]) => void
  } = $props()

  const TABS = { overview: 'Overview', matches: 'Matches', heroes: 'Heroes', laning: 'Laning', warding: 'Warding', teammates: 'Teammates' }
  // a tab hidden on the Design page gives way to the first one shown
  // ---- the account picker: the main profile from the settings first, each account with its Steam picture (which a
  // native select cannot show, so the list is the page's own)
  const isMain = (a: Account) => String(a.account_id) === prefs.s?.main_account
  const picks = $derived([...accounts].sort((a, b) => +isMain(b) - +isMain(a)))
  let picking = $state(false)
  /** The open list: the keyboard starts on the account shown, the arrows move through it, and Escape or a click
   *  outside closes it. */
  function pickList(list: HTMLElement) {
    const items = () => [...list.querySelectorAll('button')]
    ;(list.querySelector<HTMLElement>('[aria-current]') ?? items()[0])?.focus()
    const away = (e: PointerEvent) => {
      if (!list.parentElement!.contains(e.target as Node)) picking = false
    }
    const key = (e: KeyboardEvent) => {
      if (e.key === 'Escape') (picking = false), list.parentElement!.querySelector<HTMLElement>('.name')?.focus()
      if (e.key !== 'ArrowDown' && e.key !== 'ArrowUp') return
      e.preventDefault()
      const all = items()
      const at = all.indexOf(document.activeElement as HTMLButtonElement)
      all[(at + (e.key === 'ArrowDown' ? 1 : all.length - 1)) % all.length]?.focus()
    }
    document.addEventListener('pointerdown', away)
    document.addEventListener('keydown', key)
    return {
      destroy() {
        document.removeEventListener('pointerdown', away)
        document.removeEventListener('keydown', key)
      },
    }
  }

  const shown = $derived(shownTab('profile', Object.keys(TABS) as (keyof typeof TABS)[], tab in TABS ? (tab as keyof typeof TABS) : 'overview'))
  // the server narrows to every filter, the role, the queue and the number of matches among them; newest first
  let recent = $state<MatchRow[]>([])
  let wards = $state.raw<WardSpot[]>([]) // of the same matches
  let error = $state('')

  $effect(() => {
    let current = true
    Promise.all([get<MatchRow[]>('matches', query), get<typeof wards>('wards', query)]).then(
      ([found, placed]) => current && ((recent = found), (wards = placed), (error = '')),
      (e) => current && (error = e.message),
    )
    return () => (current = false)
  })
  // the Overview averages' trend: as many matches as shown, under the same filters, from before the oldest one shown
  let before = $state.raw<MatchRow[]>([])
  $effect(() => {
    const oldest = recent.at(-1)
    before = []
    if (shown !== 'overview' || !oldest) return
    let current = true
    const params = new URLSearchParams(query)
    const day = new Date(oldest.start_time * 1000)
    day.setDate(day.getDate() - 1)
    // shortcut: the API filters by whole days, so earlier matches on the oldest one's day are left out of both sets; a start_time bound if that matters
    params.delete('date_from')
    params.set('date_to', day.toLocaleDateString('en-CA'))
    params.set('last', String(recent.length))
    get<MatchRow[]>('matches', params.toString()).then((found) => current && (before = found), () => {})
    return () => (current = false)
  })
  // the same matches over every role, for the role wheel to turn from all roles to the picked ones; the main fetch reports errors
  let everyRole = $state.raw<MatchRow[]>([])
  const roleless = $derived(new URLSearchParams([...new URLSearchParams(query)].filter(([k]) => k !== 'position')).toString())
  $effect(() => {
    let current = true
    get<MatchRow[]>('matches', roleless).then((found) => current && (everyRole = found), () => {})
    return () => (current = false)
  })

  const TOP_HEROES = 10
  const LANES = 5 // matches in the best and in the worst lanes
  const wins = $derived(recent.filter((r) => r.win).length)
  const share = (part: number) => `${percent(part, recent.length)}%`
  const date = (seconds: number) => new Date(seconds * 1000).toLocaleDateString('en-GB', { dateStyle: 'medium' })

  const heroes = $derived(tally(recent))
  const roles = $derived(recent.map((r) => ({ ...r, role: r.position ?? ('none' as const) })))
  const allRoles = $derived(everyRole.map((r) => ({ ...r, role: r.position ?? ('none' as const) })))
  const FORM = 15 // results in the Form card
  let heroOpen = $state(0) // the hero a click in the Overview's table opens on the Heroes tab
  const form = $derived(recent.slice(0, FORM).reverse())
  const formWins = $derived(form.filter((r) => r.win).length)

  const signed = (n: number) => `${n > 0 ? '+' : ''}${Math.round(n).toLocaleString('en-GB')}`
  const note = (r: MatchRow) =>
    `${heroName(r.hero_id)}, ${date(r.start_time)}: ${r.win ? 'won' : 'lost'}` +
    (r.lane_nw_diff === null ? '' : `, lane ${signed(r.lane_nw_diff)} net worth at 10:00`)

  const parsed = $derived(recent.filter((r) => r.replay_state === 'parsed').length)
  $effect(() => {
    onshown({ games: recent.length, parsed })
    return () => onshown(null) // gone with the page, so another page's panel shows no stale count
  })
  const kda = $derived([mean(recent.map((r) => r.kills)), mean(recent.map((r) => r.deaths)), mean(recent.map((r) => r.assists))])
  /** The mean of a replay stat over the matches that have it, null with none */
  function mean(values: (number | null)[]) {
    const known = values.filter((v) => v !== null)
    return known.length ? known.reduce((a, b) => a + b, 0) / known.length : null
  }
  // ---- warding: per match over the matches with a parsed replay; placed and dewarded come from the wards themselves
  const placed = (kind: string) => wards.filter((w) => w.type === kind)
  /** percent of the player's wards of a kind the enemy destroyed, null with none placed */
  const dewarded = (kind: string) => {
    const all = placed(kind)
    return all.length ? (100 * all.filter((w) => w.killed).length) / all.length : null
  }
  // the map and its controls are two WardHeats bound together, so the controls can stand in a column beside the map
  let heat = $state({ periods: [true, true, true, true, true], share: 0, chosen: [] as string[], moved: null })
  const wardLists = $derived([
    ['Observers', [
      ['Placed', parsed ? placed('obs').length / parsed : null, 'tenths'],
      ['Uptime', mean(recent.map((r) => r.obs_lifetime)), 'clock'],
      ['Dewarded by the enemy', dewarded('obs'), 'percent'],
    ]],
    ['Sentries', [
      ['Placed', parsed ? placed('sen').length / parsed : null, 'tenths'],
      ['Dewarded by the enemy', dewarded('sen'), 'percent'],
    ]],
    ['Enemy wards destroyed', [
      ['Observers', mean(recent.map((r) => r.obs_destroyed)), 'tenths'],
      ['Sentries', mean(recent.map((r) => r.sen_destroyed)), 'tenths'],
    ]],
  ] as const) // prettier-ignore

  /** The "?" beside a stat of the Laning and Warding lists that needs more than its name, by `list title: label` */
  const PER_MATCH = 'per match, averaged over the selected matches with a parsed replay'
  const EXPLAIN: Record<string, string> = {
    'Observers: Placed': `Observer wards you placed ${PER_MATCH}.`,
    'Observers: Uptime': 'How long your observers stood on average, until they expired or the enemy destroyed them. One still standing when the game ended is left out.',
    'Observers: Dewarded by the enemy': 'The share of all the observers you placed in the selected matches that the enemy destroyed.',
    'Sentries: Placed': `Sentry wards you placed ${PER_MATCH}.`,
    'Sentries: Dewarded by the enemy': 'The share of all the sentries you placed in the selected matches that the enemy destroyed.',
    'Enemy wards destroyed: Observers': `Enemy observers you destroyed ${PER_MATCH}.`,
    'Enemy wards destroyed: Sentries': `Enemy sentries you destroyed ${PER_MATCH}.`,
    'Farm: Camps pulled': 'Camps you pulled into your lane creeps before 10:00, per match. The replay has no record of a pull: it is worked out from lane creeps and neutral creeps killing each other.',
    'Fights: Kills': 'Your kills before 10:00, per match.',
    'Fights: Deaths': 'Your deaths before 10:00, per match.',
    'Fights: Damage dealt': 'What your hero dealt to enemy heroes in the first 10 minutes, per match.',
    'Fights: Damage taken': 'What your hero took from enemy heroes in the first 10 minutes, per match.',
    'Your lane vs the enemy lane: Net worth lead': 'Net worth of your side in your lane minus that of the enemies in it, at 10:00. Above +500 counts as a won lane, below −500 as a lost one.',
    'Your lane vs the enemy lane: Last-hit lead': 'Last hits of your side in your lane minus those of the enemies in it, at 10:00.',
    'Your lane vs the enemy lane: Deny lead': 'Denies of your side in your lane minus those of the enemies in it, at 10:00.',
    "Your lane vs the enemy lane: Your lane's damage": 'What you and your lane partners dealt to enemy heroes by 10:00, per match.',
    "Your lane vs the enemy lane: Enemy lane's damage": 'What the enemies in your lane dealt to your side by 10:00, per match.',
  }

  // ---- averages at the bottom of the Overview, in sections, each with its spread and its trend
  const FEW = 10 // a stat over fewer matches than this is dimmed as rough, and gets no trend
  /** `better` 1 when more is better, -1 when less is, neither gets no colour; `replay` stats are null without a parsed replay */
  type Stat = { label: string; of: (r: MatchRow) => number | null; show: (v: number) => string; better?: 1 | -1; signed?: true; replay?: true; why?: string }
  const one = (v: number) => v.toFixed(1)
  const whole = (v: number) => Math.round(v).toLocaleString('en-GB')
  const pct = (v: number) => `${Math.round(100 * v)}%`
  const lead = (digits: number) => (v: number) => {
    const t = Math.abs(v).toFixed(digits)
    return Number(t) === 0 ? t : `${v > 0 ? '+' : '−'}${t}`
  }
  const stat = (label: string, key: keyof MatchRow, show = one, more?: Partial<Stat>): Stat => ({ label, of: (r) => r[key] as number | null, show, ...more })
  const SECTIONS: [string, Stat[]][] = [
    ['Economy', [
      stat('Gold per minute', 'gold_per_min', whole, { better: 1 }),
      stat('Experience per minute', 'xp_per_min', whole, { better: 1 }),
      stat('Camps stacked', 'camps_stacked', one, { replay: true, why: 'Camps you stacked per match, as the replay counts them.' }),
    ]],
    ['Laning at 10:00, vs the enemy lane', [
      stat('Last hits', 'lane_cs_diff', lead(1), { better: 1, signed: true, replay: true, why: 'Last hits of your side in your lane minus those of the enemies in it, at 10:00.' }),
      stat('Net worth', 'lane_nw_diff', lead(0), { better: 1, signed: true, replay: true, why: 'Net worth of your side in your lane minus that of the enemies in it, at 10:00.' }),
      stat('Denies', 'lane_dn_diff', lead(1), { better: 1, signed: true, replay: true, why: 'Denies of your side in your lane minus those of the enemies in it, at 10:00.' }),
    ]],
    ['Fights', [
      stat('Kill participation', 'kill_participation', pct, { better: 1, replay: true, why: "Your kills and assists as a share of your team's kills, per match." }),
      stat('Teamfights taken part in', 'fight_participation', pct, { better: 1, replay: true, why: 'The share of a match’s teamfights (three or more deaths less than 15 seconds apart) in which you dealt or took hero damage or died.' }),
      stat('Deaths outside teamfights', 'deaths_outside_fights', one, { better: -1, replay: true, why: 'Deaths per match that were not part of a teamfight: mostly getting caught alone.' }),
    ]],
  ] // prettier-ignore

  /** A stat over some matches: its average, median, lowest and highest, and how many matches have it */
  function summary(rows: MatchRow[], s: Stat) {
    const v = rows.map(s.of).filter((x) => x !== null).sort((a, b) => a - b)
    if (!v.length) return null
    const median = v.length % 2 ? v[(v.length - 1) / 2] : (v[v.length / 2 - 1] + v[v.length / 2]) / 2
    return { value: v.reduce((a, b) => a + b, 0) / v.length, median, low: v[0], high: v.at(-1)!, n: v.length }
  }
  /** What a stat's cell shows: the value, a ▲/▼ against the matches before, and the hover text */
  function describe(stat: Stat) {
    const now = summary(recent, stat)
    if (!now) return { value: '–', tone: '', rough: false, trend: null, title: '' }
    const rough = now.n < FEW
    const game = (x: number) => stat.show(x).replace(/\.0$/, '') // single games are whole counts
    const [best, worst] = stat.better === -1 ? [now.low, now.high] : [now.high, now.low]
    const words = stat.better ? ['best game', 'worst'] : ['most in a game', 'fewest']
    const lines = [
      ...(rough ? [`Only ${now.n} parsed matches have this, so it is a rough number.`] : []),
      `Average over ${now.n} ${stat.replay ? 'parsed ' : ''}matches; median ${game(now.median)}, ${words[0]} ${game(best)}, ${words[1]} ${game(worst)}`,
    ]
    let trend: { up: boolean; text: string; tone: string } | null = null
    const was = before.length >= FEW ? summary(before, stat) : null
    if (was && was.n >= FEW && !rough) {
      lines.push(`The ${before.length} matches before these: ${stat.show(was.value)}`)
      const delta = now.value - was.value
      if (stat.show(now.value) !== stat.show(was.value)) {
        const text = stat.show(Math.abs(delta)).replace(/^[+−]/, '')
        trend = { up: delta > 0, text, tone: !stat.better ? '' : delta * stat.better > 0 ? 'good' : 'bad' }
      }
    }
    const tone = stat.signed ? (now.value > 0 ? 'good' : now.value < 0 ? 'bad' : '') : ''
    return { value: stat.show(now.value), tone, rough, trend, title: lines.join('\n') }
  }
  const averages = $derived(SECTIONS.map(([title, stats]) => [title, stats.map((s) => [s, describe(s)] as const)] as const))

  // ---- laning: averages of the first 10 minutes. 'signed' stats are differences to the enemy lane, 'tenths' are counts
  // the hero is the filter panel's, like every other narrowing
  const laneGames = $derived(recent)
  // ---- the strip: one column per match, oldest on the left
  const strip = $derived([...laneGames].reverse())
  const reach = $derived(Math.max(1000, ...laneGames.map((r) => Math.abs(r.lane_nw_diff ?? 0))))
  const at10 = (key: keyof MatchRow) => mean(laneGames.map((r) => r[key] as number | null))
  const laneMatches = $derived(laneGames.filter((r) => r.xp_at_10 !== null).length)
  // the game's result after a won, an even and a lost lane: [label, games won, games], see EVEN
  const afterLane = $derived.by(() => {
    const laned = laneGames.filter((r) => r.lane_nw_diff !== null)
    const kinds = [
      ['Won lane', laned.filter((r) => r.lane_nw_diff! > EVEN)],
      ['Even lane', laned.filter((r) => Math.abs(r.lane_nw_diff!) <= EVEN)],
      ['Lost lane', laned.filter((r) => r.lane_nw_diff! < -EVEN)],
    ] as const
    return kinds.map(([label, games]) => [label, games.filter((r) => r.win).length, games.length] as const)
  })
  const EXPERIMENTAL = ['Camps pulled'] // stats whose rule is still to be reworked, see lib/Experimental.svelte
  // the time is said once, in the line above them, so no title repeats it
  const laning = $derived([
    ['Farm', [
      ['Last hits', at10('last_hits_at_10'), ''],
      ['Denies', at10('denies_at_10'), ''],
      ['Net worth', at10('net_worth_at_10'), ''],
      ['Camps pulled', at10('camps_pulled_by_10'), 'tenths'],
    ]],
    ['Fights', [
      ['Kills', at10('kills_by_10'), 'tenths'],
      ['Deaths', at10('deaths_by_10'), 'tenths'],
      ['Damage dealt', at10('damage_at_10'), ''],
      ['Damage taken', at10('damage_taken_at_10'), ''],
    ]],
  ] as const) // prettier-ignore
  const versus = $derived([
    ['Net worth lead', at10('lane_nw_diff'), 'signed'],
    ['Last-hit lead', at10('lane_cs_diff'), 'signed'],
    ['Deny lead', at10('lane_dn_diff'), 'signed'],
    ["Your lane's damage", at10('lane_damage_at_10'), ''],
    ["Enemy lane's damage", at10('enemy_lane_damage_at_10'), ''],
  ] as const) // prettier-ignore
  // the matches with the biggest and smallest net worth lead; with few matches each list takes its half, so none is in both
  const extremes = $derived.by(() => {
    const ranked = laneGames.filter((r) => r.lane_nw_diff !== null).sort((a, b) => b.lane_nw_diff! - a.lane_nw_diff!)
    const best = ranked.slice(0, Math.min(LANES, Math.ceil(ranked.length / 2)))
    return [['Best lanes', best], ['Worst lanes', ranked.slice(best.length).reverse().slice(0, LANES)]] as const
  })
  let laneOpen = $state<number[]>([]) // the best and worst lanes unfolded into their match
  const unfoldLane = (id: number) => (laneOpen = laneOpen.includes(id) ? laneOpen.filter((o) => o !== id) : [...laneOpen, id])
  const shownStat = (value: number | null, kind: string) =>
    value === null ? '–' : kind === 'signed' ? signed(value) : kind === 'tenths' ? value.toFixed(1) : kind === 'clock' ? clock(Math.round(value))
      : kind === 'percent' ? `${Math.round(value)}%` : Math.round(value).toLocaleString('en-GB')

  // ---- activity: games per day over the last 6 months, one column per week from Monday. It takes every filter but
  // Matches and Time, so it always shows the whole 6 months
  const dayOf = (d: Date) => d.toLocaleDateString('en-CA')
  const firstDay = (() => {
    const day = new Date()
    day.setHours(0, 0, 0, 0)
    day.setMonth(day.getMonth() - 6)
    day.setDate(day.getDate() - ((day.getDay() + 6) % 7)) // back to that week's Monday
    return day
  })()
  let activity = $state.raw<MatchRow[]>([])
  const activityQuery = $derived.by(() => {
    const params = new URLSearchParams([...new URLSearchParams(query)].filter(([k]) => !['last', 'date_from', 'date_to'].includes(k)))
    params.set('date_from', dayOf(firstDay))
    return params.toString()
  })
  $effect(() => {
    if (shown !== 'overview') return
    let current = true
    get<MatchRow[]>('matches', activityQuery).then((found) => current && (activity = found), () => {}) // the main fetch reports errors
    return () => (current = false)
  })
  const perDay = $derived(
    activity.reduce((m, r) => {
      const key = dayOf(new Date(r.start_time * 1000))
      const day = m.get(key) ?? { games: 0, wins: 0 }
      return m.set(key, { games: day.games + 1, wins: day.wins + r.win })
    }, new Map<string, { games: number; wins: number }>()),
  )
  /** Keeps a scrolled calendar at its newest end whenever its size changes: first layout, a phone turned. */
  function toNewest(el: HTMLElement) {
    const watch = new ResizeObserver(() => (el.scrollLeft = el.scrollWidth))
    watch.observe(el)
    return () => watch.disconnect()
  }
  const weeks = $derived.by(() => {
    const day = new Date(firstDay)
    const found: { date: Date; games: number; wins: number }[][] = []
    for (const now = new Date(); day <= now; day.setDate(day.getDate() + 1)) {
      if (day.getDay() === 1) found.push([])
      found.at(-1)!.push({ date: new Date(day), games: 0, wins: 0, ...perDay.get(dayOf(day)) })
    }
    return found
  })
  const active = $derived(weeks.flat().filter((d) => d.games))
  const busiest = $derived(Math.max(1, ...active.map((d) => d.games)))
  // yellow at a 50 % win rate, redder down to full red at 25 %, greener up to full green at 75 %; the circle's area grows
  // with the games
  const tint = (d: { games: number; wins: number }) => {
    const lean = Math.min(1, Math.abs((4 * d.wins) / d.games - 2)) // 0 at 50 %, 1 at 25 % or 75 % and beyond
    return `color-mix(in oklab, var(${d.wins * 2 < d.games ? '--dire' : '--radiant'}) ${100 * lean}%, var(--series-4))`
  }
  const dot = (games: number) => `${games && Math.max(30, 81 * Math.sqrt(games / busiest))}%` // of the day's square
  const dayNote = (d: { date: Date; games: number; wins: number }) =>
    `${d.date.toLocaleDateString('en-GB', { weekday: 'short', day: 'numeric', month: 'short' })}: ${d.games || 'no'} ${d.games === 1 ? 'game' : 'games'}` +
    (d.games ? `, ${d.wins} won (${percent(d.wins, d.games)}%)` : '')

  const laned = $derived(recent.filter((r) => r.lane_nw_diff !== null))
  const lanes = $derived({
    won: laned.filter((r) => r.lane_nw_diff! > EVEN).length,
    even: laned.filter((r) => Math.abs(r.lane_nw_diff!) <= EVEN).length,
    lost: laned.filter((r) => r.lane_nw_diff! < -EVEN).length,
  })
</script>

<!-- a titled list of stats, each a label left and its number right (Laning, Warding) -->
{#snippet list(title: string, stats: readonly (readonly [string, number | null, string])[])}
  <div>
    <h3>{title}</h3>
    <dl>
      {#each stats as [label, value, kind]}
        <div>
          <dt>{label}{#if EXPERIMENTAL.includes(label)}<Experimental what={label} />{/if}{#if EXPLAIN[`${title}: ${label}`]}<About>{EXPLAIN[`${title}: ${label}`]}</About>{/if}</dt>
          <dd class:good={kind === 'signed' && value !== null && value > 0} class:bad={kind === 'signed' && value !== null && value < 0}>{shownStat(value, kind)}</dd>
        </div>
      {/each}
    </dl>
  </div>
{/snippet}

<!-- the name is the account picker: a click on it or its arrow opens the tracked accounts; first, so that an account
     without matches for these filters can still be left -->
<header class="title">
  <h2>
    {#if account?.avatar}<img class="avatar" src={account.avatar} alt="" width="40" height="40" />{/if}
    <span class="pick">
      <button class="name" aria-haspopup="true" aria-expanded={picking} title="Show another account" onclick={() => (picking = !picking)}>
        {account?.label ?? account?.account_id}<span class="arrow" aria-hidden="true">▾</span>
      </button>
      {#if picking}
        <ul class="accounts" aria-label="Tracked accounts" use:pickList>
          {#each picks as a (a.account_id)}
            <li>
              <button aria-current={a.account_id === account?.account_id ? 'true' : undefined} onclick={() => ((picking = false), onaccount(String(a.account_id)))}>
                {#if a.avatar}<img src={a.avatar} alt="" width="24" height="24" loading="lazy" />{:else}<span class="blank"></span>{/if}
                <span>{a.label ?? a.account_id}</span>
                {#if isMain(a)}<span class="main">main</span>{/if}
              </button>
            </li>
          {/each}
        </ul>
      {/if}
    </span>
  </h2>
</header>

{#if error}
  <p class="error" role="alert">{error}</p>
{:else if recent.length === 0}
  <p class="muted">No matches for these filters.</p>
{:else}

  <div class="tabs" role="tablist" aria-label="Profile">
    {#each Object.entries(TABS) as [id, title]}
      <button role="tab" data-block="profile.{id}" aria-selected={shown === id} onclick={() => ((heroOpen = 0), (location.hash = id === 'overview' ? 'profile' : `profile/${id}`))}>{title}</button>
    {/each}
  </div>

  {#if shown === 'matches'}
    <Matches {query} />
  {:else if shown === 'heroes'}
    <Heroes matches={recent} open={heroOpen} />
  {:else if shown === 'teammates'}
    <Teammates {query} {account} {ontracked} />
  {:else if shown === 'overview'}
  <dl class="card numbers" data-block="profile.overview.numbers">
    <div>
      <dt>Win rate</dt>
      <dd>{share(wins)}</dd>
    </div>
    <div title="Even is within {EVEN} net worth at 10:00">
      <dt>Lanes won, even, lost</dt>
      <dd><span class="good">{lanes.won}</span> – {lanes.even} – <span class="bad">{lanes.lost}</span></dd>
    </div>
    <div>
      <dt>K / D / A</dt>
      {#if kda.every((v) => v !== null)}
        {@const [k, d, a] = kda as number[]}
        <dd>{k.toFixed(1)} / {d.toFixed(1)} / {a.toFixed(1)}</dd>
      {:else}
        <dd>–</dd>
      {/if}
    </div>
    <div>
      <dt>With tracked players</dt>
      <dd>{share(recent.filter((r) => r.with_tracked).length)}</dd>
    </div>
  </dl>
  <div class="overview">
    <section class="card roles" data-block="profile.overview.roles">
      <RoleWheel games={allRoles} zoomed={roles} picked={positions} onpick={(p) => onpositions(p.filter((n) => typeof n === 'number') as typeof positions)} none="No replay" />
    </section>

    <section class="card" data-block="profile.overview.heroes">
      <table>
        <thead>
          <tr><th>Hero</th><th>Matches</th><th>Win rate</th><th class="num">K / D / A</th></tr>
        </thead>
        <tbody>
          {#each heroes.slice(0, TOP_HEROES) as h (h.hero_id)}
            <tr class="open" onclick={() => ((heroOpen = h.hero_id), (location.hash = 'profile/heroes'))}>
              <td>
                <a href="#profile/heroes" onclick={() => (heroOpen = h.hero_id)} aria-label="{heroName(h.hero_id)} on the Heroes tab">
                  <img class="icon" src={heroPortrait(h.hero_id)} alt={heroName(h.hero_id)} title={heroName(h.hero_id)} width="44" height="25" loading="lazy" />
                </a>
              </td>
              <td><Count games={h.games} max={heroes[0].games} /></td>
              <td><WinRate wins={h.wins} games={h.games} /></td>
              <td class="num">{(h.kills / h.games).toFixed(1)} / {(h.deaths / h.games).toFixed(1)} / {(h.assists / h.games).toFixed(1)}</td>
            </tr>
          {/each}
        </tbody>
      </table>
    </section>
  </div>

  <div class="lower">
  <section class="card activity" data-block="profile.overview.activity">
    <h3>Activity</h3>
    <!-- too wide for a phone: it scrolls, and opens at its newest end -->
    <div class="calendar" {@attach toNewest} style:--weeks={weeks.length} role="img" aria-label="Games and win rate per day over the last 6 months: {active.length} days played">
      <div class="week">
        <span class="month"></span>
        {#each weeks[0] as d, i}<span class="weekday">{i % 2 ? '' : d.date.toLocaleDateString('en-GB', { weekday: 'short' })}</span>{/each}
      </div>
      {#each weeks as week, w}
        {@const first = week.find((d) => d.date.getDate() === 1)}
        <div class="week" style:--w={w}>
          <span class="month">{first ? first.date.toLocaleDateString('en-GB', { month: 'short' }) : ''}</span>
          {#each week as d}
            <i title={dayNote(d)}><b style:background={d.games ? tint(d) : 'transparent'} style:width={dot(d.games)}></b></i>
          {/each}
        </div>
      {/each}
    </div>
    <p class="muted">{active.reduce((n, d) => n + d.games, 0)} games on {active.length} days in the last 6 months, at most {busiest} in one day.</p>
  </section>
  <section class="card results" data-block="profile.overview.form">
    <h3>Form <span class="tally"><b class="won">{formWins} W</b> <b class="lost">{form.length - formWins} L</b></span></h3>
    <ol aria-label="The last {form.length} results, oldest first">
      {#each form as r (r.match_id)}
        <li><a href="#match/{r.match_id}" title={note(r)}>
          <img src={heroIcon(r.hero_id)} alt={note(r)} width="32" height="32" />
          <span class="mark" class:won={r.win} aria-hidden="true">{r.win ? 'W' : 'L'}</span>
        </a></li>
      {/each}
    </ol>
  </section>
  </div>

  <div class="sections" data-block="profile.overview.averages">
    {#each averages as [title, stats] (title)}
      <section class="card">
        <h3>{title}</h3>
        <dl class="numbers">
          {#each stats as [stat, d] (stat.label)}
            <div class:rough={d.rough} title={d.title}>
              <dt>{stat.label}{#if stat.why}<About>{stat.why}</About>{/if}</dt>
              <dd class={d.tone}>
                {d.value}
                <span class="trend {d.trend?.tone}">{d.trend ? `${d.trend.up ? '▲' : '▼'} ${d.trend.text}` : ''}</span>
              </dd>
            </div>
          {/each}
        </dl>
      </section>
    {/each}
  </div>

  {:else if shown === 'laning'}
  <p class="muted laning">All numbers are your averages at 10:00 over the {laneMatches} filtered matches with a parsed replay.<About>Averages over the {laneMatches} of these {laneGames.length} matches that have a parsed replay and lasted 10 minutes. Your lane is you and the allies who laned with you, the enemy lane the heroes you laned against; in the mid lane that is usually one hero each. Damage counts only hits on heroes, after armour and resistances, as the replay's combat log records it. The best and worst lanes are the {LANES} of these matches with the biggest and the smallest net worth lead at 10:00, each with every hero of both lanes, yours first; click a row to unfold the match, or Open match to open it. The Hero filter in the panel narrows all of it to one hero.</About></p>
  <!-- your own lane phase and what it meant for the game: one card, three columns of equal width; the lane record
       (as on the Overview) and what each lane result meant for the game on the left, farm and fights beside them -->
  <section class="card lists" data-block="profile.laning.lane">
    <div class="first" title="A lane is won or lost by more than {EVEN} net worth at 10:00, even within it">
      <div>
        <h3>Lanes won, even, lost</h3>
        <p class="record"><span class="good">{lanes.won}</span> – {lanes.even} – <span class="bad">{lanes.lost}</span></p>
      </div>
      <div>
        <h3>Lane result vs game result</h3>
        <dl class="after">
          {#each afterLane as [label, won, games]}
            <div>
              <dt>{label}</dt>
              <dd>{#if games}<WinRate wins={won} {games} />{:else}–{/if}</dd>
              <dd class="count" title="games won: {won} of {games}">{won} / {games}</dd>
            </div>
          {/each}
        </dl>
      </div>
    </div>
    {#each laning as [title, stats]}{@render list(title, stats)}{/each}
  </section>
  <!-- your lane against the enemy lane: the means beside the lead of every match -->
  <section class="card lists versus" data-block="profile.laning.versus">
    {@render list('Your lane vs the enemy lane', versus)}
    <div>
      <h3>Net worth lead per match<About>One column per match, the oldest on the left. The bar is the net worth lead of the player's lane: up when ahead, down when behind. A match without a parsed replay has no bar. The dot is the result.</About></h3>
      <div class="strip" class:dense={laneGames.length > 25} class:packed={laneGames.length > 100}>
        <!-- the scale: built like a column, so its labels line up with the bars -->
        <span class="scale" aria-hidden="true">
          <b></b>
          <span class="lane"><small>+{(reach / 1000).toFixed(1)}k</small><small>0</small><small>−{(reach / 1000).toFixed(1)}k</small></span>
        </span>
        {#each strip as r (r.match_id)}
          {@const nw = r.lane_nw_diff}
          <a href="#match/{r.match_id}" title={note(r)} aria-label={note(r)}>
            <img src={heroIcon(r.hero_id)} alt="" width="22" height="22" loading="lazy" />
            <span class="lane">
              {#if nw !== null}
                <i class={nw < 0 ? 'behind' : 'ahead'} style:height="{Math.max(2, (50 * Math.abs(nw)) / reach)}%"></i>
              {/if}
            </span>
            <i class="dot {r.win ? 'won' : 'lost'}"></i>
          </a>
        {/each}
      </div>
    </div>
  </section>

  {#each extremes as [title, games], i}
    {@const block = `profile.laning.${i ? 'worst' : 'best'}`}
    <h3 class="group" data-block={block}>{title}</h3>
    {#if games.length}
      <section class="card" data-block={block}>
        <table class="lanes">
          <thead>
            <tr><th></th><th>Date</th><th>Your heroes</th><th>Enemy heroes</th><th>Result</th><th class="num">Net worth lead</th><th class="num">Last-hit lead</th><th class="num">Deaths</th><th></th></tr>
          </thead>
          <tbody>
            {#each games as r (r.match_id)}
              {@const nw = r.lane_nw_diff}
              {@const cs = r.lane_cs_diff}
              {@const open = laneOpen.includes(r.match_id)}
              <!-- svelte-ignore a11y_click_events_have_key_events, a11y_no_static_element_interactions (the arrow button is the keyboard way) -->
              <tr class="folds" onclick={(e) => !(e.target as Element).closest('a, button') && unfoldLane(r.match_id)}>
                <td><button class="unfold" aria-expanded={open} aria-label="Unfold the match of {date(r.start_time)}" onclick={() => unfoldLane(r.match_id)}>{open ? '▾' : '▸'}</button></td>
                <td>{date(r.start_time)}</td>
                <!-- the whole lane on both sides: you first, then your lane partners -->
                {#each [[r.hero_id, ...r.lane_allies], r.lane_enemies] as side}
                  <td class="laners">
                    {#each side as hero}<img src={heroPortrait(hero)} alt={heroName(hero)} title={heroName(hero)} width="64" height="36" loading="lazy" />{/each}
                  </td>
                {/each}
                <td><span class="dot {r.win ? 'won' : 'lost'}"></span>{r.win ? 'Won' : 'Lost'}</td>
                <td class="num" class:good={nw !== null && nw > 0} class:bad={nw !== null && nw < 0}>{shownStat(nw, 'signed')}</td>
                <td class="num" class:good={cs !== null && cs > 0} class:bad={cs !== null && cs < 0}>{shownStat(cs, 'signed')}</td>
                <td class="num">{shownStat(r.deaths_by_10, 'tenths')}</td>
                <td><a class="open" href="#match/{r.match_id}" aria-label="Open the match of {date(r.start_time)}">Open match</a></td>
              </tr>
              {#if open}
                <tr class="more"><td colspan="9"><Match id={String(r.match_id)} brief draft={false} /></td></tr>
              {/if}
            {/each}
          </tbody>
        </table>
      </section>
    {:else}
      <p class="muted" data-block={block}>No match with a parsed replay here.</p>
    {/if}
  {/each}
  {:else}
  <p class="muted">Your wards and your averages per match over the {parsed} filtered matches with a parsed replay.<About>The wards and numbers of the {parsed} of these {recent.length} matches that have a parsed replay. Radiant and Dire ward different places, so the map shows one side's games at a time; the box beside it switches sides and kinds. {HOW} Uptime is the mean time from placing an observer to its expiry or its destruction; one still standing when the game ended is left out. Dewarded counts the wards an enemy hero, creep or building destroyed before they ran out.</About></p>
  <!-- the numbers, the map, and the map's controls in a column of their own beside it -->
  <div class="vision">
    <section class="card">
      <div class="lists wards" data-block="profile.warding.numbers">
        {#each wardLists as [title, stats]}{@render list(title, stats)}{/each}
      </div>
      <div class="map" data-block="profile.warding.map">{@render heatmap('map')}</div>
    </section>
    <!-- the map's controls in a box of their own, like the filter panel -->
    <div class="filterbox" data-block="profile.warding.map">{@render heatmap('controls')}</div>
  </div>
  {#snippet heatmap(only: 'map' | 'controls')}
    <WardHeat {only} {wards} games={recent.filter((r) => r.replay_state === 'parsed')} counts={false} label="Heatmap of the wards {account?.label ?? 'the player'} placed in these matches"
      bind:periods={heat.periods} bind:share={heat.share} bind:chosen={heat.chosen} bind:moved={heat.moved} />
  {/snippet}
  {/if}
{/if}

<style>
  .title {
    display: flex;
    flex-wrap: wrap;
    align-items: baseline;
    gap: 4px 16px;
    margin: 8px 0 14px;
  }
  .title h2 {
    margin: 0;
    font-size: 28px;
    font-weight: 800;
    font-stretch: 125%;
  }
  .avatar {
    margin-right: 10px;
    border-radius: 4px;
    vertical-align: -6px;
  }
  /* the name is the button that opens the list of accounts, under it */
  .pick {
    position: relative;
    display: inline-block;
  }
  .pick .name {
    padding: 0;
    border: 0;
    background: none;
    color: inherit;
    font: inherit;
    cursor: pointer;
  }
  .accounts {
    position: absolute;
    top: 100%;
    left: 0;
    z-index: 20;
    min-width: 260px;
    max-height: 60vh;
    overflow-y: auto;
    margin: 8px 0 0;
    padding: 4px;
    list-style: none;
    background: var(--raised);
    border: 1px solid var(--border);
    border-radius: 6px;
    box-shadow: 0 8px 24px rgba(0, 0, 0, 0.45);
    font-size: 14px;
    font-weight: 500;
    font-stretch: 100%;
  }
  .accounts button {
    display: flex;
    align-items: center;
    gap: 10px;
    width: 100%;
    padding: 5px 8px;
    border: 0;
    border-radius: 4px;
    background: none;
    color: var(--text-2);
    font: inherit;
    text-align: left;
    white-space: nowrap;
    cursor: pointer;
  }
  .accounts button:hover,
  .accounts button:focus-visible {
    background: var(--surface);
    color: var(--text);
    outline: none;
  }
  .accounts button[aria-current] {
    color: var(--text);
    font-weight: 700;
  }
  .accounts img,
  .blank {
    flex: none;
    width: 24px;
    height: 24px;
    border-radius: 3px;
  }
  .blank {
    background: var(--surface);
  }
  .main {
    margin-left: auto;
    padding-left: 12px;
    color: var(--muted);
    font-size: 12px;
    font-weight: 500;
  }
  .arrow {
    margin-left: 8px;
    font-size: 0.75em;
    color: var(--muted);
    vertical-align: 0.2em;
  }
  .pick:hover .arrow {
    color: var(--text);
  }
  .pick .name:focus-visible {
    outline: 2px solid var(--text-2);
    outline-offset: 4px;
    border-radius: 3px;
  }

  .overview {
    display: grid;
    grid-template-columns: minmax(300px, 9fr) minmax(0, 11fr);
    gap: 12px;
    margin-bottom: 12px;
  }
  @media (max-width: 900px) {
    .overview {
      grid-template-columns: 1fr;
    }
  }
  .roles {
    display: grid;
    align-content: center;
    padding: 18px;
  }
  .icon {
    display: block;
    object-fit: cover;
    border-radius: 3px;
  }
  tr.open {
    cursor: pointer;
  }
  tr.open:hover {
    background: var(--raised);
  }

  .strip {
    display: flex;
    gap: 4px;
  }
  .strip a {
    flex: 1 1 0;
    min-width: 0;
    display: flex;
    flex-direction: column;
    align-items: center;
    gap: 6px;
    padding: 4px 0;
    border-radius: 3px;
    text-decoration: none;
  }
  .strip a:hover {
    background: var(--raised);
  }
  .strip.dense {
    gap: 1px;
  }
  .strip.packed {
    gap: 0;
  }
  .strip.dense img {
    display: none;
  }
  /* the bar grows from a middle line: up when the lane was ahead, down when behind */
  .lane {
    position: relative;
    width: 100%;
    height: 84px;
    background: linear-gradient(var(--axis), var(--axis)) center / 100% 1px no-repeat;
  }
  .lane i {
    position: absolute;
    left: 22%;
    right: 22%;
    border-radius: 2px;
  }
  .lane .ahead {
    bottom: 50%;
    background: var(--text-2);
  }
  .lane .behind {
    top: 50%;
    background: var(--muted);
    opacity: 0.55;
  }
  .strip .dot {
    margin: 0;
  }
  .scale {
    display: flex;
    flex-direction: column;
    gap: 6px;
    padding: 4px 6px 0 0;
  }
  .scale b {
    height: 22px;
  }
  .strip.dense .scale b {
    display: none;
  }
  .scale .lane {
    display: flex;
    flex-direction: column;
    justify-content: space-between;
    align-items: flex-end;
    background: none;
    font-size: 11px;
    line-height: 1;
    color: var(--text-2);
    font-variant-numeric: tabular-nums;
  }
  /* the labels' middles on the top, the middle line and the bottom of the bars */
  .scale small:first-child {
    margin-top: -5px;
  }
  .scale small:last-child {
    margin-bottom: -5px;
  }
  .strip.dense .dot {
    width: 5px;
    height: 5px;
  }

  .tabs {
    display: flex;
    flex-wrap: wrap;
    gap: 0 22px;
    margin-bottom: 18px;
    border-bottom: 1px solid var(--border);
  }
  .tabs button {
    padding: 10px 0 9px;
    font: inherit;
    font-weight: 500;
    color: var(--muted);
    background: none;
    border: 0;
    border-bottom: 2px solid transparent;
    cursor: pointer;
  }
  .tabs button:hover,
  .tabs button[aria-selected='true'] {
    color: var(--text);
  }
  .tabs button[aria-selected='true'] {
    border-bottom-color: var(--text);
  }

  /* the activity under the wheel and as wide, the form beside it under the heroes */
  .lower {
    display: grid;
    grid-template-columns: minmax(300px, 9fr) minmax(0, 11fr);
    gap: 12px;
    margin-bottom: 12px;
  }
  @media (max-width: 900px) {
    .lower {
      grid-template-columns: minmax(0, 1fr);
    }
  }
  .activity,
  .results {
    padding: 14px 18px;
  }
  .lower h3 {
    margin: 0 0 8px;
  }
  .lower p {
    margin: 8px 0 0;
    font-size: 13px;
  }
  .activity {
    min-width: 0;
    container-type: inline-size;
  }
  /* the weeks share the card's whole width in square days (the page's max width keeps them near 20 px);
     below 7 px the calendar scrolls instead */
  .calendar {
    --cell: max(7px, (100cqi - 33px) / var(--weeks) - 3px);
    --row: var(--cell);
    overflow-x: auto;
    padding-bottom: 4px; /* room for the last weekday label when rows are thinner than its text */
    display: flex;
    gap: 3px;
  }
  .week {
    display: flex;
    flex-direction: column;
    gap: 3px;
  }
  .month {
    width: var(--cell); /* the name runs over into the next weeks */
    height: 18px;
    font-size: 12px;
    color: var(--muted);
    white-space: nowrap;
  }
  /* every second day named: a label taller than its row spills into the unnamed one */
  .weekday {
    display: grid;
    align-items: center;
    width: 30px;
    height: var(--row);
    font-size: 11px;
    color: var(--muted);
  }
  .week i {
    display: grid;
    place-items: center;
    width: var(--cell);
    height: var(--row);
    background: var(--raised);
    border-radius: 3px;
  }
  /* a change of filters grows, shrinks and recolours the circles, one week after the other from the left */
  .week b {
    aspect-ratio: 1;
    border-radius: 50%;
    transition-property: width, background-color;
    transition-duration: 0.45s;
    transition-timing-function: cubic-bezier(0.65, 0, 0.35, 1);
    transition-delay: calc(var(--w) * 12ms);
  }
  @media (prefers-reduced-motion: reduce) {
    .week b {
      transition: none;
    }
  }
  .tally {
    margin-left: 10px;
    font-size: 15px;
  }
  .tally .won {
    color: var(--radiant);
  }
  .tally .lost {
    margin-left: 6px;
    color: var(--dire);
  }
  /* one row of heroes, a W or L disc under each: green won, red lost; the row sits in the middle of the card's height */
  .results {
    display: flex;
    flex-direction: column;
  }
  .results ol {
    display: grid;
    grid-template-columns: repeat(15, minmax(0, 48px));
    gap: 5px;
    margin: auto 0;
    padding: 0;
    list-style: none;
  }
  .results a {
    display: grid;
    justify-items: center;
    gap: 7px;
    text-decoration: none;
  }
  .results a:hover {
    filter: brightness(1.2);
  }
  .results img {
    display: block;
    width: 100%;
    height: auto;
    border-radius: 3px;
  }
  .mark {
    display: grid;
    place-items: center;
    width: min(24px, 100%);
    aspect-ratio: 1;
    border-radius: 50%;
    font-size: 12px;
    font-weight: 800;
    color: #fff;
    background: var(--dire);
  }
  .mark.won {
    background: var(--radiant);
  }

  /* the card of numbers and map, and the box of the map's controls beside it */
  .vision {
    display: grid;
    grid-template-columns: minmax(0, 926px) 300px; /* 926: the lists, the gap and a full 640px map in the card's padding */
    align-items: start;
    gap: 16px;
    margin-bottom: 12px;
  }
  .vision .card {
    --map-max: 640px;
    display: grid;
    grid-template-columns: 230px minmax(0, 640px);
    align-items: start;
    gap: 16px 20px;
    padding: 16px 18px;
  }
  /* narrower: the controls go under the card, their blocks side by side as in the folded-out filter panel */
  @media (max-width: 1250px) {
    .vision {
      grid-template-columns: minmax(0, 1fr);
    }
    .vision .filterbox {
      grid-template-columns: repeat(auto-fill, minmax(220px, 1fr));
    }
  }
  @media (max-width: 900px) {
    .vision .card {
      grid-template-columns: minmax(0, 1fr);
    }
  }
  /* the lists beside the map: one column, no card of their own */
  .lists.wards {
    display: flex;
    flex-direction: column;
    gap: 20px;
    padding: 0;
    margin: 0;
  }

  .group {
    margin: 20px 0 8px;
  }
  .laners {
    white-space: nowrap;
  }
  .laners img {
    margin-right: 4px;
    object-fit: cover;
    border-radius: 3px;
    vertical-align: middle;
  }
  /* both tables share their column widths, so Best and Worst line up */
  .lanes {
    table-layout: fixed;
    min-width: 1040px; /* narrower, the card scrolls instead of portraits spilling over the next column */
  }
  /* the widths are of the content: each cell adds 16px of padding */
  .lanes > * > tr > :is(th, td) {
    padding-left: 8px;
    padding-right: 8px;
  }
  .lanes th:nth-child(1) {
    width: 20px;
  }
  .lanes th:nth-child(2) {
    width: 84px;
  }
  .lanes th:nth-child(3),
  .lanes th:nth-child(4) {
    width: 210px; /* three portraits each */
  }
  .lanes th:nth-child(5) {
    width: 70px;
  }
  .lanes th:nth-child(6),
  .lanes th:nth-child(7) {
    width: 80px;
  }
  .lanes th:nth-child(8) {
    width: 50px;
  }
  .lanes th:nth-child(9) {
    width: 92px;
  }
  .lanes .more > td {
    padding: 12px 12px 18px;
    background: var(--page);
  }
  .unfold {
    padding: 2px 6px;
    background: none;
    border: 0;
    color: var(--text-2);
    cursor: pointer;
  }
  .laning {
    max-width: 72ch;
  }
  /* Laning: cards of lists side by side, each row a label left and its number right */
  .lists {
    display: grid;
    grid-template-columns: repeat(3, minmax(0, 1fr));
    gap: 20px 36px;
    padding: 14px 18px 8px;
    margin: 16px 0 12px;
  }
  .lists.versus {
    grid-template-columns: minmax(0, 1fr) minmax(0, 2fr);
    margin-top: 0;
  }
  @media (max-width: 700px) {
    .lists,
    .lists.versus {
      grid-template-columns: minmax(0, 1fr);
    }
  }
  .lists h3 {
    margin: 0 0 4px;
    font-size: 13px;
    text-transform: uppercase;
    letter-spacing: 0.06em;
    color: var(--text-2);
  }
  .lists dl {
    margin: 0;
  }
  .lists dl div {
    display: flex;
    align-items: baseline;
    gap: 12px;
    padding: 8px 0;
    border-top: 1px solid var(--grid);
  }
  .lists dt {
    flex: 1;
    white-space: nowrap;
  }
  .lists dt + dd {
    font-size: 20px;
  }
  .lists .after dt + dd {
    font-size: 16px;
    font-weight: 700;
  }
  .lists .first {
    display: flex;
    flex-direction: column;
    gap: 20px;
  }
  .record {
    margin: 2px 0 0;
    font-size: 28px;
    font-weight: 800;
    font-stretch: var(--wide);
    font-variant-numeric: tabular-nums;
    line-height: 1.3;
  }
  .lists .count {
    width: 4.5em;
    text-align: right;
    font-variant-numeric: tabular-nums;
  }
  .versus .strip {
    padding-top: 8px;
  }
  /* as tall as the list beside it */
  .versus .lane {
    height: 180px;
  }
  .numbers {
    display: grid;
    grid-template-columns: repeat(auto-fit, minmax(200px, 1fr));
    margin: 0 0 12px;
  }
  .numbers div {
    padding: 16px 18px;
    border-right: 1px solid var(--grid);
  }
  .numbers div:last-child {
    border: 0;
  }
  /* a phone fits two numbers a row: one would leave the cards half empty */
  @media (max-width: 600px) {
    .numbers {
      grid-template-columns: 1fr 1fr;
    }
    .numbers div {
      padding: 12px 14px;
    }
    .numbers dt + dd {
      font-size: 22px;
    }
  }
  dt {
    color: var(--text-2);
  }
  dd {
    margin: 0;
    font-size: 13px;
  }
  dt + dd {
    font-size: 28px;
    font-weight: 800;
    font-stretch: var(--wide);
    font-variant-numeric: tabular-nums;
    line-height: 1.3;
  }
  .good {
    color: var(--good);
  }
  .bad {
    color: var(--critical);
  }
  .sections {
    display: grid;
    grid-template-columns: repeat(auto-fit, minmax(320px, 1fr));
    gap: 12px;
    margin-top: 12px;
  }
  .sections section {
    padding: 14px 4px 4px;
  }
  .sections h3 {
    margin: 0 14px 4px;
    font-size: 13px;
    text-transform: uppercase;
    letter-spacing: 0.06em;
    color: var(--text-2);
  }
  .sections .numbers {
    grid-template-columns: repeat(auto-fit, minmax(96px, 1fr));
    margin: 0;
  }
  .sections .numbers div {
    display: flex;
    flex-direction: column;
    padding: 8px 14px 12px;
    border: 0;
  }
  /* labels of one or two lines: the numbers of a row still line up at the bottom */
  .sections dt {
    flex: 1;
    font-size: 13px;
  }
  .sections dt + dd {
    font-size: 24px;
    white-space: nowrap;
  }
  .rough {
    opacity: 0.5;
  }
  .trend {
    display: block;
    font-size: 12px;
    font-weight: 700;
    line-height: 1.2;
    min-height: 1.2em;
    color: var(--muted);
  }
  .trend.good {
    color: var(--good);
  }
  .trend.bad {
    color: var(--critical);
  }
</style>
