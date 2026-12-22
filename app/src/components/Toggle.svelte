<script lang="ts">
  interface Props { checked: boolean; label?: string; hint?: string; disabled?: boolean; onchange?: (v: boolean) => void; }
  let { checked = $bindable(), label = "", hint = "", disabled = false, onchange }: Props = $props();
</script>

<label class="toggle" class:disabled>
  <span class="text">
    {#if label}<span class="label">{label}</span>{/if}
    {#if hint}<span class="hint">{hint}</span>{/if}
  </span>
  <input type="checkbox" bind:checked {disabled} onchange={() => onchange?.(checked)} />
  <span class="track"><span class="thumb"></span></span>
</label>

<style>
  .toggle { position: relative; display: flex; align-items: center; gap: 16px; cursor: pointer; padding: 4px 0; }
  .toggle.disabled { opacity: 0.5; cursor: default; }
  .text { flex: 1; display: grid; gap: 2px; }
  .label { font-weight: 600; }
  .hint { font-size: 12.5px; color: var(--text-3); }
  input { position: absolute; opacity: 0; pointer-events: none; }
  .track {
    flex: none; width: 40px; height: 23px; border-radius: 999px; background: var(--ctp-surface1);
    position: relative; transition: background 0.25s var(--ease);
  }
  .thumb {
    position: absolute; top: 3px; left: 3px; width: 17px; height: 17px; border-radius: 50%;
    background: white; box-shadow: 0 1px 3px rgb(0 0 0 / 0.3); transition: transform 0.25s var(--ease-out);
  }
  input:checked + .track { background: var(--accent); }
  input:checked + .track .thumb { transform: translateX(17px); }
  input:focus-visible + .track { outline: 2px solid var(--accent); outline-offset: 2px; }
</style>
