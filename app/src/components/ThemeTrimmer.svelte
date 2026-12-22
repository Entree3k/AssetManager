<script lang="ts">
  import { untrack } from "svelte";
  import { Check, Pause, Play, RotateCcw, Scissors } from "@lucide/svelte";
  import Modal from "./Modal.svelte";
  import type { ThemeTrim } from "../lib/types";

  interface Props {
    title: string;
    /** Playable URL of the full song (the kept original once trimmed). */
    src: string;
    trim: ThemeTrim | null;
    onsave: (cut: { start: number; end: number; fade_in: number; fade_out: number }) => void;
    onrestore: () => void;
    onclose: () => void;
  }
  let { title, src, trim, onsave, onrestore, onclose }: Props = $props();

  const BARS = 140;
  const FADES = [0, 0.5, 1, 2, 3, 5];

  let audio: HTMLAudioElement | undefined = $state();
  let length = $state(0);
  let position = $state(0);
  let playing = $state(false);
  // The last trim seeds the handles; edits are local from then on.
  const last = untrack(() => trim);
  let start = $state(last?.start ?? 0);
  let end = $state(last?.end ?? 0);
  let fadeIn = $state(last?.fade_in ?? 0);
  let fadeOut = $state(last?.fade_out ?? 0);
  /** Peak per bar, 0–1; placeholder shapes until the real waveform is decoded. */
  let peaks = $state<number[]>(Array.from({ length: BARS }, (_, i) => 0.25 + Math.abs(Math.sin(i * 1.7)) * 0.5));
  let decoded = $state(false);

  function loaded() {
    length = audio?.duration ?? 0;
    if (!trim || end <= 0 || end > length) end = length;
    start = Math.min(start, Math.max(0, end - 1));
  }

  // The real waveform: decode the file once (falls back to the placeholder).
  $effect(() => {
    const url = src;
    let cancelled = false;
    (async () => {
      try {
        const data = await (await fetch(url)).arrayBuffer();
        const ctx = new AudioContext();
        const buffer = await ctx.decodeAudioData(data);
        ctx.close();
        const channel = buffer.getChannelData(0);
        const step = Math.max(1, Math.floor(channel.length / BARS));
        const out: number[] = [];
        for (let b = 0; b < BARS; b++) {
          let peak = 0;
          for (let i = b * step, stop = Math.min(channel.length, i + step); i < stop; i += 16) peak = Math.max(peak, Math.abs(channel[i]));
          out.push(peak);
        }
        const max = Math.max(...out, 0.01);
        if (!cancelled) {
          peaks = out.map((p) => Math.max(0.04, p / max));
          decoded = true;
        }
      } catch {
        /* keep the placeholder */
      }
    })();
    return () => (cancelled = true);
  });

  // ------------------------------------------------------------- dragging
  let track: HTMLDivElement | undefined = $state();
  let dragging = $state<"start" | "end" | null>(null);

  function timeAt(clientX: number) {
    if (!track || !length) return 0;
    const rect = track.getBoundingClientRect();
    return Math.min(length, Math.max(0, ((clientX - rect.left) / rect.width) * length));
  }

  function grab(handle: "start" | "end", e: PointerEvent) {
    e.stopPropagation();
    dragging = handle;
    (e.currentTarget as HTMLElement).setPointerCapture(e.pointerId);
  }

  function move(e: PointerEvent) {
    if (!dragging) return;
    const t = round(timeAt(e.clientX));
    if (dragging === "start") start = Math.min(t, end - 1);
    else end = Math.max(t, start + 1);
  }

  function seekTrack(e: PointerEvent) {
    if (dragging || !audio) return;
    audio.currentTime = timeAt(e.clientX);
  }

  function nudge(handle: "start" | "end", e: KeyboardEvent) {
    const step = e.shiftKey ? 1 : 0.1;
    const d = e.key === "ArrowLeft" ? -step : e.key === "ArrowRight" ? step : 0;
    if (!d) return;
    e.preventDefault();
    if (handle === "start") start = round(Math.min(Math.max(0, start + d), end - 1));
    else end = round(Math.max(Math.min(length, end + d), start + 1));
  }

  const round = (t: number) => Math.round(t * 10) / 10;
  const pct = (t: number) => (length ? (t / length) * 100 : 0);

  // ------------------------------------------------------------- preview
  /** Previewing plays only the kept part, with the fades applied by volume. */
  let previewing = $state(false);

  function preview(from = start) {
    if (!audio) return;
    previewing = true;
    audio.currentTime = from;
    audio.play();
  }

  function stop() {
    audio?.pause();
    previewing = false;
    if (audio) audio.volume = 1;
  }

  function tick() {
    if (!audio) return;
    position = audio.currentTime;
    if (!previewing) return;
    if (position >= end) {
      stop();
      return;
    }
    const intoFade = fadeIn ? (position - start) / fadeIn : 1;
    const outOfFade = fadeOut ? (end - position) / fadeOut : 1;
    audio.volume = Math.min(1, Math.max(0, Math.min(intoFade, outOfFade)));
  }

  function toggle() {
    if (playing) stop();
    else preview(position >= start && position < end - 0.5 ? position : start);
  }

  // ------------------------------------------------------------ editing
  function fmt(t: number) {
    const m = Math.floor(t / 60);
    const s = t - m * 60;
    return `${m}:${s < 10 ? "0" : ""}${s.toFixed(1)}`;
  }

  function parse(text: string): number | null {
    const m = text.trim().match(/^(?:(\d+):)?(\d+(?:\.\d+)?)$/);
    return m ? Number(m[1] ?? 0) * 60 + Number(m[2]) : null;
  }

  function setStart(text: string) {
    const t = parse(text);
    if (t !== null) start = round(Math.min(Math.max(0, t), end - 1));
  }

  function setEnd(text: string) {
    const t = parse(text);
    if (t !== null) end = round(Math.max(Math.min(length, t), start + 1));
  }

  const kept = $derived(Math.max(0, end - start));
  const fadesFit = $derived(fadeIn + fadeOut <= kept);
  const unchanged = $derived(
    trim ? start === trim.start && end === trim.end && fadeIn === trim.fade_in && fadeOut === trim.fade_out
      : start <= 0 && length - end < 0.05 && !fadeIn && !fadeOut,
  );
</script>

<Modal title="Trim theme · {title}" subtitle="Keep the part you want. The full song is kept, so you can change this later." width={880} onclose={() => { stop(); onclose(); }}>
  <audio bind:this={audio} {src} preload="auto" onloadedmetadata={loaded} ontimeupdate={tick}
    onplay={() => (playing = true)} onpause={() => (playing = false)} onended={stop}></audio>

  <div class="editor">
    <div class="track" bind:this={track} onpointerdown={seekTrack} onpointermove={move}
      onpointerup={() => (dragging = null)} role="presentation" class:ready={length > 0}>
      <div class="bars" class:decoded>
        {#each peaks as p, i}
          {@const t = ((i + 0.5) / BARS) * length}
          <span style:height="{p * 100}%" class:kept={t >= start && t <= end}></span>
        {/each}
      </div>
      {#if length}
        <div class="shade" style:left="0" style:width="{pct(start)}%"></div>
        <div class="shade" style:left="{pct(end)}%" style:right="0"></div>
        <div class="selection" style:left="{pct(start)}%" style:width="{pct(end) - pct(start)}%">
          {#if fadeIn}<span class="fade in" style:width="{(fadeIn / kept) * 100}%"></span>{/if}
          {#if fadeOut}<span class="fade out" style:width="{(fadeOut / kept) * 100}%"></span>{/if}
        </div>
        <div class="playhead" style:left="{pct(position)}%"></div>
        <button class="handle" style:left="{pct(start)}%" aria-label="Start" title="Drag, or use ← → (Shift for 1s)"
          onpointerdown={(e) => grab("start", e)} onkeydown={(e) => nudge("start", e)}></button>
        <button class="handle" style:left="{pct(end)}%" aria-label="End" title="Drag, or use ← → (Shift for 1s)"
          onpointerdown={(e) => grab("end", e)} onkeydown={(e) => nudge("end", e)}></button>
      {/if}
    </div>
    <div class="scale faint small mono"><span>0:00</span><span>{fmt(position)}</span><span>{fmt(length)}</span></div>

    <div class="controls">
      <button class="play" onclick={toggle} disabled={!length} aria-label={playing ? "Stop" : "Preview"}>
        {#if playing}<Pause size={18} fill="currentColor" />{:else}<Play size={18} fill="currentColor" />{/if}
      </button>
      <div class="field">
        <span class="faint small">Start</span>
        <div class="row">
          {#key start}<input class="input mono" value={fmt(start)} onchange={(e) => setStart(e.currentTarget.value)} aria-label="Start time" />{/key}
          <button class="btn sm ghost" onclick={() => setStart(String(position))} disabled={!length} title="Start where the playhead is">Here</button>
        </div>
      </div>
      <div class="field">
        <span class="faint small">End</span>
        <div class="row">
          {#key end}<input class="input mono" value={fmt(end)} onchange={(e) => setEnd(e.currentTarget.value)} aria-label="End time" />{/key}
          <button class="btn sm ghost" onclick={() => setEnd(String(position))} disabled={!length} title="End where the playhead is">Here</button>
        </div>
      </div>
      <label class="field">
        <span class="faint small">Fade in</span>
        <select class="input" bind:value={fadeIn}>{#each FADES as f}<option value={f}>{f ? `${f}s` : "Off"}</option>{/each}</select>
      </label>
      <label class="field">
        <span class="faint small">Fade out</span>
        <select class="input" bind:value={fadeOut}>{#each FADES as f}<option value={f}>{f ? `${f}s` : "Off"}</option>{/each}</select>
      </label>
    </div>
    <div class="row quick">
      <span class="faint small">Preview</span>
      <button class="btn sm" onclick={() => preview(start)} disabled={!length}>From the start</button>
      <button class="btn sm" onclick={() => preview(Math.max(start, end - 6))} disabled={!length}>The ending</button>
    </div>
  </div>

  {#snippet footer()}
    <span class="grow small" class:warn={!fadesFit}>
      {#if !fadesFit}The fades are longer than the part you're keeping.
      {:else}<strong>{fmt(kept)}</strong> <span class="faint">of {fmt(length)} kept{trim ? " · trimmed before" : ""}</span>{/if}
    </span>
    {#if trim}
      <button class="btn ghost" onclick={() => { stop(); onrestore(); }} title="Put the full song back as theme.mp3"><RotateCcw size={15} /> Restore full song</button>
    {/if}
    <button class="btn" onclick={() => { stop(); onclose(); }}>Cancel</button>
    <button class="btn primary" disabled={!length || !fadesFit || unchanged}
      onclick={() => { stop(); onsave({ start, end, fade_in: fadeIn, fade_out: fadeOut }); }}>
      <Scissors size={15} /> Save trimmed theme
    </button>
  {/snippet}
</Modal>

<style>
  .editor { display: grid; gap: 14px; }
  .track { position: relative; height: 120px; border-radius: 10px; background: var(--ctp-mantle); cursor: pointer; touch-action: none; user-select: none; }
  .bars { position: absolute; inset: 10px 0; display: flex; align-items: center; gap: 2px; padding: 0 2px; opacity: 0.5; transition: opacity 0.3s; }
  .bars.decoded { opacity: 1; }
  .bars span { flex: 1; border-radius: 2px; background: var(--ctp-overlay0); min-height: 2px; }
  .bars span.kept { background: var(--accent); }
  .shade { position: absolute; top: 0; bottom: 0; background: color-mix(in srgb, var(--ctp-crust) 55%, transparent); pointer-events: none; }
  .shade:first-of-type { border-radius: 10px 0 0 10px; }
  .selection { position: absolute; top: 0; bottom: 0; border-top: 2px solid var(--accent); border-bottom: 2px solid var(--accent); pointer-events: none; }
  .fade { position: absolute; top: 0; bottom: 0; }
  .fade.in { left: 0; background: linear-gradient(to right, color-mix(in srgb, var(--ctp-crust) 50%, transparent), transparent); }
  .fade.out { right: 0; background: linear-gradient(to left, color-mix(in srgb, var(--ctp-crust) 50%, transparent), transparent); }
  .playhead { position: absolute; top: -4px; bottom: -4px; width: 2px; margin-left: -1px; background: var(--text); pointer-events: none; border-radius: 1px; }
  .handle {
    position: absolute; top: -6px; bottom: -6px; width: 14px; margin-left: -7px; padding: 0; border: 0; border-radius: 5px;
    background: var(--accent); cursor: ew-resize; box-shadow: var(--shadow-md);
  }
  .handle::after { content: ""; position: absolute; left: 50%; top: 50%; width: 2px; height: 22px; margin: -11px 0 0 -1px; border-radius: 1px; background: var(--on-accent); opacity: 0.7; }
  .handle:focus-visible { outline: 2px solid var(--text); outline-offset: 2px; }
  .scale { display: flex; justify-content: space-between; margin-top: -6px; }
  .controls { display: flex; align-items: flex-end; gap: 16px; flex-wrap: wrap; }
  .play { width: 44px; height: 44px; flex: none; border-radius: 50%; border: 0; display: grid; place-items: center; background: var(--accent); color: var(--on-accent); cursor: pointer; }
  .play:disabled { opacity: 0.5; cursor: default; }
  .field { display: grid; gap: 5px; }
  .field .row { gap: 4px; }
  .field input { width: 92px; height: 36px; }
  .field select { width: 88px; height: 36px; }
  .quick { gap: 8px; }
  .grow { flex: 1; }
  .warn { color: var(--warn); }
</style>
