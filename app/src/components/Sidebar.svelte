<script lang="ts">
  import { Activity, Film, House, Inbox, Settings, Tv } from "@lucide/svelte";
  import { app, type Route } from "../lib/state.svelte";

  const NAV: { label: string; icon: any; route: Route; match: (r: Route) => boolean }[] = [
    { label: "Home", icon: House, route: { name: "home" }, match: (r) => r.name === "home" },
    { label: "Movies", icon: Film, route: { name: "library", kind: "movies" }, match: (r) => r.name === "library" && r.kind === "movies" },
    { label: "Shows", icon: Tv, route: { name: "library", kind: "tv" }, match: (r) => r.name === "library" && r.kind === "tv" },
    { label: "Your picks", icon: Inbox, route: { name: "picks" }, match: (r) => r.name === "picks" },
    { label: "Activity", icon: Activity, route: { name: "activity" }, match: (r) => r.name === "activity" },
  ];

  const running = $derived(app.activeJobs.length);
  const server = $derived(app.server);
  const status = $derived(
    app.engineDown ? "Engine stopped" :
    !app.info?.configured ? "Not set up" :
    app.info?.connected ? "Connected" :
    app.info?.connection_error ? "Can't connect" : "Connecting…",
  );
</script>

<nav class="sidebar">
  <div class="brand">
    <div class="logo" aria-hidden="true">
      <span class="card c1"></span><span class="card c2"></span><span class="card c3"></span>
    </div>
    <div>
      <div class="name">Asset Manager</div>
      <div class="tag">for {server === "jellyfin" ? "Jellyfin" : "Plex"}</div>
    </div>
  </div>

  <div class="items">
    {#each NAV as entry, i}
      {@const active = entry.match(app.route)}
      <button class="nav" class:active onclick={() => app.go(entry.route)} title="{entry.label} (Ctrl+{i + 1})">
        <entry.icon size={18} strokeWidth={active ? 2.4 : 2} />
        <span>{entry.label}</span>
        {#if entry.label === "Your picks" && app.pending > 0}
          <span class="count accent">{app.pending}</span>
        {:else if entry.label === "Activity" && running > 0}
          <span class="count live">{running}</span>
        {/if}
      </button>
    {/each}
  </div>

  <div class="spacer"></div>

  <button class="server" onclick={() => app.go({ name: "settings", section: "server" })}
    title={app.info?.connection_error ?? undefined}>
    <span class="stripe"></span>
    <span class="dot" class:on={app.info?.connected}
      class:off={app.engineDown || !app.info?.configured || !!app.info?.connection_error}></span>
    <span class="col">
      <span class="server-name">{server === "jellyfin" ? "Jellyfin" : "Plex"}</span>
      <span class="server-state">{status}</span>
    </span>
  </button>

  <button class="nav" class:active={app.route.name === "settings"} onclick={() => app.go({ name: "settings" })} title="Settings (Ctrl+,)">
    <Settings size={18} />
    <span>Settings</span>
  </button>
</nav>

<style>
  .sidebar {
    width: var(--sidebar); flex: none; display: flex; flex-direction: column; gap: 6px; padding: 18px 12px 14px;
    background: var(--bg-sunken); border-right: 1px solid var(--border);
  }
  .brand { display: flex; align-items: center; gap: 12px; padding: 4px 8px 22px; }
  .logo { position: relative; width: 34px; height: 34px; flex: none; }
  .card { position: absolute; width: 17px; height: 25px; border-radius: 4px; top: 5px; left: 9px; }
  .c1 { background: var(--ctp-mauve); transform: rotate(-16deg) translateX(-7px); opacity: 0.8; }
  .c2 { background: var(--ctp-sapphire); transform: rotate(16deg) translateX(7px); opacity: 0.8; }
  .c3 { background: var(--gradient); box-shadow: 0 3px 8px rgb(0 0 0 / 0.3); }
  .name { font-weight: 700; font-size: 15px; letter-spacing: -0.01em; }
  .tag { font-size: 11.5px; color: var(--text-3); }
  .items { display: flex; flex-direction: column; gap: 2px; }
  .nav {
    position: relative; display: flex; align-items: center; gap: 12px; height: 40px; padding: 0 12px;
    border: 0; border-radius: 10px; background: none; color: var(--text-2); font-weight: 550; font-size: 13.5px;
    cursor: pointer; transition: background 0.2s var(--ease), color 0.2s;
  }
  .nav:hover { background: var(--surface-hover); color: var(--text); }
  .nav.active { background: var(--surface); color: var(--text); font-weight: 650; box-shadow: var(--shadow-sm); }
  .nav.active::before {
    content: ""; position: absolute; left: -12px; top: 9px; bottom: 9px; width: 3px; border-radius: 0 3px 3px 0;
    background: var(--gradient);
  }
  .nav.active :global(svg) { color: var(--accent); }
  .count {
    margin-left: auto; min-width: 20px; height: 20px; padding: 0 6px; border-radius: 999px;
    display: grid; place-items: center; font-size: 11px; font-weight: 700;
  }
  .count.accent { background: var(--accent); color: var(--on-accent); }
  .count.live { background: var(--accent-soft); color: var(--accent); animation: pulse 1.6s infinite; }
  .server {
    position: relative; overflow: hidden; display: flex; align-items: center; gap: 11px; margin: 0 0 6px;
    padding: 12px 12px 12px 14px; border-radius: 12px; border: 1px solid var(--border); background: var(--surface);
    cursor: pointer; text-align: left; transition: border-color 0.2s;
  }
  .server:hover { border-color: var(--border-strong); }
  .stripe { position: absolute; left: 0; top: 0; bottom: 0; width: 3px; background: var(--gradient); }
  .dot { width: 8px; height: 8px; border-radius: 50%; background: var(--ctp-overlay0); flex: none; }
  .dot.on { background: var(--ok); box-shadow: 0 0 0 3px color-mix(in srgb, var(--ok) 25%, transparent); }
  .dot.off { background: var(--warn); }
  .col { display: grid; gap: 1px; }
  .server-name { font-weight: 650; font-size: 13px; }
  .server-state { font-size: 11.5px; color: var(--text-3); }
</style>
