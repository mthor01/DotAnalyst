<script module lang="ts">
  /** The tour of the main features: the step shown, -1 while there is none. The first start and Settings start it */
  export const tour = $state({ step: -1 })
</script>

<script lang="ts">
  import { untrack } from 'svelte'

  /** A card per step next to the parts it explains, which are cut out of a dimmed page; see Tour in IMPLEMENTATION.md */
  let { maxAge }: { maxAge: number } = $props()

  /** hash: the page the step opens; at: the part it points at, the first selector found (none: the card is centred);
   * with: more parts lit beside it; open: a part shown as on hover; act: what the user does to the part before Next
   * (the part takes the mouse then), and then: the text once done. with and open of a step with act count once done */
  type Step = {
    title: string
    text: string
    hash: string
    at?: string[]
    with?: string[]
    open?: string
    act?: { event: 'mouseover' | 'click'; on: string }
    then?: string
  }
  const steps = $derived<Step[]>([
    {
      title: 'Your profile',
      text: 'The Overview sums up your matches: win rate, lanes won, K/D/A, the roles and heroes you play, your activity, your recent form and your averages. Which matches it counts, the filters on the right decide: by default your newest 100.',
      hash: 'profile',
      at: ['.content'],
    },
    {
      title: 'Filters for every tab',
      text: 'The filters hold for every tab of the profile: Overview, Matches, Heroes, Laning, Warding and Teammates all count the same matches. Pick how many of the newest, only those with a parsed replay, a role, solo or party games, the lobby, the game mode or a hero.',
      hash: 'profile',
      at: ['aside.panel'],
      with: ['.content [role="tablist"]'],
    },
    {
      title: 'Matches',
      text: 'Click Matches to see your matches one by one.',
      then: 'Here they are, newest first.',
      hash: 'profile',
      at: ['.content [role="tab"][data-block="profile.matches"]'],
      act: { event: 'click', on: '[data-block="profile.matches"]' },
    },
    {
      title: 'A match at a glance, or in full',
      text: "Almost everywhere on the site a match unfolds with a click on its row: its scoreboard, for a quick look. The Open match button shows everything about it: the draft, the lanes, the item and skill builds, wards and deaths, the teamfights and the replay on a map.",
      hash: 'profile/matches',
      at: ['tr.folds', '.content'],
    },
    {
      title: 'Player comparison',
      text: 'Here you compare any two profiles you added, side by side: the same numbers, the better of the two in green, and both players\' wards. DotAnalyst is still downloading the rest of your history, and that can take a while: your numbers here and on your profile fill in as it goes.',
      hash: 'compare',
      at: ['.content'],
    },
    {
      title: 'Replays first, then stats',
      text: `Most stats come from each match's replay, which DotAnalyst downloads and parses in the background, one after another. When a player is new, their whole match history has to go through that, which takes a while: up to a few hours. Once the history is in, each new game shows up shortly after it's played. Replays older than ${maxAge} days can't be fetched anymore, so those matches stay without replay stats.`,
      hash: 'profile',
      at: ['.progress'],
    },
    {
      title: 'What is happening right now',
      text: 'This bar counts the replays parsed. Hover over it now to see what runs in the background.',
      then: 'That is the overview: each step at work, the matches under way and how far each profile got. Click the bar for the whole queue.',
      hash: 'profile',
      at: ['.progress'],
      with: ['.progress .panel'],
      open: '.progress',
      act: { event: 'mouseover', on: '.progress' },
    },
    {
      title: 'Reload',
      text: "Pages don't refresh by themselves while matches and replays come in. Click ↻ now to reload the page with the data stored so far.",
      then: 'Reloaded. Click it whenever you want to see what came in since.',
      hash: 'profile',
      at: ['.reload'],
      act: { event: 'click', on: '.reload' },
    },
    {
      title: 'More profiles',
      text: 'Add profile tracks another player: enter their friend id or Steam id. Switch between the profiles with the name at the top of the profile; Settings picks the one DotAnalyst opens with.',
      hash: 'profile',
      at: ['[data-tour="add-profile"]'],
    },
    {
      title: 'Teammates',
      text: 'The Teammates tab shows how you do with the tracked players you play with. Click Add frequent teammates now: it tracks everyone who often was on your team in your recent matches.',
      then: 'Done: the line under the button says whom it added. Their matches load in the background like yours, and each gets a card here with your games and win rate together.',
      hash: 'profile/teammates',
      at: ['[data-tour="add-teammates"]', '[data-block="profile.teammates"]'],
      act: { event: 'click', on: '[data-tour="add-teammates"]' },
    },
    {
      title: 'Tournaments',
      text: 'Tournaments follows pro and amateur Dota tournaments: their brackets, games and stats. Open the Explore tab now.',
      then: 'Explore lists the tournaments under way, coming up and just finished; the search above finds any other.',
      hash: 'tournaments',
      at: ['[data-block="tournaments.explore"]'],
      act: { event: 'click', on: '[data-block="tournaments.explore"]' },
    },
    {
      title: 'Subscribing',
      text: 'Subscribe to a tournament with its button, here or on its page. DotAnalyst then stores all of its games as it does yours: you get its heroes, players and head-to-head stats, and every game opens on the match page.',
      hash: 'tournaments/explore',
      at: ['[data-tour="subscribe"][aria-pressed="false"]', '[data-tour="subscribe"]'],
    },
    {
      title: 'Your tournaments',
      text: 'The tournaments you subscribed to show up on the Home tab: their live games, the matches coming up and the latest results.',
      hash: 'tournaments',
      at: ['[data-block="tournaments.home.mine"]', '[data-block="tournaments.home"]'],
    },
    {
      title: "That's the tour",
      text: 'Your matches load in the background now; click ↻ now and then to see them come in. Settings (⚙) starts this tour again, on its General tab.',
      hash: 'profile',
      at: ['.gear'],
    },
  ])
  const step = $derived(tour.step >= 0 ? steps[tour.step] : undefined)
  const last = $derived(tour.step === steps.length - 1)

  type Box = { x: number; y: number; w: number; h: number }
  let parts = $state<Box[]>([]) // the lit parts, in the window: the step's at first, then its with
  const box = $derived<Box | null>(parts[0] ?? null)
  let window_ = $state({ w: innerWidth, h: innerHeight })
  let cardW = $state(360)
  let cardH = $state(200)
  let next = $state<HTMLButtonElement>()

  /** A part's rectangle, cut to the window (a page taller than it is lit as far as it shows); null when it has no size:
   *  display: none (a part hidden in Design, a folded panel) */
  function inWindow(el: Element | null | undefined): Box | null {
    const r = el?.getBoundingClientRect()
    if (!r || !(r.width || r.height)) return null
    const [x, y] = [Math.max(r.left, 0), Math.max(r.top, 0)]
    const [w, h] = [Math.min(r.right, innerWidth) - x, Math.min(r.bottom, innerHeight) - y]
    return w > 0 && h > 0 ? { x, y, w, h } : null // scrolled out of the window: found, but nothing to light yet
  }

  let did = $state(false) // the step's act was done
  // a step with act holds Next until it is done, unless its part is not there to act on (a new profile has no tabs yet)
  const waiting = $derived(!!step?.act && !did && !!box)
  const shown = $derived(!step?.act || did) // whether the step's with and open count

  // the step's open part stays open as on hover
  $effect(() => {
    if (!step?.open || !shown) return
    const opened = document.querySelector(step.open)
    opened?.setAttribute('data-tour-open', '')
    return () => opened?.removeAttribute('data-tour-open')
  })

  // opens the step's page, then follows its parts every frame: the page may load, grow or scroll under them
  $effect(() => {
    if (!step) return
    if (location.hash.slice(1) !== step.hash) location.hash = step.hash
    did = false
    const act = step.act
    const acted = (e: Event) => {
      if (act && e.target instanceof Element && e.target.closest(act.on)) did = true
    }
    if (act) document.addEventListener(act.event, acted, true) // capture: before the part's own handler changes the page
    let scrolled = false
    let frame = requestAnimationFrame(function follow() {
      const el = step.at?.map((s) => document.querySelector(s)).find((e) => inWindow(e) ?? e?.getClientRects().length)
      if (el && !scrolled) {
        el.scrollIntoView({ block: 'nearest' })
        scrolled = true
      }
      const main = inWindow(el)
      const extra = step.with && (!step.act || did) ? step.with.map((s) => inWindow(document.querySelector(s))) : []
      const found = main ? [main, ...extra.filter((b): b is Box => !!b)] : []
      if (JSON.stringify(found) !== JSON.stringify(parts)) parts = found
      frame = requestAnimationFrame(follow)
    })
    untrack(() => next)?.focus()
    return () => {
      cancelAnimationFrame(frame)
      if (act) document.removeEventListener(act.event, acted, true)
    }
  })

  const PAD = 6 // the cut-outs' margin around a part
  const GAP = 12 // between the cut-outs and the card
  const EDGE = 16
  // the card goes beside all the lit parts: below them, else above, left, right; else at the bottom of the window
  const place = $derived.by(() => {
    const { w: W, h: H } = window_
    const x = (left: number) => Math.min(Math.max(left, EDGE), W - cardW - EDGE)
    const y = (top: number) => Math.min(Math.max(top, EDGE), H - cardH - EDGE)
    if (!parts.length) return { left: (W - cardW) / 2, top: Math.max(EDGE, (H - cardH) / 2) }
    const l = Math.min(...parts.map((p) => p.x)) - PAD
    const t = Math.min(...parts.map((p) => p.y)) - PAD
    const r = Math.max(...parts.map((p) => p.x + p.w)) + PAD
    const b = Math.max(...parts.map((p) => p.y + p.h)) + PAD
    if (b + GAP + cardH <= H - EDGE) return { left: x(l), top: b + GAP }
    if (t - GAP - cardH >= EDGE) return { left: x(l), top: t - GAP - cardH }
    if (l - GAP - cardW >= EDGE) return { left: l - GAP - cardW, top: y(t) }
    if (r + GAP + cardW <= W - EDGE) return { left: r + GAP, top: y(t) }
    return { left: x((W - cardW) / 2), top: H - cardH - EDGE }
  })

  /** The window less the step's part, as a clip-path: evenodd leaves the part out of the blocker, so the mouse reaches it */
  const hole = ({ x, y, w, h }: Box) =>
    `path(evenodd, "M0 0H${window_.w}V${window_.h}H0Z M${x - PAD} ${y - PAD}h${w + 2 * PAD}v${h + 2 * PAD}h${-w - 2 * PAD}Z")`

  const end = () => (tour.step = -1)
  const go = (by: number) => (tour.step + by >= steps.length ? end() : (tour.step = Math.max(0, tour.step + by)))
  function keys(e: KeyboardEvent) {
    if (!step) return
    if (e.key === 'Escape') end()
    else if (e.key === 'ArrowRight' && !waiting) go(1)
    else if (e.key === 'ArrowLeft') go(-1)
  }
</script>

<svelte:window onkeydown={keys} onresize={() => (window_ = { w: innerWidth, h: innerHeight })} />

{#if step}
  <!-- catches the clicks outside the card, so the page stays where the step put it; one with act lets the mouse reach
       its part, through a hole cut in the blocker -->
  <div class="blocker" style:clip-path={step.act && box ? hole(box) : null}></div>
  <!-- the dimmed page with a hole for each lit part: a mask, as one box's shadow can leave out only one -->
  <svg class="shade" width={window_.w} height={window_.h} aria-hidden="true">
    <defs>
      <mask id="tour-holes">
        <rect width="100%" height="100%" fill="white" />
        {#each parts as p}<rect x={p.x - PAD} y={p.y - PAD} width={p.w + 2 * PAD} height={p.h + 2 * PAD} rx="6" fill="black" />{/each}
      </mask>
    </defs>
    <rect width="100%" height="100%" class="dim" mask="url(#tour-holes)" />
    {#each parts as p}<rect class="ring" x={p.x - PAD} y={p.y - PAD} width={p.w + 2 * PAD} height={p.h + 2 * PAD} rx="6" />{/each}
  </svg>
  <div class="card tour" role="dialog" aria-modal="true" aria-labelledby="tour-title" aria-describedby="tour-text"
    style:left="{place.left}px" style:top="{place.top}px" bind:offsetWidth={cardW} bind:offsetHeight={cardH}>
    <p class="muted count">{tour.step + 1} of {steps.length}</p>
    <h2 id="tour-title">{step.title}</h2>
    <p id="tour-text">{did && step.then ? step.then : step.text}</p>
    <div class="buttons">
      <button class="skip" onclick={end}>{last ? 'Close' : 'End tour'}</button>
      {#if tour.step > 0}<button class="action" onclick={() => go(-1)}>Back</button>{/if}
      <button class="action next" bind:this={next} onclick={() => go(1)} disabled={waiting} title={waiting ? 'Try it first' : undefined}>{last ? 'Done' : 'Next'}</button>
    </div>
  </div>
{/if}

<style>
  .blocker {
    position: fixed;
    inset: 0;
    z-index: 1000;
  }
  .shade {
    position: fixed;
    inset: 0;
    z-index: 1001;
    pointer-events: none;
  }
  .shade .dim {
    fill: rgba(8, 10, 14, 0.72);
  }
  .shade .ring {
    fill: none;
    stroke: var(--series-1);
    stroke-width: 2;
  }
  .tour {
    position: fixed;
    z-index: 1002;
    box-sizing: border-box;
    width: min(360px, calc(100vw - 32px));
    padding: 14px 18px;
    border: 1px solid var(--border);
    box-shadow: 0 8px 24px rgba(0, 0, 0, 0.5);
    overflow: visible;
  }
  .count {
    margin: 0;
    font-size: 0.85em;
  }
  h2 {
    margin: 4px 0 8px;
    font-size: 1.1em;
  }
  #tour-text {
    margin: 0 0 14px;
    line-height: 1.45;
    color: var(--text-2);
  }
  .buttons {
    display: flex;
    gap: 6px;
    align-items: center;
  }
  .skip {
    margin-right: auto;
    font: inherit;
    color: var(--muted);
    background: none;
    border: 0;
    padding: 4px 0;
    cursor: pointer;
  }
  .next {
    background: var(--series-1);
  }
  .next:disabled {
    background: var(--raised);
  }
  /* the progress bar's overview opens on hover; its step shows it without one. Progress styles it scoped, hence !important */
  :global(.progress[data-tour-open] .panel) {
    display: block !important;
  }
</style>
