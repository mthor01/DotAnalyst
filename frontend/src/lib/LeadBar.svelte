<script lang="ts">
  // a live game's net worth lead: a bar from the middle toward the side ahead (Radiant left, as on the cards), and
  // the lead in thousands on that side
  let { lead }: { lead: number } = $props()
  const FULL = 20000 // a lead this big fills its half
  const width = $derived(Math.min(Math.abs(lead) / FULL, 1) * 50)
  const text = $derived(`${(Math.abs(lead) / 1000).toFixed(1)}k`)
  const ahead = $derived(lead > 0 ? 'Radiant' : lead < 0 ? 'Dire' : 'Neither')
</script>

<span class="lead" title="Net worth: {ahead} ahead{lead ? ` by ${Math.abs(lead).toLocaleString('en-GB')}` : ''}">
  <span class="num">{lead > 0 ? text : ''}</span>
  <span class="bar"><span class="fill" class:dire={lead < 0} style="width: {width}%"></span></span>
  <span class="num">{lead < 0 ? text : ''}</span>
</span>

<style>
  .lead {
    display: grid;
    grid-template-columns: 3.2em 1fr 3.2em;
    align-items: center;
    gap: 6px;
    font-size: 12px;
    font-variant-numeric: tabular-nums;
    color: var(--text-2);
  }
  .num:first-child {
    text-align: right;
  }
  .bar {
    position: relative;
    height: 6px;
    border-radius: 3px;
    background: var(--raised);
  }
  .bar::after {
    content: '';
    position: absolute;
    left: 50%;
    top: -2px;
    bottom: -2px;
    width: 1px;
    background: var(--axis);
  }
  .fill {
    position: absolute;
    top: 0;
    bottom: 0;
    right: 50%;
    border-radius: 3px 0 0 3px;
    background: var(--radiant);
  }
  .fill.dire {
    right: auto;
    left: 50%;
    border-radius: 0 3px 3px 0;
    background: var(--dire);
  }
</style>
