<script lang="ts" generics="T extends string">
  import type { Component } from "svelte";
  interface Option { value: T; label: string; icon?: Component<any>; }
  interface Props { options: Option[]; value: T; onchange?: (v: T) => void; size?: "sm" | "md"; }
  let { options, value = $bindable(), onchange, size = "md" }: Props = $props();
  let buttons: HTMLButtonElement[] = $state([]);
  let pill = $state({ left: 0, width: 0 });

  function measure() {
    const i = options.findIndex((o) => o.value === value);
    const el = buttons[i];
    if (el) pill = { left: el.offsetLeft, width: el.offsetWidth };
  }

  $effect(() => {
    value;
    options;
    measure();
    // Fonts can finish loading after first paint and change the widths.
    document.fonts?.ready.then(measure);
  });

  function pick(v: T) {
    if (v === value) return;
    value = v;
    onchange?.(v);
  }
</script>

<div class="seg {size}" role="tablist">
  <span class="pill" style:transform="translateX({pill.left - 3}px)" style:width="{pill.width}px"></span>
  {#each options as option, i}
    <button
      bind:this={buttons[i]}
      role="tab"
      aria-selected={option.value === value}
      class:active={option.value === value}
      onclick={() => pick(option.value)}
    >
      {#if option.icon}<option.icon size={15} strokeWidth={2.2} />{/if}
      {option.label}
    </button>
  {/each}
</div>

<style>
  .seg {
    position: relative; display: inline-flex; padding: 3px; gap: 2px; border-radius: 11px;
    background: var(--bg-sunken); border: 1px solid var(--border);
  }
  .pill {
    position: absolute; top: 3px; bottom: 3px; left: 3px; border-radius: 8px;
    background: var(--surface-solid); box-shadow: var(--shadow-sm);
    transition: transform 0.32s var(--ease-out), width 0.32s var(--ease-out);
  }
  :global(:root[data-dark="false"]) .pill { background: white; }
  button {
    position: relative; z-index: 1; display: inline-flex; align-items: center; gap: 7px;
    height: 30px; padding: 0 14px; border: 0; background: none; border-radius: 8px;
    font-weight: 600; font-size: 13px; color: var(--text-3); cursor: pointer; transition: color 0.2s;
  }
  .sm button { height: 26px; padding: 0 11px; font-size: 12.5px; }
  button:hover { color: var(--text-2); }
  button.active { color: var(--text); }
</style>
