<script lang="ts">
  import { ArrowLeft, LoaderCircle, Minus, Search, Square, X } from "@lucide/svelte";
  import { inTauri, windowAction } from "../lib/engine";
  import { jobPercent } from "../lib/format";
  import { app } from "../lib/state.svelte";

  const isMac = typeof navigator !== "undefined" && navigator.userAgent.includes("Mac");
  const running = $derived(app.activeJobs);
  const lead = $derived(running.find((j) => j.status === "running") ?? running[0]);
  // Rounded down so it never reads 100% while work is left.
  const pct = $derived(lead ? jobPercent(lead) : null);
  const canGoBack = $derived(app.history.length > 0 && app.route.name === "item");
</script>

<header class="titlebar" data-tauri-drag-region>
  <div class="left" data-tauri-drag-region>
    {#if isMac && inTauri}<div class="mac-gap"></div>{/if}
    <button class="btn ghost icon sm back" class:show={canGoBack} onclick={() => app.back()} aria-label="Back" tabindex={canGoBack ? 0 : -1}>
      <ArrowLeft size={17} />
    </button>
  </div>

  <button class="search" onclick={() => (app.searchOpen = true)}>
    <Search size={14} />
    <span>Search your library</span>
    <kbd>Ctrl K</kbd>
  </button>

  <div class="right" data-tauri-drag-region>
    {#if lead}
      <button class="tasks" onclick={() => app.go({ name: "activity", job: lead.id })} title={lead.title}>
        <LoaderCircle size={14} class="spin" />
        <span class="truncate">{lead.title}</span>
        {#if pct != null}<span class="count">{Math.floor(pct)}%</span>{/if}
        {#if running.length > 1}<span class="more">+{running.length - 1}</span>{/if}
      </button>
    {/if}
    {#if inTauri && !isMac}
      <div class="controls">
        <button onclick={() => windowAction("minimize")} aria-label="Minimize"><Minus size={15} /></button>
        <button onclick={() => windowAction("toggleMaximize")} aria-label="Maximize"><Square size={12} /></button>
        <button class="close" onclick={() => windowAction("close")} aria-label="Close"><X size={16} /></button>
      </div>
    {/if}
  </div>
  {#if pct != null}
    <div class="progress" style:width="{pct}%"></div>
  {/if}
</header>

<style>
  .titlebar {
    position: relative; height: var(--titlebar); display: grid; grid-template-columns: 1fr auto 1fr; align-items: center;
    background: var(--bg-sunken); border-bottom: 1px solid var(--border); user-select: none; z-index: 20;
  }
  .left, .right { display: flex; align-items: center; height: 100%; gap: 8px; }
  .left { padding-left: 10px; }
  .right { justify-content: flex-end; }
  .mac-gap { width: 70px; }
  .back { opacity: 0; pointer-events: none; transition: opacity 0.2s; }
  .back.show { opacity: 1; pointer-events: auto; }
  .search {
    width: min(440px, 40vw); height: 28px; display: flex; align-items: center; gap: 9px; padding: 0 6px 0 11px;
    border-radius: 8px; border: 1px solid var(--border); background: var(--bg); color: var(--text-3);
    font-size: 12.5px; cursor: pointer; transition: border-color 0.2s, color 0.2s;
  }
  .search:hover { border-color: var(--border-strong); color: var(--text-2); }
  .search span { flex: 1; text-align: left; }
  kbd {
    font: 600 10.5px/1 inherit; padding: 4px 6px; border-radius: 5px; color: var(--text-3);
    background: var(--surface-hover); border: 1px solid var(--border);
  }
  .tasks {
    display: flex; align-items: center; gap: 7px; max-width: 300px; height: 26px; padding: 0 10px;
    border-radius: 999px; border: 1px solid var(--accent-line); background: var(--accent-soft);
    color: var(--text); font-size: 12px; font-weight: 600; cursor: pointer;
  }
  .tasks :global(svg) { color: var(--accent); flex: none; }
  .count { color: var(--text-2); font-variant-numeric: tabular-nums; }
  .more { color: var(--text-3); }
  .controls { display: flex; height: 100%; margin-left: 6px; }
  .controls button {
    width: 46px; height: 100%; display: grid; place-items: center; border: 0; background: none;
    color: var(--text-2); cursor: pointer; transition: background 0.15s, color 0.15s;
  }
  .controls button:hover { background: var(--surface-hover); color: var(--text); }
  .controls .close:hover { background: #e81123; color: white; }
  .progress {
    position: absolute; left: 0; bottom: -1px; height: 2px; background: var(--gradient);
    transition: width 0.4s var(--ease-out); box-shadow: 0 0 8px var(--accent);
  }
</style>
