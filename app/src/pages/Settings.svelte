<script lang="ts">
  import {
    AudioLines, Check, CircleCheckBig, CircleX, Clapperboard, Database, Eye, EyeOff, FolderOpen, FolderSearch,
    HardDrive, Image, Info, LoaderCircle, LogIn, LogOut, Palette, Plus, Server, Trash, X,
  } from "@lucide/svelte";
  import { fly } from "svelte/transition";
  import KeywordInput from "../components/KeywordInput.svelte";
  import Segmented from "../components/Segmented.svelte";
  import Toggle from "../components/Toggle.svelte";
  import { call, inWeb, onShellEvent, openPath, pickFile, pickFolder, shell } from "../lib/engine";
  import { bytes } from "../lib/format";
  import { app } from "../lib/state.svelte";
  import { FLAVORS, accentFor, palette } from "../lib/theme";
  import type { Config, Flavor, Library, Server as ServerName } from "../lib/types";

  const SECTIONS = [
    { id: "server", label: "Server", icon: Server },
    { id: "folders", label: "Folder mapping", icon: FolderSearch },
    { id: "appearance", label: "Appearance", icon: Palette },
    { id: "artwork", label: "Artwork", icon: Image },
    { id: "themes", label: "Themes", icon: AudioLines },
    { id: "trailers", label: "Trailers", icon: Clapperboard },
    { id: "youtube", label: "YouTube & ffmpeg", icon: HardDrive },
    { id: "library", label: "Library & storage", icon: Database },
    { id: "about", label: "About", icon: Info },
  ] as const;

  let section = $state<string>(app.route.name === "settings" ? app.route.section ?? "server" : "server");
  let draft = $state<Config>(structuredClone($state.snapshot(app.config!)));
  let saving = $state(false);
  const dirty = $derived(JSON.stringify(draft) !== JSON.stringify(app.config));

  // ------------------------------------------------------------- server
  let showToken = $state(false);
  let testing = $state(false);
  let test = $state<{ ok: boolean; message: string; libraries: Library[] } | null>(null);
  const server = $derived(draft.active_server);
  const tokenKey = $derived(server === "jellyfin" ? "jellyfin_api_key" : "plex_token");
  const urlKey = $derived(server === "jellyfin" ? "jellyfin_url" : "plex_url");

  async function runTest() {
    testing = true;
    test = null;
    try {
      const res = await call<{ libraries: Library[]; ms: number }>("config.test", { config: $state.snapshot(draft) });
      test = { ok: true, message: `Connected in ${res.ms} ms · ${res.libraries.length} libraries`, libraries: res.libraries };
    } catch (e) {
      test = { ok: false, message: String(e), libraries: [] };
    } finally {
      testing = false;
    }
  }

  const libsOf = (type: string) => test?.libraries.filter((l) => l.lib_type === type) ?? [];

  // ------------------------------------------------------------ folders
  type Row = { local: string; remote: string; ok: boolean | null };
  let rows = $state<Row[]>([]);
  let rowsFor = "";
  $effect(() => {
    if (rowsFor === server) return;
    rowsFor = server;
    rows = Object.entries(draft.mapped_folders[server] ?? {}).map(([local, remote]) => ({ local, remote, ok: null }));
    rows.forEach(check);
  });

  function syncRows() {
    draft.mapped_folders[server] = Object.fromEntries(
      rows.filter((r) => r.local.trim() && r.remote.trim()).map((r) => [r.local.trim(), r.remote.trim()]));
  }

  async function check(row: Row) {
    if (!row.local.trim()) { row.ok = null; return; }
    const res = await call<{ is_dir: boolean }>("fs.check", { path: row.local.trim() });
    row.ok = res.is_dir;
  }

  async function browse(row: Row) {
    const folder = await pickFolder("Choose the folder on this computer", row.local);
    if (folder) { row.local = folder; syncRows(); check(row); }
  }

  // ------------------------------------------------------------- tmdb
  const TMDB_LANGUAGES = [
    ["en", "English"], ["es", "Spanish"], ["fr", "French"], ["de", "German"], ["it", "Italian"],
    ["pt", "Portuguese"], ["nl", "Dutch"], ["sv", "Swedish"], ["da", "Danish"], ["no", "Norwegian"],
    ["fi", "Finnish"], ["pl", "Polish"], ["cs", "Czech"], ["hu", "Hungarian"], ["ru", "Russian"],
    ["uk", "Ukrainian"], ["tr", "Turkish"], ["el", "Greek"], ["he", "Hebrew"], ["ar", "Arabic"],
    ["hi", "Hindi"], ["th", "Thai"], ["vi", "Vietnamese"], ["id", "Indonesian"], ["ja", "Japanese"],
    ["ko", "Korean"], ["zh", "Chinese"],
  ] as const;
  let showTmdbKey = $state(false);
  let tmdbTesting = $state(false);
  let tmdbTest = $state<{ ok: boolean; message: string } | null>(null);

  async function testTmdb() {
    tmdbTesting = true;
    tmdbTest = null;
    try {
      await call("tmdb.test", { config: { tmdb_api_key: draft.tmdb_api_key } });
      tmdbTest = { ok: true, message: "TMDB accepted the key" };
    } catch (e) {
      tmdbTest = { ok: false, message: String(e) };
    } finally {
      tmdbTesting = false;
    }
  }

  // ---------------------------------------------------------- appearance
  async function setFlavor(f: Flavor) {
    draft.ui_settings.flavor = f;
    await app.saveConfig({ ui_settings: { flavor: f } } as Partial<Config>);
  }

  function swatch(f: Flavor) {
    const c = palette(f).colors;
    const a = accentFor(f, app.server);
    return { base: c.base.hex, mantle: c.mantle.hex, crust: c.crust.hex, surface: c.surface0.hex, surface2: c.surface1.hex,
      text: c.text.hex, sub: c.overlay1.hex, accent: a.accent, accent2: a.accent2, onAccent: a.onAccent,
      p1: c.mauve.hex, p2: c.sapphire.hex, p3: c.peach.hex, p4: c.green.hex };
  }

  // ------------------------------------------------------------ youtube
  const AUTH_METHODS = [
    ["account", "Sign in to YouTube", "Recommended. Sign in once in a private window; the app keeps the session."],
    ["cookies", "A cookies.txt file", "Exported from a private/incognito window that you then close."],
    ["browser", "My browser's cookies", "Firefox works best. Chrome, Edge and Brave lock theirs on Windows."],
    ["none", "None", "Anonymous. Works for most videos until YouTube asks to confirm you're not a bot."],
  ] as const;
  let account = $state<{ signed_in: boolean; saved_at: number | null } | null>(null);
  let signingIn = $state(false);
  let ytTesting = $state(false);
  let ytTest = $state<{ ok: boolean; message: string } | null>(null);

  async function loadAccount() {
    account = await call("youtube.account");
  }

  $effect(() => {
    if (section !== "youtube") return;
    loadAccount();
    let stop: (() => void) | undefined;
    let live = true;
    onShellEvent<{ signed_in: boolean; error?: string; cancelled?: boolean }>("youtube-account", (res) => {
      signingIn = false;
      ytTest = null;
      if (res.signed_in) {
        draft.youtube_settings.auth_method = "account";
        app.toast("Signed in to YouTube", "ok");
      } else if (res.error) {
        app.toast(res.error, "error");
      }
      loadAccount();
    }).then((fn) => (live ? (stop = fn) : fn()));
    return () => { live = false; stop?.(); };
  });

  async function signIn() {
    signingIn = true;
    try {
      await shell("youtube_sign_in");
    } catch (e) {
      signingIn = false;
      app.toast(String(e), "error");
    }
  }

  async function signOut() {
    account = await call("youtube.sign_out");
    ytTest = null;
    app.toast("Signed out of YouTube", "ok");
  }

  async function testYouTube() {
    ytTesting = true;
    ytTest = null;
    try {
      ytTest = await call("youtube.test", { config: $state.snapshot(draft) });
    } catch (e) {
      ytTest = { ok: false, message: String(e) };
    } finally {
      ytTesting = false;
    }
  }

  // --------------------------------------------------------- storage
  let cacheSize = $state<number | null>(null);
  $effect(() => {
    if (section === "library") shell<number>("image_cache_size").then((n) => (cacheSize = n));
  });

  async function clearCache() {
    await shell("image_cache_clear");
    cacheSize = 0;
    app.toast("Image cache cleared", "ok");
  }

  // ------------------------------------------------------------- save
  async function save() {
    syncRows();
    saving = true;
    try {
      await app.saveConfig($state.snapshot(draft) as Config);
      draft = structuredClone($state.snapshot(app.config!));
      app.toast("Settings saved", "ok");
    } catch (e) {
      app.toast(String(e), "error");
    } finally {
      saving = false;
    }
  }

  function discard() {
    draft = structuredClone($state.snapshot(app.config!));
    rowsFor = "";
  }
</script>

<div class="settings">
  <nav class="sections">
    <h1>Settings</h1>
    {#each SECTIONS as s}
      <button class="sec" class:active={section === s.id} onclick={() => (section = s.id)}>
        <s.icon size={17} /> {s.label}
      </button>
    {/each}
  </nav>

  <div class="content">
    <div class="inner">
      {#if section === "server"}
        <header><h2>Media server</h2><p class="muted">Asset Manager reads your library from here and saves assets beside your media files.</p></header>
        <div class="card group">
          <div class="server-pick">
            {#each [["plex", "Plex"], ["jellyfin", "Jellyfin"]] as [id, name]}
              <button class="srv {id}" class:active={server === id} onclick={() => { draft.active_server = id as ServerName; test = null; }}>
                <span class="srv-dot"></span>
                <span class="col tight"><strong>{name}</strong><span class="faint small">{id === "plex" ? "Plex Media Server" : "Jellyfin server"}</span></span>
                {#if server === id}<Check size={18} />{/if}
              </button>
            {/each}
          </div>
          <label class="field"><span>Server address</span>
            <input class="input" bind:value={draft[urlKey]} placeholder={server === "plex" ? "http://192.168.1.10:32400" : "http://192.168.1.10:8096"} spellcheck="false" />
          </label>
          <label class="field"><span>{server === "plex" ? "Plex token" : "API key"}</span>
            <div class="with-btn">
              <input class="input mono" type={showToken ? "text" : "password"} bind:value={draft[tokenKey]} spellcheck="false" autocomplete="off" />
              <button class="btn icon" onclick={() => (showToken = !showToken)} aria-label="Show">{#if showToken}<EyeOff size={16} />{:else}<Eye size={16} />{/if}</button>
            </div>
            <span class="faint small hint">
              {#if server === "plex"}Find it by opening any item's “Get Info → View XML” in Plex Web; it's the <span class="mono">X-Plex-Token</span> in the address.{:else}Create one in Jellyfin: Dashboard → API Keys.{/if}
              {#if app.info?.keychain} Stored in your system keychain, not in a file.{/if}
            </span>
          </label>
          <div class="row">
            <button class="btn" onclick={runTest} disabled={testing}>
              {#if testing}<LoaderCircle size={15} class="spin" />{:else}<Server size={15} />{/if} Test connection
            </button>
            {#if test}
              <span class="test {test.ok ? 'ok' : 'bad'}" in:fly={{ x: -6, duration: 200 }}>
                {#if test.ok}<CircleCheckBig size={16} />{:else}<CircleX size={16} />{/if} {test.message}
              </span>
            {/if}
          </div>
        </div>

        <div class="card group">
          <h3>Libraries</h3>
          <p class="muted small">Which libraries to manage. {test?.ok ? "Pick from what your server reported." : "Test the connection to choose from a list."}</p>
          <div class="libs">
            {#each [["movies", "Movies", "movie"], ["tv", "TV shows", "show"], ["music", "Music", "music"]] as [key, label, type]}
              <label class="field"><span>{label}</span>
                {#if libsOf(type).length}
                  <select class="input" bind:value={draft.library_names[server][key as "movies"]}>
                    <option value="">— none —</option>
                    {#each libsOf(type) as lib}<option value={lib.name}>{lib.name}{lib.item_count ? ` (${lib.item_count.toLocaleString()})` : ""}</option>{/each}
                  </select>
                {:else}
                  <input class="input" bind:value={draft.library_names[server][key as "movies"]} placeholder="Library name" />
                {/if}
              </label>
            {/each}
          </div>
        </div>
      {:else if section === "folders"}
        <header><h2>Folder mapping</h2><p class="muted">If {server === "plex" ? "Plex" : "Jellyfin"} runs in Docker or on another machine, it sees your media at different paths than this computer does. Map each one so assets land in the right folder.</p></header>
        <div class="card group">
          <div class="map-head small faint"><span>On this computer</span><span></span><span>As the server sees it</span><span></span></div>
          {#each rows as row, i}
            <div class="map-row">
              <div class="with-btn">
                <input class="input mono" bind:value={row.local} oninput={syncRows} onblur={() => check(row)} placeholder={"\\\\NAS\\Media\\Movies"} spellcheck="false" />
                <button class="btn icon" onclick={() => browse(row)} aria-label="Browse"><FolderOpen size={16} /></button>
              </div>
              <span class="arrow">⇄</span>
              <input class="input mono" bind:value={row.remote} oninput={syncRows} placeholder="/data/movies" spellcheck="false" />
              <span class="state">
                {#if row.ok === true}<span title="Folder found"><CircleCheckBig size={18} class="ok" /></span>
                {:else if row.ok === false}<span title="Folder not found on this computer"><CircleX size={18} class="bad" /></span>{/if}
                <button class="btn icon ghost sm" onclick={() => { rows.splice(i, 1); syncRows(); }} aria-label="Remove"><Trash size={15} /></button>
              </span>
            </div>
          {:else}
            <p class="muted small">No mappings — paths are used exactly as the server reports them.</p>
          {/each}
          <div><button class="btn sm" onclick={() => rows.push({ local: "", remote: "", ok: null })}><Plus size={15} /> Add mapping</button></div>
        </div>
        <p class="faint small">Example: the server says <span class="mono">/data/movies/Heat (1995)</span> and this PC reaches it as <span class="mono">\\TOWER\Media\movies\Heat (1995)</span> → map <span class="mono">\\TOWER\Media\movies</span> ⇄ <span class="mono">/data/movies</span>.</p>
      {:else if section === "appearance"}
        <header><h2>Appearance</h2><p class="muted">Catppuccin and Rosé Pine themes. The accent follows your server: <strong>Gold</strong> for Plex, <strong>Purple</strong> for Jellyfin.</p></header>
        {#each ["Catppuccin", "Rosé Pine"] as family}
        {@const group = FLAVORS.filter((f) => f.family === family)}
        <h3 class="family">{family}</h3>
        <div class="flavors" class:three={group.length === 3}>
          {#each group as f}
            {@const c = swatch(f.id)}
            <button class="flavor" class:active={draft.ui_settings.flavor === f.id} onclick={() => setFlavor(f.id)}>
              <div class="mini" style:background={c.base}>
                <div class="mini-side" style:background={c.mantle}>
                  <span style:background={c.accent} class="mini-nav"></span>
                  <span style:background={c.surface} class="mini-nav"></span>
                  <span style:background={c.surface} class="mini-nav"></span>
                </div>
                <div class="mini-main">
                  <div class="mini-hero" style:background="linear-gradient(120deg, {c.surface2}, {c.base})">
                    <span class="mini-title" style:background={c.text}></span>
                    <span class="mini-btn" style:background={c.accent}></span>
                  </div>
                  <div class="mini-row">
                    {#each [c.p1, c.p2, c.p3, c.p4] as p}<span class="mini-poster" style:background="linear-gradient(160deg, {p}, {c.surface})"></span>{/each}
                  </div>
                </div>
              </div>
              <div class="flavor-meta">
                <span class="col tight"><strong>{f.name}</strong><span class="faint small">{f.note}</span></span>
                <span class="dots"><span style:background={c.accent}></span><span style:background={c.accent2}></span></span>
                {#if draft.ui_settings.flavor === f.id}<span class="chosen"><Check size={14} strokeWidth={3} /></span>{/if}
              </div>
            </button>
          {/each}
        </div>
        {/each}
      {:else if section === "artwork"}
        <header><h2>Artwork</h2><p class="muted">Posters, backgrounds, logos and season posters come straight from the artwork already chosen on your server. Add a TMDB key below to choose alternatives title by title.</p></header>
        <div class="card group">
          <div class="line"><div class="col tight"><strong>Image format</strong><span class="faint small">Clear logos are always PNG to keep transparency.</span></div>
            <Segmented bind:value={draft.poster_settings.output_format} options={[{ value: "jpg", label: "JPG" }, { value: "png", label: "PNG" }]} size="sm" />
          </div>
          <hr class="divider" />
          <Toggle bind:checked={draft.poster_settings.download_logos} label="Download clear logos" hint="Transparent title logos used by some Plex/Jellyfin themes and clients." />
          <Toggle bind:checked={draft.poster_settings.overwrite} label="Replace existing images in sweeps" hint="Off: only fill in what's missing. Replacing a single title is always available on its page." />
        </div>
        <div class="card group">
          <h3>The Movie Database (TMDB)</h3>
          <p class="muted small">With a key, click the poster, background, clear logo or a season poster on a movie or show's page to pick from every image on TMDB.</p>
          <label class="field"><span>API key or read access token</span>
            <div class="with-btn">
              <input class="input mono" type={showTmdbKey ? "text" : "password"} bind:value={draft.tmdb_api_key} oninput={() => (tmdbTest = null)} placeholder="Not set" spellcheck="false" autocomplete="off" />
              <button class="btn icon" onclick={() => (showTmdbKey = !showTmdbKey)} aria-label="Show">{#if showTmdbKey}<EyeOff size={16} />{:else}<Eye size={16} />{/if}</button>
            </div>
            <span class="faint small hint">Free from themoviedb.org → Settings → API. Either the API key or the API Read Access Token works. {#if app.info?.keychain}Stored in your system keychain, not in a file.{/if}</span>
          </label>
          <label class="field"><span>Preferred language</span>
            <select class="input" bind:value={draft.tmdb_language}>
              {#each TMDB_LANGUAGES as [code, name]}<option value={code}>{name}</option>{/each}
            </select>
            <span class="faint small hint">Posters and logos in this language are listed first, then ones without text. Backgrounds list text-free images first.</span>
          </label>
          <div class="row">
            <button class="btn" onclick={testTmdb} disabled={tmdbTesting || !draft.tmdb_api_key}>
              {#if tmdbTesting}<LoaderCircle size={15} class="spin" />{:else}<Image size={15} />{/if} Test key
            </button>
            {#if tmdbTest}
              <span class="test {tmdbTest.ok ? 'ok' : 'bad'}" in:fly={{ x: -6, duration: 200 }}>
                {#if tmdbTest.ok}<CircleCheckBig size={16} />{:else}<CircleX size={16} />{/if} {tmdbTest.message}
              </span>
            {/if}
          </div>
        </div>
      {:else if section === "themes"}
        <header><h2>Theme music</h2><p class="muted">{app.server === "plex" ? "Plex's own theme first, then" : "The"} AssetManagerDB community list, then YouTube.</p></header>
        <div class="card group">
          <Toggle bind:checked={draft.theme_settings.fallback_enabled} label="Search YouTube when no direct source exists" />
          <div class="modes" class:off={!draft.theme_settings.fallback_enabled}>
            {#each [["ask", "Ask me", "Sweeps collect choices into Your picks."], ["auto", "Automatic", "Use a soundtrack playlist's first track, else the top result."], ["soundtrack", "Soundtracks only", "Take the first result labelled soundtrack, OST, score or theme."]] as [id, label, hint]}
              <button class="mode" class:active={draft.theme_settings.fallback_mode === id} onclick={() => (draft.theme_settings.fallback_mode = id as "ask")}>
                <strong>{label}</strong><span class="faint small">{hint}</span>
              </button>
            {/each}
          </div>
          <hr class="divider" />
          <Toggle bind:checked={draft.theme_settings.overwrite} label="Replace existing themes in sweeps" />
          <label class="field"><span>Skip results containing</span><KeywordInput bind:value={draft.theme_settings.ignore_keywords} /></label>
          <label class="field"><span>Longest allowed: {draft.theme_settings.max_duration_minutes ? `${draft.theme_settings.max_duration_minutes} min` : "no limit"}</span>
            <input type="range" min="0" max="20" bind:value={draft.theme_settings.max_duration_minutes} />
          </label>
        </div>
      {:else if section === "trailers"}
        <header><h2>Trailers</h2><p class="muted">AssetManagerDB community list first, then a YouTube search for “Title Year official trailer”. Downloads are capped at 1080p.</p></header>
        <div class="card group">
          <div class="modes two">
            {#each [["ask", "Ask me", "Sweeps collect choices into Your picks."], ["auto", "Automatic", "Use the top search result."]] as [id, label, hint]}
              <button class="mode" class:active={draft.trailer_settings.mode === id} onclick={() => (draft.trailer_settings.mode = id as "ask")}>
                <strong>{label}</strong><span class="faint small">{hint}</span>
              </button>
            {/each}
          </div>
          <hr class="divider" />
          <Toggle bind:checked={draft.trailer_settings.overwrite} label="Replace existing trailers in sweeps" />
          <label class="field"><span>Skip results containing</span><KeywordInput bind:value={draft.trailer_settings.ignore_keywords} /></label>
          <label class="field"><span>Longest allowed: {draft.trailer_settings.max_duration_minutes ? `${draft.trailer_settings.max_duration_minutes} min` : "no limit"}</span>
            <input type="range" min="0" max="15" bind:value={draft.trailer_settings.max_duration_minutes} />
          </label>
        </div>
      {:else if section === "youtube"}
        <header><h2>YouTube & ffmpeg</h2><p class="muted">YouTube asks many anonymous downloads to confirm they're not a bot, and age-gates others. Signing in fixes most failures; if a signed-in download fails, it's retried once anonymously.</p></header>
        <div class="card group">
          <h3>Sign-in</h3>
          <div class="modes two">
            {#each AUTH_METHODS.filter(([id]) => !inWeb || id === "cookies" || id === "none") as [id, label, hint]}
              <button class="mode" class:active={draft.youtube_settings.auth_method === id} onclick={() => { draft.youtube_settings.auth_method = id; ytTest = null; }}>
                <strong>{label}</strong><span class="faint small">{hint}</span>
              </button>
            {/each}
          </div>
          {#if draft.youtube_settings.auth_method === "account"}
            <hr class="divider" />
            <div class="line">
              <div class="col tight">
                {#if account?.signed_in}
                  <strong>Signed in</strong>
                  <span class="faint small">Session saved {account.saved_at ? new Date(account.saved_at * 1000).toLocaleString() : ""}. If YouTube ends it, sign in again.</span>
                {:else}
                  <strong>Not signed in</strong>
                  <span class="faint small">A private window opens Google's sign-in page and closes by itself once you reach YouTube. Your password goes only to Google.</span>
                {/if}
              </div>
              {#if account?.signed_in}<span class="badge ok"><Check size={12} strokeWidth={3} /> Signed in</span>{/if}
            </div>
            <div class="row">
              <button class="btn {account?.signed_in ? '' : 'primary'}" onclick={signIn} disabled={signingIn}>
                {#if signingIn}<LoaderCircle size={15} class="spin" />{:else}<LogIn size={15} />{/if}
                {account?.signed_in ? "Sign in again" : "Sign in to YouTube"}
              </button>
              {#if account?.signed_in}<button class="btn ghost" onclick={signOut}><LogOut size={15} /> Sign out</button>{/if}
              {#if signingIn}<span class="faint small">Finish signing in in the new window…</span>{/if}
            </div>
          {:else if draft.youtube_settings.auth_method === "browser"}
            <label class="field"><span>Browser</span>
              <select class="input" bind:value={draft.youtube_settings.browser_for_cookies}>
                {#each ["firefox", "chrome", "edge", "brave", "opera", "vivaldi", "safari"] as b}<option value={b}>{b[0].toUpperCase() + b.slice(1)}</option>{/each}
              </select>
            </label>
            {#if ["chrome", "edge", "brave", "opera", "vivaldi"].includes(draft.youtube_settings.browser_for_cookies)}
              <p class="faint small">On Windows, Chromium browsers encrypt their cookies so other apps can't read them, and lock them while open. If this fails, use “Sign in to YouTube” instead.</p>
            {/if}
          {:else if draft.youtube_settings.auth_method === "cookies"}
            <label class="field"><span>cookies.txt</span>
              <div class="with-btn">
                <input class="input mono" bind:value={draft.youtube_settings.cookie_file} spellcheck="false" />
                <button class="btn icon" onclick={async () => { const f = await pickFile("Choose cookies.txt"); if (f) draft.youtube_settings.cookie_file = f; }} aria-label="Browse"><FolderOpen size={16} /></button>
              </div>
              <span class="faint small hint">Export it from a private/incognito window: sign in to YouTube there, export, then close the window right away. Cookies exported from a normal window stop working as soon as the browser rotates them (“The page needs to be reloaded”).</span>
            </label>
          {/if}
          <div class="row">
            <button class="btn" onclick={testYouTube} disabled={ytTesting}>
              {#if ytTesting}<LoaderCircle size={15} class="spin" />{:else}<HardDrive size={15} />{/if} Test YouTube
            </button>
            {#if ytTest}
              <span class="test {ytTest.ok ? 'ok' : 'bad'}" in:fly={{ x: -6, duration: 200 }}>
                {#if ytTest.ok}<CircleCheckBig size={16} />{:else}<CircleX size={16} />{/if} {ytTest.message}
              </span>
            {/if}
          </div>
        </div>
        <div class="card group">
          <div class="line">
            <div class="col tight"><strong>JavaScript runtime</strong><span class="faint small">yt-dlp needs one to solve YouTube's player challenges — signed-in downloads fail without it.</span></div>
            {#if app.info?.js_runtime}<span class="badge ok"><Check size={12} strokeWidth={3} /> {app.info.js_runtime}</span>{:else}<span class="badge danger">Not found</span>{/if}
          </div>
          {#if !app.info?.js_runtime}<p class="faint small">Install Deno (deno.com) or Node.js, or point to one below.</p>{/if}
          <label class="field"><span>Custom location (optional)</span>
            <div class="with-btn">
              <input class="input mono" bind:value={draft.youtube_settings.js_runtime_path} placeholder="Leave empty to use Deno or Node.js automatically" spellcheck="false" />
              <button class="btn icon" onclick={async () => { const f = await pickFile("Choose deno or node"); if (f) draft.youtube_settings.js_runtime_path = f; }} aria-label="Browse"><FolderOpen size={16} /></button>
            </div>
          </label>
        </div>
        <div class="card group">
          <div class="line">
            <div class="col tight"><strong>ffmpeg</strong><span class="faint small">Needed to convert themes to MP3 and merge trailers.</span></div>
            {#if app.info?.ffmpeg}<span class="badge ok"><Check size={12} strokeWidth={3} /> Found</span>{:else}<span class="badge danger">Not found</span>{/if}
          </div>
          {#if app.info?.ffmpeg}<p class="mono faint small path">{app.info.ffmpeg}</p>{/if}
          <label class="field"><span>Custom location (optional)</span>
            <div class="with-btn">
              <input class="input mono" bind:value={draft.youtube_settings.ffmpeg_location} placeholder="Leave empty to use ffmpeg from PATH" spellcheck="false" />
              <button class="btn icon" onclick={async () => { const f = await pickFile("Choose ffmpeg"); if (f) draft.youtube_settings.ffmpeg_location = f; }} aria-label="Browse"><FolderOpen size={16} /></button>
            </div>
          </label>
          <p class="faint small">yt-dlp {app.info?.ytdlp || "not installed"} — YouTube changes often; keep it up to date.</p>
        </div>
      {:else if section === "library"}
        <header><h2>Library & storage</h2><p class="muted">What Asset Manager remembers between runs.</p></header>
        <div class="card group">
          <Toggle bind:checked={draft.index_settings.enabled} label="Track saved assets" hint="Lets sweeps skip titles that are already complete, and powers coverage and filters." />
          <Toggle bind:checked={draft.index_settings.store_file_paths} label="Remember file locations" hint="If a recorded file is deleted, it's downloaded again on the next sweep." />
          <hr class="divider" />
          <Toggle bind:checked={draft.record_settings.enabled} label="Record YouTube links you choose" hint="Saved as CSV in the AssetManagerDB format, ready to contribute back." />
          <label class="field"><span>CSV folder</span>
            <div class="with-btn">
              <input class="input mono" bind:value={draft.record_settings.csv_dir} placeholder="Default: records in the data folder" spellcheck="false" />
              <button class="btn icon" onclick={async () => { const f = await pickFolder("Choose the CSV folder", draft.record_settings.csv_dir); if (f) draft.record_settings.csv_dir = f; }} aria-label="Browse"><FolderOpen size={16} /></button>
            </div>
          </label>
        </div>
        <div class="card group">
          <h3>Speed</h3>
          <label class="field"><span>Parallel artwork downloads & folder checks: {draft.performance.workers}</span>
            <input type="range" min="1" max="16" bind:value={draft.performance.workers} />
          </label>
          <label class="field"><span>Parallel YouTube searches & downloads: {draft.performance.youtube_workers}</span>
            <input type="range" min="1" max="4" bind:value={draft.performance.youtube_workers} />
          </label>
          <p class="faint small">Higher is faster on a fast network share; YouTube may rate-limit above 2.</p>
        </div>
        <div class="card group">
          <div class="line">
            <div class="col tight"><strong>Image cache</strong><span class="faint small">Posters and backgrounds kept on disk so browsing is instant.</span></div>
            <span class="faint">{cacheSize === null ? "…" : bytes(cacheSize)}</span>
            <button class="btn sm" onclick={clearCache}><Trash size={14} /> Clear</button>
          </div>
          <div class="line">
            <div class="col tight"><strong>Data folder</strong><span class="mono faint small">{app.info?.data_dir}</span></div>
            {#if !inWeb}<button class="btn sm" onclick={() => openPath(app.info!.data_dir)}><FolderOpen size={14} /> Open</button>{/if}
          </div>
        </div>
      {:else if section === "about"}
        <header><h2>About</h2></header>
        <div class="card group about">
          <div class="about-logo"><span></span><span></span><span></span></div>
          <div class="col tight">
            <strong>Asset Manager {app.info?.version}</strong>
            <span class="muted small">Posters, themes, trailers and title cards for Plex and Jellyfin.</span>
            <span class="faint small">Engine: Python · Shell: Tauri (Rust) · UI: Svelte · Colors: Catppuccin</span>
          </div>
        </div>
        <div class="card group">
          <div class="line"><span>yt-dlp</span><span class="mono faint">{app.info?.ytdlp || "—"}</span></div>
          <div class="line"><span>ffmpeg</span><span class="mono faint truncate">{app.info?.ffmpeg || "not found"}</span></div>
          <div class="line"><span>JavaScript runtime</span><span class="mono faint">{app.info?.js_runtime || "not found"}</span></div>
          <div class="line"><span>Keychain</span><span class="faint">{app.info?.keychain ? "System keychain in use" : "Not available — tokens stored in config.json"}</span></div>
          <div class="line"><span>Background engine</span><button class="btn sm" onclick={() => app.restart()}>Restart</button></div>
        </div>
      {/if}
    </div>

    {#if dirty}
      <div class="savebar" transition:fly={{ y: 24, duration: 220 }}>
        <span>You have unsaved changes</span>
        <button class="btn ghost sm" onclick={discard}><X size={14} /> Discard</button>
        <button class="btn primary sm" onclick={save} disabled={saving}>
          {#if saving}<LoaderCircle size={14} class="spin" />{/if} Save changes
        </button>
      </div>
    {/if}
  </div>
</div>

<style>
  .settings { height: 100%; display: grid; grid-template-columns: 250px 1fr; min-height: 0; }
  .sections { border-right: 1px solid var(--border); padding: 28px 12px; display: flex; flex-direction: column; gap: 2px; background: color-mix(in srgb, var(--bg-sunken) 50%, transparent); }
  .sections h1 { padding: 0 12px 18px; }
  .sec { display: flex; align-items: center; gap: 11px; height: 38px; padding: 0 12px; border: 0; border-radius: 10px; background: none; color: var(--text-2); font-weight: 550; cursor: pointer; text-align: left; }
  .sec:hover { background: var(--surface-hover); color: var(--text); }
  .sec.active { background: var(--surface); color: var(--text); box-shadow: var(--shadow-sm); }
  .sec.active :global(svg) { color: var(--accent); }
  .content { position: relative; overflow-y: auto; min-width: 0; }
  .inner { max-width: 860px; padding: 30px 40px 120px; display: flex; flex-direction: column; gap: 18px; }
  header p { margin: 6px 0 0; }
  .group { padding: 20px 22px; display: flex; flex-direction: column; gap: 16px; }
  .group h3 + p { margin: -10px 0 0; }
  .tight { gap: 2px; }
  .hint { line-height: 1.5; }
  .with-btn { display: flex; gap: 8px; }
  .with-btn .input { flex: 1; }
  .server-pick { display: grid; grid-template-columns: 1fr 1fr; gap: 12px; }
  .srv { display: flex; align-items: center; gap: 12px; padding: 14px 16px; border-radius: 14px; border: 1.5px solid var(--border); background: var(--bg-sunken); cursor: pointer; text-align: left; transition: all 0.2s var(--ease); }
  .srv:hover { border-color: var(--border-strong); }
  .srv .col { flex: 1; }
  .srv-dot { width: 28px; height: 28px; border-radius: 8px; flex: none; }
  .plex .srv-dot { background: linear-gradient(135deg, var(--ctp-yellow), var(--ctp-peach)); }
  .jellyfin .srv-dot { background: linear-gradient(135deg, var(--ctp-mauve), var(--ctp-sapphire)); }
  .srv.active { border-color: var(--accent); background: var(--accent-soft); }
  .srv.active :global(svg) { color: var(--accent); }
  .test { display: inline-flex; align-items: center; gap: 7px; font-weight: 600; font-size: 13px; }
  .test.ok { color: var(--ok); }
  .test.bad { color: var(--danger); }
  .libs { display: grid; grid-template-columns: repeat(3, 1fr); gap: 14px; }
  .map-head, .map-row { display: grid; grid-template-columns: 1fr 24px 1fr 72px; gap: 10px; align-items: center; }
  .arrow { text-align: center; color: var(--text-3); }
  .state { display: flex; align-items: center; justify-content: flex-end; gap: 4px; }
  .state :global(.ok) { color: var(--ok); }
  .state :global(.bad) { color: var(--danger); }
  .family { margin: 6px 0 -6px; font-size: 13px; font-weight: 700; color: var(--text-3); text-transform: uppercase; letter-spacing: 0.06em; }
  .flavors { display: grid; grid-template-columns: repeat(2, 1fr); gap: 16px; }
  .flavors.three { grid-template-columns: repeat(3, 1fr); }
  .flavor { padding: 0; border-radius: 18px; border: 2px solid var(--border); background: var(--surface); cursor: pointer; overflow: hidden; text-align: left; transition: border-color 0.2s, transform 0.25s var(--ease-out), box-shadow 0.25s; }
  .flavor:hover { transform: translateY(-3px); box-shadow: var(--shadow-md); }
  .flavor.active { border-color: var(--accent); box-shadow: 0 0 0 4px var(--accent-soft); }
  .mini { display: flex; height: 150px; }
  .mini-side { width: 26%; padding: 12px 8px; display: flex; flex-direction: column; gap: 6px; }
  .mini-nav { height: 8px; border-radius: 4px; }
  .mini-main { flex: 1; padding: 10px; display: flex; flex-direction: column; gap: 8px; }
  .mini-hero { flex: 1; border-radius: 8px; padding: 10px; display: flex; flex-direction: column; justify-content: flex-end; gap: 6px; }
  .mini-title { width: 50%; height: 8px; border-radius: 4px; opacity: 0.9; }
  .mini-btn { width: 26%; height: 10px; border-radius: 4px; }
  .mini-row { display: flex; gap: 6px; height: 44px; }
  .mini-poster { flex: 1; border-radius: 5px; }
  .flavor-meta { display: flex; align-items: center; gap: 10px; padding: 12px 14px; border-top: 1px solid var(--border); }
  .flavor-meta .col { flex: 1; }
  .dots { display: flex; }
  .dots span { width: 16px; height: 16px; border-radius: 50%; border: 2px solid var(--ctp-base); }
  .dots span + span { margin-left: -6px; }
  .chosen { width: 22px; height: 22px; border-radius: 50%; display: grid; place-items: center; background: var(--accent); color: var(--on-accent); }
  .line { display: flex; align-items: center; justify-content: space-between; gap: 14px; }
  .line .col { flex: 1; min-width: 0; }
  .modes { display: grid; grid-template-columns: repeat(3, 1fr); gap: 10px; transition: opacity 0.2s; }
  .modes.two { grid-template-columns: repeat(2, 1fr); }
  .modes.off { opacity: 0.45; pointer-events: none; }
  .mode { display: grid; gap: 4px; padding: 13px 14px; border-radius: 12px; border: 1.5px solid var(--border); background: var(--bg-sunken); text-align: left; cursor: pointer; transition: all 0.2s; }
  .mode:hover { border-color: var(--border-strong); }
  .mode.active { border-color: var(--accent); background: var(--accent-soft); }
  input[type="range"] { width: 100%; accent-color: var(--accent); }
  .path { margin: -8px 0 0; word-break: break-all; }
  .about { flex-direction: row; align-items: center; gap: 18px; }
  .about-logo { position: relative; width: 56px; height: 56px; flex: none; }
  .about-logo span { position: absolute; left: 15px; top: 5px; width: 26px; height: 40px; border-radius: 6px; }
  .about-logo span:nth-child(1) { background: var(--ctp-mauve); transform: rotate(-16deg) translateX(-10px); opacity: 0.85; }
  .about-logo span:nth-child(2) { background: var(--ctp-sapphire); transform: rotate(16deg) translateX(10px); opacity: 0.85; }
  .about-logo span:nth-child(3) { background: var(--gradient); }
  .savebar {
    position: sticky; bottom: 20px; margin: 0 auto; width: fit-content; display: flex; align-items: center; gap: 10px;
    padding: 8px 8px 8px 18px; border-radius: 14px; background: color-mix(in srgb, var(--ctp-mantle) 92%, transparent);
    border: 1px solid var(--border-strong); box-shadow: var(--shadow-lg); backdrop-filter: blur(16px); font-weight: 600;
  }
</style>
