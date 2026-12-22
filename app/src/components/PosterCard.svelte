<script lang="ts">
  import { Check } from "@lucide/svelte";
  import { media } from "../lib/engine";
  import type { MediaItem } from "../lib/types";
  import AssetDots from "./AssetDots.svelte";
  import Img from "./Img.svelte";

  interface Props {
    item: MediaItem;
    selected?: boolean;
    selecting?: boolean;
    showDots?: boolean;
    eager?: boolean;
    onopen?: (item: MediaItem) => void;
    onselect?: (item: MediaItem, e: MouseEvent) => void;
  }
  let { item, selected = false, selecting = false, showDots = true, eager = false, onopen, onselect }: Props = $props();

  function click(e: MouseEvent) {
    if (selecting || e.ctrlKey || e.metaKey || e.shiftKey) {
      e.preventDefault();
      onselect?.(item, e);
    } else {
      onopen?.(item);
    }
  }
</script>

<button class="poster-card" class:selected class:selecting onclick={click} title={item.title}>
  <div class="frame">
    <Img src={media(item.images?.poster)} alt={item.title} label={item.title} {eager} />
    <div class="shade"></div>
    {#if showDots}
      <div class="dots"><AssetDots {item} compact /></div>
    {/if}
    {#if onselect}
      <span
        class="check"
        role="checkbox"
        aria-checked={selected}
        tabindex="-1"
        onclick={(e) => { e.stopPropagation(); onselect?.(item, e); }}
        onkeydown={() => {}}
      >
        {#if selected}<Check size={14} strokeWidth={3} />{/if}
      </span>
    {/if}
  </div>
  <div class="meta">
    <span class="title truncate">{item.title}</span>
    <span class="year">{item.year ?? "—"}</span>
  </div>
</button>

<style>
  .poster-card {
    display: flex; flex-direction: column; gap: 9px; width: 100%; padding: 0; border: 0;
    background: none; text-align: left; cursor: pointer; color: inherit;
  }
  .frame {
    position: relative; aspect-ratio: 2 / 3; width: 100%; border-radius: 12px; overflow: hidden;
    box-shadow: var(--shadow-md);
    transition: transform 0.35s var(--ease-out), box-shadow 0.35s var(--ease-out);
    outline: 2px solid transparent; outline-offset: 3px;
  }
  .frame::after {
    content: ""; position: absolute; inset: 0; border-radius: inherit; pointer-events: none;
    box-shadow: inset 0 0 0 1px rgb(255 255 255 / 0.07);
  }
  .poster-card:hover .frame { transform: translateY(-4px) scale(1.015); box-shadow: var(--shadow-lg); }
  .poster-card:active .frame { transform: translateY(-1px) scale(0.99); }
  .selected .frame { outline-color: var(--accent); }
  .shade {
    position: absolute; inset: auto 0 0 0; height: 38%; pointer-events: none;
    background: linear-gradient(to top, rgb(0 0 0 / 0.62), transparent);
    opacity: 0.85; transition: opacity 0.3s;
  }
  .dots { position: absolute; left: 10px; bottom: 9px; }
  .check {
    position: absolute; top: 9px; right: 9px; width: 24px; height: 24px; border-radius: 8px;
    display: grid; place-items: center; color: var(--on-accent);
    background: rgb(0 0 0 / 0.35); border: 1.5px solid rgb(255 255 255 / 0.7); backdrop-filter: blur(6px);
    opacity: 0; transform: scale(0.85); transition: all 0.2s var(--ease);
  }
  .poster-card:hover .check, .selecting .check, .selected .check { opacity: 1; transform: none; }
  .selected .check { background: var(--accent); border-color: var(--accent); }
  .meta { display: flex; align-items: baseline; gap: 8px; padding: 0 2px; min-width: 0; }
  .title { flex: 1; font-weight: 600; font-size: 13.5px; }
  .year { font-size: 12px; color: var(--text-3); font-variant-numeric: tabular-nums; }
</style>
