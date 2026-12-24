<script lang="ts">
  // Folder picker for the web build: the browser can't see the container's disks,
  // so the engine lists them (fs.list). Starts at the folders mounted into the container.
  import { ArrowUp, Folder, HardDrive } from "@lucide/svelte";
  import { call } from "../lib/engine";
  import { app } from "../lib/state.svelte";
  import Modal from "./Modal.svelte";

  const request = app.folderPicker!;
  let path = $state("");
  let parent = $state<string | null>(null);
  let dirs = $state<string[]>([]);
  let error = $state("");

  async function open(target: string) {
    try {
      const res = await call<{ path: string; parent: string | null; dirs: string[] }>("fs.list", { path: target });
      ({ path, parent, dirs } = res);
      error = "";
    } catch (e) {
      if (target && !path) return open(""); // a stale starting folder: show the mounts instead
      error = String(e);
    }
  }
  open(request.start);

  function done(result: string | null) {
    app.folderPicker = null;
    request.resolve(result);
  }

  const name = (p: string) => p.replace(/\/+$/, "").split("/").pop() || p;
</script>

<Modal title={request.title} subtitle={path || "Folders mapped into the container"} width={560} onclose={() => done(null)}>
  {#if error}<p class="error small">{error}</p>{/if}
  <div class="list">
    {#if path}
      <button class="row" onclick={() => open(parent ?? "")}><ArrowUp size={16} /> {parent ? ".." : "Mapped folders"}</button>
    {/if}
    {#each dirs as dir (dir)}
      <button class="row" onclick={() => open(dir)}>
        {#if path}<Folder size={16} /> {name(dir)}{:else}<HardDrive size={16} /> <span class="mono">{dir}</span>{/if}
      </button>
    {:else}
      <p class="muted small">No subfolders here.</p>
    {/each}
  </div>
  {#snippet footer()}
    <button class="btn ghost" onclick={() => done(null)}>Cancel</button>
    <button class="btn primary" disabled={!path} onclick={() => done(path)}>Choose this folder</button>
  {/snippet}
</Modal>

<style>
  .list { display: flex; flex-direction: column; gap: 2px; min-height: 240px; }
  .row {
    display: flex; align-items: center; gap: 10px; padding: 8px 10px; border: 0; border-radius: 10px;
    background: none; color: inherit; font: inherit; text-align: left; cursor: pointer;
  }
  .row:hover { background: var(--bg-sunken); }
</style>
