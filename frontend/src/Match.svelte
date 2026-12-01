<script lang="ts">
  import About from './lib/About.svelte'
  import { GAME_MODES, LOBBY_TYPES, clock, get, post, type MatchDetail, type MatchPlayer } from './lib/api'
  import Chart, { type Ink } from './lib/Chart.svelte'
  import Draft from './lib/Draft.svelte'
  import Experimental from './lib/Experimental.svelte'
  import { ATTRIBUTES, abilityIcon, abilityName, constants, heroIcon, heroName, heroPortrait, itemIcon, itemIconByName } from './lib/constants.svelte'
  import Hero from './lib/Hero.svelte'
  import MiniMap, { KINDS, SIDES, mapX, mapY, viewOf } from './lib/MiniMap.svelte'
  import Playback from './lib/Playback.svelte'
  import { isHidden, prefs } from './lib/settings.svelte'

  /** tab: the one in the address (#match/123/graphs), '' the first; brief: only the scoreboard, the draft and the
   *  lead chart, for a game unfolded on a team page; notes: a word under each side's name in the draft; draft: false
   *  leaves the draft out of the brief view */
  let {
    id,
    tab: tabAsked = '',
    brief = false,
    notes,
    draft = true,
  }: { id: string; tab?: string; brief?: boolean; notes?: [string, string]; draft?: boolean } = $props()
  let match = $state<MatchDetail | null>(null)
  let error = $state('')

  $effect(() => {
    let current = true
    match = null
    open = []
    hidden = []
    off = []
    openPlayers = []
    watching = null
    asked = ''
    get<MatchDetail>(`matches/${id}`).then(
      (found) => current && ((match = found), (error = '')),
      (e) => current && (error = e.message),
    )
    return () => (current = false)
  })

  // ---- a player without a profile here can get one from the scoreboard
  let added = $state(new Set<number>())
  let notAdded = $state<{ account_id: number; why: string } | null>(null) // shown in that player's cell, the match stays
  async function addProfile(account_id: number) {
    try {
      await post('accounts', { account_id: String(account_id) })
      added = new Set([...added, account_id])
    } catch (e) {
      notAdded = { account_id, why: (e as Error).message }
    }
  }

  // ---- a match without a replay can ask for it: the server downloads and parses it while the request waits
  let asking = $state(false)
  let asked = $state('') // why the last request brought no replay
  async function requestReplay() {
    asking = true
    asked = ''
    try {
      const { replay_state } = await post<{ replay_state: string }>(`matches/${id}/replay`)
      if (replay_state === 'parsed') match = await get<MatchDetail>(`matches/${id}`)
      else {
        match!.replay_state = replay_state
        asked = replay_state === 'unavailable' ? 'Valve no longer has this replay.' : 'There is no replay to get yet. Try again later.'
      }
    } catch (e) {
      asked = (e as Error).message
    }
    asking = false
  }
  // ---- a parsed match can be parsed again, when a newer parser reads more of a replay
  let reparsing = $state(false)
  let reparsed = $state('') // how the last reparse went
  async function reparse() {
    reparsing = true
    reparsed = ''
    try {
      await post(`matches/${id}/reparse`)
      match = await get<MatchDetail>(`matches/${id}`)
      reparsed = 'Parsed again.'
    } catch (e) {
      reparsed = (e as Error).message
    }
    reparsing = false
  }

  // ---- the page is split into parts; all but the first two need the replay, the draft one a game with a draft
  const TABS = { general: 'General', draft: 'Draft', graphs: 'Graphs', laning: 'Laning', builds: 'Builds', map: 'Wards and deaths', fights: 'Teamfights' } // prettier-ignore
  const tab = $derived((Object.hasOwn(TABS, tabAsked) ? tabAsked : 'general') as keyof typeof TABS)

  const TEAMS = ['Radiant', 'Dire'] as const
  const isRadiant = (slot: number) => slot < 128
  const teamOf = (slot: number) => (isRadiant(slot) ? 'radiant' : 'dire')
  const number = (n: number | null | undefined) => (n == null ? '–' : n.toLocaleString('en-GB')) // Steam omits some stats for older matches
  const thousands = (n: number) => (n === 0 ? '0' : `${Math.round(n / 100) / 10}k`)
  const sum = (values: number[]) => values.reduce((a, b) => a + b, 0)

  const players = $derived(match?.players ?? [])
  const teams = $derived([players.filter((p) => isRadiant(p.player_slot)), players.filter((p) => !isRadiant(p.player_slot))])
  const hero = $derived(new Map(players.map((p) => [p.player_slot, p.hero_id])))
  const name = (slot: number | null) => (slot === null ? '' : heroName(hero.get(slot) ?? 0))
  const hasReplay = $derived(!!match?.player_minute.length)
  const hasDraft = $derived(!!match?.draft.length && (draft || !brief))
  const captains = $derived(match?.game_mode === 2) // only Captains Mode has a draft worth a tab; other games show the pick order
  const RANKED = 7 // lobby_type
  const tabs = $derived(Object.entries(TABS).filter(([id]) => (id === 'general' || (id === 'draft' ? hasDraft && captains : hasReplay)) && !isHidden(`match.${id}`)))
  // the tab picked, else the first one there and not hidden on the Design page
  const shown = $derived(brief ? 'general' : tabs.some(([id]) => id === tab) ? tab : ((tabs[0]?.[0] ?? 'general') as keyof typeof TABS))
  const lastMinute = $derived(Math.max(0, ...(match?.player_minute ?? []).map((r) => r.minute)))
  const minuteRow = $derived(new Map((match?.player_minute ?? []).map((r) => [`${r.player_slot}:${r.minute}`, r])))

  // ---- graphs: one chart at a time, chosen with the buttons above it. The first is the teams against each other,
  // the others are a running total per hero
  const GRAPHS = { lead: 'Team lead', net_worth: 'Net worth', hero_damage: 'Hero damage', healing: 'Healing' } as const
  type PerHero = Exclude<keyof typeof GRAPHS, 'lead'>
  const GRAPH_NOTES: Record<PerHero, string> = {
    net_worth: '',
    hero_damage: 'Damage dealt to enemy heroes so far. ',
    healing: 'Healing of the other heroes on the own team so far. What a hero heals itself (regeneration, lifesteal) is not counted. ',
  }
  let graph = $state<keyof typeof GRAPHS>('lead')

  // every hero in one chart. Ten lines need two signs each: the colour is the hero's place in its team, and Dire's
  // lines are dashed. The heroes above the chart are its legend and switch lines off and on.
  let hidden = $state<number[]>([]) // player slots taken out of the chart
  /** The list without `n` if it is in it, with `n` if not. */
  const flip = (list: number[], n: number) => (list.includes(n) ? list.filter((o) => o !== n) : [...list, n])
  const pick = (slot: number) => (hidden = flip(hidden, slot))
  const heroChart = (key: PerHero) => (ink: Ink) => {
    const rows = match!.player_minute
    const radiant = new Set(teams[0].map((p) => heroName(p.hero_id)))
    const series = teams.flatMap((team, t) =>
      team
        .map((p, i) => ({ p, color: ink[`series-${i + 1}` as keyof Ink] })) // before the filter: a hero keeps its colour
        .filter(({ p }) => !hidden.includes(p.player_slot))
        .map(({ p, color }) => ({
          type: 'line',
          name: heroName(p.hero_id),
          data: rows.filter((r) => r.player_slot === p.player_slot).map((r) => [r.minute, r[key]]),
          showSymbol: false,
          lineStyle: { width: 2, type: t ? 'dashed' : 'solid' },
          itemStyle: { color },
          endLabel: { show: true, formatter: '{a}', color: ink['text-2'], distance: 6 },
          labelLayout: { moveOverlap: 'shiftY' },
          emphasis: { focus: 'series' },
        })),
    )
    return {
      animationDuration: 300,
      grid: { left: 48, right: 132, top: 12, bottom: 28 },
      xAxis: {
        type: 'value',
        min: 0,
        max: lastMinute,
        minInterval: 5,
        axisLabel: { color: ink.muted, formatter: '{value}:00' },
        axisLine: { lineStyle: { color: ink.axis } },
        splitLine: { show: false },
      },
      // no fixed top: the scale follows the heroes that are shown
      yAxis: {
        type: 'value',
        min: 0,
        axisLabel: { color: ink.muted, formatter: (v: number) => thousands(v) },
        splitLine: { lineStyle: { color: ink.grid } },
      },
      tooltip: {
        trigger: 'axis',
        formatter: (params: { seriesName: string; marker: string; value: [number, number] }[]) =>
          `<b>${params[0].value[0]}:00</b>` +
          TEAMS.map((team, t) => {
            const lines = params.filter((p) => radiant.has(p.seriesName) === (t === 0))
            return lines.length === 0
              ? ''
              : `<br><span style="color:${ink['text-2']}">${team}</span>` +
                  lines
                    .sort((a, b) => b.value[1] - a.value[1])
                    .map((p) => `<br>${p.marker}${p.seriesName} <b style="float:right;margin-left:16px">${number(p.value[1])}</b>`)
                    .join('')
          }).join(''),
      },
      series,
    }
  }

  // ---- leads: Radiant's total minus Dire's, for the whole teams and for each lane
  type Lead = { net_worth: number; xp: number }
  /** The two lines of a lead chart: key, name, the short name at the line's end, its colour (gold and blue, as in
   *  the game) */
  const MEASURES = [
    ['net_worth', 'Net worth', 'Net worth', 'series-4'],
    ['xp', 'Experience', 'XP', 'series-1'],
  ] as const
  const ahead = (v: number) => (v === 0 ? 'even' : `${v > 0 ? 'Radiant' : 'Dire'} +${number(Math.abs(v))}`)
  /** Radiant's lead among these players at each minute from 0 to `minutes`. */
  function leadOf(group: MatchPlayer[], minutes: number): Lead[] {
    return Array.from({ length: minutes + 1 }, (_, minute) => {
      const lead = { net_worth: 0, xp: 0 }
      for (const p of group) {
        const row = minuteRow.get(`${p.player_slot}:${minute}`)
        const sign = isRadiant(p.player_slot) ? 1 : -1
        if (row) (lead.net_worth += sign * row.net_worth), (lead.xp += sign * row.xp)
      }
      return lead
    })
  }
  /** Adds the point where a series crosses zero, so a fill clipped at zero ends exactly on the line. */
  function withCrossings(points: number[][]): number[][] {
    return points.flatMap(([x, v], i) => {
      const next = points[i + 1]
      return next && v * next[1] < 0 ? [[x, v], [x + (next[0] - x) * (v / (v - next[1])), 0]] : [[x, v]]
    })
  }
  /** A lead over time: net worth and experience as two lines on one scale (both run to the same tens of thousands),
   *  the net worth line filled in the colour of the side ahead. `bound` fixes the scale, so charts drawn side by side
   *  can be compared. */
  function leadChart(lead: Lead[], bound?: number) {
    const last = lead.length - 1
    return (ink: Ink) => ({
      grid: { left: 48, right: 76, top: 12, bottom: 28 },
      xAxis: {
        type: 'value',
        min: 0,
        max: last,
        minInterval: last > 15 ? 5 : 2,
        axisLabel: { color: ink.muted, formatter: '{value}:00' },
        axisLine: { show: false },
        axisTick: { show: false },
        splitLine: { show: false },
      },
      yAxis: {
        type: 'value',
        min: bound && -bound,
        max: bound,
        axisLabel: { color: ink.muted, formatter: (v: number) => thousands(Math.abs(v)) },
        splitLine: { lineStyle: { color: ink.grid } },
      },
      tooltip: {
        trigger: 'axis',
        formatter: (params: { axisValue: number }[]) => {
          const minute = Math.min(last, Math.round(params[0].axisValue)) // a fill may add a point between minutes
          return `<b>${minute}:00</b><br>Net worth: ${ahead(lead[minute].net_worth)}<br>Experience: ${ahead(lead[minute].xp)}`
        },
      },
      // the sign carries the meaning, so the fill colour follows it; the lines keep their own colours
      series: MEASURES.flatMap(([key, text, short, color], i) => {
        const points = withCrossings(lead.map((at, minute) => [minute, at[key]]))
        const line = { type: 'line', showSymbol: false }
        const fill = (name: string, color: string, part: (v: number) => number) => ({
          ...line,
          name,
          data: points.map(([x, v]) => [x, part(v)]),
          lineStyle: { width: 0 },
          areaStyle: { color, opacity: 0.3 },
          silent: true,
        })
        return [
          {
            ...line,
            name: text,
            data: points,
            z: 3,
            lineStyle: { width: 2, color: ink[color] },
            itemStyle: { color: ink[color] },
            endLabel: { show: true, formatter: short, color: ink[color], distance: 6 },
            labelLayout: { moveOverlap: 'shiftY' },
            markLine: i
              ? undefined
              : { silent: true, symbol: 'none', lineStyle: { color: ink.axis, type: 'solid', width: 1 }, label: { show: false }, data: [{ yAxis: 0 }] },
          },
          ...(key === 'net_worth' ? [fill('Radiant ahead', ink.radiant, (v) => Math.max(v, 0)), fill('Dire ahead', ink.dire, (v) => Math.min(v, 0))] : []),
        ]
      }),
    })
  }

  // ---- laning: each lane once, Radiant's heroes against Dire's, up to 10:00 (or the end of a shorter game)
  const LANES = { top: 'Top', mid: 'Mid', bot: 'Bottom', jungle: 'Jungle' } as const
  const LANE_ORDER = Object.keys(LANES)
  const laneMinute = $derived(Math.min(10, lastMinute))
  const laneOf = $derived(new Map((match?.lanes ?? []).map((l) => [l.player_slot, l.lane])))
  const lanes = $derived(
    (['top', 'mid', 'bot'] as const).map((lane) => {
      const there = players.filter((p) => laneOf.get(p.player_slot) === lane)
      const sides = [there.filter((p) => isRadiant(p.player_slot)), there.filter((p) => !isRadiant(p.player_slot))]
      // a lead needs both sides in the lane
      return { lane, sides, lead: sides[0].length && sides[1].length ? leadOf(there, laneMinute) : null }
    }),
  )
  // The overview map puts every hero on its lane: where the laners of that side stand in the first ten minutes
  // (the median over 60 replays), a second and third hero of the side in a row beside the first. Per lane, for
  // Radiant and for Dire: x and y of the first hero, and the step to the next, in map cells.
  const LANE_SPOTS: Record<string, [number, number, number, number][]> = {
    top: [[81, 157, 6.5, 0], [85.5, 165.5, 6.5, 0]],
    mid: [[121.7, 122.6, 4.6, -4.6], [126.5, 127.4, -4.6, 4.6]],
    bot: [[170, 86.5, -6.5, 0], [174, 94.5, -6.5, 0]],
    jungle: [[135, 98, 6.5, 0], [118, 158, -6.5, 0]], // each side's own jungle; the replay's lane does not say which
  } // prettier-ignore
  const onLanes = $derived(
    Object.entries(LANE_SPOTS).flatMap(([lane, sides]) =>
      sides.flatMap(([x, y, dx, dy], dire) =>
        players
          .filter((p) => laneOf.get(p.player_slot) === lane && isRadiant(p.player_slot) === !dire)
          .map((p, i) => ({ player_slot: p.player_slot, x: x + i * dx, y: y + i * dy, lane: lane as keyof typeof LANES })),
      ),
    ),
  )
  /** One scale for every lane chart: the largest lead in any lane, rounded up to a full thousand. */
  const laneBound = $derived(
    Math.max(1000, Math.ceil(Math.max(...lanes.flatMap((l) => (l.lead ?? []).flatMap((at) => [Math.abs(at.net_worth), Math.abs(at.xp)]))) / 1000) * 1000),
  )
  const laneRank = (p: MatchPlayer) => (LANE_ORDER.indexOf(laneOf.get(p.player_slot) ?? '') + 9) % 9 // no lane sorts last
  const byLane = (team: MatchPlayer[]) => [...team].sort((a, b) => laneRank(a) - laneRank(b))

  // ---- purchases on a timeline, without what is bought over and over
  const UNLISTED = new Set([
    'tango', 'tango_single', 'clarity', 'flask', 'enchanted_mango', 'famango', 'faerie_fire', 'tpscroll',
    'ward_observer', 'ward_sentry', 'ward_dispenser', 'smoke_of_deceit', 'dust', 'blood_grenade', 'tome_of_knowledge',
  ]) // prettier-ignore
  const itemName = (item: string) => item.replaceAll('_', ' ')
  // seconds; a part that went into a bigger item this soon after it was bought is not shown. The starting items are
  // always shown
  const BUILT_SOON = 60
  const ICON = 29 // px one item takes on the timeline, gap included
  const ROW = 23
  let trackWidth = $state(0)
  const span = $derived(Math.max(match?.duration ?? 0, ...(match?.purchases ?? []).map((b) => b.time), 1))
  const timeX = (seconds: number) => (seconds / span) * Math.max(trackWidth - ICON, 0)
  const ticks = $derived(Array.from({ length: Math.floor(span / 600) + 1 }, (_, i) => i * 600))
  /** A player's build: what was bought before the horn, and everything after placed by time. Items bought too close
   *  together to sit side by side move down a row. */
  function timeline(slot: number) {
    const build = match!.purchases.filter(
      (b) =>
        b.player_slot === slot &&
        !UNLISTED.has(b.item) &&
        !b.item.startsWith('recipe') &&
        !(b.time >= 0 && b.built_at !== null && b.built_at - b.time <= BUILT_SOON),
    )
    const rowEnds: number[] = []
    const placed = build
      .filter((b) => b.time >= 0)
      .map((b) => {
        const x = timeX(b.time)
        let row = rowEnds.findIndex((end) => end <= x)
        if (row < 0) row = rowEnds.length
        rowEnds[row] = x + ICON
        return { ...b, x, row }
      })
    return { start: build.filter((b) => b.time < 0), placed, rows: Math.max(1, rowEnds.length) }
  }

  // ---- skill points: abilities as icons in the order they were levelled, talents as text
  const isTalent = (ability: string) => ability.startsWith('special_bonus_') && ability !== ATTRIBUTES
  const skillPoints = (slot: number) => match!.ability_upgrades.filter((u) => u.player_slot === slot)
  const TIERS = [25, 20, 15, 10] // the talent tree from the top, as the game draws it
  /** A hero's talent tree: per tier its left and right talent, the one taken marked with when */
  function talentTree(slot: number) {
    const own = match!.talents.filter((t) => t.player_slot === slot)
    if (own.length !== 8) return null
    const taken = new Map(skillPoints(slot).filter((u) => isTalent(u.ability)).map((u) => [u.ability, u]))
    const side = (level: number, left: boolean) => {
      const ability = own.find((t) => t.level === level && t.left === left)!.ability
      return { ability, taken: taken.get(ability) }
    }
    return TIERS.map((level) => ({ level, left: side(level, true), right: side(level, false) }))
  }

  // ---- the two maps: the stretches of ten minutes switched on in the timeline, as on the profile's ward map
  type Ward = MatchDetail['wards'][number]
  type Death = MatchDetail['deaths'][number]
  let off = $state<number[]>([]) // first minutes of the stretches switched off; none: the whole game
  const periods = $derived(Array.from({ length: Math.max(1, Math.ceil((match?.duration ?? 0) / 600)) }, (_, i) => i * 10))
  const every = $derived(periods.every((p) => !off.includes(p)))
  /** What happened before the horn belongs to the first ten minutes. */
  const inPeriod = (time: number) => !off.includes(Math.floor(Math.max(time, 0) / 600) * 10)
  const wardsShown = $derived((match?.wards ?? []).filter((w) => inPeriod(w.placed)))
  const deathsShown = $derived((match?.deaths ?? []).filter((d) => d.x !== null && inPeriod(d.time)))
  const periodText = $derived(every ? 'in this match' : `in minutes ${periods.filter((p) => !off.includes(p)).map((p) => `${p}–${p + 10}`).join(', ') || 'none'}`)
  let deathOf = $state<number | null>(null) // player slot of the hero whose deaths the map shows; null: every hero
  /** The buildings on both maps are those standing when the last stretch switched on ends. */
  const periodEnd = $derived.by(() => {
    const last = [...periods].reverse().find((p) => !off.includes(p)) // findLast is past the TypeScript target
    return every || last === undefined ? Infinity : (last + 10) * 60
  })
  const standing = (w: Ward, time: number) => w.placed <= time && (w.removed === null || w.removed > time)

  const WARD = { obs: 'Observer', sen: 'Sentry' }
  function wardNote(w: Ward) {
    const fate =
      w.removed === null
        ? 'still up at the end'
        : !w.killed
          ? `expired ${clock(w.removed)}`
          : `destroyed ${clock(w.removed)}${w.killed_by === null ? '' : ` by ${name(w.killed_by)}`}`
    return `${WARD[w.type]} by ${name(w.player_slot)}, placed ${clock(w.placed)}, ${fate}`
  }
  const deathNote = (d: Death) =>
    `${name(d.player_slot)} died at ${clock(d.time)}` +
    (d.killer_slot === null ? '' : `, killed by ${name(d.killer_slot)}`) +
    (d.in_teamfight ? ' (teamfight)' : '')
  const fightPlayers = (n: number, radiant: boolean) =>
    match!.teamfight_players.filter((p) => p.n === n && isRadiant(p.player_slot) === radiant)

  // ---- fights: the first ten minutes are laning, and three deaths there are a skirmish in a lane
  const FIGHTS_FROM = 600
  const fights = $derived((match?.teamfights ?? []).filter((f) => f.start >= FIGHTS_FROM))
  let open = $state<number[]>([])
  const toggle = (n: number) => (open = flip(open, n))
  const signed = (n: number) => (n > 0 ? '+' : n < 0 ? '−' : '') + number(Math.abs(n))
  const GAINS = [
    ['net_worth_gain', 'Net worth'],
    ['xp_gain', 'Experience'],
  ] as const
  /** What Radiant gained during the fight minus what Dire gained. */
  const swing = (n: number, key: (typeof GAINS)[number][0]) =>
    sum(fightPlayers(n, true).map((p) => p[key])) - sum(fightPlayers(n, false).map((p) => p[key]))
  /** The largest swing of any fight shown, per measure: the scale of the swing bars. */
  const swingBound = $derived(GAINS.map(([key]) => Math.max(1, ...fights.map((f) => Math.abs(swing(f.n, key))))))
  const fallen = (fight: MatchDetail['teamfights'][number]) =>
    match!.deaths.filter((d) => d.x !== null && d.time >= fight.start && d.time <= fight.end)

  // ---- the scoreboard's unfolded players: what the table has no room for
  let openPlayers = $state<number[]>([])
  const unfold = (slot: number) => (openPlayers = flip(openPlayers, slot))
  type Stat = [string, string, string?] // label, value, what it means (on hover)
  /** A number from player_totals, which a match derived before December 2026 has only after recomputing */
  const fromTotals = (label: string, value: string | undefined, why?: string): Stat =>
    value === undefined ? [label, '–', 'Not worked out for this match yet: recompute the stats on the Settings page'] : [label, value, why]
  function playerStats(p: MatchPlayer): [string, Stat[]][] {
    const slot = p.player_slot
    const total = match!.player_totals?.find((t) => t.player_slot === slot) // missing from a server not restarted since
    const teamKills = sum(teams[isRadiant(slot) ? 0 : 1].map((o) => o.kills))
    const died = match!.deaths.filter((d) => d.player_slot === slot)
    const inFights = fights.filter((f) => match!.teamfight_players.some((t) => t.n === f.n && t.player_slot === slot && t.took_part)).length
    const placed = (type: Ward['type']) => match!.wards.filter((w) => w.player_slot === slot && w.type === type).length
    const dewarded = match!.wards.filter((w) => w.killed && w.killed_by === slot && isRadiant(w.player_slot) !== isRadiant(slot)).length
    const early = minuteRow.get(`${slot}:${laneMinute}`)
    const lane = laneOf.get(slot)
    return [
      ['Fighting', [
        ['Kill participation', teamKills ? `${Math.round((100 * (p.kills + p.assists)) / teamKills)}%` : '–', "Kills and assists, of the team's kills"],
        ['Teamfights', `${inFights} of ${fights.length}`, 'Teamfights from 10:00 on that the hero took part in'],
        ['Deaths in teamfights', `${died.filter((d) => d.in_teamfight).length} of ${died.length}`],
        fromTotals('Stun duration', total && `${total.stuns.toFixed(1)} s`, 'Seconds of stun the hero dealt, as the replay counts it'),
        fromTotals('Healing of allies', total && number(total.healing), 'What the hero healed the other heroes of its team; healing itself does not count'),
        fromTotals('Damage taken from heroes', total && number(total.damage_taken)),
      ]],
      ['Farming', [
        ['Lane', lane ? LANES[lane as keyof typeof LANES] : '–'],
        [`Last hits at ${laneMinute}:00`, number(early?.last_hits)],
        [`Denies at ${laneMinute}:00`, number(early?.denies)],
        ['Camps stacked', number(minuteRow.get(`${slot}:${lastMinute}`)?.camps_stacked)],
        fromTotals('Tower damage', total && number(total.tower_damage)),
      ]],
      ['Vision and map', [
        ['Observers placed', String(placed('obs'))],
        ['Sentries placed', String(placed('sen'))],
        ['Enemy wards destroyed', String(dewarded)],
        fromTotals('Runes picked up', total && String(total.runes)),
      ]],
    ] // prettier-ignore
  }

  // ---- playback (lib/Playback.svelte): the 20 seconds before a death, or a whole fight
  const REPLAY = 20 // seconds shown before a death
  let watching = $state.raw<Death | null>(null)
</script>

{#snippet side(team: MatchPlayer[], won: boolean)}
  <div class="side" class:lost={!won}>
    {#each team as p (p.player_slot)}
      <figure class={teamOf(p.player_slot)}>
        <img src={heroPortrait(p.hero_id)} alt={heroName(p.hero_id)} title={heroName(p.hero_id)} width="256" height="144" />
        {#if p.label}<figcaption>{p.label}</figcaption>{/if}
      </figure>
    {/each}
  </div>
{/snippet}

{#snippet icons(team: MatchPlayer[])}
  {#each team as p (p.player_slot)}
    <img src={heroIcon(p.hero_id)} alt={heroName(p.hero_id)} title={heroName(p.hero_id)} width="28" height="28" loading="lazy" />
  {/each}
{/snippet}

{#snippet wardMark(w: Ward, r: number, tone: string)}
  {@const x = mapX(w.x)}
  {@const y = mapY(w.y)}
  <g>
    <title>{wardNote(w)}</title>
    {#if w.type === 'obs'}
      <circle class="mark {teamOf(w.player_slot)} {tone}" cx={x} cy={y} {r} stroke-width={r * 0.26} />
    {:else}
      <rect
        class="mark {teamOf(w.player_slot)} {tone}"
        x={x - r * 0.82}
        y={y - r * 0.82}
        width={r * 1.64}
        height={r * 1.64}
        stroke-width={r * 0.26}
        transform="rotate(45 {x} {y})"
      />
    {/if}
  </g>
{/snippet}

{#snippet wardsAt(time: number, size: number)}
  {#each (match?.wards ?? []).filter((w) => standing(w, time)) as w}{@render wardMark(w, size * 0.025, '')}{/each}
{/snippet}

{#snippet heroMark(at: { player_slot: number; x: number | null; y: number | null }, icon: number, note: string)}
  {@const x = mapX(at.x!)}
  {@const y = mapY(at.y!)}
  <g class="onmap {teamOf(at.player_slot)}">
    <title>{note}</title>
    <circle cx={x} cy={y} r={icon * 0.62} stroke-width={icon * 0.1} />
    <image href={heroIcon(hero.get(at.player_slot) ?? 0)} x={x - icon / 2} y={y - icon / 2} width={icon} height={icon} />
  </g>
{/snippet}

{#snippet party(n: number, radiant: boolean)}
  {#each fightPlayers(n, radiant) as p (p.player_slot)}
    <img
      src={heroIcon(hero.get(p.player_slot) ?? 0)}
      alt="{name(p.player_slot)}{p.took_part ? '' : ' (not in the fight)'}"
      title="{name(p.player_slot)}: {number(p.damage)} damage, {p.deaths} deaths{p.took_part ? '' : ', not in the fight'}"
      class:absent={!p.took_part}
      width="24"
      height="24"
      loading="lazy"
    />
  {/each}
{/snippet}

{#if !brief}<p class="back"><a href="#profile/matches">← Matches</a></p>{/if}
{#if error}
  <p class="error" role="alert">{error}</p>
{:else if match}
  {#if !brief}
  <header class="faceoff">
    {@render side(teams[0], match.radiant_win)}
    <div class="score">
      <p class="kills">
        <b class="radiant">{sum(teams[0].map((p) => p.kills))}</b>
        <span>{clock(match.duration)}</span>
        <b class="dire">{sum(teams[1].map((p) => p.kills))}</b>
      </p>
      <p class="result">{match.radiant_win ? 'Radiant' : 'Dire'} victory</p>
      <p class="muted">
        {LOBBY_TYPES[match.lobby_type] ?? `Lobby ${match.lobby_type}`}
        {GAME_MODES[match.game_mode] ?? `Mode ${match.game_mode}`},
        {new Date(match.start_time * 1000).toLocaleString('en-GB', { dateStyle: 'medium', timeStyle: 'short' })}
        <br />match {match.match_id}
      </p>
      {#if match.replay_state === 'parsed'}
        <p class="muted reparse">
          <button class="link" onclick={reparse} disabled={reparsing} title="Download the replay again and read it with the parser as it is now, for what a newer parser reads (all bans of a ranked game, say). The stored replay data stays if anything goes wrong.">
            {reparsing ? 'Parsing again, about half a minute…' : 'Parse the replay again'}
          </button>
          {#if reparsed}<span role="status">{reparsed}</span>{/if}
        </p>
      {/if}
    </div>
    {@render side(teams[1], !match.radiant_win)}
  </header>
  {/if}

  {#if !brief && tabs.length > 1}
    <div class="tabs" role="tablist" aria-label="Parts of the match">
      {#each tabs as [id, title]}
        <button role="tab" aria-selected={shown === id} onclick={() => (location.hash = id === 'general' ? `match/${match!.match_id}` : `match/${match!.match_id}/${id}`)}>{title}</button>
      {/each}
    </div>
  {/if}

  {#if shown === 'general'}
    <!-- on a team page the draft stands right of the scoreboard, both as tall as the taller one -->
    <div class:beside={brief && hasDraft}>
    <div class="card" data-block="match.general.score">
      <table>
        <thead>
          <tr>
            <th>Hero</th><th class="num">Level</th><th class="num">K / D / A</th><th class="num">LH / DN</th>
            <th class="num">GPM</th><th class="num">XPM</th><th class="num">Net worth</th><th class="num">Hero damage</th><th>Items</th>
            {#if hasReplay}<th aria-label="More stats"></th>{/if}
          </tr>
        </thead>
        <tbody>
          {#each teams as team, i}
            <tr class="team {i ? 'dire' : 'radiant'}">
              <th colspan={hasReplay ? 10 : 9}>{TEAMS[i]}{#if match.radiant_win === (i === 0)}<span class="tag">Winner</span>{/if}</th>
            </tr>
            {#each team as p (p.player_slot)}
              {@const more = openPlayers.includes(p.player_slot)}
              <!-- with a replay a click on the row unfolds the player's stats; the button at its end is the keyboard's
                   way in, and a link or button of the row does its own thing -->
              <!-- svelte-ignore a11y_click_events_have_key_events, a11y_no_noninteractive_element_interactions -->
              <tr class={teamOf(p.player_slot)} class:foldable={hasReplay} class:unfolded={more} onclick={(e) => hasReplay && !(e.target as Element).closest('a, button:not(.more)') && unfold(p.player_slot)}>
                <td><div class="player">
                  <Hero id={p.hero_id} />
                  {#if p.account_id && (p.tracked || added.has(p.account_id))}
                    <a href="#account/{p.account_id}">{p.label ?? p.name ?? 'Profile'}</a>
                  {:else if p.account_id}
                    <span>{p.name ?? 'Unknown player'}</span>
                    <button type="button" class="add" title="Add this player's profile" aria-label="Add {p.name ?? 'this player'}'s profile" onclick={() => addProfile(p.account_id!)}>+</button>
                    {#if notAdded?.account_id === p.account_id}<span class="error" role="alert">{notAdded.why}</span>{/if}
                  {:else}
                    <span class="muted">Anonymous</span>
                  {/if}
                </div></td>
                <td class="num">{p.level}</td>
                <td class="num">{p.kills} / {p.deaths} / {p.assists}</td>
                <td class="num">{p.last_hits} / {p.denies}</td>
                <td class="num">{p.gold_per_min}</td>
                <td class="num">{p.xp_per_min}</td>
                <td class="num">{number(p.net_worth)}</td>
                <td class="num">{number(p.hero_damage)}</td>
                <td class="items">
                  {#each p.items.filter((item) => item) as item}
                    {#if itemIcon(item)}
                      <img src={itemIcon(item)} alt={itemName(constants.items[item])} title={itemName(constants.items[item])} width="30" height="22" loading="lazy" />
                    {/if}
                  {/each}
                </td>
                {#if hasReplay}
                  <td><button class="more" aria-expanded={more} aria-label="More stats of {heroName(p.hero_id)}" title="More stats"></button></td>
                {/if}
              </tr>
              {#if more}
                <tr class="detail">
                  <td colspan="10">
                    <div class="more-stats">
                      {#each playerStats(p) as [title, stats] (title)}
                        <section>
                          <h3>{title}</h3>
                          <dl>
                            {#each stats as [label, value, why]}
                              <div title={why}><dt>{label}</dt><dd>{value}</dd></div>
                            {/each}
                          </dl>
                        </section>
                      {/each}
                    </div>
                  </td>
                </tr>
              {/if}
            {/each}
          {/each}
        </tbody>
      </table>
    </div>
    {#if brief && hasDraft}<Draft draft={match.draft} {captains} {notes} />{/if}
    </div>
    <!-- the pick order and the lane map stand side by side, each taking what it needs, and stack on a narrow screen -->
    <div class="pair">
    {#if !brief && hasDraft && !captains}
      <section class="picks" data-block="match.general.picks">
        <h2>Draft</h2>
        <Draft draft={match.draft} captains={false} fewBans={match.lobby_type === RANKED && !match.all_bans} />
      </section>
    {/if}
    {#if hasReplay}
      {#if brief}
        <h2 data-block="match.general.lead">Lead</h2>
        <p class="legend" data-block="match.general.lead">
          <span><i class="swatch radiant"></i>Radiant ahead in net worth</span>
          <span><i class="swatch dire"></i>Dire ahead in net worth</span>
        </p>
        <div class="card chart" data-block="match.general.lead">
          <Chart option={leadChart(leadOf(players, lastMinute))} height={320} label="Radiant's lead over Dire in net worth and in experience over time; above zero Radiant is ahead, below zero Dire" />
        </div>
      {:else}
      <section class="lanes" data-block="match.general.lanes">
      <h2>Lanes and buildings</h2>
      <p class="legend">
        <span>■ building standing at the end</span>
        <span>□ destroyed</span>
      </p>
      <MiniMap label="Map of the lane each hero played, and of the buildings standing at the end of the match" fallen={match.buildings}>
        {#snippet children(size)}
          {#each onLanes as at (at.player_slot)}
            {@render heroMark(at, size * 0.04, `${name(at.player_slot)}: ${LANES[at.lane]}`)}
          {/each}
        {/snippet}
      </MiniMap>
      <p class="muted">Each hero on the lane where it spent the first ten minutes.<About>A hero is drawn on the lane where it spent most of the first ten minutes, not at an exact place. Hover a hero or a building for its name.</About></p>
      </section>
      {/if}
    {:else}
      <p class="muted">
        No replay data for this match (replay: {match.replay_state}), so only the scoreboard above is known. Replays are
        fetched on their own for matches up to {prefs.s?.max_age_days ?? 90} days old; Valve keeps them for about 100 days.
      </p>
      <p>
        <button class="action" onclick={requestReplay} disabled={asking}>
          {asking ? 'Fetching the replay, about 15 seconds…' : 'Request replay'}
        </button>
        <span class="muted" role="status">{asked}</span>
      </p>
    {/if}
    </div>
  {:else if shown === 'draft'}
    <div class="draft"><Draft draft={match.draft} {captains} wide /></div>
  {:else if shown === 'graphs'}
    <p class="filters">
      <span class="choice" role="group" aria-label="What the graph shows">
        {#each Object.entries(GRAPHS) as [id, title]}
          <button aria-pressed={graph === id} onclick={() => (graph = id as keyof typeof GRAPHS)}>{title}</button>
        {/each}
      </span>
    </p>
    {#if graph === 'lead'}
    <p class="legend">
      <span><i class="swatch radiant"></i>Radiant ahead in net worth</span>
      <span><i class="swatch dire"></i>Dire ahead in net worth</span>
    </p>
    <div class="card chart">
      <Chart option={leadChart(leadOf(players, lastMinute))} height={320} label="Radiant's lead over Dire in net worth and in experience over time; above zero Radiant is ahead, below zero Dire" />
    </div>
    {:else}
    <p class="muted">Dire's lines are dashed.<About>{GRAPH_NOTES[graph]}Click a hero to take its line out of the chart, and again to put it back.</About></p>
    <div class="pick">
      {#each teams as team, t}
        <div class={t ? 'dire' : 'radiant'} role="group" aria-label="{TEAMS[t]} heroes in the chart">
          <span>{TEAMS[t]}</span>
          {#each team as p, i (p.player_slot)}
            <button aria-pressed={!hidden.includes(p.player_slot)} onclick={() => pick(p.player_slot)} title={heroName(p.hero_id)}>
              <img src={heroIcon(p.hero_id)} alt={heroName(p.hero_id)} width="28" height="28" />
              <i class:dashed={t === 1} style:border-color="var(--series-{i + 1})"></i>
            </button>
          {/each}
        </div>
      {/each}
    </div>
    <div class="card chart">
      <Chart option={heroChart(graph)} height={380} label="{GRAPHS[graph]} over time of the heroes chosen above" />
    </div>
    {/if}

  {:else if shown === 'laning'}
    <h2>Laning, first {laneMinute} minutes</h2>
    <p class="muted">Each lane's Radiant heroes against its Dire heroes.<About>A hero's lane is where it spent most of that time. Each chart is the lane's Radiant heroes together against its Dire heroes, all three on one scale.</About></p>
    <div class="lanes">
      {#each lanes as { lane, sides, lead } (lane)}
        {@const now = lead?.[laneMinute]}
        <section class="card lane">
          <h3>{LANES[lane]}</h3>
          <div class="versus">
            <span class="heroes">{@render icons(sides[0])}</span>
            <span class="tug" aria-hidden="true" title="Net worth lead at {laneMinute}:00. A full bar is {laneBound / 1000}k, the top of the chart below">
              <span><i class="radiant" style:width="{now ? (100 * Math.max(now.net_worth, 0)) / laneBound : 0}%"></i></span>
              <span><i class="dire" style:width="{now ? (100 * Math.max(-now.net_worth, 0)) / laneBound : 0}%"></i></span>
            </span>
            <span class="heroes">{@render icons(sides[1])}</span>
          </div>
          {#if lead && now}
            <p class="standing">{ahead(now.net_worth)} net worth, {ahead(now.xp)} experience at {laneMinute}:00</p>
            <Chart option={leadChart(lead, laneBound)} height={230} label="{LANES[lane]} lane: Radiant's lead over Dire in net worth and experience, minute by minute" />
          {:else}
            <p class="standing muted">{sides[0].length || sides[1].length ? 'Only one team had heroes in this lane.' : 'No hero spent the laning stage here.'}</p>
          {/if}
        </section>
      {/each}
    </div>

    <div class="card">
      <table>
        <thead>
          <tr>
            <th>Hero at {laneMinute}:00</th><th>Lane</th><th class="num">Last hits</th><th class="num">Denies</th>
            <th class="num">Net worth</th><th class="num">Experience</th><th class="num">Camps stacked</th>
            <th class="num" title="Worked out from lane creeps and neutral creeps killing each other: the replay does not record a pull">Camps pulled<Experimental what="Camps pulled" /></th><th class="num" title="Worked out from who stood at a lotus pool while it had lotuses: the replay does not record the pick-up">Lotuses collected<Experimental what="Lotuses collected" /></th>
          </tr>
        </thead>
        <tbody>
          {#each teams as team}
            {#each byLane(team) as p (p.player_slot)}
              {@const at = minuteRow.get(`${p.player_slot}:${laneMinute}`)}
              {@const lane = laneOf.get(p.player_slot)}
              <tr class={teamOf(p.player_slot)}>
                <td><Hero id={p.hero_id} /></td>
                <td>{lane ? LANES[lane as keyof typeof LANES] : '–'}</td>
                <td class="num">{number(at?.last_hits)}</td>
                <td class="num">{number(at?.denies)}</td>
                <td class="num">{number(at?.net_worth)}</td>
                <td class="num">{number(at?.xp)}</td>
                <td class="num">{number(at?.camps_stacked)}</td>
                <td class="num">{number(at?.camps_pulled)}</td>
                <td class="num">{number(at?.lotuses)}</td>
              </tr>
            {/each}
          {/each}
        </tbody>
      </table>
    </div>

  {:else if shown === 'builds'}
    <h2 data-block="match.builds.items">Item timeline</h2>
    <p class="muted" data-block="match.builds.items">Items at the time they were bought.<About>Each item sits at the time it was bought; hover one for its name and time. A part that went into a bigger item within a minute is left out, so only the finished item shows. Consumables, wards and recipes are left out too.</About></p>
    <div class="card timeline" data-block="match.builds.items" style:--step="{Math.max(timeX(300), 1)}px">
      <span></span>
      <span class="head">Before 0:00</span>
      <span class="head axis" bind:clientWidth={trackWidth}>
        {#each ticks as t}<span style:left="{timeX(t)}px">{clock(t)}</span>{/each}
      </span>
      {#each players as p (p.player_slot)}
        {@const line = timeline(p.player_slot)}
        <span class="owner {teamOf(p.player_slot)}"><Hero id={p.hero_id} /></span>
        <span class="start">
          {#each line.start as b}
            <img src={itemIconByName(b.item)} alt={itemName(b.item)} title="{itemName(b.item)} at {clock(b.time)}" width="27" height="20" loading="lazy" />
          {/each}
        </span>
        <span class="track" style:min-height="{line.rows * ROW}px">
          {#each line.placed as b}
            <img
              src={itemIconByName(b.item)}
              alt="{itemName(b.item)} at {clock(b.time)}"
              title="{itemName(b.item)} at {clock(b.time)}"
              style:left="{b.x}px"
              style:top="{b.row * ROW}px"
              width="27"
              height="20"
              loading="lazy"
            />
          {/each}
        </span>
      {/each}
    </div>

    <h2 data-block="match.builds.skills">Skills and talents</h2>
    <p class="muted" data-block="match.builds.skills">Skill points in the order they were spent.<About>Every skill point in the order it was spent, with the hero's level under it; hover one for the ability, its level and the time. Talents are listed apart, each with the level it was taken at.</About></p>
    <div class="card" data-block="match.builds.skills">
      <table>
        <thead>
          <tr><th>Hero</th><th>Skills</th><th>Talents</th></tr>
        </thead>
        <tbody>
          {#each players as p (p.player_slot)}
            {@const points = skillPoints(p.player_slot)}
            {@const tree = talentTree(p.player_slot)}
            <tr class={teamOf(p.player_slot)}>
              <td><Hero id={p.hero_id} /></td>
              <td>
                <span class="skills">
                  {#each points.filter((u) => !isTalent(u.ability)) as u}
                    <span title="{abilityName(u.ability)}, level {u.level}, at {clock(u.time)}">
                      <img src={abilityIcon(u.ability)} alt="{abilityName(u.ability)} {u.level}" width="26" height="26" loading="lazy" />
                      {u.hero_level ?? ''}
                    </span>
                  {/each}
                </span>
              </td>
              <td class="talents">
                {#if tree}
                  <!-- as the game draws it: level 25 on top, the taken talents bright, the others grey -->
                  <div class="tree">
                    {#each tree as tier}
                      {#each [tier.left, tier.right] as t, k}
                        <span class="talent" class:left={k === 0} class:taken={t.taken} title={t.taken ? `Taken at level ${t.taken.hero_level ?? '?'}, ${clock(t.taken.time)}` : 'Not taken'}>{abilityName(t.ability)}</span>
                        {#if k === 0}<span class="tier" class:taken={tier.left.taken || tier.right.taken}>{tier.level}</span>{/if}
                      {/each}
                    {/each}
                  </div>
                {:else}
                  {#each points.filter((u) => isTalent(u.ability)) as u}
                    <span title="at {clock(u.time)}"><b>{u.hero_level ?? '–'}</b> {abilityName(u.ability)}</span>
                  {/each}
                {/if}
              </td>
            </tr>
          {/each}
        </tbody>
      </table>
    </div>

  {:else if shown === 'map'}
    <h2>Wards and deaths</h2>
    <p class="timeline">
      <span class="choice" role="group" aria-label="Minutes of the game shown on both maps" title="Minutes of the game shown on both maps">
        {#each periods as from}
          <button aria-pressed={!off.includes(from)} onclick={() => (off = flip(off, from))}>{from}–{from + 10}</button>
        {/each}
      </span>
      <button class="action" onclick={() => (off = every ? [...periods] : [])}>{every ? 'All off' : 'All on'}</button>
      <About>A ward belongs to the ten minutes it was placed in, a death to the ten minutes it happened in. ■ Towers, barracks and the Ancients as they stood at the end of the last ten minutes switched on; an empty one has fallen. Hover a mark for details.</About>
    </p>
    <div class="maps">
      <section>
        <h3>Wards placed</h3>
        <p class="legend">
          <span>Marks in their side's colour</span>
          <span>● Observer</span>
          <span>◆ Sentry</span>
        </p>
        <MiniMap label="Map of the {wardsShown.length} wards placed {periodText}" fallen={match.buildings} at={periodEnd} toggles={[SIDES, KINDS]}>
          {#snippet children(size, on)}
            {#each wardsShown.filter((w) => on[teamOf(w.player_slot)] && on[w.type]) as w}{@render wardMark(w, size * 0.0134, '')}{/each}
          {/snippet}
        </MiniMap>
      </section>
      <section>
        <h3>Deaths</h3>
        <p class="legend">
          <span><i class="swatch radiant"></i>green edge: a Radiant hero died</span>
          <span><i class="swatch dire"></i>red edge: a Dire hero died</span>
        </p>
        <MiniMap label="Map of the {deathsShown.length} hero deaths {periodText}" fallen={match.buildings} at={periodEnd} toggles={[SIDES]}>
          {#snippet controls()}
            <span class="choice victims" role="group" aria-label="Hero whose deaths are shown">
              <button aria-pressed={deathOf === null} onclick={() => (deathOf = null)}>All</button>
              {#each players as p (p.player_slot)}
                <button aria-pressed={deathOf === p.player_slot} onclick={() => (deathOf = p.player_slot)} title={heroName(p.hero_id)}>
                  <img src={heroIcon(p.hero_id)} alt={heroName(p.hero_id)} width="20" height="20" />
                </button>
              {/each}
            </span>
          {/snippet}
          {#snippet children(size, on)}
            {#each deathsShown.filter((d) => on[teamOf(d.player_slot)] && (deathOf === null || d.player_slot === deathOf)) as d}{@render heroMark(d, size * 0.043, deathNote(d))}{/each}
          {/snippet}
        </MiniMap>
      </section>
    </div>

    <details class="card replay">
      <summary>Play back a death</summary>
      <div class="playback">
        <ul aria-label="Deaths {periodText}">
          {#each deathsShown as d}
            <li>
              <button aria-pressed={watching === d} onclick={() => (watching = d)}>
                <span class="num">{clock(d.time)}</span>
                <img src={heroIcon(hero.get(d.player_slot) ?? 0)} alt={name(d.player_slot)} title={name(d.player_slot)} width="22" height="22" loading="lazy" />
                {#if d.killer_slot !== null}
                  <img class="killer" src={heroIcon(hero.get(d.killer_slot) ?? 0)} alt="killed by {name(d.killer_slot)}" title="killed by {name(d.killer_slot)}" width="22" height="22" loading="lazy" />
                {/if}
              </button>
            </li>
          {/each}
        </ul>
        <section>
          {#if !watching}
            <p class="muted">Choose a death to replay the {REPLAY} seconds before it.<About>Choose a death to see the {REPLAY} seconds before it: every hero's position second by second, and the wards standing at that moment. The list follows the part of the game chosen above.</About></p>
          {:else}
            <h3>{deathNote(watching)}</h3>
            <Playback
              matchId={id}
              start={watching.time - REPLAY}
              end={watching.time}
              {players}
              fallen={match.buildings}
              points={[watching]}
              follow={watching.player_slot}
              wards={wardsAt}
              label="the {REPLAY} seconds before {name(watching.player_slot)} died"
            />
            <p class="muted">White ring: the hero that dies.<About>The hero with the white ring is the one that dies; a faded hero is dead, and one that teleports or blinks jumps. Wards as on the map above: ● observer, ◆ sentry. ■ Towers, barracks and the Ancient; an empty one has fallen.</About></p>
          {/if}
        </section>
      </div>
    </details>

  {:else}
    <h2>Teamfights</h2>
    {#if fights.length === 0}
      <p class="muted">No fight with three or more deaths after 10:00.</p>
    {:else}
      <p class="muted">Click a fight to see where it happened.<About>Three or more deaths less than 15 seconds apart, from 10:00 on. Faded heroes neither dealt nor took hero damage and did not die. The bar under the time is how much more net worth one team gained in the fight than the other. Click a fight to see where it happened and what each hero did.</About></p>
      <div class="card">
        <table class="fights">
          <thead>
            <tr>
              <th class="num">Radiant took part</th><th class="num">Damage</th><th class="num">Deaths</th>
              <th class="when">Time and net worth swing</th>
              <th>Deaths</th><th>Damage</th><th>Dire took part</th>
            </tr>
          </thead>
          <tbody>
            {#each fights as fight (fight.n)}
              {@const radiant = fightPlayers(fight.n, true)}
              {@const dire = fightPlayers(fight.n, false)}
              {@const unfolded = open.includes(fight.n)}
              {@const when = `${clock(fight.start)} – ${clock(fight.end)}`}
              {@const gold = swing(fight.n, 'net_worth_gain')}
              <!-- the button in the row is the keyboard's way in; its click reaches this handler too -->
              <!-- svelte-ignore a11y_click_events_have_key_events, a11y_no_noninteractive_element_interactions -->
              <tr class="fight" class:unfolded onclick={() => toggle(fight.n)}>
                <td class="num party">{@render party(fight.n, true)}</td>
                <td class="num">{number(sum(radiant.map((p) => p.damage)))}</td>
                <td class="num">{sum(radiant.map((p) => p.deaths))}</td>
                <td class="when">
                  <button aria-expanded={unfolded}>{when}</button>
                  <span class="tug" aria-hidden="true">
                    <span><i class="radiant" style:width="{(100 * Math.max(gold, 0)) / swingBound[0]}%"></i></span>
                    <span><i class="dire" style:width="{(100 * Math.max(-gold, 0)) / swingBound[0]}%"></i></span>
                  </span>
                  <span class="swing">{ahead(gold)}</span>
                </td>
                <td>{sum(dire.map((p) => p.deaths))}</td>
                <td>{number(sum(dire.map((p) => p.damage)))}</td>
                <td class="party">{@render party(fight.n, false)}</td>
              </tr>
              {#if unfolded}
                {@const dead = fallen(fight)}
                {@const view = viewOf(dead)}
                {@const most = Math.max(1, ...[...radiant, ...dire].flatMap((p) => [p.damage, p.healing]))}
                <tr class="detail">
                  <td colspan="7">
                    <div class="inside">
                      <section>
                        <h3>Swing</h3>
                        {#each GAINS as [key, text], i}
                          {@const v = swing(fight.n, key)}
                          <p class="standing">{text}: {ahead(v)}</p>
                          <span class="tug" aria-hidden="true">
                            <span><i class="radiant" style:width="{(100 * Math.max(v, 0)) / swingBound[i]}%"></i></span>
                            <span><i class="dire" style:width="{(100 * Math.max(-v, 0)) / swingBound[i]}%"></i></span>
                          </span>
                        {/each}
                      </section>
                      <table>
                        <thead>
                          <tr>
                            <th>Hero</th><th class="wide">Damage to heroes</th><th class="wide">Healing</th>
                            <th class="num">Net worth</th><th class="num">Experience</th>
                          </tr>
                        </thead>
                        <tbody>
                          {#each [...radiant, ...dire] as p (p.player_slot)}
                            <tr class={teamOf(p.player_slot)} class:absent={!p.took_part}>
                              <td><Hero id={hero.get(p.player_slot) ?? 0} /></td>
                              {#each [p.damage, p.healing] as v}
                                <td>
                                  <span class="meter"><span><i style:width="{(100 * v) / most}%"></i></span>{number(v)}</span>
                                </td>
                              {/each}
                              <td class="num">{signed(p.net_worth_gain)}</td>
                              <td class="num">{signed(p.xp_gain)}</td>
                            </tr>
                          {/each}
                        </tbody>
                      </table>
                    </div>
                    <!-- under the table, side by side: where the heroes died, and the fight played back -->
                    <div class="fightmaps">
                      <section>
                        <h3>Deaths and wards</h3>
                        <MiniMap label="Where the {dead.length} heroes died in the fight at {when}, and the wards standing there" {view} fallen={match.buildings} at={fight.end} layers={[{ '': 'Deaths and wards', deaths: 'Deaths only', wards: 'Wards only' }]}>
                          {#snippet children(size, on)}
                            {#if on.wards}
                              <!-- a ward that stood through the fight is a dark mark on a light one -->
                              {#each match!.wards.filter((w) => standing(w, fight.start)) as w}{@render wardMark(w, size * 0.04, 'light')}{/each}
                              {#each match!.wards.filter((w) => standing(w, fight.end)) as w}{@render wardMark(w, size * 0.022, 'dark')}{/each}
                            {/if}
                            {#if on.deaths}
                              {#each dead as d}{@render heroMark(d, size * 0.12, deathNote(d))}{/each}
                            {/if}
                          {/snippet}
                        </MiniMap>
                        <p class="legend wardkey">
                          <span><i class="swatch radiant light"></i><i class="swatch dire light"></i>ward up at {clock(fight.start)}</span>
                          <span><i class="swatch radiant dark"></i><i class="swatch dire dark"></i>ward up at {clock(fight.end)}</span>
                          <span>■ building; empty if fallen by {clock(fight.end)}</span>
                        </p>
                      </section>
                      <section>
                        <h3>Playback, {when}</h3>
                        <Playback
                          matchId={id}
                          start={fight.start}
                          end={Math.min(fight.end, match.duration)}
                          {players}
                          fallen={match.buildings}
                          points={dead}
                          wards={wardsAt}
                          label="during the fight at {when}"
                        />
                        <p class="muted">● observer, ◆ sentry, ■ buildings.<About>A faded hero is dead, and one that teleports or blinks jumps. The wards are those standing at each moment: ● observer, ◆ sentry. ■ Towers, barracks and the Ancient; an empty one has fallen.</About></p>
                      </section>
                    </div>
                  </td>
                </tr>
              {/if}
            {/each}
          </tbody>
        </table>
      </div>
    {/if}
  {/if}
{:else}
  <p class="muted">Loading…</p>
{/if}

<style>
  .draft {
    margin: 16px 0;
  }
  .pair {
    display: flex;
    flex-wrap: wrap;
    align-items: start;
    gap: 0 48px;
  }
  .pair > :not(section),
  .pair .picks {
    flex-basis: 100%; /* the lead chart, the no-replay note and the draft's row of boxes keep the whole width */
  }
  .pair .lanes {
    flex: 1 1 360px;
    max-width: 520px;
  }
  .beside {
    display: grid;
    grid-template-columns: minmax(0, 1fr) auto;
    gap: 16px;
  }
  .back {
    margin: 0 0 12px;
  }

  /* the game's own top bar: Radiant on the left, Dire on the right, the score between them */
  .faceoff {
    display: grid;
    grid-template-columns: minmax(0, 1fr) auto minmax(0, 1fr);
    align-items: center;
    gap: 12px 28px;
    margin-bottom: 20px;
  }
  .side {
    display: flex;
    align-items: flex-start;
    gap: 4px;
  }
  .side:first-child {
    justify-content: flex-end;
  }
  .side figure {
    flex: 1 1 0;
    max-width: 104px;
    margin: 0;
    min-width: 0;
    display: flex;
    flex-direction: column;
  }
  .side img {
    width: 100%;
    height: auto;
  }
  /* the team's bar sits between portrait and name, and is not dimmed with a losing portrait */
  .side figure::before {
    content: '';
    order: 1;
    height: 3px;
  }
  figure.radiant::before {
    background: var(--radiant);
  }
  figure.dire::before {
    background: var(--dire);
  }
  figcaption {
    order: 2;
  }
  .side.lost img {
    filter: saturate(0.35) brightness(0.75);
  }
  figcaption {
    padding: 2px 4px;
    background: var(--surface);
    font-size: 12px;
    font-stretch: var(--narrow);
    text-align: center;
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
  }
  .score {
    text-align: center;
  }
  .score p {
    margin: 0;
  }
  .kills {
    display: flex;
    align-items: baseline;
    justify-content: center;
    gap: 16px;
    font-variant-numeric: tabular-nums;
    line-height: 1;
  }
  .kills b {
    font-size: 46px;
    font-weight: 800;
    font-stretch: 125%;
  }
  .kills .radiant {
    color: var(--radiant);
  }
  .kills .dire {
    color: var(--dire);
  }
  .kills span {
    font-size: 16px;
    color: var(--text-2);
  }
  .reparse {
    display: grid;
    gap: 2px;
    margin-top: 4px;
    font-size: 12px;
  }
  .reparse button {
    padding: 0;
    border: 0;
    background: none;
    color: var(--series-1);
    font: inherit;
    cursor: pointer;
  }
  .reparse button:hover:not(:disabled) {
    text-decoration: underline;
  }
  .reparse button:disabled {
    color: var(--muted);
    cursor: progress;
  }
  .result {
    font-weight: 700;
    font-stretch: var(--wide);
    padding: 6px 0 2px;
  }
  .score .muted {
    font-size: 13px;
  }
  .player {
    display: flex;
    align-items: center;
    gap: 8px;
    white-space: nowrap;
  }
  .player .add {
    padding: 0 6px;
    line-height: 18px;
  }
  @media (max-width: 860px) {
    .faceoff {
      grid-template-columns: minmax(0, 1fr) minmax(0, 1fr);
    }
    .score {
      grid-row: 1;
      grid-column: 1 / -1;
    }
    .side:first-child {
      justify-content: flex-start;
    }
  }
  @media (max-width: 560px) {
    .faceoff {
      grid-template-columns: minmax(0, 1fr); /* each team gets the whole width, Radiant above Dire */
    }
  }

  /* the parts of a match, in the look of the site's own navigation */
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
  .tabs button:hover {
    color: var(--text);
  }
  .tabs button[aria-selected='true'] {
    color: var(--text);
    border-bottom-color: var(--text);
  }
  .tabs + :global(h2) {
    margin-top: 0;
  }

  tr.radiant > :first-child,
  tr.team.radiant th {
    box-shadow: inset 3px 0 0 var(--radiant);
  }
  tr.dire > :first-child,
  tr.team.dire th {
    box-shadow: inset 3px 0 0 var(--dire);
  }
  .team th {
    background: var(--page);
    color: var(--text);
    font-size: 14px;
    font-stretch: var(--wide);
  }
  .tag {
    margin-left: 8px;
    padding: 1px 6px;
    border-radius: 3px;
    background: var(--raised);
    color: var(--text-2);
    font-size: 12px;
    font-weight: 500;
    font-stretch: normal;
  }

  .lanes {
    display: grid;
    grid-template-columns: repeat(auto-fit, minmax(300px, 1fr));
    gap: 12px;
    margin-bottom: 12px;
  }
  .lane {
    padding: 14px;
  }
  .versus {
    display: grid;
    grid-template-columns: auto 1fr auto;
    align-items: center;
    gap: 10px;
  }
  .heroes {
    display: flex;
    gap: 3px;
    min-height: 28px;
  }
  /* a rope pulled from the middle: the bar grows towards the side that is ahead in net worth */
  .tug {
    display: grid;
    grid-template-columns: 1fr 1fr;
    height: 8px;
    background: var(--raised);
    border-radius: 2px;
    overflow: hidden;
  }
  .tug span {
    display: flex;
  }
  .tug span:first-child {
    justify-content: flex-end;
    border-right: 1px solid var(--text-2);
  }
  .tug .radiant {
    background: var(--radiant);
  }
  .tug .dire {
    background: var(--dire);
  }
  .standing {
    margin: 8px 0 10px;
    color: var(--text-2);
    font-variant-numeric: tabular-nums;
  }

  .timeline {
    display: grid;
    grid-template-columns: max-content max-content 1fr;
    align-items: center;
    padding: 6px 14px 10px;
  }
  .timeline > * {
    padding: 6px 12px 6px 0;
    border-bottom: 1px solid var(--grid);
    align-self: stretch;
  }
  .head {
    color: var(--muted);
    font-size: 13px;
    font-weight: 600;
    font-stretch: var(--narrow);
  }
  .axis {
    position: relative;
    padding-right: 0;
    font-variant-numeric: tabular-nums;
  }
  .axis span {
    position: absolute;
  }
  .owner {
    display: flex;
    align-items: center;
    padding-left: 10px;
  }
  .owner.radiant {
    box-shadow: inset 3px 0 0 var(--radiant);
  }
  .owner.dire {
    box-shadow: inset 3px 0 0 var(--dire);
  }
  .start {
    display: flex;
    flex-wrap: wrap;
    align-content: center;
    gap: 3px 2px;
    max-width: 90px;
  }
  /* a faint line every five minutes */
  .track {
    position: relative;
    box-sizing: content-box;
    padding-right: 0;
    background-image: repeating-linear-gradient(90deg, var(--grid) 0 1px, transparent 1px var(--step));
  }
  .track img {
    position: absolute;
    margin-top: 6px;
  }
  .timeline img {
    border-radius: 2px;
  }

  /* one skill point: the ability, and under it the hero's level */
  .skills {
    display: flex;
    flex-wrap: wrap;
    gap: 6px 3px;
  }
  .skills span {
    display: grid;
    justify-items: center;
    color: var(--muted);
    font-size: 12px;
    line-height: 1.3;
  }
  .skills img {
    border-radius: 3px;
  }
  .talents {
    white-space: normal;
  }
  .talents > span {
    display: block;
    color: var(--text-2);
  }
  .talents b {
    display: inline-block;
    min-width: 2.2ch;
    color: var(--text);
  }
  /* the talent tree: the left talents flush against the tiers down the middle, the right ones from them */
  .tree {
    display: grid;
    grid-template-columns: minmax(0, 1fr) auto minmax(0, 1fr);
    align-items: center;
    gap: 3px 10px;
    min-width: 400px;
    max-width: 520px;
    font-size: 12px;
    line-height: 1.25;
  }
  .tree .talent {
    display: block;
    color: var(--muted);
    opacity: 0.75;
  }
  .tree .talent.left {
    text-align: right;
  }
  .tree .talent.taken {
    color: var(--text);
    opacity: 1;
    font-weight: 600;
  }
  .tier {
    width: 24px;
    height: 24px;
    display: grid;
    place-items: center;
    border: 1px solid var(--axis);
    border-radius: 50%;
    font-size: 11px;
    color: var(--muted);
  }
  .tier.taken {
    border-color: var(--series-4);
    color: var(--series-4);
  }

  .maps {
    --map-max: min(62vh, 560px);
    display: grid;
    grid-template-columns: repeat(auto-fit, minmax(300px, var(--map-max)));
    gap: 0 32px;
  }
  /* the deaths map has more controls above it: both pictures sit on the same line at the foot of their column */
  .maps section {
    display: flex;
    flex-direction: column;
  }
  .maps section > :global(.map) {
    margin-top: auto;
  }
  .timeline {
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    gap: 6px;
    font-size: 13px;
  }
  .timeline .choice {
    flex: 0 1 auto;
    flex-wrap: nowrap;
  }
  .timeline .choice button {
    white-space: nowrap;
    padding: 4px 10px;
  }
  .maps h3 {
    font-size: 15px;
  }
  .victims button {
    padding: 2px 4px;
  }
  .victims img {
    display: block;
    border-radius: 2px;
  }
  .victims button[aria-pressed='false'] img {
    opacity: 0.55;
  }
  .mark.radiant,
  .swatch.radiant {
    --team: var(--radiant);
  }
  .mark.dire,
  .swatch.dire {
    --team: var(--dire);
  }
  .mark {
    stroke: #fff;
    fill: var(--team);
  }
  /* in a fight: light for a ward up at its start, dark for one up at its end */
  .mark.light {
    fill: color-mix(in srgb, var(--team) 40%, #fff);
    stroke: var(--team);
  }
  .mark.dark {
    fill: color-mix(in srgb, var(--team) 45%, #000);
  }
  .swatch.light {
    background: color-mix(in srgb, var(--team) 40%, #fff);
  }
  .swatch.dark {
    background: color-mix(in srgb, var(--team) 45%, #000);
  }
  .wardkey {
    margin: 8px 0 0;
    font-size: 13px;
  }
  .wardkey .swatch.radiant {
    margin-right: 2px;
  }

  /* the heroes above the net worth chart: its legend, and the switches for its lines */
  .pick {
    display: flex;
    flex-wrap: wrap;
    gap: 8px 28px;
    margin-bottom: 10px;
  }
  .pick div {
    display: flex;
    align-items: center;
    gap: 4px;
  }
  .pick span {
    margin-right: 6px;
    padding-left: 9px;
    color: var(--text-2);
    font-weight: 600;
  }
  .pick .radiant span {
    box-shadow: inset 3px 0 0 var(--radiant);
  }
  .pick .dire span {
    box-shadow: inset 3px 0 0 var(--dire);
  }
  .pick button {
    display: grid;
    justify-items: center;
    gap: 4px;
    padding: 4px 6px 6px;
    background: var(--surface);
    border: 0;
    border-radius: 4px;
    cursor: pointer;
  }
  .pick i {
    width: 28px;
    border-top: 3px solid;
  }
  .pick i.dashed {
    border-top-style: dashed;
  }
  .pick button[aria-pressed='false'] {
    background: none;
  }
  .pick button[aria-pressed='false'] > * {
    opacity: 0.3;
    filter: grayscale(1);
  }

  .fights .when {
    text-align: center;
    color: var(--text-2);
  }
  .when .tug {
    width: 150px;
    background: var(--axis); /* the row turns the colour of the usual track when hovered or unfolded */
    margin: 5px auto 3px;
  }
  .swing {
    display: block;
    font-size: 13px;
  }
  .party img {
    vertical-align: middle;
    margin: 0 1px;
  }
  .party .absent {
    opacity: 0.25;
  }
  .fight,
  .foldable {
    cursor: pointer;
  }
  .foldable.unfolded td {
    border-bottom-color: transparent;
    background: var(--raised);
  }
  /* the scoreboard's fold mark, drawn like the fights' */
  .more {
    padding: 4px;
    background: none;
    border: 0;
    cursor: pointer;
  }
  .more::after {
    content: '';
    display: block;
    border: 4px solid transparent;
    border-left-color: var(--muted);
    border-right-width: 0;
    transition: transform 0.15s;
  }
  .more[aria-expanded='true']::after {
    transform: rotate(90deg);
  }
  .more-stats {
    display: grid;
    grid-template-columns: repeat(auto-fit, minmax(220px, 1fr));
    gap: 12px 36px;
  }
  .more-stats h3 {
    margin: 0 0 6px;
    font-size: 13px;
    color: var(--text-2);
  }
  .more-stats dl {
    margin: 0;
  }
  .more-stats dl div {
    display: flex;
    justify-content: space-between;
    gap: 12px;
    padding: 3px 0;
    border-bottom: 1px solid var(--border);
    font-size: 13px;
  }
  .more-stats dt {
    color: var(--text-2);
  }
  .more-stats dd {
    margin: 0;
    color: var(--text);
    font-variant-numeric: tabular-nums;
  }
  .when button {
    font: inherit;
    color: inherit;
    background: none;
    border: 0;
    padding: 0;
    cursor: pointer;
  }
  /* the mark turns down when the fight is unfolded */
  .when button::after {
    content: '';
    display: inline-block;
    margin-left: 8px;
    border: 4px solid transparent;
    border-left-color: var(--muted);
    border-right-width: 0;
    transition: transform 0.15s;
  }
  .when button[aria-expanded='true']::after {
    transform: rotate(90deg);
  }
  .fight.unfolded td {
    border-bottom-color: transparent;
    background: var(--raised);
  }
  /* an unfolded fight is a well in the card; hovering it lights nothing up */
  .detail td {
    background: none;
  }
  .detail > td {
    padding: 16px;
    background: var(--page);
    white-space: normal;
  }
  .inside {
    display: grid;
    grid-template-columns: 250px minmax(0, 1fr);
    align-items: start;
    gap: 16px 28px;
  }
  .inside .standing {
    margin: 0 0 4px;
  }
  .inside .tug {
    margin-bottom: 10px;
  }
  .fightmaps {
    --map-max: 460px;
    display: grid;
    grid-template-columns: repeat(auto-fit, minmax(280px, var(--map-max)));
    align-items: start;
    gap: 0 32px;
    margin-top: 16px;
  }
  .fightmaps .muted {
    max-width: var(--map-max);
    margin: 8px 0 0;
    font-size: 13px;
  }
  .inside th.wide {
    width: 28%;
  }
  .inside tr.absent td {
    color: var(--muted);
  }
  .meter {
    display: grid;
    grid-template-columns: minmax(40px, 1fr) 6ch;
    align-items: center;
    gap: 8px;
    text-align: right;
  }
  .meter span {
    display: flex;
    height: 8px;
  }
  .meter i {
    border-radius: 0 2px 2px 0;
  }
  tr.radiant .meter i {
    background: var(--radiant);
  }
  tr.dire .meter i {
    background: var(--dire);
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

  .replay {
    margin-top: 16px;
  }
  .replay summary {
    padding: 11px 14px;
    font-weight: 600;
    cursor: pointer;
  }
  .playback {
    display: grid;
    grid-template-columns: 250px minmax(0, 1fr);
    align-items: start;
    gap: 16px 28px;
    padding: 4px 14px 14px;
  }
  .playback ul {
    list-style: none;
    margin: 0;
    padding: 0;
    max-height: 600px;
    overflow-y: auto;
    font-variant-numeric: tabular-nums;
  }
  .playback li button {
    display: flex;
    align-items: center;
    gap: 7px;
    width: 100%;
    padding: 4px 8px;
    font: inherit;
    color: var(--text-2);
    text-align: left;
    background: none;
    border: 0;
    border-radius: 3px;
    cursor: pointer;
  }
  .playback li button[aria-pressed='true'] {
    background: var(--raised);
    color: var(--text);
  }
  .playback li .num {
    min-width: 5ch;
  }
  .playback .killer {
    margin-left: auto;
  }
  .playback h3 {
    margin-top: 0;
    font-size: 15px;
  }
  .playback section .muted {
    max-width: 520px;
    font-size: 13px;
  }
  @media (max-width: 760px) {
    .inside,
    .playback {
      grid-template-columns: minmax(0, 1fr);
    }
    .playback ul {
      max-height: 220px;
    }
  }
  @media (prefers-reduced-motion: reduce) {
    .more::after,
    .when button::after {
      transition: none;
    }
  }
</style>
