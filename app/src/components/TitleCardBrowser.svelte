<script lang="ts">
  import { untrack } from "svelte";
  import { Download, User } from "@lucide/svelte";
  import { call, media } from "../lib/engine";
  import { app } from "../lib/state.svelte";
  import type { TitleCardSet } from "../lib/types";
  import Img from "./Img.svelte";
  import Modal from "./Modal.svelte";
  import Toggle from "./Toggle.svelte";

  let { id, title, onclose }: { id: string; title: string; onclose: () => void } = $props();
  let sets = $state<TitleCardSet[]>([]);
  let loading = $state(true);
  let error = $state<string | null>(null);
  let chosen = $state(0);
  let overwrite = $state(false);

  call<{ sets: TitleCardSet[] }>("titlecards.sets", { id: untrack(() => id) })
    .then((r) => (sets = r.sets))
    .catch((e) => (error = String(e)))
    .finally(() => (loading = false));

  const set = $derived(sets[chosen]);
  const seasons = $derived(set ? [...new Set(set.cards.map((c) => c.season))].sort((a, b) => a - b) : []);

  async function download() {
    if (!set) return;
    const job = await app.start("titlecards.download", { id, set_id: set.id, overwrite });
    if (job) onclose();
  }
</script>

<Modal title="Title cards · {title}" subtitle="Community sets from MediUX. Each card is saved next to its episode file." width={1080} {onclose}>
  {#if loading}
    <div class="state muted">Loading sets from MediUX…</div>
  {:else if error}
    <div class="state error">{error}</div>
  {:else if !sets.length}
    <div class="state muted">No title card sets exist on MediUX for this show yet.</div>
  {:else}
    <div class="layout">
      <div class="sets">
        {#each sets as s, i (s.id)}
          <button class="set" class:active={i === chosen} onclick={() => (chosen = i)}>
            <div class="cover"><Img src={media(s.cards[0]?.url)} label={s.name} /></div>
            <div class="set-text">
              <strong class="truncate">{s.name}</strong>
              <span class="faint small row"><User size={12} /> {s.creator || "unknown"} · {s.cards.length} cards</span>
            </div>
          </button>
        {/each}
      </div>
      <div class="cards">
        {#each seasons as season}
          <div class="eyebrow">Season {season}</div>
          <div class="grid">
            {#each set.cards.filter((c) => c.season === season) as card (card.id)}
              <figure>
                <div class="card-img"><Img src={media(card.url)} label="E{card.episode}" /></div>
                <figcaption>S{String(card.season).padStart(2, "0")}E{String(card.episode).padStart(2, "0")}</figcaption>
              </figure>
            {/each}
          </div>
        {/each}
      </div>
    </div>
  {/if}
  {#snippet footer()}
    <div class="grow"><Toggle bind:checked={overwrite} label="Replace existing cards" /></div>
    <button class="btn" onclick={onclose}>Cancel</button>
    <button class="btn primary" onclick={download} disabled={!set}><Download size={16} /> Download {set ? `${set.cards.length} cards` : ""}</button>
  {/snippet}
</Modal>

<style>
  .state { padding: 60px; text-align: center; }
  .error { color: var(--danger); }
  .layout { display: grid; grid-template-columns: 280px 1fr; gap: 18px; height: min(62vh, 640px); }
  .sets { overflow-y: auto; display: flex; flex-direction: column; gap: 6px; padding-right: 4px; }
  .set { display: flex; gap: 10px; align-items: center; padding: 7px; border-radius: 12px; border: 1px solid transparent; background: none; cursor: pointer; text-align: left; }
  .set:hover { background: var(--surface-hover); }
  .set.active { background: var(--accent-soft); border-color: var(--accent-line); }
  .cover { width: 88px; aspect-ratio: 16 / 9; border-radius: 7px; overflow: hidden; flex: none; }
  .set-text { display: grid; gap: 3px; min-width: 0; }
  .cards { overflow-y: auto; padding-right: 6px; display: flex; flex-direction: column; gap: 10px; }
  .grid { display: grid; grid-template-columns: repeat(auto-fill, minmax(190px, 1fr)); gap: 12px; margin-bottom: 10px; }
  figure { margin: 0; display: grid; gap: 6px; }
  .card-img { aspect-ratio: 16 / 9; border-radius: 9px; overflow: hidden; box-shadow: var(--shadow-sm); }
  figcaption { font-size: 12px; font-weight: 600; color: var(--text-3); }
  .grow { flex: 1; }
</style>
