<script module lang="ts">
  /** The tour of the main features: the step shown, -1 while there is none. The first start and Settings start it.
   *  example: the player the comparison shows beside the main profile while the tour runs, untracked (see Tour in
   *  IMPLEMENTATION.md), null without one */
  export const tour = $state<{ step: number; example: number | null }>({ step: -1, example: null })
</script>

<script lang="ts">
  import { untrack } from 'svelte'
  import { get } from './api'
  import { prefs } from './settings.svelte'

  /** A card per step next to the parts it explains, which are cut out of a dimmed page; see Tour in IMPLEMENTATION.md */
  let { maxAge }: { maxAge: number } = $props()

  /** hash: the page the step opens; at: the part it points at, the first selector found (none: the card is centred);
   * with: more parts lit beside it; open: a part shown as on hover; act: what the user does to the part before Next
   * (the part takes the mouse then; clicks on its skip parts are stopped), then: the text once done, and thenAt: the
   * parts lit once done instead of at, as one box around all of them. with and open of a step with act count once done.
   * Texts stay short and plain, without colons or semicolons */
  type Step = {
    title: string
    text: string
    hash: string
    at?: string[]
    with?: string[]
    open?: string
    act?: { event: 'mouseover' | 'click'; on: string; skip?: string }
    then?: string
    thenAt?: string[]
  }
  const PROFILE_TAB = (id: string) => `.content [role="tab"][data-block="profile.${id}"]`
  const PAGE_LINK = (id: string) => `nav[aria-label="Pages"] a[href="#${id}"]`
  const TOURNAMENTS_TAB = (id: string) => `.tabs button[data-block="tournaments.${id}"]`
  const steps = $derived<Step[]>([
    {
      title: 'Your profile',
      text: 'This is your Overview. It sums up your matches at a glance. The filters on the right decide which matches count.',
      hash: 'profile',
      at: ['.content'],
    },
    {
      title: 'Filters for every tab',
      text: 'The filters work on every tab of your profile. Change them once and all tabs follow.',
      hash: 'profile',
      at: ['aside.panel'],
      with: ['.content [role="tablist"]'],
    },
    {
      title: 'Matches',
      text: 'Click Matches to see your games one by one.',
      then: 'Here they are, newest first.',
      hash: 'profile',
      at: [PROFILE_TAB('matches')],
      act: { event: 'click', on: '[data-block="profile.matches"]' },
      thenAt: ['.content'],
    },
    {
      title: 'Unfold a match',
      text: 'Click your newest match to unfold it.',
      then: 'This quick look works almost everywhere on the site.',
      hash: 'profile/matches',
      at: ['tr.folds'],
      act: { event: 'click', on: 'tr.folds', skip: 'a[href]' },
      thenAt: ['tr.folds', 'tr.more'],
    },
    {
      title: 'Open match',
      text: 'Open match shows every detail of a game. We skip that for now and move on.',
      hash: 'profile/matches',
      at: ['tr.folds .open'],
    },
    {
      title: 'Teammates',
      text: 'Click Teammates.',
      then: 'This tab shows how you perform with your usual teammates. That includes your friends, and it also shows which heroes you do well with or against.',
      hash: 'profile/matches',
      at: [PROFILE_TAB('teammates')],
      act: { event: 'click', on: '[data-block="profile.teammates"]' },
      thenAt: ['.content'],
    },
    {
      title: 'Add your teammates',
      text: 'Click Add frequent teammates. It finds the players you often play with and adds them to your profiles.',
      then: 'Done. Their matches now load in the background like yours.',
      hash: 'profile/teammates',
      at: ['[data-tour="add-teammates"]', '[data-block="profile.teammates"]'],
      act: { event: 'click', on: '[data-tour="add-teammates"]' },
    },
    {
      title: 'Add profile',
      text: 'Add profile is how you add any profile yourself, by friend id or Steam id. Switch between your profiles with the name at the top.',
      hash: 'profile/teammates',
      at: ['[data-tour="add-profile"]'],
      with: ['header.title .pick'],
    },
    {
      title: 'Player comparison',
      text: 'Click Player comparison.',
      then: 'Here you compare yourself directly with your friends or with pro players you added. DotAnalyst always gets your main profile first, so you may have to wait a bit before this is ready.',
      hash: 'profile/teammates',
      at: [PAGE_LINK('compare')],
      act: { event: 'click', on: PAGE_LINK('compare') },
      thenAt: ['.content'],
    },
    {
      title: 'Replays first, then stats',
      text: `Most stats come from the replays. DotAnalyst downloads them in the background one after another. For a new player this takes a while. After that each new game shows up soon after you play it. Replays older than ${maxAge} days can't be downloaded anymore.`,
      hash: 'profile',
      at: ['.progress'],
    },
    {
      title: 'What is happening right now',
      text: 'Hover over this bar to see what runs in the background.',
      then: 'Here you see each step at work and how far each profile got. Clicking the bar opens a detailed debugging page, but we skip that for now.',
      hash: 'profile',
      at: ['.progress'],
      with: ['.progress .panel'],
      open: '.progress',
      act: { event: 'mouseover', on: '.progress' },
    },
    {
      title: 'Reload',
      text: 'DotAnalyst updates your data in the background, but your screen only shows it once you change tabs or reload with this button. Click ↻ now.',
      then: 'Done. Use it whenever you want to see the newest data.',
      hash: 'profile',
      at: ['.reload'],
      act: { event: 'click', on: '.reload' },
    },
    {
      title: 'Tournaments',
      text: 'Click Tournaments.',
      then: 'This is Home. It shows the tournaments you subscribed to, so for now it is empty. Let us find some.',
      hash: 'profile',
      at: [PAGE_LINK('tournaments')],
      act: { event: 'click', on: PAGE_LINK('tournaments') },
      thenAt: ['.content'],
    },
    {
      title: 'Explore',
      text: 'Click Explore.',
      then: 'Explore shows the tournaments going on, coming up and just finished.',
      hash: 'tournaments',
      at: [TOURNAMENTS_TAB('explore')],
      act: { event: 'click', on: TOURNAMENTS_TAB('explore') },
      thenAt: ['.content'],
    },
    {
      title: 'Subscribing',
      text: 'Subscribe to a tournament with this button. DotAnalyst then stores all its games and works out its stats.',
      hash: 'tournaments/explore',
      at: ['[data-tour="subscribe"][aria-pressed="false"]', '[data-tour="subscribe"]'],
    },
    {
      title: 'Back to Home',
      text: 'Click Home.',
      then: 'Now Home shows the tournaments you subscribed to, with live games and the latest results.',
      hash: 'tournaments/explore',
      at: [TOURNAMENTS_TAB('home')],
      act: { event: 'click', on: TOURNAMENTS_TAB('home') },
      thenAt: ['.content'],
    },
    {
      title: "That's the tour",
      text: 'Your matches keep loading in the background. Click ↻ now and then to see them come in. You can start this tour again in Settings.',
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

  /** One box around all these, null when none is there */
  function around(boxes: (Box | null)[]): Box | null {
    const found = boxes.filter((b): b is Box => !!b)
    if (!found.length) return null
    const [x, y] = [Math.min(...found.map((b) => b.x)), Math.min(...found.map((b) => b.y))]
    return { x, y, w: Math.max(...found.map((b) => b.x + b.w)) - x, h: Math.max(...found.map((b) => b.y + b.h)) - y }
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
      if (!act || !(e.target instanceof Element) || !e.target.closest(act.on)) return
      if (act.skip && e.target.closest(act.skip)) {
        e.preventDefault() // Open match and the like stay where they are: the step only shows them
        e.stopPropagation()
      } else did = true
    }
    if (act) document.addEventListener(act.event, acted, true) // capture: before the part's own handler changes the page
    let scrolled = false
    let frame = requestAnimationFrame(function follow() {
      const el = step.at?.map((s) => document.querySelector(s)).find((e) => inWindow(e) ?? e?.getClientRects().length)
      if (el && !scrolled) {
        el.scrollIntoView({ block: 'nearest' })
        scrolled = true
      }
      const main = step.thenAt && did ? around(step.thenAt.map((s) => inWindow(document.querySelector(s)))) : inWindow(el)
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

  // the example for the comparison, asked for as the tour starts; it goes when the tour ends
  $effect(() => {
    const main = prefs.s?.main_account
    if (tour.step < 0 || !main) return
    untrack(() => tour.example) ?? get<{ account_id: number | null }>(`accounts/${main}/example`).then((r) => (tour.example = r.account_id), () => {})
  })
  function end() {
    tour.step = -1
    tour.example = null
  }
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
  <div class="blocker" style:clip-path={waiting && box ? hole(box) : null}></div>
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
