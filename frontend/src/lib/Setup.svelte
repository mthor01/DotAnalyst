<script lang="ts">
  import { get, post, type MatchRow } from './api'
  import { progress, replaySign } from './poller.svelte'
  import { prefs, type Settings } from './settings.svelte'

  /** The first start: asks for what DotAnalyst cannot work without (the Steam Web API key) and the main profile, then
   * waits for that profile's newest FIRST replays, so the profile has stats when it opens, and hands its id to ondone.
   * Shown while the server has no key; see First start in IMPLEMENTATION.md */
  let { ondone }: { ondone: (accountId: string) => void } = $props()

  const FIRST = 25 // the newest matches whose replays the setup waits for
  let key = $state('')
  let profile = $state(prefs.s?.main_account ?? '')
  let altUser = $state('')
  let altPassword = $state('')
  let error = $state('')
  let saving = $state(false)
  // the installed app cannot run the second account's script (it needs Node.js), so only a run from source offers it
  const fromSource = $derived(prefs.s?.start_with_windows === null)

  let account = $state('') // set once saved: the setup then waits for its replays
  let synced = $state(false) // Steam's history of the profile is stored
  let rows = $state<MatchRow[]>([]) // the profile's newest FIRST matches stored so far
  const maxAge = $derived(prefs.s?.max_age_days ?? 90)
  // ready: parsed, failed, gone from Valve or too old to fetch, the poller's own view (replaySign)
  const ready = $derived(rows.filter((r) => !['waiting', 'working'].includes(replaySign(r.match_id, r.replay_state, r.start_time))).length)
  const goal = $derived(synced ? Math.min(FIRST, rows.length) : FIRST) // a short history has fewer than FIRST
  const shown = $derived(Math.min(ready, goal))
  const doing = $derived(progress.now?.running?.downloads?.doing ?? progress.now?.running?.accounts?.doing ?? '')

  async function finish(event: SubmitEvent) {
    event.preventDefault()
    saving = true
    error = ''
    try {
      prefs.s = await post<Settings>('settings/steam-key', { key: key.trim() })
      // sent as text: a Steam id is too long for a JavaScript number, the server reads it as one
      const { account_id } = await post<{ account_id: number }>('accounts', { account_id: profile.trim() })
      const alt = altUser.trim() ? { alt_user: altUser.trim(), ...(altPassword && { alt_password: altPassword }) } : {}
      prefs.s = await post<Settings>('settings', { main_account: String(account_id), ...alt })
      account = String(account_id)
      // the history now, not at the poller's next round; the poller takes up its replays as they are stored
      // Steam refusing (mostly a mistyped key): back to the form with why; sending it again is safe
      post('refresh').then(
        () => (synced = true),
        (e) => ([account, error] = ['', `Steam did not give the profile's matches: ${(e as Error).message}`]),
      )
    } catch (e) {
      error = (e as Error).message
    }
    saving = false
  }

  // while waiting: the profile's newest matches every 3 seconds, until their replays are ready
  $effect(() => {
    if (!account) return
    const id = account
    const load = () => get<MatchRow[]>(`matches?account_id=${id}&last=${FIRST}`).then((found) => (rows = found), () => {})
    load()
    const timer = setInterval(load, 3000)
    return () => clearInterval(timer)
  })
  $effect(() => {
    if (!account || !synced || !goal || ready < goal) return
    const timer = setTimeout(() => ondone(account), 800) // the full bar shows a moment first
    return () => clearTimeout(timer)
  })
</script>

<div class="shade" role="dialog" aria-modal="true" aria-labelledby="setup-title">
  {#if !account}
    <form class="card setup" onsubmit={finish}>
      <img src="/logo.png" alt="DotAnalyst" width="209" height="32" />
      <h2 id="setup-title">Set up DotAnalyst</h2>
      <p class="muted">Two things and you're in. They stay on this PC, in the data folder's .env file.</p>

      <label>
        <span>Steam Web API key</span>
        <!-- svelte-ignore a11y_autofocus: the only thing to do on this screen -->
        <input bind:value={key} required autofocus pattern={'\\s*[0-9A-Fa-f]{32}\\s*'} title="32 letters and digits (0-9, A-F)" autocomplete="off" spellcheck="false" />
        <small class="muted">DotAnalyst asks Steam for new matches with it. Get yours at <a href="https://steamcommunity.com/dev/apikey" target="_blank" rel="noreferrer">steamcommunity.com/dev/apikey</a>: sign in, enter any domain name (localhost will do) and copy the key.</small>
      </label>

      <label>
        <span>Your profile</span>
        <input bind:value={profile} required pattern={'\\s*\\d+\\s*'} inputmode="numeric" placeholder="Friend id or Steam id" autocomplete="off" />
        <small class="muted">The number in your Dotabuff or OpenDota link (dotabuff.com/players/<b>123456789</b>), or your Steam id. Your matches load from it.</small>
      </label>

      {#if fromSource}
        <details>
          <summary>Optional: a second Steam account for replay ids</summary>
          <p class="muted">It asks Valve for the replay ids, so fewer replays wait on OpenDota. Use an account of its own, not yours. You can add it later in Settings too.</p>
          <div class="pair">
            <input bind:value={altUser} aria-label="Steam account name" placeholder="account name" autocomplete="off" />
            <input bind:value={altPassword} type="password" aria-label="Steam password" placeholder="password" autocomplete="new-password" />
          </div>
        </details>
      {/if}

      <p class="error" role="alert">{error}</p>
      <button class="action go" disabled={saving}>{saving ? 'Saving…' : 'Save and get my matches'}</button>
    </form>
  {:else}
    <div class="card setup">
      <img src="/logo.png" alt="DotAnalyst" width="209" height="32" />
      <h2 id="setup-title">Getting your first matches</h2>
      <p class="muted">Most stats come from each match's replay. DotAnalyst now downloads and parses the replays of your newest {FIRST} matches, so your profile has something to show when it opens. Each one takes about half a minute to a minute.</p>
      {#if synced && !rows.length}
        <p class="error" role="alert">Steam gave no matches for this profile. Its match history may be private: in Dota, Settings › Options › Social › Expose Public Match Data. Your profile opens anyway, and its matches load once Steam shows them.</p>
        <button class="action go" onclick={() => ondone(account)}>Open my profile</button>
      {:else}
        <div class="bar" role="progressbar" aria-label="Replays ready" aria-valuemin={0} aria-valuemax={goal} aria-valuenow={shown}>
          <span style:width="{goal ? (100 * shown) / goal : 0}%"></span>
        </div>
        <p class="status" role="status">
          {#if !rows.length}Asking Steam for your match history…{:else}<span><b>{shown} of {goal}</b> replays ready</span>{/if}
          {#if doing}<small class="muted">{doing}</small>{/if}
        </p>
        <p class="muted">After these, the rest of your history goes on loading in the background while you look around. Replays older than {maxAge} days can't be fetched anymore: those matches count as ready, without replay stats.</p>
        <button class="skip" onclick={() => ondone(account)}>Don't wait: open my profile now</button>
      {/if}
    </div>
  {/if}
</div>

<style>
  .shade {
    position: fixed;
    inset: 0;
    z-index: 1000;
    display: grid;
    place-items: center;
    padding: 16px;
    background: var(--page);
    overflow-y: auto;
  }
  .setup {
    box-sizing: border-box;
    width: min(520px, 100%);
    padding: 24px 28px;
    display: grid;
    gap: 16px;
    overflow: visible;
  }
  img {
    height: 28px;
    width: auto;
  }
  h2 {
    margin: 0;
  }
  p {
    margin: 0;
  }
  label {
    display: grid;
    gap: 6px;
  }
  label span {
    font-weight: 600;
  }
  input {
    font: inherit;
    width: 100%;
    box-sizing: border-box;
  }
  small {
    line-height: 1.4;
  }
  summary {
    cursor: pointer;
    color: var(--text-2);
  }
  details p {
    margin: 8px 0;
  }
  .pair {
    display: flex;
    gap: 6px;
  }
  .error:empty {
    display: none;
  }
  .go {
    justify-self: start;
    padding: 8px 16px;
    background: var(--series-1);
  }
  .bar {
    height: 10px;
    border-radius: 5px;
    background: var(--page);
    overflow: hidden;
  }
  .bar span {
    display: block;
    height: 100%;
    background: var(--series-1);
    transition: width 0.4s;
  }
  .status {
    display: grid;
    gap: 2px;
    font-variant-numeric: tabular-nums;
  }
  .skip {
    justify-self: start;
    font: inherit;
    color: var(--muted);
    background: none;
    border: 0;
    padding: 0;
    text-decoration: underline;
    cursor: pointer;
  }
  @media (prefers-reduced-motion: reduce) {
    .bar span {
      transition: none;
    }
  }
</style>
