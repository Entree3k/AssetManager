<script lang="ts">
  import { onMount } from "svelte";
  import { fade } from "svelte/transition";
  import EasterEggs from "./components/EasterEggs.svelte";
  import FolderBrowser from "./components/FolderBrowser.svelte";
  import SearchPalette from "./components/SearchPalette.svelte";
  import Sidebar from "./components/Sidebar.svelte";
  import TitleBar from "./components/TitleBar.svelte";
  import Toasts from "./components/Toasts.svelte";
  import { inTauri } from "./lib/engine";
  import { app } from "./lib/state.svelte";
  import { applyTheme } from "./lib/theme";
  import Activity from "./pages/Activity.svelte";
  import Home from "./pages/Home.svelte";
  import Item from "./pages/Item.svelte";
  import Library from "./pages/Library.svelte";
  import Onboarding from "./pages/Onboarding.svelte";
  import Picks from "./pages/Picks.svelte";
  import Settings from "./pages/Settings.svelte";

  applyTheme("mocha", "plex");
  onMount(async () => {
    await app.init();
    if (!inTauri && location.hash) {
      // Browser preview only (mock engine): #page=library&kind=tv&flavor=latte&server=jellyfin
      const q = new URLSearchParams(location.hash.slice(1));
      if (q.get("flavor") || q.get("server")) {
        await app.saveConfig({ ui_settings: { flavor: q.get("flavor") ?? app.info!.flavor }, active_server: q.get("server") ?? app.server } as any);
      }
      const page = q.get("page");
      if (page) app.go({ name: page, kind: q.get("kind") ?? "movies", id: q.get("id") ?? "1000", section: q.get("section") ?? undefined } as any);
    }
  });

  // A route key that remounts pages when their identity changes.
  const routeKey = $derived(JSON.stringify({ ...app.route, job: undefined, section: undefined, filter: undefined }));
  const needsSetup = $derived(app.info !== null && !app.info.configured);

  function key(e: KeyboardEvent) {
    const mod = e.ctrlKey || e.metaKey;
    if (mod && e.key.toLowerCase() === "k") { e.preventDefault(); app.searchOpen = !app.searchOpen; return; }
    if (mod && e.key === ",") { e.preventDefault(); app.go({ name: "settings" }); return; }
    if (mod && /^[1-5]$/.test(e.key)) {
      e.preventDefault();
      const routes = [
        { name: "home" }, { name: "library", kind: "movies" }, { name: "library", kind: "tv" },
        { name: "picks" }, { name: "activity" },
      ] as const;
      app.go(routes[Number(e.key) - 1] as any);
      return;
    }
    if (e.altKey && e.key === "ArrowLeft") app.back();
    if (e.key === "Escape" && app.route.name === "item" && !document.querySelector("[role=dialog]")) app.back();
  }
</script>

<svelte:window onkeydown={key} onmouseup={(e) => { if (e.button === 3) app.back(); }} />

<div class="shell">
  {#if app.booting}
    <TitleBar />
    <div class="boot" out:fade={{ duration: 200 }}>
      <div class="boot-logo"><span></span><span></span><span></span></div>
      <p class="muted">Starting Asset Manager…</p>
    </div>
  {:else if app.bootError && !app.info}
    <TitleBar />
    <div class="boot">
      <h2>The engine didn't start</h2>
      <p class="muted small mono err">{app.bootError}</p>
      <button class="btn primary" onclick={() => app.restart()}>Try again</button>
    </div>
  {:else if needsSetup}
    <TitleBar />
    <Onboarding />
  {:else}
    <TitleBar />
    <div class="body">
      <Sidebar />
      <main>
        {#if app.engineDown}
          <div class="banner">
            <span>The background engine stopped. Downloads and scans are paused.</span>
            <button class="btn sm primary" onclick={() => app.restart()}>Restart engine</button>
          </div>
        {/if}
        {#key routeKey}
          <div class="view" in:fade={{ duration: 180, delay: 40 }}>
            {#if app.route.name === "home"}
              <Home />
            {:else if app.route.name === "library"}
              <Library kind={app.route.kind} />
            {:else if app.route.name === "item"}
              <Item id={app.route.id} />
            {:else if app.route.name === "picks"}
              <Picks />
            {:else if app.route.name === "activity"}
              <Activity />
            {:else if app.route.name === "settings"}
              <Settings />
            {/if}
          </div>
        {/key}
      </main>
    </div>
  {/if}
  {#if app.searchOpen}<SearchPalette />{/if}
  {#if app.folderPicker}<FolderBrowser />{/if}
  <Toasts />
  <EasterEggs />
</div>

<style>
  .shell { height: 100%; display: flex; flex-direction: column; }
  .body { flex: 1; display: flex; min-height: 0; }
  main { flex: 1; min-width: 0; position: relative; display: flex; flex-direction: column; }
  .view { flex: 1; min-height: 0; }
  .banner {
    display: flex; align-items: center; gap: 14px; justify-content: space-between; padding: 10px 18px;
    background: color-mix(in srgb, var(--danger) 14%, var(--bg)); border-bottom: 1px solid color-mix(in srgb, var(--danger) 35%, transparent);
    font-weight: 550;
  }
  .boot { flex: 1; display: grid; place-content: center; justify-items: center; gap: 16px; text-align: center; }
  .err { max-width: 640px; white-space: pre-wrap; }
  .boot-logo { position: relative; width: 64px; height: 64px; }
  .boot-logo span { position: absolute; left: 18px; top: 6px; width: 30px; height: 46px; border-radius: 7px; }
  .boot-logo span:nth-child(1) { background: var(--ctp-mauve); animation: fan-l 1.4s var(--ease) infinite alternate; opacity: 0.85; }
  .boot-logo span:nth-child(2) { background: var(--ctp-sapphire); animation: fan-r 1.4s var(--ease) infinite alternate; opacity: 0.85; }
  .boot-logo span:nth-child(3) { background: var(--gradient); box-shadow: var(--shadow-md); }
  @keyframes fan-l { from { transform: rotate(0); } to { transform: rotate(-18deg) translateX(-12px); } }
  @keyframes fan-r { from { transform: rotate(0); } to { transform: rotate(18deg) translateX(12px); } }
</style>
