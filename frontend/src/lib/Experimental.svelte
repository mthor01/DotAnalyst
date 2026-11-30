<script lang="ts">
  // a stat worked out by a rule of our own that is still to be reworked (camps pulled, lotuses collected)
  let { what = 'This number' }: { what?: string } = $props()
</script>

<span class="experimental" title="{what} is experimental: worked out by a rule of DotAnalyst's own that is still to be reworked, so take it as a rough guide.">experimental</span>

<style>
  .experimental {
    display: inline-block;
    margin-left: 6px;
    padding: 0 5px;
    border: 1px solid var(--border);
    border-radius: 4px;
    font-size: 11px;
    font-weight: 400;
    line-height: 16px;
    color: var(--muted);
    white-space: nowrap;
    vertical-align: 1px;
    cursor: help;
  }
</style>
