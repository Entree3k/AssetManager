<script lang="ts">
  import { X } from "@lucide/svelte";
  let { value = $bindable(), placeholder = "Add a word and press Enter" }: { value: string[]; placeholder?: string } = $props();
  let text = $state("");

  function add() {
    const words = text.split(",").map((w) => w.trim()).filter(Boolean);
    if (words.length) value = [...new Set([...value, ...words])];
    text = "";
  }

  function key(e: KeyboardEvent) {
    if (e.key === "Enter" || e.key === ",") { e.preventDefault(); add(); }
    else if (e.key === "Backspace" && !text && value.length) value = value.slice(0, -1);
  }
</script>

<div class="kw">
  {#each value as word (word)}
    <span class="tag">{word}<button onclick={() => (value = value.filter((w) => w !== word))} aria-label="Remove {word}"><X size={12} /></button></span>
  {/each}
  <input bind:value={text} onkeydown={key} onblur={add} {placeholder} />
</div>

<style>
  .kw {
    display: flex; flex-wrap: wrap; gap: 6px; align-items: center; min-height: 38px; padding: 5px 8px;
    border-radius: 10px; border: 1px solid var(--border); background: var(--bg-sunken);
  }
  .kw:focus-within { border-color: var(--accent); box-shadow: 0 0 0 3px var(--accent-soft); }
  .tag { display: inline-flex; align-items: center; gap: 4px; height: 24px; padding: 0 4px 0 9px; border-radius: 999px; background: var(--surface-hover); font-size: 12.5px; font-weight: 550; }
  .tag button { border: 0; background: none; color: var(--text-3); cursor: pointer; display: grid; padding: 2px; border-radius: 50%; }
  .tag button:hover { color: var(--text); }
  input { flex: 1; min-width: 140px; border: 0; outline: 0; background: none; height: 26px; }
</style>
