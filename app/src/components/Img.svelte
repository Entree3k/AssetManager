<script lang="ts">
  // Image that fades in when loaded and degrades to a tinted placeholder.
  interface Props {
    src: string;
    alt?: string;
    fit?: "cover" | "contain";
    label?: string;
    class?: string;
    eager?: boolean;
    onerror?: () => void;
  }
  let { src, alt = "", fit = "cover", label = "", class: cls = "", eager = false, onerror }: Props = $props();
  let loaded = $state(false);
  let failed = $state(false);

  $effect(() => {
    src;
    loaded = false;
    failed = !src;
  });

  const initials = $derived(
    label.split(/\s+/).filter(Boolean).slice(0, 2).map((w) => w[0]?.toUpperCase()).join(""),
  );
</script>

<div class="img {cls}" class:loaded class:failed>
  {#if !failed}
    <img
      {src}
      {alt}
      loading={eager ? "eager" : "lazy"}
      decoding="async"
      draggable="false"
      style:object-fit={fit}
      onload={() => (loaded = true)}
      onerror={() => { failed = true; onerror?.(); }}
    />
  {/if}
  {#if failed && label}
    <div class="fallback"><span>{initials}</span></div>
  {/if}
</div>

<style>
  .img { position: relative; overflow: hidden; background: var(--ctp-surface0); width: 100%; height: 100%; }
  .img:not(.loaded):not(.failed) {
    background: linear-gradient(100deg, var(--ctp-surface0) 30%, color-mix(in srgb, var(--ctp-surface1) 80%, transparent) 50%, var(--ctp-surface0) 70%);
    background-size: 300% 100%; animation: shimmer 1.6s linear infinite;
  }
  img { width: 100%; height: 100%; opacity: 0; transition: opacity 0.45s var(--ease); }
  .loaded img { opacity: 1; }
  .fallback {
    position: absolute; inset: 0; display: grid; place-items: center;
    background: linear-gradient(150deg, color-mix(in srgb, var(--accent) 22%, var(--ctp-surface0)), var(--ctp-surface0) 60%);
  }
  .fallback span { font-size: 28px; font-weight: 700; color: var(--text-3); letter-spacing: 0.04em; }
</style>
