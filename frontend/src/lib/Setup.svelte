<script lang="ts">
  import { post } from './api'
  import { prefs, type Settings } from './settings.svelte'

  /** The first start: asks for what DotAnalyst cannot work without (the Steam Web API key) and the main profile, and
   * hands that profile's id to ondone. Shown while the server has no key; see First start in IMPLEMENTATION.md */
  let { ondone }: { ondone: (accountId: string) => void } = $props()

  let key = $state('')
  let profile = $state(prefs.s?.main_account ?? '')
  let altUser = $state('')
  let altPassword = $state('')
  let error = $state('')
  let saving = $state(false)
  // the installed app cannot run the second account's script (it needs Node.js), so only a run from source offers it
  const fromSource = $derived(prefs.s?.start_with_windows === null)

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
      ondone(String(account_id))
    } catch (e) {
      error = (e as Error).message
    }
    saving = false
  }
</script>

<div class="shade" role="dialog" aria-modal="true" aria-labelledby="setup-title">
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
    <button class="action go" disabled={saving}>{saving ? 'Saving…' : 'Save and open my profile'}</button>
  </form>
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
</style>
