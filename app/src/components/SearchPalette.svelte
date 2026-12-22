<script lang="ts">
  import { onDestroy, untrack } from "svelte";
  import { Film, MessageCircle, Search, Tv } from "@lucide/svelte";
  import { fade, fly } from "svelte/transition";
  import { call, media } from "../lib/engine";
  import { eggs, matchEgg, type Egg } from "../lib/eggs.svelte";
  import { app } from "../lib/state.svelte";
  import type { MediaItem } from "../lib/types";
  import AssetDots from "./AssetDots.svelte";
  import Img from "./Img.svelte";

  let query = $state("");
  let all = $state<MediaItem[]>([]);
  let active = $state(0);
  let input: HTMLInputElement | undefined = $state();
  let icon: HTMLSpanElement | undefined = $state();
  let resultsEl: HTMLDivElement | undefined = $state();
  let canvas: HTMLCanvasElement | undefined = $state();

  $effect(() => {
    app.libraryVersion;
    Promise.all([
      call<{ items: MediaItem[] }>("library.items", { kind: "movies" }),
      call<{ items: MediaItem[] }>("library.items", { kind: "tv" }),
    ]).then(([m, t]) => (all = [...m.items, ...t.items]));
    input?.focus();
  });

  const results = $derived.by(() => {
    const q = query.trim().toLowerCase();
    if (!q) return all.slice().sort((a, b) => (b.added_at ?? 0) - (a.added_at ?? 0)).slice(0, 8);
    const scored: [number, MediaItem][] = [];
    for (const item of all) {
      const t = item.title.toLowerCase();
      const at = t.indexOf(q);
      if (at === -1 && !String(item.year ?? "").startsWith(q)) continue;
      scored.push([at === 0 ? 0 : at > 0 ? 1 : 2, item]);
    }
    return scored.sort((a, b) => a[0] - b[0] || a[1].title.localeCompare(b[1].title)).slice(0, 12).map((s) => s[1]);
  });

  $effect(() => {
    query;
    active = 0;
  });

  // ------------------------------------------------------- easter eggs
  const egg = $derived(matchEgg(query));
  let fired: Egg | null = null;
  let placeholder = $state("Find a movie or show…");
  let rocket = $state<{ x: number; y: number } | null>(null);
  let landing = $state(false);
  let raining = $state(false);
  let wilson = $state(0);
  const timers: ReturnType<typeof setTimeout>[] = [];
  const later = (ms: number, fn: () => void) => timers.push(setTimeout(fn, ms));
  onDestroy(() => timers.forEach(clearTimeout));

  $effect(() => {
    const e = egg;
    if (e && e !== fired) untrack(() => play(e));
    fired = e;
  });

  function play(e: Egg) {
    if (e === "infinity" && icon && !rocket) {
      const r = icon.getBoundingClientRect();
      rocket = { x: r.left, y: r.top };
      later(1100, () => { rocket = null; landing = true; });
      later(1800, () => (landing = false));
    } else if (e === "spoon" && !raining) {
      raining = true;
      requestAnimationFrame(() => matrix(4200));
      later(4800, () => (raining = false));
    } else if (e === "rosebud") {
      eggs.sled++;
      later(3200, () => {
        query = "";
        placeholder = "…";
        input?.focus();
      });
      later(5600, () => (placeholder = "Find a movie or show…"));
    } else if (e === "bekind") {
      eggs.setVhs(true);
      later(500, close);
    } else if (e === "rewind" && eggs.vhs) {
      eggs.setVhs(false);
      later(500, close);
    } else if (e === "home") {
      eggs.kansas++;
      later(350, close);
      // Kept off this component's timers: the palette closes before Home opens.
      setTimeout(() => app.go({ name: "home" }), 1300);
    } else if (e === "wilson") {
      wilson++;
    }
  }

  /** "there is no spoon": falling green code over the results. */
  function matrix(ms: number) {
    if (!canvas || !resultsEl) return;
    const ctx = canvas.getContext("2d");
    if (!ctx) return;
    const w = (canvas.width = resultsEl.clientWidth);
    const h = (canvas.height = resultsEl.clientHeight);
    const size = 15;
    const glyphs = "ｱｲｳｴｵｶｷｸｹｺｻｼｽｾｿﾀﾁﾂﾃﾄﾅﾆﾇﾈﾉﾊﾋﾌﾍﾎﾏﾐﾑﾒﾓﾔﾕﾖﾗﾘﾙﾚﾛﾜﾝ0123456789" +
      all.slice(0, 40).map((i) => i.title.replace(/\s/g, "")).join("").toUpperCase();
    const drops = Array.from({ length: Math.ceil(w / size) }, () => (Math.random() * -h) / size);
    const end = performance.now() + ms;
    let last = 0;
    const frame = (now: number) => {
      if (now > end || !canvas) return;
      if (now - last > 45) {
        last = now;
        ctx.fillStyle = "rgba(0, 10, 2, 0.16)";
        ctx.fillRect(0, 0, w, h);
        ctx.font = `${size}px Consolas, monospace`;
        drops.forEach((y, i) => {
          const ch = glyphs[Math.floor(Math.random() * glyphs.length)];
          ctx.fillStyle = Math.random() > 0.94 ? "#d8ffe4" : "#2bff7a";
          ctx.fillText(ch, i * size, y * size);
          drops[i] = y * size > h && Math.random() > 0.96 ? 0 : y + 1;
        });
      }
      requestAnimationFrame(frame);
    };
    requestAnimationFrame(frame);
  }

  function close() {
    app.searchOpen = false;
  }

  function open(item: MediaItem) {
    close();
    app.go({ name: "item", id: item.item_id });
  }

  function key(e: KeyboardEvent) {
    if (e.key === "Escape") close();
    else if (e.key === "ArrowDown") { active = Math.min(results.length - 1, active + 1); e.preventDefault(); }
    else if (e.key === "ArrowUp") { active = Math.max(0, active - 1); e.preventDefault(); }
    else if (e.key === "Enter" && results[active]) open(results[active]);
  }
</script>

<div class="overlay" transition:fade={{ duration: 140 }} onclick={close} role="presentation">
  <div class="palette" transition:fly={{ y: -12, duration: 200 }} onclick={(e) => e.stopPropagation()} role="dialog" aria-label="Search" tabindex="-1" onkeydown={() => {}}>
    <div class="field">
      <span class="icon" class:gone={rocket} class:landing bind:this={icon}><Search size={18} /></span>
      <input bind:this={input} bind:value={query} onkeydown={key} {placeholder} spellcheck="false" />
      <kbd>Esc</kbd>
    </div>
    <div class="results" class:stage={raining || wilson} bind:this={resultsEl}>
      {#if raining}<canvas class="rain" bind:this={canvas} aria-hidden="true"></canvas>{/if}
      {#key wilson}
        {#if wilson}
          <!-- "wilson": a volleyball bounces across and rolls away. -->
          <span class="ball-x" aria-hidden="true" onanimationend={(e) => { if (e.target === e.currentTarget) wilson = 0; }}>
            <span class="ball-y"><svg class="ball" viewBox="0 0 40 40" width="40" height="40">
              <circle cx="20" cy="20" r="18" fill="#f5f1e6" stroke="#c9c2ad" stroke-width="1.5" />
              <path d="M20 2 C12 12 12 28 20 38 M2.6 16 C14 18 26 14 37 8 M4 30 C16 24 28 26 36 32" fill="none" stroke="#c9c2ad" stroke-width="1.5" />
            </svg></span>
          </span>
        {/if}
      {/key}
      {#if egg === "hello"}
        <div class="result active kenobi">
          <div class="thumb hello"><MessageCircle size={18} /></div>
          <div class="info">
            <span class="title">General Kenobi!</span>
            <span class="sub">You are a bold one.</span>
          </div>
        </div>
      {/if}
      {#if !query && results.length}<div class="eyebrow label">Recently added</div>{/if}
      {#each results as item, i (item.item_id)}
        <button class="result" class:active={i === active} onmouseenter={() => (active = i)} onclick={() => open(item)}>
          <div class="thumb"><Img src={media(item.images?.poster)} label={item.title} /></div>
          <div class="info">
            <span class="title truncate">{item.title}</span>
            <span class="sub">
              {#if item.media_type === "show"}<Tv size={12} />{:else}<Film size={12} />{/if}
              {item.year ?? ""} · {item.library}
            </span>
          </div>
          <AssetDots {item} />
        </button>
      {:else}
        {#if egg !== "hello"}<div class="empty muted">{all.length ? "No titles match." : "Your library hasn't been loaded yet."}</div>{/if}
      {/each}
    </div>
  </div>
</div>

{#if rocket}
  <!-- "to infinity and beyond": the search icon blasts off… -->
  <span class="rocket" style:left="{rocket.x}px" style:top="{rocket.y}px" aria-hidden="true">
    <Search size={18} /><span class="flame"></span>
  </span>
{/if}

<style>
  .overlay {
    position: fixed; inset: 0; z-index: 55; display: flex; justify-content: center; padding-top: 12vh;
    background: color-mix(in srgb, var(--ctp-crust) 50%, transparent); backdrop-filter: blur(4px);
  }
  .palette {
    width: min(640px, calc(100vw - 40px)); max-height: 66vh; display: flex; flex-direction: column; overflow: hidden;
    border-radius: 18px; background: var(--ctp-base); border: 1px solid var(--border-strong); box-shadow: var(--shadow-lg);
    align-self: flex-start;
  }
  .field { display: flex; align-items: center; gap: 12px; padding: 0 16px; height: 58px; border-bottom: 1px solid var(--border); color: var(--text-3); }
  .field input { flex: 1; border: 0; outline: 0; background: none; font-size: 16px; color: var(--text); }
  kbd { font: 600 10.5px/1 inherit; padding: 4px 6px; border-radius: 5px; background: var(--surface-hover); border: 1px solid var(--border); }
  .results { position: relative; overflow-y: auto; overflow-x: hidden; padding: 8px; }
  .results.stage { min-height: 260px; }
  .icon { display: grid; }
  .icon.gone { visibility: hidden; }
  /* …and lands back in place. */
  .icon.landing { animation: land 0.7s cubic-bezier(0.3, 1.6, 0.5, 1); }
  @keyframes land { from { transform: translateY(-40px) rotate(-25deg); opacity: 0; } to { transform: none; opacity: 1; } }
  .rocket {
    position: fixed; z-index: 90; display: grid; color: var(--accent); pointer-events: none;
    animation: blastoff 1.1s cubic-bezier(0.55, 0, 0.9, 0.4) forwards;
  }
  .flame {
    position: absolute; left: 50%; top: 100%; width: 8px; height: 16px; margin-left: -4px; border-radius: 50% 50% 60% 60%;
    background: linear-gradient(var(--ctp-yellow), var(--ctp-peach), transparent); filter: blur(1px);
    animation: flame 0.08s linear infinite alternate;
  }
  @keyframes blastoff {
    0% { transform: translate(0, 0); }
    15% { transform: translate(-1px, 2px) rotate(-3deg); }
    25% { transform: translate(1px, 0) rotate(3deg); }
    100% { transform: translate(40px, -100vh) rotate(12deg) scale(1.4); }
  }
  @keyframes flame { from { transform: scaleY(0.8); } to { transform: scaleY(1.25); } }
  .rain { position: absolute; inset: 0; width: 100%; height: 100%; z-index: 2; animation: rain-out 4.8s forwards; }
  @keyframes rain-out { 0%, 85% { opacity: 1; } 100% { opacity: 0; } }
  .ball-x { position: absolute; z-index: 2; left: 0; bottom: 14px; pointer-events: none; animation: ball-x 3.4s linear forwards; }
  .ball-y { display: block; animation: ball-y 3.4s forwards; }
  .ball { display: block; animation: spin 0.9s linear infinite; filter: drop-shadow(0 3px 3px rgb(0 0 0 / 0.3)); }
  @keyframes ball-x { from { transform: translateX(-50px); } to { transform: translateX(700px); } }
  @keyframes ball-y {
    0% { transform: translateY(-190px); animation-timing-function: ease-in; }
    14% { transform: translateY(0); animation-timing-function: ease-out; }
    26% { transform: translateY(-110px); animation-timing-function: ease-in; }
    38% { transform: translateY(0); animation-timing-function: ease-out; }
    47% { transform: translateY(-50px); animation-timing-function: ease-in; }
    56% { transform: translateY(0); animation-timing-function: ease-out; }
    62% { transform: translateY(-16px); animation-timing-function: ease-in; }
    68%, 100% { transform: translateY(0); }
  }
  @keyframes spin { to { transform: rotate(360deg); } }
  .kenobi { cursor: default; }
  .hello { display: grid; place-items: center; background: var(--accent-soft); color: var(--accent); }
  .label { padding: 8px 10px 6px; }
  .result {
    width: 100%; display: flex; align-items: center; gap: 12px; padding: 7px 10px; border: 0; border-radius: 10px;
    background: none; text-align: left; cursor: pointer;
  }
  .result.active { background: var(--surface-hover); }
  .thumb { width: 34px; height: 51px; border-radius: 6px; overflow: hidden; flex: none; }
  .info { flex: 1; min-width: 0; display: grid; gap: 2px; }
  .title { font-weight: 600; }
  .sub { display: flex; align-items: center; gap: 5px; font-size: 12px; color: var(--text-3); }
  .empty { padding: 28px; text-align: center; }
</style>
