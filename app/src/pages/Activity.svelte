<script lang="ts">
  import { Activity, CircleCheckBig, CircleX, Clock, Copy, LoaderCircle, Square, Trash } from "@lucide/svelte";
  import ProgressBar from "../components/ProgressBar.svelte";
  import { call } from "../lib/engine";
  import { ago, jobPercent } from "../lib/format";
  import { app } from "../lib/state.svelte";
  import type { Job, LogEntry } from "../lib/types";

  let selectedId = $state<number | null>(app.route.name === "activity" ? app.route.job ?? null : null);
  let history = $state<LogEntry[]>([]);
  let filter = $state<"all" | "ok" | "warn" | "error">("all");
  let logBox: HTMLDivElement | undefined = $state();
  let follow = $state(true);

  const jobs = $derived(app.recentJobs);
  const selected = $derived(jobs.find((j) => j.id === selectedId) ?? jobs[0] ?? null);

  // Full history from the engine, then live lines from events.
  $effect(() => {
    const id = selected?.id;
    if (!id) return;
    history = [];
    call<Job>("jobs.get", { id }).then((j) => (history = j.logs ?? [])).catch(() => {});
  });

  const lines = $derived.by(() => {
    if (!selected) return [];
    const live = app.logs[selected.id] ?? [];
    const seen = new Set(history.map((l) => `${l.time}|${l.message}`));
    const merged = [...history, ...live.filter((l) => !seen.has(`${l.time}|${l.message}`))];
    return merged.filter((l) => l.level !== "debug" && (filter === "all" || l.level === filter));
  });

  $effect(() => {
    lines.length;
    if (follow && logBox) queueMicrotask(() => logBox!.scrollTo({ top: logBox!.scrollHeight }));
  });

  function onScroll() {
    if (!logBox) return;
    follow = logBox.scrollTop + logBox.clientHeight >= logBox.scrollHeight - 30;
  }

  function copy() {
    navigator.clipboard.writeText(lines.map((l) => `${l.time} [${l.level.toUpperCase()}] ${l.message}`).join("\n"));
    app.toast("Log copied to clipboard", "ok");
  }

  function elapsed(job: Job) {
    const end = job.finished_at ?? Date.now() / 1000;
    const s = Math.max(0, Math.round(end - (job.started_at ?? end)));
    return `${Math.floor(s / 60)}:${String(s % 60).padStart(2, "0")}`;
  }

  // Tick the running timers.
  let now = $state(Date.now());
  $effect(() => {
    const t = setInterval(() => (now = Date.now()), 1000);
    return () => clearInterval(t);
  });
</script>

<div class="activity">
  <aside class="list">
    <div class="list-head">
      <div><h1>Activity</h1><p class="muted small">{app.activeJobs.length ? `${app.activeJobs.length} running` : "Nothing running"}</p></div>
      <button class="btn ghost sm" onclick={() => call("jobs.clear")} title="Remove finished tasks"><Trash size={14} /> Clear</button>
    </div>
    <div class="jobs">
      {#each jobs as job (job.id)}
        <button class="job" class:active={job.id === selected?.id} onclick={() => (selectedId = job.id)}>
          <span class="status {job.status}">
            {#if job.status === "running"}<LoaderCircle size={16} class="spin" />
            {:else if job.status === "queued"}<Clock size={16} />
            {:else if job.status === "done"}<CircleCheckBig size={16} />
            {:else if job.status === "failed"}<CircleX size={16} />
            {:else}<Square size={14} />{/if}
          </span>
          <span class="col tight grow">
            <strong class="truncate">{job.title}</strong>
            <span class="faint small truncate">{job.detail}{#if job.status !== "running" && job.finished_at} · {ago(job.finished_at)}{/if}</span>
            {#if job.status === "running"}<ProgressBar value={jobPercent(job) ?? 0} total={100} indeterminate={jobPercent(job) == null} height={4} />{/if}
          </span>
        </button>
      {:else}
        <div class="empty muted small">Downloads, scans and library refreshes show up here.</div>
      {/each}
    </div>
  </aside>

  <section class="detail">
    {#if selected}
      {@const _ = now}
      <div class="detail-head">
        <div class="col tight">
          <span class="eyebrow">{selected.kind} · {selected.lane === "quick" ? "single title" : "library task"}</span>
          <h2>{selected.title}</h2>
        </div>
        <div class="row">
          {#if selected.status === "running" || selected.status === "queued"}
            <button class="btn danger" onclick={() => call("jobs.cancel", { id: selected.id })}><Square size={14} /> Stop</button>
          {/if}
        </div>
      </div>

      <div class="stats">
        <div class="stat"><span class="faint small">Progress</span><strong>{selected.total ? `${selected.done.toLocaleString()} / ${selected.total.toLocaleString()}` : "—"}</strong></div>
        <div class="stat"><span class="faint small">Elapsed</span><strong class="mono">{elapsed(selected)}</strong></div>
        <div class="stat ok"><span class="faint small">Saved</span><strong>{selected.counts.ok.toLocaleString()}</strong></div>
        <div class="stat warn"><span class="faint small">Notices</span><strong>{selected.counts.warn.toLocaleString()}</strong></div>
        <div class="stat err"><span class="faint small">Errors</span><strong>{selected.counts.error.toLocaleString()}</strong></div>
      </div>
      {#if selected.status === "running"}
        <ProgressBar value={jobPercent(selected) ?? 0} total={100} indeterminate={jobPercent(selected) == null} height={8} />
      {/if}
      {#if selected.error}<div class="card failure"><CircleX size={18} /> {selected.error}</div>{/if}

      <div class="log-tools">
        <div class="row">
          {#each [["all", "All"], ["ok", "Saved"], ["warn", "Notices"], ["error", "Errors"]] as [key, label]}
            <button class="chip" class:active={filter === key} onclick={() => (filter = key as typeof filter)}>{label}</button>
          {/each}
        </div>
        <button class="btn ghost sm" onclick={copy}><Copy size={14} /> Copy</button>
      </div>
      <div class="log" bind:this={logBox} onscroll={onScroll}>
        {#each lines as line, i (i)}
          <div class="line {line.level}"><span class="t">{line.time}</span><span class="m">{line.message}</span></div>
        {:else}
          <div class="faint small pad">No log lines{filter !== "all" ? " for this filter" : " yet"}.</div>
        {/each}
      </div>
    {:else}
      <div class="nothing">
        <div class="nothing-icon"><Activity size={28} /></div>
        <h2>No tasks yet</h2>
        <p class="muted">Start a download from Home, a library, or any title.</p>
      </div>
    {/if}
  </section>
</div>

<style>
  .activity { height: 100%; display: grid; grid-template-columns: 340px 1fr; min-height: 0; }
  .list { border-right: 1px solid var(--border); display: flex; flex-direction: column; min-height: 0; background: color-mix(in srgb, var(--bg-sunken) 50%, transparent); }
  .list-head { display: flex; align-items: flex-end; justify-content: space-between; padding: 28px 18px 16px 22px; }
  .list-head p { margin: 4px 0 0; }
  .jobs { flex: 1; overflow-y: auto; padding: 0 10px 20px; display: flex; flex-direction: column; gap: 4px; }
  .job { display: flex; gap: 12px; align-items: flex-start; padding: 11px 12px; border-radius: 12px; border: 1px solid transparent; background: none; text-align: left; cursor: pointer; }
  .job:hover { background: var(--surface-hover); }
  .job.active { background: var(--surface); border-color: var(--border-strong); box-shadow: var(--shadow-sm); }
  .status { display: grid; margin-top: 1px; color: var(--text-3); }
  .status.running { color: var(--accent); }
  .status.done { color: var(--ok); }
  .status.failed { color: var(--danger); }
  .tight { gap: 4px; min-width: 0; }
  .grow { flex: 1; }
  .empty { padding: 20px 14px; }
  .detail { display: flex; flex-direction: column; gap: 16px; padding: 28px 36px 24px; min-width: 0; min-height: 0; }
  .detail-head { display: flex; align-items: flex-end; justify-content: space-between; gap: 16px; }
  .stats { display: grid; grid-template-columns: repeat(5, 1fr); gap: 12px; }
  .stat { display: grid; gap: 4px; padding: 12px 14px; border-radius: 12px; background: var(--surface); border: 1px solid var(--border); }
  .stat strong { font-size: 18px; font-variant-numeric: tabular-nums; }
  .stat.ok strong { color: var(--ok); }
  .stat.warn strong { color: var(--warn); }
  .stat.err strong { color: var(--danger); }
  .failure { display: flex; gap: 10px; align-items: center; padding: 12px 14px; color: var(--danger); border-color: color-mix(in srgb, var(--danger) 40%, transparent); }
  .log-tools { display: flex; align-items: center; justify-content: space-between; }
  .log { flex: 1; min-height: 200px; overflow-y: auto; border-radius: 14px; background: var(--bg-deep); border: 1px solid var(--border); padding: 10px 0; font-family: "Cascadia Code", "JetBrains Mono", Consolas, monospace; font-size: 12.5px; }
  .line { display: flex; gap: 14px; padding: 2px 16px; line-height: 1.6; }
  .line:hover { background: var(--surface); }
  .t { color: var(--text-3); flex: none; }
  .m { white-space: pre-wrap; word-break: break-word; }
  .ok .m { color: var(--ok); }
  .warn .m { color: var(--warn); }
  .error .m { color: var(--danger); }
  .pad { padding: 8px 16px; }
  .nothing { height: 100%; display: grid; place-content: center; justify-items: center; gap: 10px; text-align: center; }
  .nothing p { margin: 0; }
  .nothing-icon { width: 64px; height: 64px; border-radius: 18px; display: grid; place-items: center; background: var(--accent-soft); color: var(--accent); }
</style>
