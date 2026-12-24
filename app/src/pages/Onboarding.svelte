<script lang="ts">
  import { ArrowLeft, ArrowRight, Check, CircleCheckBig, CircleX, FolderOpen, LoaderCircle, Plus, Trash } from "@lucide/svelte";
  import { fly } from "svelte/transition";
  import { call, inWeb, pickFolder } from "../lib/engine";
  import { app } from "../lib/state.svelte";
  import { applyTheme } from "../lib/theme";
  import type { Config, Library, Server } from "../lib/types";

  let step = $state(0);
  let draft = $state<Config>(structuredClone($state.snapshot(app.config!)));
  let testing = $state(false);
  let error = $state<string | null>(null);
  let libraries = $state<Library[]>([]);
  let rows = $state<{ local: string; remote: string; ok: boolean | null }[]>([]);
  let finishing = $state(false);

  const server = $derived(draft.active_server);
  const urlKey = $derived(server === "jellyfin" ? "jellyfin_url" : "plex_url");
  const tokenKey = $derived(server === "jellyfin" ? "jellyfin_api_key" : "plex_token");
  const STEPS = ["Server", "Connect", "Libraries", "Folders"];

  function chooseServer(s: Server) {
    draft.active_server = s;
    applyTheme(draft.ui_settings.flavor, s);
    step = 1;
  }

  async function connect() {
    testing = true;
    error = null;
    try {
      const res = await call<{ libraries: Library[] }>("config.test", { config: $state.snapshot(draft) });
      libraries = res.libraries;
      const names = draft.library_names[server];
      for (const [key, type] of [["movies", "movie"], ["tv", "show"], ["music", "music"]] as const) {
        const found = libraries.filter((l) => l.lib_type === type);
        if (!found.some((l) => l.name === names[key])) names[key] = found[0]?.name ?? "";
      }
      rows = Object.entries(draft.mapped_folders[server] ?? {}).map(([local, remote]) => ({ local, remote, ok: null }));
      if (!rows.length) rows = [{ local: "", remote: "", ok: null }];
      step = 2;
    } catch (e) {
      error = String(e);
    } finally {
      testing = false;
    }
  }

  async function check(row: (typeof rows)[number]) {
    row.ok = row.local.trim() ? (await call<{ is_dir: boolean }>("fs.check", { path: row.local.trim() })).is_dir : null;
  }

  async function finish() {
    finishing = true;
    draft.mapped_folders[server] = Object.fromEntries(
      rows.filter((r) => r.local.trim() && r.remote.trim()).map((r) => [r.local.trim(), r.remote.trim()]));
    try {
      await app.saveConfig($state.snapshot(draft) as Config);
      app.go({ name: "home" });
      app.start("library.scan", {}, true);
      app.toast("You're all set — loading your library in the background.", "ok");
    } catch (e) {
      error = String(e);
    } finally {
      finishing = false;
    }
  }
</script>

<div class="onboarding">
  <div class="glow"></div>
  <div class="panel">
    <div class="steps">
      {#each STEPS as label, i}
        <div class="step" class:done={i < step} class:current={i === step}>
          <span class="num">{#if i < step}<Check size={12} strokeWidth={3} />{:else}{i + 1}{/if}</span>{label}
        </div>
      {/each}
    </div>

    {#key step}
      <div class="body" in:fly={{ x: 20, duration: 260, delay: 60 }}>
        {#if step === 0}
          <h1>Welcome to Asset Manager</h1>
          <p class="muted lead">Posters, backgrounds, logos, theme music, trailers and title cards — saved right beside your media. Which server do you use?</p>
          <div class="servers">
            <button class="srv plex" onclick={() => chooseServer("plex")}>
              <span class="mark"></span><strong>Plex</strong><span class="faint small">Plex Media Server</span>
            </button>
            <button class="srv jellyfin" onclick={() => chooseServer("jellyfin")}>
              <span class="mark"></span><strong>Jellyfin</strong><span class="faint small">Jellyfin server</span>
            </button>
          </div>
        {:else if step === 1}
          <h1>Connect to {server === "plex" ? "Plex" : "Jellyfin"}</h1>
          <p class="muted lead">Asset Manager only reads from your server; it never changes your library there.</p>
          <label class="field"><span>Server address</span>
            <input class="input" bind:value={draft[urlKey]} spellcheck="false" placeholder={server === "plex" ? "http://192.168.1.10:32400" : "http://192.168.1.10:8096"} />
          </label>
          <label class="field"><span>{server === "plex" ? "Plex token" : "API key"}</span>
            <input class="input mono" type="password" bind:value={draft[tokenKey]} spellcheck="false" autocomplete="off" />
            <span class="faint small">{server === "plex" ? "In Plex Web: any item → ⋯ → Get Info → View XML. Copy the X-Plex-Token value from the address bar." : "In Jellyfin: Dashboard → API Keys → +."}</span>
          </label>
          {#if error}<p class="error small"><CircleX size={15} /> {error}</p>{/if}
          <div class="nav">
            <button class="btn ghost" onclick={() => (step = 0)}><ArrowLeft size={16} /> Back</button>
            <button class="btn primary" onclick={connect} disabled={testing || !draft[urlKey] || !draft[tokenKey]}>
              {#if testing}<LoaderCircle size={16} class="spin" /> Connecting…{:else}Connect <ArrowRight size={16} />{/if}
            </button>
          </div>
        {:else if step === 2}
          <h1>Pick your libraries</h1>
          <p class="muted lead"><CircleCheckBig size={15} class="ok-icon" /> Connected — found {libraries.length} {libraries.length === 1 ? "library" : "libraries"}.</p>
          {#each [["movies", "Movies", "movie"], ["tv", "TV shows", "show"], ["music", "Music (artwork only)", "music"]] as [key, label, type]}
            <label class="field"><span>{label}</span>
              <select class="input" bind:value={draft.library_names[server][key as "movies"]}>
                <option value="">— don't manage —</option>
                {#each libraries.filter((l) => l.lib_type === type) as lib}<option value={lib.name}>{lib.name}</option>{/each}
              </select>
            </label>
          {/each}
          <div class="nav">
            <button class="btn ghost" onclick={() => (step = 1)}><ArrowLeft size={16} /> Back</button>
            <button class="btn primary" onclick={() => (step = 3)}>Continue <ArrowRight size={16} /></button>
          </div>
        {:else}
          <h1>Where are your media folders?</h1>
          <p class="muted lead">If {server === "plex" ? "Plex" : "Jellyfin"} runs on this computer with the same paths, skip this. If it runs in Docker or on a NAS, map how this PC reaches each folder.</p>
          {#each rows as row, i}
            <div class="map">
              <div class="with-btn">
                <input class="input mono" bind:value={row.local} onblur={() => check(row)} placeholder={inWeb ? "/movies" : "\\\\NAS\\Media\\Movies"} spellcheck="false" />
                <button class="btn icon" aria-label="Browse" onclick={async () => { const f = await pickFolder("Folder on this computer"); if (f) { row.local = f; check(row); } }}><FolderOpen size={16} /></button>
              </div>
              <span class="faint">⇄</span>
              <input class="input mono" bind:value={row.remote} placeholder="/data/movies" spellcheck="false" />
              <span class="st">{#if row.ok === true}<CircleCheckBig size={17} class="ok-icon" />{:else if row.ok === false}<CircleX size={17} class="bad-icon" />{/if}</span>
              <button class="btn icon ghost sm" onclick={() => rows.splice(i, 1)} aria-label="Remove"><Trash size={15} /></button>
            </div>
          {/each}
          <button class="btn sm add" onclick={() => rows.push({ local: "", remote: "", ok: null })}><Plus size={15} /> Add another</button>
          {#if error}<p class="error small"><CircleX size={15} /> {error}</p>{/if}
          <div class="nav">
            <button class="btn ghost" onclick={() => (step = 2)}><ArrowLeft size={16} /> Back</button>
            <button class="btn gradient lg" onclick={finish} disabled={finishing}>
              {#if finishing}<LoaderCircle size={16} class="spin" />{/if} Finish setup
            </button>
          </div>
        {/if}
      </div>
    {/key}
  </div>
</div>

<style>
  .onboarding { position: relative; flex: 1; display: grid; place-items: center; padding: 30px; overflow: auto; isolation: isolate; }
  .glow {
    position: absolute; inset: 0; z-index: -1;
    background: radial-gradient(60% 50% at 20% 10%, color-mix(in srgb, var(--accent) 18%, transparent), transparent),
      radial-gradient(50% 50% at 90% 90%, color-mix(in srgb, var(--accent-2) 16%, transparent), transparent);
  }
  .panel { width: min(640px, 100%); padding: 34px 38px; border-radius: 24px; background: color-mix(in srgb, var(--ctp-base) 85%, transparent); border: 1px solid var(--border-strong); box-shadow: var(--shadow-lg); backdrop-filter: blur(20px); }
  .steps { display: flex; gap: 18px; margin-bottom: 30px; }
  .step { display: flex; align-items: center; gap: 8px; font-size: 12.5px; font-weight: 600; color: var(--text-3); }
  .num { width: 22px; height: 22px; border-radius: 50%; display: grid; place-items: center; font-size: 11.5px; background: var(--surface-hover); }
  .step.current { color: var(--text); }
  .step.current .num { background: var(--accent); color: var(--on-accent); }
  .step.done .num { background: var(--accent-soft); color: var(--accent); }
  .body { display: flex; flex-direction: column; gap: 18px; }
  .lead { margin: -8px 0 4px; font-size: 14.5px; line-height: 1.55; display: flex; align-items: center; gap: 6px; flex-wrap: wrap; }
  .servers { display: grid; grid-template-columns: 1fr 1fr; gap: 14px; }
  .srv { display: grid; justify-items: start; gap: 4px; padding: 20px; border-radius: 18px; border: 1.5px solid var(--border); background: var(--surface); cursor: pointer; text-align: left; transition: all 0.25s var(--ease-out); }
  .srv:hover { transform: translateY(-3px); box-shadow: var(--shadow-md); border-color: var(--border-strong); }
  .srv strong { font-size: 17px; margin-top: 8px; }
  .mark { width: 44px; height: 44px; border-radius: 12px; }
  .plex .mark { background: linear-gradient(135deg, var(--ctp-yellow), var(--ctp-peach)); }
  .jellyfin .mark { background: linear-gradient(135deg, var(--ctp-mauve), var(--ctp-sapphire)); }
  .nav { display: flex; justify-content: space-between; margin-top: 8px; }
  .error { color: var(--danger); display: flex; gap: 6px; align-items: center; margin: 0; }
  .map { display: grid; grid-template-columns: 1fr 18px 1fr 22px 30px; gap: 8px; align-items: center; }
  .with-btn { display: flex; gap: 6px; }
  .add { align-self: flex-start; }
  .st { display: grid; }
  :global(.ok-icon) { color: var(--ok); }
  :global(.bad-icon) { color: var(--danger); }
</style>
