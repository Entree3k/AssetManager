<script lang="ts">
  import {
    AudioLines, Ban, Check, Clapperboard, Download, ExternalLink, FolderOpen, Image, Images, Layers,
    LoaderCircle, MousePointerClick, Pause, Play, RotateCcw, Scissors, Search, Sparkles, Star, Undo2,
  } from "@lucide/svelte";
  import Img from "../components/Img.svelte";
  import Modal from "../components/Modal.svelte";
  import TitleCardBrowser from "../components/TitleCardBrowser.svelte";
  import ThemeTrimmer from "../components/ThemeTrimmer.svelte";
  import TmdbArtPicker from "../components/TmdbArtPicker.svelte";
  import YouTubePicker from "../components/YouTubePicker.svelte";
  import { call, inWeb, localFile, media, openPath } from "../lib/engine";
  import { duration, quip, runtime } from "../lib/format";
  import { app } from "../lib/state.svelte";
  import type { ArtKind, Candidate, ItemDetail, Job, Pending } from "../lib/types";

  let { id }: { id: string } = $props();

  let item = $state<ItemDetail | null>(null);
  let error = $state<string | null>(null);
  let first = true;
  const loadingLine = quip();

  async function load() {
    try {
      item = await call<ItemDetail>("item.get", { id, refresh: first });
      first = false;
      error = null;
    } catch (e) {
      error = String(e);
    }
  }

  $effect(() => {
    app.libraryVersion;
    load();
  });

  // ------------------------------------------------------------ jobs for this title
  let watching = $state<Record<string, number>>({});
  const busy = (key: string) => {
    const jobId = watching[key];
    const job = jobId ? app.jobs[jobId] : undefined;
    return !!job && (job.status === "queued" || job.status === "running");
  };

  async function start(key: string, params: Record<string, unknown>, after?: (job: Job) => void) {
    const job = await app.start("assets.download", { ids: [id], ...params }, true);
    if (!job) return;
    watching[key] = job.id;
    if (after) followUps[job.id] = after;
  }

  const followUps: Record<number, (job: Job) => void> = {};
  $effect(() => {
    // Object.values tracks every job, so this re-runs as any of them changes.
    for (const job of Object.values(app.jobs)) {
      const fn = followUps[job.id];
      if (fn && job.status !== "queued" && job.status !== "running") {
        delete followUps[job.id];
        fn(job);
      }
    }
  });

  // ---------------------------------------------------------------- picker
  let picker = $state<{ kind: "theme" | "trailer"; candidates: Candidate[]; query: string; pendingId?: number } | null>(null);
  let searching = $state(false);
  let cardsOpen = $state(false);

  async function choose(kind: "theme" | "trailer", query?: string) {
    picker = { kind, candidates: picker?.kind === kind ? picker.candidates : [], query: query ?? "" };
    searching = true;
    try {
      const res = await call<{ query: string; candidates: Candidate[] }>("assets.candidates", { id, kind, query });
      picker = { kind, candidates: res.candidates, query: res.query };
    } catch (e) {
      app.toast(String(e), "error");
      picker = null;
    } finally {
      searching = false;
    }
  }

  async function find(kind: "theme" | "trailer", overwrite = false) {
    await start(kind, { types: [kind], overwrite: overwrite || null }, async (job) => {
      if (job.status !== "done") return;
      // In "ask" mode the engine leaves a pick in the inbox; open it right here.
      const { items } = await call<{ items: Pending[] }>("pending.list");
      const mine = items.find((p) => p.item.item_id === id && p.kind === kind);
      if (mine) picker = { kind, candidates: mine.candidates, query: "", pendingId: mine.id };
      else if (job.counts.error) app.toast(job.last_log?.message ?? `No ${kind} found`, "error");
      else app.toast(`${kind === "theme" ? "Theme" : "Trailer"} saved for ${item?.title}`, "ok");
    });
  }

  async function usePick(url: string) {
    if (!picker) return;
    const { kind, pendingId } = picker;
    picker = null;
    const { job } = pendingId
      ? await call<{ job: Job }>("pending.resolve", { id: pendingId, url })
      : await call<{ job: Job }>("assets.use_url", { id, kind, url });
    app.jobs[job.id] = job;
    watching[kind] = job.id;
    followUps[job.id] = (j) => {
      if (j.status === "done") app.toast(`${kind === "theme" ? "Theme" : "Trailer"} saved for ${item?.title}`, "ok");
    };
  }

  async function markNone(kind: string) {
    await call("assets.mark_none", { id, kind });
    if (picker?.pendingId) await call("pending.dismiss", { id: picker.pendingId });
    picker = null;
    app.toast(`Marked: no ${kind} for ${item?.title}. Sweeps will skip it.`, "info");
  }

  async function unmark(kind: string) {
    await call("assets.unmark", { id, kind });
  }

  // ---------------------------------------------------------- tmdb artwork
  let artPicker = $state<ArtKind | null>(null);
  let seasonPicker = $state<number | null>(null);
  const tmdbReady = $derived(!!app.info?.tmdb);

  async function useTmdb(kind: ArtKind, url: string) {
    artPicker = null;
    // The finished job raises its own toast; the frame shows a spinner meanwhile.
    const job = await app.start("assets.use_image", { id, kind, url }, true);
    if (job) watching[`tmdb-${kind}`] = job.id;
  }

  async function useTmdbSeason(season: number, url: string) {
    seasonPicker = null;
    const job = await app.start("assets.use_image", { id, kind: "season", season, url }, true);
    if (job) watching[`tmdb-s${season}`] = job.id;
  }

  /** The season poster saved on disk, else the server's. */
  function seasonSource(n: number, server: string | null) {
    const key = `season${String(n).padStart(2, "0")}`;
    const local = item ? localFile(item.files[key]) : "";
    return local ? `${local}?v=${encodeURIComponent(item!.records[key]?.updated_at ?? "")}` : media(server);
  }

  // ----------------------------------------------------------------- audio
  let audio: HTMLAudioElement | undefined = $state();
  let playing = $state(false);
  let position = $state(0);
  let length = $state(0);

  function toggleAudio() {
    if (!audio) return;
    if (audio.paused) audio.play(); else audio.pause();
  }

  // ------------------------------------------------------------------ trim
  let trimming = $state(false);

  function openTrimmer() {
    audio?.pause();
    trimming = true;
  }

  async function saveTrim(cut: { start: number; end: number; fade_in: number; fade_out: number }) {
    trimming = false;
    const job = await app.start("theme.trim", { id, ...cut }, true);
    if (job) watching["theme-trim"] = job.id;
  }

  async function restoreTheme() {
    trimming = false;
    try {
      await call("theme.restore", { id });
      app.toast(`Full theme restored for ${item?.title}`, "ok");
    } catch (e) {
      app.toast(String(e), "error");
    }
  }

  function seek(e: MouseEvent) {
    if (!audio || !length) return;
    const rect = (e.currentTarget as HTMLElement).getBoundingClientRect();
    audio.currentTime = ((e.clientX - rect.left) / rect.width) * length;
  }

  // --------------------------------------------------------------- display
  const ART = [
    { key: "poster", label: "Poster", icon: Image, ratio: "2 / 3" },
    { key: "background", label: "Background", icon: Images, ratio: "16 / 9" },
    { key: "logo", label: "Clear logo", icon: Layers, ratio: "16 / 9" },
  ] as const;

  function artSource(key: string) {
    if (!item) return "";
    const local = localFile(item.files[key]);
    if (local) return `${local}?v=${encodeURIComponent(item.records[key]?.updated_at ?? "")}`;
    const server = key === "poster" ? item.images.poster : key === "background" ? item.images.art : item.images.logo;
    return media(server);
  }

  function status(key: string): "ok" | "none" | "missing" {
    if (!item) return "missing";
    if (item.files[key]) return "ok";
    if (item.records[key]?.none) return "none";
    return "missing";
  }

  const missingArt = $derived(item ? ART.filter((a) => status(a.key) === "missing" && (a.key !== "logo" || item!.has_logo_on_server)).length : 0);
  const seasonsMissing = $derived(item?.seasons.filter((s) => !s.on_disk).length ?? 0);
  const folderOk = $derived(!!item?.local_dir);
  /** Artwork can be replaced from TMDB or a pasted link (the folder is reachable). */
  const pickable = $derived(folderOk);
  const pickLabel = $derived(tmdbReady ? "Choose from TMDB or a link" : "Use an image link");
</script>

{#if !item}
  <div class="page loading">
    {#if error}
      <div class="card notice"><h3>Couldn't open this title</h3><p class="muted">{error}</p><button class="btn" onclick={() => app.back()}>Go back</button></div>
    {:else}
      <div class="skeleton hero-skel"></div>
      <p class="muted center">{loadingLine}…</p>
    {/if}
  </div>
{:else}
  <div class="page">
    <section class="hero">
      <div class="backdrop"><Img src={artSource("background") || media(item.images.art)} alt="" eager /></div>
      <div class="scrim"></div>
      <div class="hero-inner">
        <svelte:element
          this={pickable ? "button" : "div"}
          class="poster"
          class:pickable
          onclick={pickable ? () => (artPicker = "poster") : undefined}
          aria-label={pickable ? "Choose a different poster" : undefined}
          role={pickable ? undefined : "img"}
        >
          <Img src={artSource("poster") || media(item.images.poster)} label={item.title} eager />
          {#if busy("tmdb-poster")}
            <span class="frame-busy"><LoaderCircle size={22} class="spin" /></span>
          {:else if pickable}
            <span class="pick-hint"><Images size={15} /> {pickLabel}</span>
          {/if}
        </svelte:element>
        <div class="info">
          {#if (item.images.logo && item.has_logo_on_server) || item.files.logo}
            <div class="logo"><Img src={artSource("logo")} fit="contain" alt={item.title} /></div>
            <h1 class="sr">{item.title}</h1>
          {:else}
            <h1 class="title">{item.title}</h1>
          {/if}
          <div class="facts">
            {#if item.year}<span>{item.year}</span>{/if}
            {#if item.content_rating}<span class="rated">{item.content_rating}</span>{/if}
            {#if item.duration_ms}<span>{runtime(item.duration_ms)}</span>{/if}
            {#if item.child_count && item.media_type === "show"}<span>{item.child_count} seasons</span>{/if}
            {#if item.rating}<span class="row star"><Star size={13} fill="currentColor" /> {item.rating.toFixed(1)}</span>{/if}
            {#each item.genres ?? [] as g}<span class="genre">{g}</span>{/each}
          </div>
          {#if item.summary}<p class="summary clamp-3">{item.summary}</p>{/if}
          <div class="row wrap">
            {#if folderOk && !inWeb}
              <button class="btn glass" onclick={() => openPath(item!.local_dir!)}><FolderOpen size={16} /> Open folder</button>
            {/if}
            <button class="btn glass" onclick={() => start("everything", { types: ["artwork", "theme", "trailer"] })} disabled={!folderOk || busy("everything")}>
              {#if busy("everything")}<LoaderCircle size={16} class="spin" />{:else}<Sparkles size={16} />{/if} Get everything missing
            </button>
          </div>
        </div>
      </div>
    </section>

    <div class="page-inner body">
      {#if !folderOk}
        <div class="card warning">
          <FolderOpen size={20} />
          <div>
            <strong>This title's folder isn't reachable from this computer.</strong>
            <p class="muted small">The server reports <span class="mono">{item.path ?? "no path"}</span>{#if item.mapped_dir && item.mapped_dir !== item.path}, mapped to <span class="mono">{item.mapped_dir}</span>{/if}. Add or fix a folder mapping so assets can be saved beside the media.</p>
          </div>
          <button class="btn" onclick={() => app.go({ name: "settings", section: "folders" })}>Folder mapping</button>
        </div>
      {/if}

      <!-- Artwork -->
      <section class="card panel">
        <header>
          <div class="row"><span class="ico"><Image size={17} /></span><h2>Artwork</h2>
            {#if folderOk}
              <span class="muted small row hint"><MousePointerClick size={14} /> Click an image to {tmdbReady ? "choose from TMDB or paste a link" : "paste an image link"}</span>
            {/if}
            {#if !tmdbReady}
              <button class="link small" onclick={() => app.go({ name: "settings", section: "artwork" })}>Add a TMDB key to browse artwork</button>
            {/if}
          </div>
          <div class="row">
            <button class="btn sm" onclick={() => start("artwork", { types: ["artwork"], overwrite: true, artwork: { seasons: false } })} disabled={!folderOk || busy("artwork")}>
              <RotateCcw size={14} /> Replace from server
            </button>
            <button class="btn sm primary" onclick={() => start("artwork", { types: ["artwork"], artwork: { seasons: false } })} disabled={!folderOk || busy("artwork") || missingArt === 0}>
              {#if busy("artwork")}<LoaderCircle size={14} class="spin" />{:else}<Download size={14} />{/if}
              {missingArt ? `Save ${missingArt} missing` : "All saved"}
            </button>
          </div>
        </header>
        <div class="art-grid">
          {#each ART as a}
            {@const st = status(a.key)}
            {@const noServerLogo = a.key === "logo" && !item.has_logo_on_server}
            <div class="art">
              <svelte:element
                this={pickable ? "button" : "div"}
                class="art-frame"
                class:logo-frame={a.key === "logo"}
                class:pickable
                style:aspect-ratio={a.ratio}
                onclick={pickable ? () => (artPicker = a.key) : undefined}
                aria-label={pickable ? `Choose a different ${a.label.toLowerCase()}` : undefined}
                role={pickable ? undefined : "img"}
              >
                {#if noServerLogo && st !== "ok"}
                  <div class="placeholder muted small">{pickable ? `Your server has no clear logo — click to ${tmdbReady ? "find one on TMDB" : "add one from a link"}` : "Your server has no clear logo for this title"}</div>
                {:else}
                  <Img src={artSource(a.key)} fit={a.key === "logo" ? "contain" : "cover"} label={a.label} />
                {/if}
                {#if busy(`tmdb-${a.key}`)}
                  <span class="frame-busy"><LoaderCircle size={22} class="spin" /></span>
                {:else if pickable}
                  <span class="pick-hint"><Images size={15} /> {pickLabel}</span>
                {/if}
              </svelte:element>
              <div class="art-meta">
                <span class="art-label"><a.icon size={14} /> {a.label}</span>
                {#if st === "ok"}<span class="badge ok"><Check size={12} strokeWidth={3} /> Saved</span>
                {:else if noServerLogo}<span class="badge">Unavailable</span>
                {:else}<span class="badge warn">Missing</span>{/if}
              </div>
            </div>
          {/each}
        </div>
      </section>

      <div class="two">
        <!-- Theme -->
        <section class="card panel">
          <header>
            <div class="row"><span class="ico"><AudioLines size={17} /></span><h2>Theme music</h2></div>
            {#if status("theme") === "ok"}<span class="badge ok"><Check size={12} strokeWidth={3} /> theme.mp3{item.theme_trim ? " · trimmed" : ""}</span>
            {:else if status("theme") === "none"}<span class="badge">Marked: none exists</span>
            {:else}<span class="badge warn">Missing</span>{/if}
          </header>
          {#if item.files.theme}
            <div class="player">
              <button class="play-btn" onclick={toggleAudio} aria-label={playing ? "Pause" : "Play"}>
                {#if playing}<Pause size={18} fill="currentColor" />{:else}<Play size={18} fill="currentColor" />{/if}
              </button>
              <div class="wave" onclick={seek} role="slider" aria-label="Seek" aria-valuenow={position} tabindex="0" onkeydown={() => {}}>
                {#each Array(48) as _, i}
                  <span style:height="{20 + Math.abs(Math.sin(i * 1.7) * 60) + (i % 5) * 4}%" class:past={length && i / 48 < position / length}></span>
                {/each}
              </div>
              <span class="time mono">{duration(position)} / {duration(length)}</span>
              <audio
                bind:this={audio}
                src={localFile(item.files.theme) + `?v=${encodeURIComponent(item.records.theme?.updated_at ?? "")}`}
                onplay={() => (playing = true)} onpause={() => (playing = false)} onended={() => (playing = false)}
                ontimeupdate={() => (position = audio?.currentTime ?? 0)} onloadedmetadata={() => (length = audio?.duration ?? 0)}
                preload="metadata"
              ></audio>
            </div>
          {:else}
            <p class="muted small explain">Plays when someone opens this title in {app.server === "jellyfin" ? "Jellyfin" : "Plex"}. Sources: {app.server === "plex" ? "your server's own theme, then " : ""}the community database, then YouTube.</p>
          {/if}
          <div class="row wrap actions">
            {#if status("theme") === "none"}
              <button class="btn sm" onclick={() => unmark("theme")}><Undo2 size={14} /> Undo “none exists”</button>
            {:else}
              <button class="btn sm primary" onclick={() => find("theme", status("theme") === "ok")} disabled={!folderOk || busy("theme")}>
                {#if busy("theme")}<LoaderCircle size={14} class="spin" />{:else}<Search size={14} />{/if}
                {status("theme") === "ok" ? "Find a different theme" : "Find theme"}
              </button>
              <button class="btn sm" onclick={() => choose("theme")} disabled={!folderOk}><Clapperboard size={14} /> Choose on YouTube</button>
              {#if item.files.theme}
                <button class="btn sm" onclick={openTrimmer} disabled={!folderOk || busy("theme-trim") || busy("theme")}>
                  {#if busy("theme-trim")}<LoaderCircle size={14} class="spin" />{:else}<Scissors size={14} />{/if} Trim
                </button>
              {/if}
              {#if status("theme") !== "ok"}
                <button class="btn sm ghost" onclick={() => markNone("theme")}><Ban size={14} /> None exists</button>
              {/if}
            {/if}
          </div>
        </section>

        <!-- Trailer -->
        <section class="card panel">
          <header>
            <div class="row"><span class="ico"><Clapperboard size={17} /></span><h2>Trailer</h2></div>
            {#if status("trailer") === "ok"}<span class="badge ok"><Check size={12} strokeWidth={3} /> Saved</span>
            {:else if status("trailer") === "none"}<span class="badge">Marked: none exists</span>
            {:else}<span class="badge warn">Missing</span>{/if}
          </header>
          {#if item.files.trailer}
            <button class="file" onclick={() => openPath(item!.files.trailer)}>
              <span class="file-icon"><Play size={16} fill="currentColor" /></span>
              <span class="col tight"><strong class="truncate">{item.files.trailer.split(/[\\/]/).pop()}</strong><span class="faint small">Opens in your default player</span></span>
              <ExternalLink size={15} class="faint" />
            </button>
          {:else}
            <p class="muted small explain">Saved beside the {item.media_type === "show" ? "show" : "movie file"} with a <span class="mono">-trailer</span> name so your server picks it up. Capped at 1080p.</p>
          {/if}
          <div class="row wrap actions">
            {#if status("trailer") === "none"}
              <button class="btn sm" onclick={() => unmark("trailer")}><Undo2 size={14} /> Undo “none exists”</button>
            {:else}
              <button class="btn sm primary" onclick={() => find("trailer", status("trailer") === "ok")} disabled={!folderOk || busy("trailer")}>
                {#if busy("trailer")}<LoaderCircle size={14} class="spin" />{:else}<Search size={14} />{/if}
                {status("trailer") === "ok" ? "Find a different trailer" : "Find trailer"}
              </button>
              <button class="btn sm" onclick={() => choose("trailer")} disabled={!folderOk}><Clapperboard size={14} /> Choose on YouTube</button>
              {#if status("trailer") !== "ok"}
                <button class="btn sm ghost" onclick={() => markNone("trailer")}><Ban size={14} /> None exists</button>
              {/if}
            {/if}
          </div>
        </section>
      </div>

      {#if item.media_type === "show"}
        <section class="card panel">
          <header>
            <div class="row"><span class="ico"><Images size={17} /></span><h2>Season posters</h2>
              <span class="muted small">{item.seasons.length - seasonsMissing} of {item.seasons.length} saved</span></div>
            <button class="btn sm primary" disabled={!folderOk || !seasonsMissing || busy("seasons")}
              onclick={() => start("seasons", { types: ["artwork"], artwork: { poster: false, background: false, logo: false, seasons: true } })}>
              {#if busy("seasons")}<LoaderCircle size={14} class="spin" />{:else}<Download size={14} />{/if}
              {seasonsMissing ? `Save ${seasonsMissing} missing` : "All saved"}
            </button>
          </header>
          <div class="seasons">
            {#each item.seasons as s (s.number)}
              <div class="season">
                <svelte:element
                  this={pickable ? "button" : "div"}
                  class="season-img"
                  class:pickable
                  onclick={pickable ? () => (seasonPicker = s.number) : undefined}
                  aria-label={pickable ? `Choose a different poster for ${s.title}` : undefined}
                  role={pickable ? undefined : "img"}
                >
                  <Img src={seasonSource(s.number, s.poster)} label={s.title} />
                  {#if s.on_disk}<span class="on-disk"><Check size={12} strokeWidth={3} /></span>{/if}
                  {#if busy(`tmdb-s${s.number}`)}
                    <span class="frame-busy"><LoaderCircle size={18} class="spin" /></span>
                  {:else if pickable}
                    <span class="pick-hint small-hint"><Images size={13} /> Change</span>
                  {/if}
                </svelte:element>
                <span class="small truncate">{s.number === 0 ? "Specials" : s.title}</span>
              </div>
            {:else}
              <p class="muted small">No seasons reported by the server.</p>
            {/each}
          </div>
        </section>

        <section class="card panel cards-panel">
          <div class="row"><span class="ico"><Layers size={17} /></span>
            <div class="col tight">
              <h2>Episode title cards</h2>
              <span class="muted small">
                {#if item.title_cards}{item.title_cards.with_cards} of {item.title_cards.episodes} episodes have a title card{:else}Folder not reachable{/if}
              </span>
            </div>
          </div>
          {#if item.title_cards && item.title_cards.episodes}
            <div class="meter"><div style:width="{(item.title_cards.with_cards / item.title_cards.episodes) * 100}%"></div></div>
          {/if}
          <button class="btn primary" onclick={() => (cardsOpen = true)} disabled={!folderOk || !item.tmdb_id}>Browse MediUX sets</button>
        </section>
      {/if}
    </div>
  </div>
{/if}

{#if picker && item}
  <Modal title="{picker.kind === 'theme' ? 'Theme' : 'Trailer'} for {item.title}" subtitle="Preview a result, then use it — or paste a link you trust." width={1020} onclose={() => (picker = null)}>
    <YouTubePicker
      kind={picker.kind}
      candidates={picker.candidates}
      query={picker.query}
      {searching}
      onsearch={(q) => choose(picker!.kind, q)}
      onpick={usePick}
      onnone={() => markNone(picker!.kind)}
    />
  </Modal>
{/if}

{#if artPicker && item}
  <TmdbArtPicker {id} title={item.title} kind={artPicker} onpick={useTmdb} onclose={() => (artPicker = null)} />
{/if}

{#if trimming && item?.files.theme}
  <ThemeTrimmer
    title={item.title}
    src={item.theme_trim ? localFile(item.theme_trim.path) : localFile(item.files.theme) + `?v=${encodeURIComponent(item.records.theme?.updated_at ?? "")}`}
    trim={item.theme_trim}
    onsave={saveTrim}
    onrestore={restoreTheme}
    onclose={() => (trimming = false)}
  />
{/if}

{#if seasonPicker !== null && item}
  {@const n = seasonPicker}
  <TmdbArtPicker {id} title={item.title} kind="poster" season={n} onpick={(_, url) => useTmdbSeason(n, url)} onclose={() => (seasonPicker = null)} />
{/if}

{#if cardsOpen && item}
  <TitleCardBrowser {id} title={item.title} onclose={() => (cardsOpen = false)} />
{/if}

<style>
  .loading { padding: 36px; }
  .hero-skel { height: 420px; border-radius: 20px; }
  .center { text-align: center; }
  .notice { padding: 28px; display: grid; gap: 10px; justify-items: start; max-width: 560px; }
  .hero { position: relative; min-height: 460px; overflow: hidden; isolation: isolate; display: flex; align-items: flex-end; }
  .backdrop { position: absolute; inset: 0; z-index: -2; }
  .backdrop :global(.img) { height: 100%; }
  .scrim {
    position: absolute; inset: 0; z-index: -1;
    background: linear-gradient(to top, var(--bg) 2%, color-mix(in srgb, var(--bg) 70%, transparent) 40%, color-mix(in srgb, var(--bg) 25%, transparent)),
      linear-gradient(to right, color-mix(in srgb, var(--bg) 75%, transparent), transparent 70%);
  }
  .hero-inner { display: flex; align-items: flex-end; gap: 32px; padding: 90px 36px 30px; width: 100%; max-width: 1680px; margin: 0 auto; }
  .poster { position: relative; display: block; padding: 0; border: 0; width: 210px; aspect-ratio: 2 / 3; border-radius: 14px; overflow: hidden; flex: none; box-shadow: var(--shadow-lg); outline: 1px solid rgb(255 255 255 / 0.08); color: inherit; font: inherit; }
  .info { display: flex; flex-direction: column; gap: 13px; min-width: 0; max-width: 760px; padding-bottom: 4px; }
  .logo { height: 96px; width: min(420px, 100%); }
  .logo :global(.img) { background: none; animation: none; }
  .logo :global(img) { object-position: left bottom; filter: drop-shadow(0 6px 18px rgb(0 0 0 / 0.4)); }
  .sr { position: absolute; width: 1px; height: 1px; overflow: hidden; clip: rect(0 0 0 0); }
  .title { font-size: 40px; font-weight: 750; letter-spacing: -0.03em; }
  .facts { display: flex; flex-wrap: wrap; gap: 6px 12px; align-items: center; font-weight: 600; font-size: 13px; color: var(--text-2); }
  .rated { padding: 1px 7px; border-radius: 5px; border: 1px solid var(--border-strong); font-size: 11.5px; }
  .star { gap: 4px; color: var(--ctp-yellow); }
  .genre { padding: 2px 9px; border-radius: 999px; background: var(--surface); border: 1px solid var(--border); font-size: 12px; }
  .summary { margin: 0; color: var(--text-2); line-height: 1.55; font-size: 14.5px; }
  .wrap { flex-wrap: wrap; }
  .body { display: flex; flex-direction: column; gap: 18px; padding-top: 10px; }
  .warning { display: flex; align-items: center; gap: 16px; padding: 16px 18px; border-color: color-mix(in srgb, var(--warn) 40%, transparent); background: color-mix(in srgb, var(--warn) 8%, var(--surface)); }
  .warning > :global(svg) { color: var(--warn); flex: none; }
  .warning p { margin: 4px 0 0; }
  .warning > div { flex: 1; }
  .panel { padding: 20px 22px; display: flex; flex-direction: column; gap: 16px; }
  .panel header { display: flex; align-items: center; justify-content: space-between; gap: 12px; }
  .ico { width: 32px; height: 32px; border-radius: 9px; display: grid; place-items: center; background: var(--accent-soft); color: var(--accent); flex: none; }
  .art-grid { display: grid; grid-template-columns: minmax(150px, 0.55fr) 1.6fr 1.2fr; gap: 18px; align-items: end; }
  .art { display: flex; flex-direction: column; gap: 10px; min-width: 0; }
  .art-frame { position: relative; display: block; width: 100%; padding: 0; border: 0; border-radius: 12px; overflow: hidden; box-shadow: var(--shadow-sm); background: var(--ctp-surface0); color: inherit; font: inherit; }
  .pickable { cursor: pointer; outline: 2px solid transparent; outline-offset: 2px; transition: outline-color 0.15s, box-shadow 0.2s; }
  .pickable:hover, .pickable:focus-visible { outline-color: var(--accent); box-shadow: var(--shadow-md); }
  .pick-hint, .frame-busy { position: absolute; display: flex; align-items: center; justify-content: center; gap: 6px; font-weight: 600; font-size: 12.5px; }
  .pick-hint { left: 50%; bottom: 10px; transform: translate(-50%, 6px); padding: 6px 11px; border-radius: 999px; white-space: nowrap;
    background: color-mix(in srgb, var(--ctp-crust) 78%, transparent); color: var(--ctp-text); backdrop-filter: blur(8px); opacity: 0; transition: opacity 0.15s, transform 0.2s var(--ease-out); }
  .pickable:hover .pick-hint, .pickable:focus-visible .pick-hint { opacity: 1; transform: translate(-50%, 0); }
  .frame-busy { inset: 0; background: color-mix(in srgb, var(--ctp-crust) 55%, transparent); color: var(--ctp-text); }
  .hint { gap: 6px; margin-left: 4px; }
  .link { border: 0; background: none; padding: 0; margin-left: 4px; color: var(--accent); cursor: pointer; font-weight: 600; }
  .link:hover { text-decoration: underline; }
  .logo-frame { background: repeating-conic-gradient(var(--ctp-surface0) 0 25%, var(--ctp-mantle) 0 50%) 0 0 / 18px 18px; padding: 16px; }
  .logo-frame :global(.img) { background: none; animation: none; }
  .placeholder { height: 100%; display: grid; place-items: center; text-align: center; padding: 16px; }
  .art-meta { display: flex; align-items: center; justify-content: space-between; gap: 8px; }
  .art-label { display: inline-flex; align-items: center; gap: 6px; font-weight: 600; font-size: 13px; }
  .two { display: grid; grid-template-columns: 1fr 1fr; gap: 18px; }
  .explain { margin: 0; line-height: 1.55; }
  .actions { gap: 8px; margin-top: auto; }
  .player { display: flex; align-items: center; gap: 14px; padding: 12px 14px; border-radius: 14px; background: var(--bg-sunken); border: 1px solid var(--border); }
  .play-btn { width: 42px; height: 42px; flex: none; border-radius: 50%; border: 0; display: grid; place-items: center; background: var(--gradient); color: var(--on-accent); cursor: pointer; box-shadow: var(--shadow-md); transition: transform 0.15s var(--ease); }
  .play-btn:hover { transform: scale(1.06); }
  .wave { flex: 1; height: 36px; display: flex; align-items: center; gap: 3px; cursor: pointer; }
  .wave span { flex: 1; border-radius: 3px; background: var(--ctp-surface2); transition: background 0.2s; }
  .wave span.past { background: var(--accent); }
  .time { color: var(--text-3); font-size: 12px; white-space: nowrap; }
  .file { display: flex; align-items: center; gap: 12px; padding: 12px 14px; border-radius: 14px; border: 1px solid var(--border); background: var(--bg-sunken); cursor: pointer; text-align: left; min-width: 0; }
  .file:hover { border-color: var(--border-strong); }
  .file-icon { width: 38px; height: 38px; border-radius: 10px; display: grid; place-items: center; background: var(--gradient); color: var(--on-accent); flex: none; padding-left: 2px; }
  .file .col { flex: 1; min-width: 0; }
  .tight { gap: 2px; }
  /* The scroller clips at its padding box; room for the hover outline (2px + 2px offset) and shadow. */
  .seasons { display: flex; gap: 14px; overflow-x: auto; padding: 6px 6px 10px; margin: -6px -6px -4px; }
  .season { width: 112px; flex: none; display: grid; gap: 7px; }
  .season-img { position: relative; display: block; width: 100%; padding: 0; border: 0; aspect-ratio: 2 / 3; border-radius: 9px; overflow: hidden; box-shadow: var(--shadow-sm); color: inherit; font: inherit; }
  .small-hint { bottom: 7px; padding: 4px 8px; font-size: 11.5px; gap: 4px; }
  .on-disk { position: absolute; right: 6px; top: 6px; width: 20px; height: 20px; border-radius: 50%; display: grid; place-items: center; background: var(--ok); color: var(--ctp-crust); }
  .cards-panel { flex-direction: row; align-items: center; justify-content: space-between; gap: 20px; }
  .cards-panel .meter { flex: 1; max-width: 420px; height: 8px; border-radius: 999px; background: color-mix(in srgb, var(--ctp-surface1) 70%, transparent); overflow: hidden; }
  .cards-panel .meter div { height: 100%; background: var(--gradient); border-radius: inherit; }
  @media (max-width: 1200px) {
    .two { grid-template-columns: 1fr; }
    .art-grid { grid-template-columns: 0.6fr 1.4fr; }
  }
</style>
