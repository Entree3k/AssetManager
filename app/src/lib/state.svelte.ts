import { call, onEngineEvent, restartEngine } from "./engine";
import { applyTheme } from "./theme";
import type { AppInfo, Config, Job, LibraryKind, LogEntry } from "./types";

export type Route =
  | { name: "home" }
  | { name: "library"; kind: LibraryKind; filter?: string }
  | { name: "item"; id: string }
  | { name: "picks" }
  | { name: "activity"; job?: number }
  | { name: "settings"; section?: string };

export interface Toast {
  id: number;
  message: string;
  tone: "ok" | "error" | "info";
  action?: { label: string; run: () => void };
}

class AppState {
  info = $state<AppInfo | null>(null);
  config = $state<Config | null>(null);
  route = $state<Route>({ name: "home" });
  history = $state<Route[]>([]);
  jobs = $state<Record<number, Job>>({});
  logs = $state<Record<number, LogEntry[]>>({});
  pending = $state(0);
  /** Bumped whenever library contents or asset status change. */
  libraryVersion = $state(0);
  toasts = $state<Toast[]>([]);
  engineDown = $state(false);
  booting = $state(true);
  bootError = $state<string | null>(null);
  searchOpen = $state(false);
  /** Web build only: the open folder browser (lib/engine.ts pickFolder). */
  folderPicker = $state<{ title: string; start: string; resolve: (path: string | null) => void } | null>(null);
  /** Remembered per kind so returning to the library keeps your place. */
  libraryState = $state<Record<string, { query: string; missing: string; sort: string; scroll: number }>>({});
  private toastId = 0;
  private libraryTimer: ReturnType<typeof setTimeout> | null = null;

  get server() {
    return this.info?.server ?? "plex";
  }

  get activeJobs(): Job[] {
    return Object.values(this.jobs)
      .filter((j) => j.status === "running" || j.status === "queued")
      .sort((a, b) => a.id - b.id);
  }

  get recentJobs(): Job[] {
    return Object.values(this.jobs).sort((a, b) => b.id - a.id);
  }

  async init() {
    await onEngineEvent((e) => this.handle(e.event, e.data));
    await this.load();
  }

  async load() {
    try {
      const [info, config, jobs] = await Promise.all([
        call<AppInfo>("app.info"),
        call<Config>("config.get"),
        call<{ jobs: Job[] }>("jobs.list"),
      ]);
      this.setInfo(info);
      this.config = config;
      this.jobs = Object.fromEntries(jobs.jobs.map((j) => [j.id, j]));
      this.engineDown = false;
      this.bootError = null;
    } catch (e) {
      this.bootError = String(e);
    } finally {
      this.booting = false;
    }
  }

  setInfo(info: AppInfo) {
    this.info = info;
    this.pending = info.pending;
    applyTheme(info.flavor, info.server);
    // The engine connects on demand; connect now (also after settings change)
    // so the sidebar status is real. The result arrives as a "connection" event.
    if (info.configured && !info.connected && !info.connection_error) call("server.connect").catch(() => {});
  }

  private handle(event: string, data: any) {
    switch (event) {
      case "job": {
        const prev = this.jobs[data.id];
        this.jobs[data.id] = data;
        if (prev && prev.status !== data.status) this.jobFinished(data);
        break;
      }
      case "log": {
        const list = (this.logs[data.job_id] ??= []);
        list.push(data);
        if (list.length > 800) list.splice(0, list.length - 800);
        break;
      }
      case "jobs_cleared":
        this.jobs = Object.fromEntries(Object.entries(this.jobs).filter(([, j]) =>
          j.status === "running" || j.status === "queued"));
        break;
      case "library":
        // Coalesce bursts (a sweep emits several) into one refresh.
        if (this.libraryTimer) clearTimeout(this.libraryTimer);
        this.libraryTimer = setTimeout(() => this.libraryVersion++, 250);
        break;
      case "connection":
        if (this.info) this.info = { ...this.info, connected: data.connected, connection_error: data.error };
        break;
      case "pending":
        this.pending = data.count;
        break;
      case "config":
        this.setInfo(data);
        call<Config>("config.get").then((c) => (this.config = c));
        this.libraryVersion++;
        break;
      case "exit":
        this.engineDown = true;
        break;
      case "ready":
        if (this.engineDown) this.load();
        this.engineDown = false;
        break;
    }
  }

  private jobFinished(job: Job) {
    if (job.status === "done") {
      const notices = job.counts.error ? ` · ${job.counts.error} error${job.counts.error === 1 ? "" : "s"}` : "";
      this.toast(`${job.title} — done${notices}`, job.counts.error ? "info" : "ok", {
        label: "View", run: () => this.go({ name: "activity", job: job.id }),
      });
    } else if (job.status === "failed") {
      this.toast(`${job.title} — ${job.error ?? "failed"}`, "error", {
        label: "Details", run: () => this.go({ name: "activity", job: job.id }),
      });
    }
  }

  go(route: Route) {
    const same = JSON.stringify(route) === JSON.stringify(this.route);
    if (same) return;
    this.history = [...this.history.slice(-30), this.route];
    this.route = route;
  }

  back() {
    const prev = this.history.at(-1);
    if (!prev) return this.go({ name: "home" });
    this.history = this.history.slice(0, -1);
    this.route = prev;
  }

  toast(message: string, tone: Toast["tone"] = "info", action?: Toast["action"]) {
    const id = ++this.toastId;
    this.toasts = [...this.toasts.slice(-3), { id, message, tone, action }];
    setTimeout(() => this.dismiss(id), tone === "error" ? 9000 : 5000);
  }

  dismiss(id: number) {
    this.toasts = this.toasts.filter((t) => t.id !== id);
  }

  /** Start an engine job and say so. */
  async start(method: string, params: Record<string, unknown>, quiet = false): Promise<Job | null> {
    try {
      const { job } = await call<{ job: Job }>(method, params);
      this.jobs[job.id] = job;
      if (!quiet) this.toast(`Started: ${job.title}`, "info", {
        label: "Watch", run: () => this.go({ name: "activity", job: job.id }),
      });
      return job;
    } catch (e) {
      this.toast(String(e), "error");
      return null;
    }
  }

  async saveConfig(patch: Partial<Config>) {
    const info = await call<AppInfo>("config.save", { config: patch });
    this.setInfo(info);
    this.config = await call<Config>("config.get");
    return info;
  }

  async restart() {
    await restartEngine();
    await this.load();
  }
}

export const app = new AppState();
