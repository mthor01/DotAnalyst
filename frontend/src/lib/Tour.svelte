<script module lang="ts">
  /** The tour of the main features: the step shown, -1 while there is none. The first start and Settings start it */
  export const tour = $state({ step: -1 })
</script>

<script lang="ts">
  /** A card per step next to the part it explains, which is cut out of a dimmed page; see Tour in IMPLEMENTATION.md */
  let { maxAge }: { maxAge: number } = $props()

  /** hash: the page the step opens; at: the part it points at, the first selector found (none: the card is centred);
   * with: a part added to the cut-out; open: a part shown as on hover while the step lasts */
  type Step = { title: string; text: string; hash: string; at?: string[]; with?: string; open?: string }
  const steps = $derived<Step[]>([
    {
      title: 'Welcome to DotAnalyst',
      text: 'Your profile is set up. This short tour shows where things are and takes about a minute. Leave it any time with Esc; Settings starts it again.',
      hash: 'profile',
    },
    {
      title: 'Replays first, then stats',
      text: `Most stats come from each match's replay. DotAnalyst downloads and parses the replays of your matches in the background, one after another, which takes a while: up to a few hours for a long match history. Until its replay is parsed, a match shows only its basic numbers. Replays older than ${maxAge} days can't be fetched anymore, so those matches stay without replay stats.`,
      hash: 'profile',
      at: ['.progress'],
    },
    {
      title: 'What is happening right now',
      text: 'This bar counts the replays parsed. Hover over it to see what runs in the background right now: each step, the matches under way and how far each profile got. Click it for the whole queue.',
      hash: 'profile',
      at: ['.progress'],
      with: '.progress .panel',
      open: '.progress',
    },
    {
      title: 'Reload',
      text: "Pages don't refresh by themselves while matches and replays come in. Click ↻ to reload the page with the data stored so far.",
      hash: 'profile',
      at: ['.reload'],
    },
    {
      title: 'Filters',
      text: 'The filters narrow everything on the profile: the newest 25 matches up to all of them, only matches with a parsed replay, a role, solo or party games, the lobby, the game mode and a hero. They hold for every tab.',
      hash: 'profile',
      at: ['aside.panel'],
    },
    {
      title: 'More profiles',
      text: "Add profile tracks another player: enter their friend id or Steam id. Switch between the profiles with the name at the top of the profile; Settings picks the one DotAnalyst opens with.",
      hash: 'profile',
      at: ['[data-tour="add-profile"]'],
    },
    {
      title: 'Matches',
      text: 'The Matches tab lists your matches, newest first. Click a row to unfold its scoreboard; Open match shows the whole match: draft, lanes, item and skill builds, wards and the replay on a map. Your matches show up here once the first check found them.',
      hash: 'profile/matches',
      at: ['tr.folds', '[data-block="profile.matches"]'],
    },
    {
      title: 'Teammates',
      text: 'The Teammates tab shows how you do with the tracked players you play with. Add frequent teammates tracks, in one click, everyone who often was on your team in your recent matches.',
      hash: 'profile/teammates',
      at: ['[data-tour="add-teammates"]', '[data-block="profile.teammates"]'],
    },
    {
      title: 'Player comparison',
      text: "Puts two tracked profiles side by side: the same numbers, the better of the two in green, and both players' wards. Pick the two at the top; a teammate's Compare button opens it for the two of you.",
      hash: 'compare',
      at: ['nav [data-block="compare"]'],
    },
    {
      title: 'Tournaments',
      text: "Find any Dota tournament here and look at its overview, bracket and games. Subscribe to one and DotAnalyst stores all of its games as it does yours: you get its heroes, players and head-to-head stats, and each game opens on the match page. Home shows your subscribed tournaments' live games, upcoming matches and results.",
      hash: 'tournaments',
      at: ['nav [data-block="tournaments"]'],
    },
    {
      title: "That's the tour",
      text: 'Your matches load in the background now. Click ↻ now and then to see them come in.',
      hash: 'profile',
    },
  ])
  const step = $derived(tour.step >= 0 ? steps[tour.step] : undefined)
  const last = $derived(tour.step === steps.length - 1)

  type Box = { x: number; y: number; w: number; h: number }
  let box = $state<Box | null>(null) // the cut-out, in the window
  let window_ = $state({ w: innerWidth, h: innerHeight })
  let cardW = $state(360)
  let cardH = $state(200)
  let next = $state<HTMLButtonElement>()

  const visible = (el: Element | null) => {
    const r = el?.getBoundingClientRect()
    return r && (r.width || r.height) ? r : null // display: none (a part hidden in Design, a folded panel) has no size
  }

  // opens the step's page, then follows its part every frame: the page may load, grow or scroll under it
  $effect(() => {
    if (!step) return
    if (location.hash.slice(1) !== step.hash) location.hash = step.hash
    const opened = step.open ? document.querySelector(step.open) : null
    opened?.setAttribute('data-tour-open', '')
    let scrolled = false
    let frame = requestAnimationFrame(function follow() {
      const el = step.at?.map((s) => document.querySelector(s)).find(visible)
      const r = visible(el ?? null)
      const extra = step.with ? visible(document.querySelector(step.with)) : null
      if (el && !scrolled) {
        el.scrollIntoView({ block: 'nearest' })
        scrolled = true
      }
      const found = r && {
        x: Math.min(r.left, extra?.left ?? r.left),
        y: Math.min(r.top, extra?.top ?? r.top),
        w: Math.max(r.right, extra?.right ?? r.right) - Math.min(r.left, extra?.left ?? r.left),
        h: Math.max(r.bottom, extra?.bottom ?? r.bottom) - Math.min(r.top, extra?.top ?? r.top),
      }
      if (JSON.stringify(found) !== JSON.stringify(box)) box = found
      frame = requestAnimationFrame(follow)
    })
    next?.focus()
    return () => {
      cancelAnimationFrame(frame)
      opened?.removeAttribute('data-tour-open')
    }
  })

  const PAD = 6 // the cut-out's margin around the part
  const GAP = 12 // between the cut-out and the card
  const EDGE = 16
  // below the part, else above, left, right; else at the bottom of the window
  const place = $derived.by(() => {
    const { w: W, h: H } = window_
    const x = (left: number) => Math.min(Math.max(left, EDGE), W - cardW - EDGE)
    const y = (top: number) => Math.min(Math.max(top, EDGE), H - cardH - EDGE)
    if (!box) return { left: (W - cardW) / 2, top: Math.max(EDGE, (H - cardH) / 2) }
    const [l, t, r, b] = [box.x - PAD, box.y - PAD, box.x + box.w + PAD, box.y + box.h + PAD]
    if (b + GAP + cardH <= H - EDGE) return { left: x(l), top: b + GAP }
    if (t - GAP - cardH >= EDGE) return { left: x(l), top: t - GAP - cardH }
    if (l - GAP - cardW >= EDGE) return { left: l - GAP - cardW, top: y(t) }
    if (r + GAP + cardW <= W - EDGE) return { left: r + GAP, top: y(t) }
    return { left: x((W - cardW) / 2), top: H - cardH - EDGE }
  })

  const end = () => (tour.step = -1)
  const go = (by: number) => (tour.step + by >= steps.length ? end() : (tour.step = Math.max(0, tour.step + by)))
  function keys(e: KeyboardEvent) {
    if (!step) return
    if (e.key === 'Escape') end()
    else if (e.key === 'ArrowRight') go(1)
    else if (e.key === 'ArrowLeft') go(-1)
  }
</script>

<svelte:window onkeydown={keys} onresize={() => (window_ = { w: innerWidth, h: innerHeight })} />

{#if step}
  <!-- catches the clicks outside the card, so the page stays where the step put it -->
  <div class="blocker" class:dim={!box}></div>
  {#if box}
    <div class="hole" style:left="{box.x - PAD}px" style:top="{box.y - PAD}px" style:width="{box.w + 2 * PAD}px" style:height="{box.h + 2 * PAD}px"></div>
  {/if}
  <div class="card tour" role="dialog" aria-modal="true" aria-labelledby="tour-title" aria-describedby="tour-text"
    style:left="{place.left}px" style:top="{place.top}px" bind:offsetWidth={cardW} bind:offsetHeight={cardH}>
    <p class="muted count">{tour.step + 1} of {steps.length}</p>
    <h2 id="tour-title">{step.title}</h2>
    <p id="tour-text">{step.text}</p>
    <div class="buttons">
      <button class="skip" onclick={end}>{last ? 'Close' : 'End tour'}</button>
      {#if tour.step > 0}<button class="action" onclick={() => go(-1)}>Back</button>{/if}
      <button class="action next" bind:this={next} onclick={() => go(1)}>{last ? 'Done' : 'Next'}</button>
    </div>
  </div>
{/if}

<style>
  .blocker {
    position: fixed;
    inset: 0;
    z-index: 1000;
  }
  .blocker.dim {
    background: rgba(8, 10, 14, 0.72);
  }
  /* the dimming is the cut-out's shadow, so the part itself stays lit */
  .hole {
    position: fixed;
    z-index: 1001;
    pointer-events: none;
    border-radius: 6px;
    box-shadow:
      0 0 0 2px var(--series-1),
      0 0 0 100vmax rgba(8, 10, 14, 0.72);
    transition:
      left 0.2s,
      top 0.2s,
      width 0.2s,
      height 0.2s;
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
  @media (prefers-reduced-motion: reduce) {
    .hole {
      transition: none;
    }
  }
  /* the progress bar's overview opens on hover; its step shows it without one. Progress styles it scoped, hence !important */
  :global(.progress[data-tour-open] .panel) {
    display: block !important;
  }
</style>
