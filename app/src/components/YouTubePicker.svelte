<script lang="ts">
  import { untrack } from "svelte";
  import { Ban, Check, ExternalLink, Link, LoaderCircle, Play, Search } from "@lucide/svelte";
  import { call, localFile, media, openUrl } from "../lib/engine";
  import type { Candidate } from "../lib/types";
  import Img from "./Img.svelte";

  interface Props {
    candidates: Candidate[];
    kind: "theme" | "trailer";
    query?: string;
    searching?: boolean;
    onsearch?: (query: string) => void;
    onpick: (url: string) => void;
    onnone?: () => void;
    onskip?: () => void;
  }
  let { candidates, kind, query = "", searching = false, onsearch, onpick, onnone, onskip }: Props = $props();

  let chosen = $state(0);
  /** The previewed video. Previews are fetched by the engine with the YouTube
   *  sign-in (the embedded player can't use it), then played from disk. */
  let preview = $state<{ id: string; status: "loading" | "ready" | "error" | "embed"; path?: string; error?: string } | null>(null);
  const playing = $derived(preview?.id ?? null);

  async function play(videoId: string) {
    preview = { id: videoId, status: "loading" };
    try {
      const res = await call<{ path: string }>("youtube.preview", { video_id: videoId });
      if (preview?.id === videoId) preview = { id: videoId, status: "ready", path: res.path };
    } catch (e) {
      if (preview?.id === videoId) preview = { id: videoId, status: "error", error: String(e) };
    }
  }
  let manual = $state("");
  let q = $state(untrack(() => query));
  let urlError = $state("");

  $effect(() => {
    candidates;
    chosen = 0;
    preview = null;
  });

  const current = $derived(candidates[chosen]);

  function use() {
    const url = manual.trim();
    if (url) {
      if (!/^https?:\/\/\S+$/i.test(url)) {
        urlError = "Paste a full link that starts with https://";
        return;
      }
      onpick(url);
    } else if (current) {
      onpick(current.url);
    }
  }

  function key(e: KeyboardEvent) {
    if ((e.target as HTMLElement).tagName === "INPUT") return;
    if (e.key === "ArrowRight" || e.key === "ArrowDown") { chosen = Math.min(candidates.length - 1, chosen + 1); e.preventDefault(); }
    if (e.key === "ArrowLeft" || e.key === "ArrowUp") { chosen = Math.max(0, chosen - 1); e.preventDefault(); }
    if (e.key === "Enter") use();
  }
</script>

<svelte:window onkeydown={key} />

<div class="picker">
  <div class="stage">
    {#if current}
      <div class="player">
        {#if playing === current.video_id && preview?.status === "ready"}
          <!-- svelte-ignore a11y_media_has_caption -->
          <video
            src={localFile(preview.path)}
            autoplay
            controls
            onerror={() => preview && (preview = { ...preview, status: "error", error: "This preview couldn't be played here." })}
          ></video>
        {:else if playing === current.video_id && preview?.status === "embed"}
          <iframe
            src="https://www.youtube-nocookie.com/embed/{current.video_id}?autoplay=1&rel=0&modestbranding=1"
            title={current.title}
            allow="autoplay; encrypted-media; picture-in-picture"
            referrerpolicy="strict-origin-when-cross-origin"
            allowfullscreen
          ></iframe>
        {:else if playing === current.video_id && preview?.status === "error"}
          <div class="poster failed">
            <Img src={media(current.thumbnail)} label={current.title} eager />
            <div class="failed-text">
              <p class="small">{preview.error}</p>
              <div class="row">
                <button class="btn sm" onclick={() => preview && (preview = { ...preview, status: "embed" })}>Try YouTube's player</button>
                <button class="btn sm" onclick={() => openUrl(current.url)}><ExternalLink size={14} /> Open on YouTube</button>
              </div>
            </div>
          </div>
        {:else}
          {@const loading = playing === current.video_id && preview?.status === "loading"}
          <button class="poster" onclick={() => play(current.video_id)} aria-label="Preview" disabled={loading}>
            <Img src={media(current.thumbnail)} label={current.title} eager />
            <span class="play" class:loading>
              {#if loading}<LoaderCircle size={26} class="spin" />{:else}<Play size={26} fill="currentColor" />{/if}
            </span>
            {#if loading}<span class="loading-text small">Loading preview…</span>{/if}
          </button>
        {/if}
      </div>
      <div class="now">
        <div class="col tight">
          <strong class="clamp-2">{current.title}</strong>
          <span class="muted small">{current.uploader || "Unknown channel"} · {current.duration_text}</span>
        </div>
        <button class="btn ghost sm" onclick={() => openUrl(current.url)} title="Open on YouTube"><ExternalLink size={15} /></button>
      </div>
    {:else}
      <div class="player empty">
        <p class="muted">{searching ? "Searching YouTube…" : "No results. Try another search or paste a link."}</p>
      </div>
    {/if}
  </div>

  <div class="side">
    {#if onsearch}
      <form class="research" onsubmit={(e) => { e.preventDefault(); onsearch?.(q); }}>
        <Search size={15} />
        <input bind:value={q} placeholder="Search YouTube…" spellcheck="false" />
        <button class="btn sm" type="submit" disabled={searching}>{searching ? "…" : "Search"}</button>
      </form>
    {/if}
    <div class="list" role="listbox" aria-label="Results">
      {#each candidates as c, i (c.url)}
        <button class="cand" class:active={i === chosen} role="option" aria-selected={i === chosen} onclick={() => { chosen = i; manual = ""; }} ondblclick={() => onpick(c.url)}>
          <div class="thumb">
            <Img src={media(c.thumbnail)} label={c.title} />
            <span class="dur">{c.duration_text}</span>
          </div>
          <div class="cand-text">
            <span class="clamp-2">{c.title}</span>
            <span class="faint small truncate">{c.uploader}</span>
          </div>
          {#if i === chosen}<span class="tick"><Check size={14} strokeWidth={3} /></span>{/if}
        </button>
      {/each}
    </div>
    <label class="manual">
      <Link size={15} />
      <input bind:value={manual} oninput={() => (urlError = "")} placeholder="…or paste a video link" spellcheck="false" />
    </label>
    {#if urlError}<p class="error small">{urlError}</p>{/if}
  </div>
</div>

<div class="actions">
  {#if onnone}
    <button class="btn danger" onclick={onnone} title="Remember that this title has no {kind}; sweeps will skip it">
      <Ban size={15} /> No {kind} exists
    </button>
  {/if}
  <div class="spacer"></div>
  {#if onskip}<button class="btn" onclick={onskip}>Skip for now</button>{/if}
  <button class="btn primary" onclick={use} disabled={!current && !manual.trim()}>
    Use {manual.trim() ? "this link" : "selected"}
  </button>
</div>

<style>
  .picker { display: grid; grid-template-columns: minmax(0, 1.35fr) minmax(280px, 1fr); gap: 20px; }
  .stage { display: flex; flex-direction: column; gap: 12px; min-width: 0; }
  .player { position: relative; aspect-ratio: 16 / 9; border-radius: 14px; overflow: hidden; background: var(--ctp-crust); box-shadow: var(--shadow-md); }
  .player.empty { display: grid; place-items: center; }
  iframe, video { width: 100%; height: 100%; border: 0; display: block; background: #000; }
  .play.loading { padding-left: 0; }
  .loading-text { position: absolute; left: 50%; top: calc(50% + 44px); translate: -50% 0; padding: 3px 10px; border-radius: 999px; background: rgb(0 0 0 / 0.6); color: #fff; }
  .failed { cursor: default; }
  .failed :global(.img) { filter: brightness(0.35) blur(2px); }
  .failed-text { position: absolute; inset: 0; display: grid; place-content: center; gap: 12px; padding: 24px; text-align: center; color: #fff; }
  .failed-text .row { justify-content: center; gap: 8px; }
  .poster { all: unset; position: absolute; inset: 0; cursor: pointer; }
  .play {
    position: absolute; left: 50%; top: 50%; translate: -50% -50%; width: 64px; height: 64px; border-radius: 50%;
    display: grid; place-items: center; padding-left: 4px; color: var(--on-accent); background: var(--accent);
    box-shadow: 0 8px 30px rgb(0 0 0 / 0.4); transition: transform 0.2s var(--ease);
  }
  .poster:hover .play { transform: scale(1.08); }
  .now { display: flex; align-items: flex-start; gap: 10px; justify-content: space-between; }
  .tight { gap: 3px; }
  .side { display: flex; flex-direction: column; gap: 10px; min-width: 0; }
  .research, .manual {
    display: flex; align-items: center; gap: 8px; height: 38px; padding: 0 4px 0 12px; border-radius: 10px;
    border: 1px solid var(--border); background: var(--bg-sunken); color: var(--text-3);
  }
  .manual { padding-right: 12px; }
  .research:focus-within, .manual:focus-within { border-color: var(--accent); }
  .research input, .manual input { flex: 1; min-width: 0; border: 0; outline: 0; background: none; color: var(--text); }
  .list { display: flex; flex-direction: column; gap: 6px; max-height: 340px; overflow-y: auto; padding-right: 2px; }
  .cand {
    position: relative; display: flex; gap: 11px; align-items: center; padding: 6px; border-radius: 12px;
    border: 1px solid transparent; background: none; text-align: left; cursor: pointer; transition: background 0.15s, border-color 0.15s;
  }
  .cand:hover { background: var(--surface-hover); }
  .cand.active { background: var(--accent-soft); border-color: var(--accent-line); }
  .thumb { position: relative; width: 112px; aspect-ratio: 16 / 9; border-radius: 8px; overflow: hidden; flex: none; }
  .dur { position: absolute; right: 4px; bottom: 4px; padding: 1px 5px; border-radius: 4px; background: rgb(0 0 0 / 0.75); color: white; font-size: 10.5px; font-weight: 700; }
  .cand-text { display: grid; gap: 3px; min-width: 0; font-size: 13px; font-weight: 550; padding-right: 18px; }
  .tick { position: absolute; top: 8px; right: 8px; color: var(--accent); }
  .error { color: var(--danger); margin: 0; }
  .actions { display: flex; align-items: center; gap: 10px; margin-top: 18px; }
</style>
