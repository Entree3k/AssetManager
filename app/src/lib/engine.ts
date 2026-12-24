// Bridge to the Python engine through the Rust shell.
// Web builds (VITE_TARGET=web, the Docker image) talk to web.py over HTTP instead;
// any other plain browser (UI work) gets a mock engine.
import type { UnlistenFn } from "@tauri-apps/api/event";

export const inTauri = typeof window !== "undefined" && "__TAURI_INTERNALS__" in window;
export const inWeb = !inTauri && import.meta.env.VITE_TARGET === "web";

async function webCall<T>(method: string, params: Record<string, unknown>): Promise<T> {
  const res = await fetch("api/call", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ method, params }),
  });
  const body = await res.json().catch(() => ({ error: { message: `Server error (HTTP ${res.status})` } }));
  if (body.error) throw body.error.message;
  return body.result as T;
}

export interface EngineEvent {
  event: string;
  data: any;
}

let mock: typeof import("./mock") | null = null;
async function mockEngine() {
  mock ??= await import("./mock");
  return mock;
}

export async function call<T = any>(method: string, params: Record<string, unknown> = {}): Promise<T> {
  if (inWeb) return webCall<T>(method, params);
  if (!inTauri) return (await mockEngine()).call(method, params) as Promise<T>;
  const { invoke } = await import("@tauri-apps/api/core");
  return invoke<T>("engine_call", { method, params });
}

export async function onEngineEvent(handler: (e: EngineEvent) => void): Promise<UnlistenFn> {
  if (inWeb) {
    // EventSource reconnects by itself; the server greets each connection with "ready".
    const source = new EventSource("api/events");
    source.onmessage = (e) => handler(JSON.parse(e.data));
    source.onerror = () => handler({ event: "exit", data: null });
    return () => source.close();
  }
  if (!inTauri) return (await mockEngine()).subscribe(handler);
  const { listen } = await import("@tauri-apps/api/event");
  return listen<EngineEvent>("engine", (e) => handler(e.payload));
}

/** Shell events other than the engine's (e.g. "youtube-account"). */
export async function onShellEvent<T = any>(name: string, handler: (data: T) => void): Promise<UnlistenFn> {
  if (!inTauri) return () => {};
  const { listen } = await import("@tauri-apps/api/event");
  return listen<T>(name, (e) => handler(e.payload));
}

export async function restartEngine(): Promise<void> {
  if (!inTauri) return;
  const { invoke } = await import("@tauri-apps/api/core");
  await invoke("engine_restart");
}

export async function shell<T = any>(command: string, args: Record<string, unknown> = {}): Promise<T | null> {
  if (inWeb) return webCall<T>(command, args); // web.py answers the shell's commands
  if (!inTauri) return null;
  const { invoke } = await import("@tauri-apps/api/core");
  return invoke<T>(command, args);
}

let convert: ((path: string, protocol?: string) => string) | null = null;
if (inTauri) {
  import("@tauri-apps/api/core").then((m) => (convert = m.convertFileSrc));
}

/** URL for an image/audio source served by the Rust `thumb` protocol. */
export function media(source: string | null | undefined): string {
  if (!source) return "";
  if (source.startsWith("data:") || source.startsWith("blob:")) return source;
  const spec = source.startsWith("/") ? `srv:${source}` : source;
  if (inWeb) return `thumb/${encodeURIComponent(spec)}`;
  if (!inTauri) return source.startsWith("http") ? source : "";
  if (convert) return convert(spec, "thumb");
  const encoded = encodeURIComponent(spec);
  return navigator.userAgent.includes("Windows")
    ? `http://thumb.localhost/${encoded}`
    : `thumb://localhost/${encoded}`;
}

export function localFile(path: string | null | undefined): string {
  return path ? media(`file:${path}`) : "";
}

export async function openPath(path: string) {
  if (!inTauri) return;
  const { openPath } = await import("@tauri-apps/plugin-opener");
  await openPath(path);
}

export async function revealPath(path: string) {
  if (!inTauri) return;
  const { revealItemInDir } = await import("@tauri-apps/plugin-opener");
  await revealItemInDir(path);
}

export async function openUrl(url: string) {
  if (!inTauri) {
    window.open(url, "_blank");
    return;
  }
  const { openUrl } = await import("@tauri-apps/plugin-opener");
  await openUrl(url);
}

export async function pickFolder(title: string, start?: string): Promise<string | null> {
  if (inWeb) {
    // Browses the container's folders (components/FolderBrowser.svelte).
    const { app } = await import("./state.svelte");
    return new Promise((resolve) => (app.folderPicker = { title, start: start || "", resolve }));
  }
  if (!inTauri) return null;
  const { open } = await import("@tauri-apps/plugin-dialog");
  const result = await open({ directory: true, title, defaultPath: start || undefined });
  return typeof result === "string" ? result : null;
}

export async function pickFile(title: string): Promise<string | null> {
  if (inWeb) return window.prompt(`${title} (path inside the container)`) || null;
  if (!inTauri) return null;
  const { open } = await import("@tauri-apps/plugin-dialog");
  const result = await open({ directory: false, title });
  return typeof result === "string" ? result : null;
}

export async function windowAction(action: "minimize" | "toggleMaximize" | "close" | "isMaximized") {
  if (!inTauri) return false;
  const { getCurrentWindow } = await import("@tauri-apps/api/window");
  const win = getCurrentWindow();
  if (action === "isMaximized") return win.isMaximized();
  await win[action]();
  return false;
}
