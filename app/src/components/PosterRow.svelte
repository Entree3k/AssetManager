<script lang="ts">
  import { ChevronLeft, ChevronRight } from "@lucide/svelte";
  import type { MediaItem } from "../lib/types";
  import PosterCard from "./PosterCard.svelte";

  interface Props { items: MediaItem[]; loading?: boolean; width?: number; onopen: (item: MediaItem) => void; }
  let { items, loading = false, width = 176, onopen }: Props = $props();
  let scroller: HTMLDivElement | undefined = $state();
  let atStart = $state(true);
  let atEnd = $state(false);

  function update() {
    if (!scroller) return;
    atStart = scroller.scrollLeft < 8;
    atEnd = scroller.scrollLeft + scroller.clientWidth >= scroller.scrollWidth - 8;
  }

  function page(dir: number) {
    scroller?.scrollBy({ left: dir * scroller.clientWidth * 0.85, behavior: "smooth" });
  }

  $effect(() => {
    items;
    queueMicrotask(update);
  });
</script>

<div class="row-wrap" class:fade-start={!atStart} class:fade-end={!atEnd}>
  <button class="nav prev" class:hidden={atStart} onclick={() => page(-1)} aria-label="Scroll left">
    <ChevronLeft size={22} />
  </button>
  <div class="scroller" bind:this={scroller} onscroll={update} style:--w="{width}px">
    {#if loading && !items.length}
      {#each Array(9) as _}
        <div class="slot"><div class="ghost skeleton"></div><div class="ghost-line skeleton"></div></div>
      {/each}
    {:else}
      {#each items as item, i (item.item_id)}
        <div class="slot fade-up" style:animation-delay="{Math.min(i, 12) * 30}ms">
          <PosterCard {item} {onopen} eager={i < 8} />
        </div>
      {/each}
    {/if}
  </div>
  <button class="nav next" class:hidden={atEnd} onclick={() => page(1)} aria-label="Scroll right">
    <ChevronRight size={22} />
  </button>
</div>

<style>
  .row-wrap { position: relative; margin: 0 -36px; }
  .scroller {
    display: flex; gap: 18px; overflow-x: auto; overflow-y: visible; padding: 10px 36px 16px;
    scroll-snap-type: x proximity; scrollbar-width: none; scroll-padding: 0 36px;
  }
  .scroller::-webkit-scrollbar { display: none; }
  .slot { flex: none; width: var(--w); scroll-snap-align: start; }
  .ghost { aspect-ratio: 2 / 3; border-radius: 12px; }
  .ghost-line { height: 12px; width: 70%; border-radius: 6px; margin-top: 10px; }
  .row-wrap::before, .row-wrap::after {
    content: ""; position: absolute; top: 0; bottom: 0; width: 64px; z-index: 2; pointer-events: none;
    opacity: 0; transition: opacity 0.3s;
  }
  .row-wrap::before { left: 0; background: linear-gradient(to right, var(--bg), transparent); }
  .row-wrap::after { right: 0; background: linear-gradient(to left, var(--bg), transparent); }
  .fade-start::before, .fade-end::after { opacity: 1; }
  .nav {
    position: absolute; top: calc(50% - 34px); z-index: 3; width: 40px; height: 40px; border-radius: 50%;
    display: grid; place-items: center; cursor: pointer; color: var(--text);
    background: color-mix(in srgb, var(--ctp-base) 80%, transparent); border: 1px solid var(--border-strong);
    box-shadow: var(--shadow-md); backdrop-filter: blur(10px);
    transition: opacity 0.25s, transform 0.2s var(--ease);
  }
  .nav:hover { transform: scale(1.08); }
  .prev { left: 14px; }
  .next { right: 14px; }
  .nav.hidden { opacity: 0; pointer-events: none; }
</style>
