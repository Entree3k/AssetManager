<script lang="ts">
  import { seasonsComplete, seasonsLabel } from "../lib/assets";
  import type { MediaItem } from "../lib/types";
  interface Props { item: Pick<MediaItem, "assets" | "child_count" | "media_type">; compact?: boolean; }
  let { item, compact = false }: Props = $props();
  const KINDS = [
    ["poster", "Poster"], ["background", "Background"], ["logo", "Clear logo"],
    ["theme", "Theme"], ["trailer", "Trailer"],
  ] as const;
  const show = $derived(item.media_type === "show");
  const seasons = $derived(!show ? "missing" : seasonsComplete(item) ? "ok" : item.assets?.seasons ? "partial" : "missing");
</script>

<div class="dots" class:compact role="list" aria-label="Asset status">
  {#each KINDS as [key, label]}
    {@const state = item.assets?.[key]}
    <span
      role="listitem"
      class="dot {state === 'ok' ? 'ok' : state === 'none' ? 'none' : 'missing'}"
      title="{label}: {state === 'ok' ? 'saved' : state === 'none' ? 'marked unavailable' : 'missing'}"
    ></span>
  {/each}
  {#if show}
    <span role="listitem" class="dot season {seasons}" title="Seasons: {seasonsLabel(item)}"></span>
  {/if}
</div>

<style>
  .dots { display: flex; gap: 4px; align-items: center; }
  .dot { width: 7px; height: 7px; border-radius: 50%; transition: transform 0.2s var(--ease); }
  .compact .dot { width: 6px; height: 6px; }
  /* Seasons read as a separate group: a small square after the five dots. */
  .season { border-radius: 2px; margin-left: 3px; }
  .ok { background: var(--ok); box-shadow: 0 0 6px color-mix(in srgb, var(--ok) 60%, transparent); }
  .partial { background: linear-gradient(90deg, var(--ok) 50%, transparent 50%); box-shadow: inset 0 0 0 1.5px var(--ok); }
  .missing { background: transparent; box-shadow: inset 0 0 0 1.5px color-mix(in srgb, var(--ctp-overlay1) 85%, transparent); }
  .none { background: var(--ctp-overlay0); opacity: 0.6; }
</style>
