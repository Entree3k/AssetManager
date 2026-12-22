<script lang="ts">
  import { eggs } from "../lib/eggs.svelte";

  $effect(() => {
    if (eggs.vhs) document.documentElement.dataset.vhs = "";
    else delete document.documentElement.dataset.vhs;
  });
</script>

{#key eggs.sled}
  {#if eggs.sled}
    <!-- "rosebud": a little wooden sled glides across the title bar. -->
    <div class="sled" aria-hidden="true">
      <svg viewBox="0 0 64 28" width="64" height="28">
        <path d="M6 18 H52 Q60 18 60 11" fill="none" stroke="#7a4a2a" stroke-width="2.6" stroke-linecap="round" />
        <path d="M4 24 H54 Q62 24 62 15" fill="none" stroke="#5b3720" stroke-width="2.6" stroke-linecap="round" />
        <path d="M14 18 V24 M30 18 V24 M46 18 V24" stroke="#5b3720" stroke-width="2.2" />
        <rect x="8" y="10" width="44" height="7" rx="2" fill="#b36b3c" />
        <path d="M20 13.5 c3 -3 6 3 9 0 s6 3 9 0" fill="none" stroke="#d9a441" stroke-width="1.4" />
      </svg>
      <span class="snow"></span>
    </div>
  {/if}
{/key}

{#key eggs.kansas}
  {#if eggs.kansas}
    <!-- "there's no place like home": sepia, then the color comes back on Home. -->
    <div class="kansas" aria-hidden="true"></div>
  {/if}
{/key}

{#if eggs.vhs}
  <div class="vhs" aria-hidden="true"><span class="band"></span></div>
  <div class="osd corner" aria-hidden="true">PLAY ▶</div>
{/if}
{#if eggs.tape}
  {#key eggs.tape}
    <div class="osd big" aria-hidden="true">{eggs.tape === "play" ? "PLAY ▶" : "◀◀ REWIND"}</div>
  {/key}
{/if}

<style>
  .sled {
    position: fixed; z-index: 90; top: 4px; left: 0; pointer-events: none;
    animation: glide 3.2s cubic-bezier(0.35, 0.05, 0.55, 1) forwards;
  }
  .sled svg { display: block; animation: bob 0.45s ease-in-out infinite alternate; filter: drop-shadow(0 2px 2px rgb(0 0 0 / 0.35)); }
  .snow {
    position: absolute; right: 60px; top: 18px; width: 70px; height: 8px; border-radius: 50%;
    background: radial-gradient(closest-side, rgb(255 255 255 / 0.75), transparent); filter: blur(2px);
  }
  @keyframes glide { from { transform: translateX(-160px); } to { transform: translateX(calc(100vw + 160px)); visibility: hidden; } }
  @keyframes bob { from { transform: translateY(0) rotate(-1deg); } to { transform: translateY(2px) rotate(1deg); } }

  .kansas {
    position: fixed; inset: 0; z-index: 85; pointer-events: none;
    backdrop-filter: sepia(1) saturate(0.7) contrast(1.05);
    animation: kansas 3.4s ease forwards;
  }
  @keyframes kansas {
    0% { opacity: 0; }
    15%, 45% { opacity: 1; }
    100% { opacity: 0; }
  }

  .vhs {
    position: fixed; inset: 0; z-index: 80; pointer-events: none; overflow: hidden;
    background: repeating-linear-gradient(to bottom, rgb(0 0 0 / 0.16) 0 1px, transparent 1px 3px);
    animation: flicker 0.18s steps(2) infinite;
  }
  .band {
    position: absolute; left: 0; right: 0; height: 60px;
    background: linear-gradient(to bottom, transparent, rgb(255 255 255 / 0.05), transparent);
    animation: tracking 7s linear infinite;
  }
  @keyframes flicker { from { opacity: 0.85; } to { opacity: 1; } }
  @keyframes tracking { from { top: -60px; } to { top: 100%; } }
  .osd {
    position: fixed; z-index: 81; pointer-events: none; color: #fff; letter-spacing: 0.08em;
    font: 700 18px/1 "Consolas", "Courier New", monospace;
    text-shadow: 2px 0 rgb(255 0 80 / 0.55), -2px 0 rgb(0 220 255 / 0.55), 0 0 6px rgb(255 255 255 / 0.4);
  }
  .corner { top: calc(var(--titlebar, 36px) + 14px); right: 22px; opacity: 0.8; }
  .big { top: 22%; left: 50%; transform: translateX(-50%); font-size: 54px; animation: osd 1.8s steps(1) forwards; }
  @keyframes osd { 0%, 20%, 40%, 60% { opacity: 1; } 10%, 30% { opacity: 0.3; } 100% { opacity: 0; } }

  /* The VHS look on artwork: a touch of bleed and over-saturated color. */
  :global(:root[data-vhs] img) {
    filter: saturate(1.35) contrast(1.08) drop-shadow(1.5px 0 rgb(255 0 80 / 0.35)) drop-shadow(-1.5px 0 rgb(0 200 255 / 0.35));
  }
</style>
