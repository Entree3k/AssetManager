<script lang="ts">
  import { CircleCheckBig, CircleX, Info, X } from "@lucide/svelte";
  import { flip } from "svelte/animate";
  import { fly } from "svelte/transition";
  import { app } from "../lib/state.svelte";
</script>

<div class="toasts" aria-live="polite">
  {#each app.toasts as toast (toast.id)}
    <div class="toast {toast.tone}" in:fly={{ y: 16, duration: 260 }} out:fly={{ x: 40, duration: 200 }} animate:flip={{ duration: 220 }}>
      <span class="icon">
        {#if toast.tone === "ok"}<CircleCheckBig size={17} />{:else if toast.tone === "error"}<CircleX size={17} />{:else}<Info size={17} />{/if}
      </span>
      <span class="msg">{toast.message}</span>
      {#if toast.action}
        <button class="btn sm ghost" onclick={() => { toast.action!.run(); app.dismiss(toast.id); }}>{toast.action.label}</button>
      {/if}
      <button class="close" onclick={() => app.dismiss(toast.id)} aria-label="Dismiss"><X size={14} /></button>
    </div>
  {/each}
</div>

<style>
  .toasts { position: fixed; right: 20px; bottom: 20px; z-index: 60; display: flex; flex-direction: column; gap: 10px; align-items: flex-end; }
  .toast {
    display: flex; align-items: center; gap: 10px; max-width: 460px; padding: 10px 10px 10px 14px;
    border-radius: 14px; background: color-mix(in srgb, var(--ctp-mantle) 92%, transparent);
    border: 1px solid var(--border-strong); box-shadow: var(--shadow-lg); backdrop-filter: blur(16px);
  }
  .icon { display: grid; flex: none; }
  .ok .icon { color: var(--ok); }
  .error .icon { color: var(--danger); }
  .info .icon { color: var(--accent); }
  .msg { font-size: 13px; font-weight: 550; line-height: 1.35; }
  .close { border: 0; background: none; color: var(--text-3); cursor: pointer; display: grid; padding: 4px; border-radius: 6px; }
  .close:hover { color: var(--text); background: var(--surface-hover); }
</style>
