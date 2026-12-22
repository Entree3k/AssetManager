<script lang="ts">
  interface Props { value?: number; total?: number; indeterminate?: boolean; tone?: "accent" | "ok" | "danger" | "muted"; height?: number; }
  let { value = 0, total = 0, indeterminate = false, tone = "accent", height = 6 }: Props = $props();
  const pct = $derived(total > 0 ? Math.min(100, (value / total) * 100) : 0);
</script>

<div class="bar {tone}" class:indeterminate={indeterminate} style:height="{height}px">
  <div class="fill" style:width="{pct}%"></div>
</div>

<style>
  .bar { position: relative; width: 100%; border-radius: 999px; background: color-mix(in srgb, var(--ctp-surface1) 70%, transparent); overflow: hidden; }
  .fill { height: 100%; border-radius: inherit; background: var(--gradient); transition: width 0.4s var(--ease-out); }
  .ok .fill { background: var(--ok); }
  .danger .fill { background: var(--danger); }
  .muted .fill { background: var(--ctp-overlay0); }
  .indeterminate .fill { width: 35% !important; position: absolute; animation: slide 1.3s var(--ease) infinite; }
  @keyframes slide { from { left: -35%; } to { left: 100%; } }
</style>
