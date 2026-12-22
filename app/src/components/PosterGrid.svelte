<script lang="ts">
  // Virtualized poster grid: only the rows near the viewport exist in the DOM,
  // so a library of thousands scrolls as smoothly as one of fifty.
  import type { Snippet } from "svelte";
  import type { MediaItem } from "../lib/types";
  import PosterCard from "./PosterCard.svelte";

  interface Props {
    items: MediaItem[];
    selected: Set<string>;
    selecting: boolean;
    minWidth?: number;
    scrollTop?: number;
    header?: Snippet;
    onopen: (item: MediaItem) => void;
    onselect: (item: MediaItem, e: MouseEvent) => void;
    onscroll?: (top: number) => void;
  }
  let { items, selected, selecting, minWidth = 168, scrollTop = 0, header, onopen, onselect, onscroll }: Props = $props();

  const GAP = 22;
  const META = 34; // title row under each poster
  const PAD = 36;

  let viewport: HTMLDivElement | undefined = $state();
  let headerEl: HTMLDivElement | undefined = $state();
  let width = $state(1000);
  let height = $state(800);
  let top = $state(0);
  let headerHeight = $state(0);

  const columns = $derived(Math.max(2, Math.floor((width - PAD * 2 + GAP) / (minWidth + GAP))));
  const cardWidth = $derived((width - PAD * 2 - GAP * (columns - 1)) / columns);
  const rowHeight = $derived(cardWidth * 1.5 + META + GAP);
  const rows = $derived(Math.ceil(items.length / columns));
  const first = $derived(Math.max(0, Math.floor((top - headerHeight) / rowHeight) - 2));
  const last = $derived(Math.min(rows, Math.ceil((top - headerHeight + height) / rowHeight) + 2));
  const visible = $derived.by(() => {
    const out: { item: MediaItem; row: number; col: number }[] = [];
    for (let r = first; r < last; r++) {
      for (let c = 0; c < columns; c++) {
        const item = items[r * columns + c];
        if (item) out.push({ item, row: r, col: c });
      }
    }
    return out;
  });

  $effect(() => {
    if (!viewport) return;
    const ro = new ResizeObserver(() => {
      width = viewport!.clientWidth;
      height = viewport!.clientHeight;
      headerHeight = headerEl?.offsetHeight ?? 0;
    });
    ro.observe(viewport);
    if (headerEl) ro.observe(headerEl);
    return () => ro.disconnect();
  });

  // Restore the remembered position once the grid has a size.
  let restored = false;
  $effect(() => {
    if (viewport && !restored && rows > 0) {
      restored = true;
      viewport.scrollTop = scrollTop;
    }
  });

  let frame = 0;
  function scrolled() {
    cancelAnimationFrame(frame);
    frame = requestAnimationFrame(() => {
      top = viewport!.scrollTop;
      onscroll?.(top);
    });
  }

  export function scrollToTop() {
    viewport?.scrollTo({ top: 0, behavior: "smooth" });
  }
</script>

<div class="viewport" bind:this={viewport} onscroll={scrolled}>
  <div class="header" bind:this={headerEl}>
    {#if header}{@render header()}{/if}
  </div>
  <div class="canvas" style:height="{rows * rowHeight}px">
    {#each visible as { item, row, col } (item.item_id)}
      <div
        class="cell"
        style:width="{cardWidth}px"
        style:transform="translate({PAD + col * (cardWidth + GAP)}px, {row * rowHeight}px)"
      >
        <PosterCard {item} {selecting} selected={selected.has(item.item_id)} {onopen} {onselect} />
      </div>
    {/each}
  </div>
</div>

<style>
  .viewport { height: 100%; overflow-y: auto; overflow-x: hidden; position: relative; }
  .canvas { position: relative; margin-bottom: 120px; }
  .cell { position: absolute; top: 0; left: 0; will-change: transform; }
</style>
