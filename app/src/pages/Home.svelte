<script lang="ts">
  import { ArrowUpDown, ChevronRight, Clapperboard, Film, GalleryVerticalEnd, Image, Images, Inbox, Layers, AudioLines, RefreshCw, ScanSearch, Tv } from "@lucide/svelte";
  import { fade } from "svelte/transition";
  import AssetDots from "../components/AssetDots.svelte";
  import Img from "../components/Img.svelte";
  import PosterRow from "../components/PosterRow.svelte";
  import Segmented from "../components/Segmented.svelte";
  import { call, media } from "../lib/engine";
  import { ago, quip, runtime } from "../lib/format";
  import { app } from "../lib/state.svelte";
  import type { LibraryKind, MediaItem, Summary } from "../lib/types";

  let kind = $state<LibraryKind>((localStorage.getItem("home.kind") as LibraryKind) || "movies");
  let items = $state<MediaItem[]>([]);
  let loading = $state(true);
  let error = $state<string | null>(null);
  let offline = $state(false);
  let summary = $state<Summary | null>(null);
  let heroIndex = $state(0);
  let paused = $state(false);
  const loadingLine = quip();

  async function load() {
    loading = true;
    error = null;
    try {
      const res = await call<{ items: MediaItem[]; source: string }>("library.recent", { kind, limit: 30 });
      items = res.items;
      offline = res.source === "cache";
      heroIndex = 0;
    } catch (e) {
      error = String(e);
      items = [];
    } finally {
      loading = false;
    }
  }

  $effect(() => {
    kind;
    app.libraryVersion;
    try { localStorage.setItem("home.kind", kind); } catch {}
    load();
    call<Summary>("library.summary").then((s) => (summary = s)).catch(() => {});
  });

  const heroes = $derived(items.filter((i) => i.images?.art).slice(0, 6));
  const hero = $derived(heroes[heroIndex % Math.max(1, heroes.length)]);

  $effect(() => {
    if (paused || heroes.length < 2) return;
    const t = setInterval(() => (heroIndex = (heroIndex + 1) % heroes.length), 8000);
    return () => clearInterval(t);
  });

  const cov = $derived(summary ? summary.coverage[kind === "tv" ? "show" : "movie"] : null);
  const ASSETS = [
    { key: "poster", label: "Posters", icon: Image },
    { key: "background", label: "Backgrounds", icon: Images },
    { key: "logo", label: "Clear logos", icon: Layers },
    { key: "theme", label: "Themes", icon: AudioLines },
    { key: "trailer", label: "Trailers", icon: Clapperboard },
  ] as const;
  /** Shows also track season posters: every season has one on disk. */
  const SEASONS = { key: "seasons", label: "Seasons", icon: GalleryVerticalEnd } as const;
  const assets = $derived(kind === "tv" ? [...ASSETS, SEASONS] : ASSETS);

  function open(item: MediaItem) {
    app.go({ name: "item", id: item.item_id });
  }
</script>

<div class="page">
  <section class="hero" onmouseenter={() => (paused = true)} onmouseleave={() => (paused = false)} aria-label="Featured">
    {#key hero?.item_id}
      <div class="backdrop" transition:fade={{ duration: 900 }}>
        {#if hero}
          <Img src={media(hero.images.art)} alt="" eager />
        {/if}
      </div>
    {/key}
    <div class="scrim"></div>
    <div class="hero-content">
      {#if hero}
        {#key hero.item_id}
          <div class="hero-text" in:fade={{ duration: 500, delay: 200 }}>
            <span class="eyebrow pill">Recently added · {ago(hero.added_at)}</span>
            {#if hero.images.logo}
              <div class="logo"><Img src={media(hero.images.logo)} fit="contain" alt={hero.title} /></div>
            {:else}
              <h1 class="hero-title">{hero.title}</h1>
            {/if}
            <div class="facts">
              {#if hero.year}<span>{hero.year}</span>{/if}
              {#if hero.content_rating}<span class="rating">{hero.content_rating}</span>{/if}
              {#if hero.duration_ms}<span>{runtime(hero.duration_ms)}</span>{/if}
              {#if hero.child_count && hero.media_type === "show"}<span>{hero.child_count} seasons</span>{/if}
              {#if hero.genres?.length}<span>{hero.genres.slice(0, 3).join(" · ")}</span>{/if}
            </div>
            <p class="summary clamp-3">{hero.summary}</p>
            <div class="row">
              <button class="btn primary lg" onclick={() => open(hero)}>View assets <ChevronRight size={17} /></button>
              <div class="glass-dots"><AssetDots item={hero} /></div>
            </div>
          </div>
        {/key}
      {:else if loading}
        <div class="hero-text"><span class="muted">{loadingLine}…</span></div>
      {:else}
        <div class="hero-text">
          <h1 class="hero-title">Welcome back</h1>
          <p class="summary">{error ? "Your server isn't reachable right now." : "Nothing has been added recently."}</p>
        </div>
      {/if}
    </div>
    {#if heroes.length > 1}
      <div class="pager">
        {#each heroes as h, i (h.item_id)}
          <button class:active={i === heroIndex % heroes.length} onclick={() => (heroIndex = i)} aria-label="Show {h.title}"></button>
        {/each}
      </div>
    {/if}
  </section>

  <div class="page-inner content">
    <div class="section-head">
      <div>
        <h2>Recently added</h2>
        <p class="muted small">
          {#if offline}Offline — showing your saved library.{:else}Newest on your server, with their asset status.{/if}
        </p>
      </div>
      <div class="row">
        <Segmented bind:value={kind} options={[{ value: "movies", label: "Movies", icon: Film }, { value: "tv", label: "Shows", icon: Tv }]} />
        <button class="btn ghost" onclick={() => app.go({ name: "library", kind })}>See all <ChevronRight size={16} /></button>
      </div>
    </div>

    {#if error && !items.length}
      <div class="card notice">
        <div>
          <h3>Couldn't reach your server</h3>
          <p class="muted small">{error}</p>
        </div>
        <button class="btn" onclick={load}><RefreshCw size={15} /> Retry</button>
      </div>
    {:else}
      <PosterRow {items} {loading} onopen={open} />
    {/if}

    {#if app.pending > 0}
      <button class="card picks fade-up" onclick={() => app.go({ name: "picks" })}>
        <div class="picks-icon"><Inbox size={20} /></div>
        <div class="col grow">
          <h3>{app.pending} {app.pending === 1 ? "title needs" : "titles need"} your pick</h3>
          <p class="muted small">Themes and trailers where you asked to choose the YouTube source yourself.</p>
        </div>
        <span class="btn primary">Review picks <ChevronRight size={16} /></span>
      </button>
    {/if}

    <div class="section-head">
      <div>
        <h2>{kind === "tv" ? "Shows" : "Movies"} at a glance</h2>
        <p class="muted small">How much of your library already has each asset.</p>
      </div>
      <div class="row">
        <button class="btn" onclick={() => app.start("library.scan", {})}><ScanSearch size={16} /> Scan local files</button>
      </div>
    </div>

    {#if cov && cov.total > 0}
      <div class="health">
        {#each assets as asset, i}
          {@const have = cov[asset.key] ?? 0}
          {@const pct = Math.round((have / cov.total) * 100)}
          <button
            class="card stat fade-up"
            style:animation-delay="{i * 50}ms"
            onclick={() => app.go({ name: "library", kind, filter: asset.key })}
            title="Show {kind === 'tv' ? 'shows' : 'movies'} missing {asset.key === 'seasons' ? 'a season poster' : `a ${asset.label.toLowerCase().replace(/s$/, '')}`}"
          >
            <div class="stat-top">
              <span class="stat-icon"><asset.icon size={17} /></span>
              <span class="stat-label">{asset.label}</span>
            </div>
            <div class="stat-value">{pct}<span>%</span></div>
            <div class="meter"><div style:width="{pct}%"></div></div>
            <div class="stat-foot">
              <span class="muted small">{have.toLocaleString()} of {cov.total.toLocaleString()}</span>
              {#if cov.total - have > 0}<span class="missing small">{(cov.total - have).toLocaleString()} missing</span>{/if}
            </div>
          </button>
        {/each}
      </div>
    {:else}
      <div class="card notice">
        <div>
          <h3>Load your library to see coverage</h3>
          <p class="muted small">Reads every title from your server and checks which assets are already in their folders. Nothing is changed.</p>
        </div>
        <button class="btn primary" onclick={() => app.start("library.scan", {})}><ArrowUpDown size={15} /> Load & scan library</button>
      </div>
    {/if}
  </div>
</div>

<style>
  .hero { position: relative; height: clamp(380px, 52vh, 560px); overflow: hidden; isolation: isolate; }
  .backdrop { position: absolute; inset: 0; z-index: -2; }
  .backdrop :global(.img) { height: 100%; }
  .backdrop :global(img) { animation: drift 24s ease-in-out infinite alternate; }
  @keyframes drift { from { transform: scale(1.02); } to { transform: scale(1.09) translate(-1%, -1%); } }
  .scrim {
    position: absolute; inset: 0; z-index: -1;
    background:
      linear-gradient(to right, var(--bg) 0%, color-mix(in srgb, var(--bg) 82%, transparent) 30%, color-mix(in srgb, var(--bg) 10%, transparent) 70%),
      linear-gradient(to top, var(--bg) 0%, color-mix(in srgb, var(--bg) 0%, transparent) 45%);
  }
  .hero-content { height: 100%; display: flex; align-items: flex-end; padding: 0 36px 44px; max-width: 1680px; margin: 0 auto; }
  .hero-text { max-width: 560px; display: flex; flex-direction: column; gap: 14px; }
  .pill { align-self: flex-start; padding: 5px 10px; border-radius: 999px; background: var(--accent-soft); color: var(--accent); border: 1px solid var(--accent-line); }
  .logo { height: 110px; width: min(440px, 100%); }
  .logo :global(.img) { background: none; animation: none; }
  .logo :global(img) { object-position: left bottom; filter: drop-shadow(0 6px 20px rgb(0 0 0 / 0.45)); }
  .hero-title { font-size: 44px; font-weight: 750; letter-spacing: -0.035em; line-height: 1.02; }
  .facts { display: flex; flex-wrap: wrap; gap: 6px 14px; align-items: center; font-size: 13px; font-weight: 600; color: var(--text-2); }
  .rating { padding: 1px 7px; border-radius: 5px; border: 1px solid var(--border-strong); font-size: 11.5px; }
  .summary { margin: 0; color: var(--text-2); font-size: 14.5px; line-height: 1.55; }
  .glass-dots { padding: 13px 14px; border-radius: 12px; background: var(--surface); border: 1px solid var(--border); backdrop-filter: blur(10px); }
  .pager { position: absolute; right: 36px; bottom: 50px; display: flex; gap: 8px; }
  .pager button { width: 8px; height: 8px; padding: 0; border-radius: 999px; border: 0; background: var(--ctp-overlay0); opacity: 0.6; cursor: pointer; transition: all 0.35s var(--ease-out); }
  .pager button.active { width: 26px; background: var(--accent); opacity: 1; }

  .content { padding-top: 6px; display: flex; flex-direction: column; gap: 18px; }
  .section-head { display: flex; align-items: flex-end; justify-content: space-between; gap: 16px; margin-top: 12px; }
  .section-head p { margin: 4px 0 0; }
  .notice { display: flex; align-items: center; justify-content: space-between; gap: 20px; padding: 22px 24px; }
  .notice p { margin: 6px 0 0; max-width: 620px; }
  .picks {
    display: flex; align-items: center; gap: 18px; padding: 18px 20px; text-align: left; cursor: pointer;
    border-color: var(--accent-line); background: linear-gradient(110deg, var(--accent-soft), var(--surface) 55%);
    transition: transform 0.25s var(--ease-out), box-shadow 0.25s;
  }
  .picks:hover { transform: translateY(-2px); box-shadow: var(--shadow-md); }
  .picks p { margin: 2px 0 0; }
  .grow { flex: 1; gap: 0; }
  .picks-icon { width: 44px; height: 44px; border-radius: 12px; display: grid; place-items: center; background: var(--gradient); color: var(--on-accent); flex: none; }
  .health { display: grid; grid-template-columns: repeat(auto-fit, minmax(150px, 1fr)); gap: 14px; }
  .stat {
    display: flex; flex-direction: column; gap: 10px; padding: 18px; text-align: left; cursor: pointer;
    transition: transform 0.25s var(--ease-out), box-shadow 0.25s, border-color 0.25s;
  }
  .stat:hover { transform: translateY(-3px); box-shadow: var(--shadow-md); border-color: var(--accent-line); }
  .stat-top { display: flex; align-items: center; gap: 10px; }
  .stat-icon { width: 30px; height: 30px; border-radius: 9px; display: grid; place-items: center; background: var(--accent-soft); color: var(--accent); }
  .stat-label { font-weight: 600; color: var(--text-2); }
  .stat-value { font-size: 34px; font-weight: 750; letter-spacing: -0.03em; line-height: 1; font-variant-numeric: tabular-nums; }
  .stat-value span { font-size: 18px; color: var(--text-3); margin-left: 2px; }
  .meter { height: 6px; border-radius: 999px; background: color-mix(in srgb, var(--ctp-surface1) 70%, transparent); overflow: hidden; }
  .meter div { height: 100%; border-radius: inherit; background: var(--gradient); transition: width 0.8s var(--ease-out); }
  .stat-foot { display: flex; justify-content: space-between; gap: 8px; }
  .missing { color: var(--accent); font-weight: 600; }
</style>
