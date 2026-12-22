<script lang="ts">
  import { untrack } from "svelte";
  import { Check, Image, Images, Layers, Link, Star } from "@lucide/svelte";
  import { call, media } from "../lib/engine";
  import { app } from "../lib/state.svelte";
  import type { ArtKind, TmdbImage, TmdbImages } from "../lib/types";
  import Img from "./Img.svelte";
  import Modal from "./Modal.svelte";
  import Segmented from "./Segmented.svelte";

  interface Props {
    id: string;
    title: string;
    kind: ArtKind;
    /** Pick a poster for this season of a show instead of the title's own art. */
    season?: number | null;
    onpick: (kind: ArtKind, url: string) => void;
    onclose: () => void;
  }
  let { id, title, kind: initial, season = null, onpick, onclose }: Props = $props();

  const LABEL: Record<ArtKind, string> = { poster: "poster", background: "background", logo: "clear logo" };
  const RATIO: Record<ArtKind, string> = { poster: "2 / 3", background: "16 / 9", logo: "16 / 9" };
  const MIN_COL: Record<ArtKind, number> = { poster: 150, background: 250, logo: 220 };

  let kind = $state<ArtKind>(untrack(() => initial));
  let data = $state<TmdbImages | null>(null);
  let loading = $state(true);
  let error = $state<string | null>(null);
  let language = $state("all");
  let chosen = $state<TmdbImage | null>(null);
  /** A pasted image link, used instead of a TMDB image. */
  let link = $state("");
  let linkBroken = $state(false);

  const tmdb = !!app.info?.tmdb;
  // MediUX needs no TMDB key, so the engine is always asked.
  call<TmdbImages>("tmdb.images", untrack(() => (season === null ? { id } : { id, season })))
    .then((r) => (data = r))
    .catch((e) => (error = String(e)))
    .finally(() => (loading = false));

  const linkUrl = $derived(link.trim());
  const linkValid = $derived(/^https?:\/\/\S+$/i.test(linkUrl));

  const all = $derived(data?.images[kind] ?? []);
  const langKey = (img: TmdbImage) => img.language ?? "none";
  const languages = $derived.by(() => {
    const counts = new Map<string, number>();
    for (const img of all) counts.set(langKey(img), (counts.get(langKey(img)) ?? 0) + 1);
    return [...counts];
  });
  const shown = $derived(language === "all" ? all : all.filter((img) => langKey(img) === language));

  const tabs = $derived(
    ([
      { value: "poster", label: "Posters", icon: Image },
      { value: "background", label: "Backgrounds", icon: Images },
      { value: "logo", label: "Clear logos", icon: Layers },
    ] as const).map((t) => ({ ...t, label: data ? `${t.label} · ${data.images[t.value].length}` : t.label })),
  );

  function switchKind(k: ArtKind) {
    kind = k;
    language = "all";
    chosen = null;
  }

  function select(img: TmdbImage) {
    chosen = img;
    link = "";
  }

  const langName = (code: string) => (code === "none" ? "No text" : code.toUpperCase());

  function use(img: TmdbImage | null = chosen) {
    if (img) onpick(kind, img.url);
    else if (linkValid) onpick(kind, linkUrl);
  }

  const seasonName = $derived(season === 0 ? "Specials" : `Season ${season}`);
  const noun = $derived(season === null ? LABEL[kind] : `${seasonName.toLowerCase()} poster`);
</script>

<Modal
  title={season === null ? `Choose artwork · ${title}` : `${seasonName} poster · ${title}`}
  subtitle={`${tmdb ? "From MediUX, The Movie Database or any image link." : "From MediUX or any image link."} Your pick replaces the ${season === null ? "file in this title's folder" : "poster in this season's folder"}.`}
  width={1120}
  {onclose}
>
  <div class="toolbar">
    {#if season === null}
      <Segmented options={tabs} value={kind} onchange={switchKind} size="sm" />
    {:else if tmdb}
      <span class="faint small">{all.length} poster{all.length === 1 ? "" : "s"} on {tmdb ? "MediUX and TMDB" : "MediUX"}</span>
    {/if}
    {#if languages.length > 1}
      <select class="input" bind:value={language} onchange={() => (chosen = null)} aria-label="Language">
        <option value="all">All languages</option>
        {#each languages as [code, count]}<option value={code}>{langName(code)} ({count})</option>{/each}
      </select>
    {/if}
  </div>

  <div class="link-row" class:active={linkValid}>
    <label class="link-field">
      <Link size={15} />
      <input
        class="input"
        type="url"
        placeholder="Or paste an image link — https://…"
        bind:value={link}
        oninput={() => { chosen = null; linkBroken = false; }}
        onkeydown={(e) => { if (e.key === "Enter" && linkValid) use(null); }}
        spellcheck="false"
        autocomplete="off"
      />
    </label>
    {#if linkValid}
      <div class="link-preview" class:logo={kind === "logo"} style:aspect-ratio={RATIO[kind]}>
        {#key linkUrl}
          <img src={media(linkUrl)} alt="" class:hidden={linkBroken} onerror={() => (linkBroken = true)} onload={() => (linkBroken = false)} style:object-fit={kind === "logo" ? "contain" : "cover"} />
        {/key}
        {#if linkBroken}<span class="no-preview faint small">No preview</span>{/if}
      </div>
    {/if}
  </div>

  {#if loading}
    <div class="grid" style:--min="{MIN_COL[kind]}px">
      {#each Array(8) as _}<div class="skeleton tile-skel" style:aspect-ratio={RATIO[kind]}></div>{/each}
    </div>
  {:else if error}
    <div class="state error">{error}</div>
  {:else if !shown.length && !tmdb}
    <div class="state muted">
      MediUX has no {noun}s for this {season === null ? "title" : "season"}. Paste a link to a {noun} image above, or
      <button class="link-btn" onclick={() => { onclose(); app.go({ name: "settings", section: "artwork" }); }}>add a TMDB API key</button>
      to browse every {noun} TMDB has too.
    </div>
  {:else if !shown.length}
    <div class="state muted">MediUX and TMDB have no {noun}s for this {season === null ? "title" : "season"}.</div>
  {:else}
    <div class="grid" style:--min="{MIN_COL[kind]}px">
      {#each shown as img (img.url)}
        <button
          class="tile"
          class:active={chosen?.url === img.url}
          onclick={() => select(img)}
          ondblclick={() => use(img)}
          title="Double-click to use"
        >
          <div class="frame" class:logo={kind === "logo"} style:aspect-ratio={RATIO[kind]}>
            <Img src={media(img.thumb)} fit={kind === "logo" ? "contain" : "cover"} />
            {#if chosen?.url === img.url}<span class="tick"><Check size={14} strokeWidth={3} /></span>{/if}
          </div>
          <div class="meta small">
            <span class="lang">{langName(langKey(img))}</span>
            <span class="faint">{img.width}×{img.height}</span>
            {#if img.source === "mediux"}<span class="faint source" title={img.creator ? `MediUX set by ${img.creator}` : "MediUX"}>MediUX{img.creator ? ` · ${img.creator}` : ""}</span>
            {:else if img.vote_count}<span class="faint row votes"><Star size={11} fill="currentColor" />{img.votes.toFixed(1)}</span>{/if}
          </div>
        </button>
      {/each}
    </div>
  {/if}

  {#snippet footer()}
    <span class="grow faint small" class:warn={!chosen && linkValid && linkBroken}>
      {chosen ? `${chosen.width}×${chosen.height} · ${langName(langKey(chosen))}${chosen.source === "mediux" ? ` · MediUX${chosen.creator ? ` (${chosen.creator})` : ""}` : ""}`
        : linkValid ? (linkBroken ? "The preview didn't load — check that the link points to an image." : "Using the pasted link.")
        : "Click an image to select it, or double-click to use it."}
    </span>
    <button class="btn" onclick={onclose}>Cancel</button>
    <button class="btn primary" onclick={() => use()} disabled={!chosen && !linkValid}><Check size={16} /> Use this {noun}</button>
  {/snippet}
</Modal>

<style>
  .toolbar { display: flex; align-items: center; justify-content: space-between; gap: 12px; margin-bottom: 16px; position: sticky; top: -4px; z-index: 1; padding: 4px 0 8px; background: var(--ctp-base); }
  .toolbar select { width: auto; height: 34px; font-size: 13px; }
  .state { padding: 60px; text-align: center; }
  .error { color: var(--danger); }
  .grid { display: grid; grid-template-columns: repeat(auto-fill, minmax(var(--min), 1fr)); gap: 14px; min-height: min(56vh, 560px); align-content: start; }
  .tile-skel { border-radius: 10px; }
  /* min-width: 0 keeps a large preview (MediUX's are 1000px+) or a long caption from widening the tile past its column. */
  .tile { display: grid; gap: 7px; padding: 0; border: 0; background: none; cursor: pointer; text-align: left; min-width: 0; }
  .frame { position: relative; border-radius: 10px; overflow: hidden; box-shadow: var(--shadow-sm); outline: 2px solid transparent; outline-offset: 2px; transition: outline-color 0.15s, transform 0.2s var(--ease-out); }
  .frame.logo { background: repeating-conic-gradient(var(--ctp-surface0) 0 25%, var(--ctp-mantle) 0 50%) 0 0 / 16px 16px; padding: 12px; }
  .frame.logo :global(.img) { background: none; animation: none; }
  .tile:hover .frame { transform: translateY(-2px); outline-color: var(--border-strong); }
  .tile.active .frame { outline-color: var(--accent); }
  .tick { position: absolute; right: 7px; top: 7px; width: 24px; height: 24px; border-radius: 50%; display: grid; place-items: center; background: var(--accent); color: var(--on-accent); box-shadow: var(--shadow-md); }
  .meta { display: flex; align-items: center; gap: 8px; min-width: 0; }
  .meta > * { flex: none; }
  .lang { white-space: nowrap; padding: 0 6px; border-radius: 5px; border: 1px solid var(--border-strong); font-size: 11px; font-weight: 600; }
  .votes { gap: 3px; margin-left: auto; }
  .meta > .source { flex: 0 1 auto; margin-left: auto; min-width: 0; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
  .grow { flex: 1; }
  .warn { color: var(--warn); }
  .link-row { display: flex; align-items: center; gap: 12px; margin-bottom: 18px; }
  .link-field { flex: 1; position: relative; display: flex; align-items: center; }
  .link-field :global(svg) { position: absolute; left: 11px; color: var(--text-3); pointer-events: none; }
  .link-field input { padding-left: 34px; }
  .link-row.active .link-field input { border-color: var(--accent); }
  .link-preview { height: 72px; flex: none; border-radius: 8px; overflow: hidden; background: var(--ctp-surface0); box-shadow: var(--shadow-sm); }
  .link-preview.logo { background: repeating-conic-gradient(var(--ctp-surface0) 0 25%, var(--ctp-mantle) 0 50%) 0 0 / 12px 12px; padding: 6px; }
  .link-preview img { width: 100%; height: 100%; display: block; }
  .link-preview img.hidden { display: none; }
  .no-preview { display: grid; place-items: center; height: 100%; padding: 0 10px; text-align: center; }
  .link-btn { border: 0; background: none; padding: 0; color: var(--accent); cursor: pointer; font: inherit; text-decoration: underline; }
</style>
