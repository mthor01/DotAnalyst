<script lang="ts">
  import type { CalendarEntry, Side } from './leagues'

  // a tournament's series by day, one month at a time: played ones with their score, the ones to come with their start.
  // A played one opens its games (onpick); under 700px only the days with series are listed
  let { entries, logo, onpick, now = Date.now() / 1000 }: {
    entries: CalendarEntry[]
    logo: (teamId: number) => string | null
    onpick?: (key: string) => void
    now?: number
  } = $props()

  const monthOf = (t: number) => {
    const d = new Date(t * 1000)
    return d.getFullYear() * 12 + d.getMonth()
  }
  const dayKey = (d: Date) => `${d.getFullYear()}-${d.getMonth()}-${d.getDate()}`
  const first = $derived(Math.min(...entries.map((e) => monthOf(e.time))))
  const last = $derived(Math.max(...entries.map((e) => monthOf(e.time))))
  // the month of today while the tournament runs, else the nearest end of it
  const start = $derived(Math.min(Math.max(monthOf(now), first), last))
  let shift = $state(0) // months from `start` the arrows moved
  const month = $derived(Math.min(Math.max(start + shift, first), last))

  const byDay = $derived.by(() => {
    const found = new Map<string, CalendarEntry[]>()
    for (const e of [...entries].sort((a, b) => a.time - b.time)) {
      const key = dayKey(new Date(e.time * 1000))
      found.set(key, [...(found.get(key) ?? []), e])
    }
    return found
  })
  /** The month's weeks from the first with a series to the last (the first and the last month of a tournament leave
   *  out the empty weeks around it), after as many empty cells as the first day shown is past Monday */
  const cells = $derived.by(() => {
    const year = Math.floor(month / 12)
    const all = Array.from({ length: new Date(year, (month % 12) + 1, 0).getDate() }, (_, i) => new Date(year, month % 12, i + 1))
    const busy = all.map((d, i) => (byDay.has(dayKey(d)) ? i : -1)).filter((i) => i >= 0)
    const weekday = (d: Date) => (d.getDay() + 6) % 7 // Monday 0
    const from = busy.length ? Math.max(0, busy[0] - weekday(all[busy[0]])) : 0
    const to = busy.length ? Math.min(all.length - 1, busy.at(-1)! + 6 - weekday(all[busy.at(-1)!])) : all.length - 1
    return { pad: weekday(all[from]), days: all.slice(from, to + 1) }
  })
  const today = $derived(dayKey(new Date(now * 1000)))
  const title = $derived(new Date(Math.floor(month / 12), month % 12, 1).toLocaleDateString('en-GB', { month: 'long', year: 'numeric' }))
  const hm = (t: number) => new Date(t * 1000).toLocaleTimeString('en-GB', { hour: '2-digit', minute: '2-digit' })
  const teamName = (s: Side) => s.name ?? 'TBD'
  /** A team without a logo: its initials, or its name when that is short */
  const short = (s: Side) => (!s.name ? 'TBD' : s.name.length <= 5 ? s.name : s.name.split(/\s+/).map((w) => w[0]).join('').slice(0, 3).toUpperCase())
  const about = (e: CalendarEntry) =>
    `${teamName(e.teams[0])} ${e.score ? `${e.score[0]} – ${e.score[1]}` : 'vs'} ${teamName(e.teams[1])}, ${e.score ? '' : `${hm(e.time)}, `}${e.best_of ? `Bo${e.best_of}` : ''}${e.score && onpick ? '. Click for its games' : ''}`
</script>

{#snippet mark(s: Side, lost: boolean)}
  {@const src = s.team_id ? logo(s.team_id) : null}
  <span class="mark" class:lost>
    {#if src}<img {src} alt={teamName(s)} width="18" height="18" loading="lazy" />{:else}{short(s)}{/if}
  </span>
{/snippet}

{#snippet inside(e: CalendarEntry)}
  {@render mark(e.teams[0], !!e.score && e.score[0] < e.score[1])}
  <span class="mid">{e.score ? `${e.score[0]}–${e.score[1]}` : hm(e.time)}</span>
  {@render mark(e.teams[1], !!e.score && e.score[1] < e.score[0])}
{/snippet}

<div class="calendar">
  <div class="head">
    <button class="action" onclick={() => (shift = month - 1 - start)} disabled={month <= first} aria-label="Month before">‹</button>
    <h4 aria-live="polite">{title}</h4>
    <button class="action" onclick={() => (shift = month + 1 - start)} disabled={month >= last} aria-label="Month after">›</button>
  </div>
  <div class="month">
    {#each ['Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat', 'Sun'] as w (w)}<span class="weekday">{w}</span>{/each}
    {#each { length: cells.pad }, i (i)}<span class="pad"></span>{/each}
    {#each cells.days as d (d.getTime())}
      {@const found = byDay.get(dayKey(d)) ?? []}
      <div class="day" class:empty={!found.length} class:today={dayKey(d) === today}>
        <span class="date">{d.toLocaleDateString('en-GB', { weekday: 'short', day: 'numeric', month: 'short' })}</span>
        <span class="number">{d.getDate()}</span>
        {#each found as e (e.key)}
          {#if e.score && onpick}
            <button class="entry" title={about(e)} aria-label={about(e)} onclick={() => onpick(e.key)}>{@render inside(e)}</button>
          {:else}
            <div class="entry" class:ahead={!e.score} title={about(e)} aria-label={about(e)} role="note">{@render inside(e)}</div>
          {/if}
        {/each}
      </div>
    {/each}
  </div>
</div>

<style>
  .head {
    display: flex;
    align-items: center;
    gap: 12px;
    margin-bottom: 10px;
  }
  .head h4 {
    margin: 0;
    min-width: 9em;
    text-align: center;
  }
  .month {
    display: grid;
    grid-template-columns: repeat(7, minmax(0, 1fr));
    gap: 4px;
  }
  .weekday {
    padding: 0 6px;
    font-size: 12px;
    color: var(--muted);
  }
  .day {
    display: flex;
    flex-direction: column;
    gap: 3px;
    min-height: 64px;
    padding: 4px 6px 6px;
    background: var(--page);
    border-radius: 4px;
  }
  .day.empty .number {
    color: var(--muted);
  }
  .day.today {
    box-shadow: inset 0 0 0 1px var(--series-1);
  }
  .number {
    font-size: 12px;
    font-weight: 600;
  }
  .date {
    display: none;
  }
  .entry {
    display: grid;
    grid-template-columns: 1fr auto 1fr;
    align-items: center;
    gap: 4px;
    padding: 2px 4px;
    border: 0;
    border-radius: 3px;
    background: var(--surface);
    color: var(--text);
    font: inherit;
    font-size: 12px;
    text-align: center;
  }
  button.entry {
    cursor: pointer;
  }
  button.entry:hover {
    background: var(--raised);
  }
  .entry.ahead .mid {
    color: var(--text-2);
    font-weight: 400;
  }
  .mid {
    font-weight: 700;
    font-variant-numeric: tabular-nums;
    white-space: nowrap;
  }
  .mark {
    display: flex;
    justify-content: center;
    min-width: 0;
    overflow: hidden;
    font-size: 11px;
    font-weight: 600;
    white-space: nowrap;
  }
  .mark img {
    display: block;
    object-fit: contain;
  }
  .mark.lost {
    opacity: 0.45;
  }
  /* a phone: no grid, only the days with series, each with its date */
  @media (max-width: 700px) {
    .month {
      grid-template-columns: 1fr;
    }
    .weekday,
    .pad,
    .day.empty,
    .number {
      display: none;
    }
    .date {
      display: block;
      font-size: 12px;
      font-weight: 600;
    }
    .day {
      min-height: 0;
    }
    .entry {
      max-width: 220px;
    }
  }
</style>
