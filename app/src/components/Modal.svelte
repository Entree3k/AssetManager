<script lang="ts">
  import type { Snippet } from "svelte";
  import { X } from "@lucide/svelte";
  import { fade, scale } from "svelte/transition";
  interface Props { title: string; subtitle?: string; width?: number; onclose: () => void; children: Snippet; footer?: Snippet; }
  let { title, subtitle = "", width = 760, onclose, children, footer }: Props = $props();

  function key(e: KeyboardEvent) {
    if (e.key === "Escape") { e.stopPropagation(); onclose(); }
  }
</script>

<svelte:window onkeydown={key} />

<div class="overlay" transition:fade={{ duration: 160 }} onclick={onclose} role="presentation">
  <div
    class="modal"
    style:width="min({width}px, calc(100vw - 48px))"
    role="dialog"
    aria-modal="true"
    aria-label={title}
    tabindex="-1"
    transition:scale={{ duration: 220, start: 0.96 }}
    onclick={(e) => e.stopPropagation()}
    onkeydown={() => {}}
  >
    <header>
      <div>
        <h2>{title}</h2>
        {#if subtitle}<p class="muted small">{subtitle}</p>{/if}
      </div>
      <button class="btn icon ghost sm" onclick={onclose} aria-label="Close"><X size={18} /></button>
    </header>
    <div class="body">{@render children()}</div>
    {#if footer}<footer>{@render footer()}</footer>{/if}
  </div>
</div>

<style>
  .overlay {
    position: fixed; inset: 0; z-index: 50; display: grid; place-items: center; padding: 24px;
    background: color-mix(in srgb, var(--ctp-crust) 55%, transparent); backdrop-filter: blur(6px);
  }
  .modal {
    max-height: calc(100vh - 80px); display: flex; flex-direction: column; overflow: hidden;
    background: var(--ctp-base); border: 1px solid var(--border-strong); border-radius: 20px; box-shadow: var(--shadow-lg);
  }
  header { display: flex; align-items: flex-start; justify-content: space-between; gap: 16px; padding: 20px 22px 14px; }
  header p { margin: 4px 0 0; }
  .body { padding: 4px 22px 22px; overflow: auto; }
  footer { display: flex; gap: 10px; justify-content: flex-end; align-items: center; padding: 14px 22px; border-top: 1px solid var(--border); background: var(--bg-sunken); }
</style>
