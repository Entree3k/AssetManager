<script lang="ts">
  import { untrack } from "svelte";
  import { AudioLines, CheckCheck, Clapperboard, Image, ListFilter, RefreshCw, ScanSearch, Search, WandSparkles, X } from "@lucide/svelte";
  import { fly } from "svelte/transition";
  import PosterGrid from "../components/PosterGrid.svelte";
  import { seasonsComplete } from "../lib/assets";
  import { call } from "../lib/engine";
  import { plural, quip } from "../lib/format";
  import { app } from "../lib/state.svelte";
  import type { LibraryKind, MediaItem } from "../lib/types";

  let { kind }: { kind: LibraryKind } = $props();

  // The page remounts when `kind` changes, so reading it once is right.
  const kindAtMount = untrack(() => kind);
  const saved = app.libraryState[kindAtMount] ?? { query: "", missing: "", sort: "added", scroll: 0 };
  const routeFilter = app.route.name === "library" ? app.route.filter : undefined;

  let items = $state<MediaItem[]>([]);
  let loaded = $state(false);
  let query = $state(saved.query);
  let missing = $state(routeFilter ?? saved.missing);
  let sort = $state(saved.sort);
  /** Where to put the grid on arrival; later scrolling is saved as it happens. */
  const initialScroll = routeFilter ? 0 : saved.scroll;
  let selected = $state(new Set<string>());
  let lastClicked: string | null = null;
  const loadingLine = quip();

  // noun: what the fix bar says the titles are without.
  const FILTERS = [
    { key: "", label: "All", noun: "" },
    { key: "poster", label: "No poster", noun: "a poster" },
    { key: "background", label: "No background", noun: "a background" },
    { key: "logo", label: "No logo", noun: "a logo" },
    { key: "theme", label: "No theme", noun: "a theme" },
    { key: "trailer", label: "No trailer", noun: "a trailer" },
    ...(kindAtMount === "tv" ? [{ key: "seasons", label: "No season posters", noun: "every season poster" }] : []),
    { key: "complete", label: "Complete", noun: "" },
  ];

  function has(item: MediaItem, key: string): boolean {
    return key === "seasons" ? seasonsComplete(item) : !!item.assets[key as "poster"];
  }

  $effect(() => {
    app.libraryVersion;
    call<{ items: MediaItem[] }>("library.items", { kind }).then((r) => {
      items = r.items;
      loaded = true;
    });
  });

  $effect(() => {
    const scroll = untrack(() => app.libraryState[kind]?.scroll) ?? initialScroll;
    app.libraryState[kind] = { query, missing, sort, scroll };
  });

  const COMPLETE = ["poster", "background", "theme", "trailer", ...(kindAtMount === "tv" ? ["seasons"] : [])];

  const shown = $derived.by(() => {
    const q = query.trim().toLowerCase();
    let list = items.filter((i) => {
      if (q && !i.title.toLowerCase().includes(q) && String(i.year ?? "") !== q) return false;
      if (missing === "complete") return COMPLETE.every((k) => has(i, k));
      if (missing) return !has(i, missing);
      return true;
    });
    const by: Record<string, (a: MediaItem, b: MediaItem) => number> = {
      added: (a, b) => (b.added_at ?? 0) - (a.added_at ?? 0),
      title: (a, b) => a.title.localeCompare(b.title, undefined, { numeric: true, sensitivity: "base" }),
      year: (a, b) => (b.year ?? 0) - (a.year ?? 0) || a.title.localeCompare(b.title),
      rating: (a, b) => (b.rating ?? 0) - (a.rating ?? 0),
    };
    return list.sort(by[sort] ?? by.added);
  });

  function toggle(item: MediaItem, e: MouseEvent) {
    const next = new Set(selected);
    if (e.shiftKey && lastClicked) {
      const ids = shown.map((i) => i.item_id);
      const [a, b] = [ids.indexOf(lastClicked), ids.indexOf(item.item_id)].sort((x, y) => x - y);
      if (a >= 0) ids.slice(a, b + 1).forEach((id) => next.add(id));
    } else if (next.has(item.item_id)) next.delete(item.item_id);
    else next.add(item.item_id);
    lastClicked = item.item_id;
    selected = next;
  }

  function selectAll() {
    selected = new Set(shown.map((i) => i.item_id));
  }

  async function run(types: string[], ids: string[], artwork?: Record<string, boolean>) {
    const job = await app.start("assets.download", { ids, types, artwork });
    if (job) selected = new Set();
  }

  const missingCount = $derived(missing && missing !== "complete" ? shown.length : 0);
  const missingType = $derived(["poster", "background", "logo", "seasons"].includes(missing) ? "artwork" : missing);
  /** Fill only the missing kind of artwork (season posters alone for that filter). */
  const missingArtwork = $derived(missing === "seasons" ? { poster: false, background: false, logo: false, seasons: true } : undefined);
  const label = $derived(kind === "tv" ? "Shows" : "Movies");
</script>

<div class="library">
  <PosterGrid
    items={shown}
    {selected}
    selecting={selected.size > 0}
    scrollTop={initialScroll}
    onscroll={(t) => { if (app.libraryState[kind]) app.libraryState[kind].scroll = t; }}
    onopen={(item) => app.go({ name: "item", id: item.item_id })}
    onselect={toggle}
  >
    {#snippet header()}
      <div class="head">
        <div class="title-row">
          <div>
            <h1>{label}</h1>
            <p class="muted small">
              {#if loaded}{plural(shown.length, "title")}{#if shown.length !== items.length} of {items.length.toLocaleString()}{/if}{:else}{loadingLine}…{/if}
            </p>
          </div>
          <div class="row">
            <button class="btn" onclick={() => app.start("library.scan", { kinds: [kind] })}
              title="Re-read this library from your server and check which assets each folder has. Nothing is changed.">
              <RefreshCw size={15} /> Refresh
            </button>
          </div>
        </div>

        <div class="toolbar">
          <label class="search">
            <Search size={15} />
            <input bind:value={query} placeholder="Filter {label.toLowerCase()}…" spellcheck="false" />
            {#if query}<button class="clear" onclick={() => (query = "")} aria-label="Clear"><X size={14} /></button>{/if}
          </label>
          <div class="chips">
            <ListFilter size={15} class="faint" />
            {#each FILTERS as f}
              <button class="chip" class:active={missing === f.key} onclick={() => (missing = f.key)}>{f.label}</button>
            {/each}
          </div>
          <div class="spacer"></div>
          <select class="input sort" bind:value={sort} aria-label="Sort">
            <option value="added">Recently added</option>
            <option value="title">Title</option>
            <option value="year">Year</option>
            <option value="rating">Rating</option>
          </select>
        </div>

        {#if missingCount > 0}
          <div class="fixbar card fade-up">
            <WandSparkles size={18} />
            <span><strong>{plural(missingCount, label.slice(0, -1).toLowerCase(), label.toLowerCase())}</strong> without {FILTERS.find((f) => f.key === missing)?.noun}.</span>
            <div class="spacer"></div>
            <button class="btn primary sm" onclick={() => run([missingType], shown.map((i) => i.item_id), missingArtwork)}>
              Get them all
            </button>
          </div>
        {/if}

        {#if loaded && items.length === 0}
          <div class="empty card">
            <h3>This library hasn't been loaded yet</h3>
            <p class="muted">Asset Manager reads your {label.toLowerCase()} from the server and checks their folders. Nothing is downloaded or changed.</p>
            <button class="btn primary" onclick={() => app.start("library.scan", { kinds: [kind] })}><ScanSearch size={16} /> Load & scan {label.toLowerCase()}</button>
          </div>
        {:else if loaded && shown.length === 0}
          <div class="empty"><p class="muted">Nothing matches these filters{missing && missing !== "complete" ? " — every title already has it" : ""}.</p></div>
        {/if}
      </div>
    {/snippet}
  </PosterGrid>

  {#if selected.size > 0}
    <div class="selection" transition:fly={{ y: 30, duration: 240 }}>
      <span class="sel-count">{selected.size} selected</span>
      <button class="btn ghost sm" onclick={selectAll}><CheckCheck size={15} /> All {shown.length}</button>
      <span class="sep"></span>
      <button class="btn sm" onclick={() => run(["artwork"], [...selected])}><Image size={15} /> Artwork</button>
      <button class="btn sm" onclick={() => run(["theme"], [...selected])}><AudioLines size={15} /> Themes</button>
      <button class="btn sm" onclick={() => run(["trailer"], [...selected])}><Clapperboard size={15} /> Trailers</button>
      <button class="btn sm primary" onclick={() => run(["artwork", "theme", "trailer"], [...selected])}><WandSparkles size={15} /> Everything</button>
      <button class="btn icon ghost sm" onclick={() => (selected = new Set())} aria-label="Clear selection"><X size={16} /></button>
    </div>
  {/if}
</div>

<style>
  .library { position: relative; height: 100%; }
  .head { padding: 28px 36px 22px; display: flex; flex-direction: column; gap: 18px; max-width: 100%; }
  .title-row { display: flex; align-items: flex-end; justify-content: space-between; gap: 16px; }
  .title-row p { margin: 4px 0 0; }
  .toolbar { display: flex; align-items: center; gap: 14px; flex-wrap: wrap; }
  .search {
    display: flex; align-items: center; gap: 8px; height: 36px; width: 260px; padding: 0 10px 0 12px;
    border-radius: 10px; border: 1px solid var(--border); background: var(--bg-sunken); color: var(--text-3);
    transition: border-color 0.2s, box-shadow 0.2s;
  }
  .search:focus-within { border-color: var(--accent); box-shadow: 0 0 0 3px var(--accent-soft); }
  .search input { flex: 1; min-width: 0; border: 0; outline: 0; background: none; color: var(--text); }
  .clear { border: 0; background: none; color: var(--text-3); cursor: pointer; display: grid; }
  .chips { display: flex; align-items: center; gap: 6px; flex-wrap: wrap; }
  .sort { width: 170px; height: 36px; }
  .fixbar { display: flex; align-items: center; gap: 12px; padding: 12px 14px 12px 16px; border-color: var(--accent-line); background: linear-gradient(110deg, var(--accent-soft), var(--surface) 60%); }
  .fixbar :global(svg) { color: var(--accent); }
  .empty { padding: 40px; text-align: center; display: grid; justify-items: center; gap: 10px; }
  .empty p { margin: 0; max-width: 520px; }
  .selection {
    position: absolute; left: 50%; bottom: 24px; transform: translateX(-50%); z-index: 10;
    display: flex; align-items: center; gap: 8px; padding: 8px 8px 8px 16px; border-radius: 16px;
    background: color-mix(in srgb, var(--ctp-mantle) 90%, transparent); border: 1px solid var(--border-strong);
    box-shadow: var(--shadow-lg); backdrop-filter: blur(18px);
  }
  .sel-count { font-weight: 700; margin-right: 4px; white-space: nowrap; }
  .sep { width: 1px; height: 22px; background: var(--border-strong); margin: 0 4px; }
</style>
