<script lang="ts">
  import { AudioLines, Clapperboard, Inbox, Trash } from "@lucide/svelte";
  import { flip } from "svelte/animate";
  import { fade } from "svelte/transition";
  import Img from "../components/Img.svelte";
  import YouTubePicker from "../components/YouTubePicker.svelte";
  import { call, media } from "../lib/engine";
  import { app } from "../lib/state.svelte";
  import type { Candidate, Job, Pending } from "../lib/types";

  let items = $state<Pending[]>([]);
  let loaded = $state(false);
  let activeId = $state<number | null>(null);
  let override = $state<{ id: number; candidates: Candidate[] } | null>(null);
  let searching = $state(false);

  async function load() {
    const res = await call<{ items: Pending[] }>("pending.list");
    items = res.items;
    loaded = true;
    if (!items.some((p) => p.id === activeId)) activeId = items[0]?.id ?? null;
  }

  $effect(() => {
    app.pending;
    load();
  });

  const active = $derived(items.find((p) => p.id === activeId) ?? null);
  const candidates = $derived(override && override.id === activeId ? override.candidates : active?.candidates ?? []);

  function advance(id: number) {
    const i = items.findIndex((p) => p.id === id);
    items = items.filter((p) => p.id !== id);
    activeId = items[Math.min(i, items.length - 1)]?.id ?? null;
    override = null;
  }

  async function pick(url: string) {
    if (!active) return;
    const id = active.id;
    try {
      const { job } = await call<{ job: Job }>("pending.resolve", { id, url });
      app.jobs[job.id] = job;
      advance(id);
    } catch (e) {
      app.toast(String(e), "error");
    }
  }

  async function none() {
    if (!active) return;
    const id = active.id;
    await call("pending.mark_none", { id });
    advance(id);
  }

  function skip() {
    if (!active) return;
    const i = items.findIndex((p) => p.id === active.id);
    activeId = items[(i + 1) % items.length]?.id ?? null;
    override = null;
  }

  async function research(query: string) {
    if (!active) return;
    searching = true;
    try {
      const res = await call<{ candidates: Candidate[] }>("assets.candidates", {
        id: active.item.item_id, kind: active.kind, query,
      });
      override = { id: active.id, candidates: res.candidates };
    } catch (e) {
      app.toast(String(e), "error");
    } finally {
      searching = false;
    }
  }

  async function dismissAll() {
    await call("pending.dismiss", { ids: items.map((p) => p.id) });
    items = [];
    activeId = null;
  }
</script>

<div class="picks">
  <aside class="queue">
    <div class="queue-head">
      <div>
        <h1>Your picks</h1>
        <p class="muted small">{items.length ? `${items.length} waiting` : "All caught up"}</p>
      </div>
      {#if items.length > 1}
        <button class="btn ghost sm" onclick={dismissAll} title="Clear the whole list without downloading"><Trash size={14} /> Clear</button>
      {/if}
    </div>
    <div class="queue-list">
      {#each items as p (p.id)}
        <button class="entry" class:active={p.id === activeId} onclick={() => { activeId = p.id; override = null; }} animate:flip={{ duration: 220 }} out:fade={{ duration: 150 }}>
          <div class="thumb"><Img src={media(p.item.images?.poster)} label={p.item.title} /></div>
          <div class="col tight">
            <strong class="truncate">{p.item.title}</strong>
            <span class="kind small">
              {#if p.kind === "theme"}<AudioLines size={12} /> Theme{:else}<Clapperboard size={12} /> Trailer{/if}
              · {p.item.year ?? ""}
            </span>
          </div>
        </button>
      {/each}
    </div>
  </aside>

  <section class="detail">
    {#if active}
      {#key active.id}
        <div class="detail-inner" in:fade={{ duration: 200 }}>
          <div class="detail-head">
            <span class="badge accent">{active.kind === "theme" ? "Theme music" : "Trailer"}</span>
            <h2>{active.item.title} {#if active.item.year}<span class="faint">({active.item.year})</span>{/if}</h2>
            <button class="btn ghost sm" onclick={() => app.go({ name: "item", id: active.item.item_id })}>Open title</button>
          </div>
          <YouTubePicker
            kind={active.kind}
            {candidates}
            {searching}
            query="{active.item.title} {active.item.year ?? ''} {active.kind === 'theme' ? 'soundtrack' : 'official trailer'}"
            onsearch={research}
            onpick={pick}
            onnone={none}
            onskip={items.length > 1 ? skip : undefined}
          />
          <p class="faint small hint">Tip: arrow keys move between results, Enter uses the selected one.</p>
        </div>
      {/key}
    {:else if loaded}
      <div class="empty">
        <div class="empty-icon"><Inbox size={30} /></div>
        <h2>Nothing waiting for you</h2>
        <p class="muted">When a theme or trailer sweep runs in “ask” mode, titles that need a human choice land here instead of interrupting the sweep.</p>
        <button class="btn" onclick={() => app.go({ name: "library", kind: "movies", filter: "theme" })}>Find movies without a theme</button>
      </div>
    {/if}
  </section>
</div>

<style>
  .picks { height: 100%; display: grid; grid-template-columns: 300px 1fr; min-height: 0; }
  .queue { border-right: 1px solid var(--border); display: flex; flex-direction: column; min-height: 0; background: color-mix(in srgb, var(--bg-sunken) 50%, transparent); }
  .queue-head { display: flex; align-items: flex-end; justify-content: space-between; padding: 28px 18px 16px 22px; }
  .queue-head p { margin: 4px 0 0; }
  .queue-list { flex: 1; overflow-y: auto; padding: 0 10px 20px; display: flex; flex-direction: column; gap: 4px; }
  .entry { display: flex; align-items: center; gap: 12px; padding: 8px 10px; border-radius: 12px; border: 1px solid transparent; background: none; cursor: pointer; text-align: left; }
  .entry:hover { background: var(--surface-hover); }
  .entry.active { background: var(--surface); border-color: var(--accent-line); box-shadow: var(--shadow-sm); }
  .thumb { width: 40px; height: 60px; border-radius: 7px; overflow: hidden; flex: none; }
  .tight { gap: 3px; min-width: 0; }
  .kind { display: inline-flex; align-items: center; gap: 5px; color: var(--text-3); }
  .detail { overflow-y: auto; min-width: 0; }
  .detail-inner { padding: 28px 36px 40px; max-width: 1240px; }
  .detail-head { display: flex; align-items: center; gap: 12px; margin-bottom: 18px; flex-wrap: wrap; }
  .detail-head h2 { font-size: 22px; }
  .hint { margin: 16px 0 0; }
  .empty { height: 100%; display: grid; place-content: center; justify-items: center; gap: 12px; text-align: center; padding: 40px; }
  .empty p { max-width: 460px; margin: 0; }
  .empty-icon { width: 68px; height: 68px; border-radius: 20px; display: grid; place-items: center; background: var(--accent-soft); color: var(--accent); }
</style>
