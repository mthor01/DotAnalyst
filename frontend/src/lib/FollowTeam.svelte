<script lang="ts">
  import { prefs, saveSettings } from './settings.svelte'

  // follow a team or stop: its next match and last result go on Home, and a tray message tells when it plays live
  // (the followed_teams setting, team ids joined by commas)
  let { teamId, name }: { teamId: number; name: string } = $props()
  const ids = $derived(prefs.s?.followed_teams ? prefs.s.followed_teams.split(',') : [])
  const following = $derived(ids.includes(String(teamId)))
  let busy = $state(false)
  async function toggle() {
    busy = true
    try {
      await saveSettings({ followed_teams: (following ? ids.filter((i) => i !== String(teamId)) : [...ids, String(teamId)]).join(',') })
    } finally {
      busy = false
    }
  }
</script>

<button class="action follow" aria-pressed={following} disabled={busy || !prefs.s} onclick={toggle} title={following ? `Stop following ${name}` : `Follow ${name}: Home shows its matches`}>
  {following ? 'Following ✓' : 'Follow'}
</button>

<style>
  .follow {
    font-size: 13px;
    padding: 3px 10px;
  }
  .follow[aria-pressed='true'] {
    color: var(--text-2);
    background: transparent;
    box-shadow: inset 0 0 0 1px var(--border);
  }
</style>
