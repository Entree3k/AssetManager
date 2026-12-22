// A stand-in engine for working on the UI in a normal browser (`npm run dev`).
// Never used inside the desktop app.
import { seasonsComplete } from "./assets";
import type { EngineEvent } from "./engine";
import type { Job, MediaItem } from "./types";

const listeners = new Set<(e: EngineEvent) => void>();
export function subscribe(handler: (e: EngineEvent) => void) {
  listeners.add(handler);
  return () => listeners.delete(handler);
}
const emit = (event: string, data: unknown) => listeners.forEach((l) => l({ event, data }));

const HUES = [
  ["#f5c2e7", "#cba6f7"], ["#fab387", "#f38ba8"], ["#a6e3a1", "#94e2d5"], ["#89b4fa", "#b4befe"],
  ["#f9e2af", "#fab387"], ["#74c7ec", "#89dceb"], ["#eba0ac", "#f5e0dc"], ["#cba6f7", "#89b4fa"],
];
const WORDS = ["Midnight", "Harbor", "Echoes", "Paper", "Kingdom", "Static", "Northern", "Lights", "Velvet",
  "Signal", "Garden", "Iron", "Summer", "Orbit", "Tidal", "Hollow", "Silver", "Atlas", "Ember", "Quiet",
  "Glass", "Frontier", "Wild", "Cinder", "Lantern", "Vapor", "Paragon", "Driftwood", "Nova", "Meridian"];
const GENRES = ["Drama", "Sci-Fi", "Comedy", "Thriller", "Adventure", "Mystery", "Animation", "Romance"];

function rand(seed: number) {
  let s = seed;
  return () => ((s = (s * 9301 + 49297) % 233280) / 233280);
}

function svg(w: number, h: number, body: string) {
  return `data:image/svg+xml;utf8,${encodeURIComponent(
    `<svg xmlns='http://www.w3.org/2000/svg' width='${w}' height='${h}' viewBox='0 0 ${w} ${h}'>${body}</svg>`)}`;
}

function poster(title: string, i: number) {
  const [a, b] = HUES[i % HUES.length];
  const r = rand(i + 7);
  const circles = Array.from({ length: 3 }, () =>
    `<circle cx='${(r() * 300).toFixed(0)}' cy='${(r() * 330).toFixed(0)}' r='${(40 + r() * 90).toFixed(0)}' fill='white' opacity='${(0.08 + r() * 0.12).toFixed(2)}'/>`).join("");
  const words = title.split(" ");
  const text = words.map((w, n) => `<text x='24' y='${370 + n * 40}' font-family='Georgia, serif' font-size='34' font-weight='700' fill='#11111b' opacity='.85'>${w}</text>`).join("");
  return svg(300, 450, `<defs><linearGradient id='g' x1='0' y1='0' x2='1' y2='1'><stop offset='0' stop-color='${a}'/><stop offset='1' stop-color='${b}'/></linearGradient></defs><rect width='300' height='450' fill='url(#g)'/>${circles}${text}`);
}

function art(i: number) {
  const [a, b] = HUES[(i + 3) % HUES.length];
  const r = rand(i + 99);
  const hills = Array.from({ length: 4 }, (_, n) =>
    `<path d='M0 ${560 + n * 60} Q ${400 + r() * 400} ${380 + n * 70 - r() * 120} 1600 ${520 + n * 50} V900 H0Z' fill='#11111b' opacity='${0.18 + n * 0.14}'/>`).join("");
  return svg(1600, 900, `<defs><linearGradient id='s' x1='0' y1='0' x2='1' y2='1'><stop offset='0' stop-color='${a}'/><stop offset='1' stop-color='${b}'/></linearGradient></defs><rect width='1600' height='900' fill='url(#s)'/><circle cx='${1100 + r() * 300}' cy='260' r='120' fill='white' opacity='.35'/>${hills}`);
}

function makeItems(type: "movie" | "show", count: number, offset: number): MediaItem[] {
  return Array.from({ length: count }, (_, n) => {
    const i = n + offset;
    const r = rand(i * 13 + 5);
    const title = `${WORDS[i % WORDS.length]} ${WORDS[(i * 7 + 3) % WORDS.length]}`;
    const flags: MediaItem["assets"] = {};
    if (r() > 0.08) flags.poster = "ok";
    if (r() > 0.2) flags.background = "ok";
    if (r() > 0.6) flags.logo = "ok";
    if (r() > 0.35) flags.theme = r() > 0.9 ? "none" : "ok";
    if (r() > 0.3) flags.trailer = "ok";
    if (type === "show") flags.seasons = Math.floor(r() * 5);
    return {
      item_id: String(1000 + i), title, media_type: type, year: 1990 + Math.floor(r() * 36),
      library: type === "movie" ? "Movies" : "TV Shows", tmdb_id: String(5000 + i), imdb_id: null,
      summary: "A quiet story about people, places, and the small decisions that turn into everything. Beautifully shot and impossible to stop thinking about once the credits roll.",
      rating: Math.round((5 + r() * 4.5) * 10) / 10, content_rating: ["PG", "PG-13", "R", "TV-MA"][i % 4],
      duration_ms: type === "movie" ? (90 + Math.floor(r() * 70)) * 60000 : null,
      genres: [GENRES[i % 8], GENRES[(i + 3) % 8]], child_count: type === "show" ? 1 + (i % 6) : null,
      added_at: Date.now() / 1000 - i * 86400 * 1.7, path: `/data/${type}s/${title}`, media_file: null,
      images: { poster: poster(title, i), art: art(i) }, assets: flags,
    };
  });
}

const movies = makeItems("movie", 140, 0);
const shows = makeItems("show", 48, 200);
const jobs: Job[] = [];
let nextJob = 1;
let flavor = "mocha";
let server = "plex";
let account = false;

function info() {
  return {
    version: "2.0.0", server, configured: true, connected: true, connection_error: null, flavor, data_dir: "C:\\Users\\you\\AppData\\Roaming\\AssetManager",
    ffmpeg: "C:\\ffmpeg\\bin\\ffmpeg.exe", ytdlp: "2026.11.23", js_runtime: "node", youtube_account: account, tmdb: true, keychain: true, pending: 3, synced_items: movies.length + shows.length,
  };
}

function coverage(list: MediaItem[]) {
  const c = { total: list.length, poster: 0, background: 0, logo: 0, theme: 0, trailer: 0 };
  for (const item of list) for (const k of ["poster", "background", "logo", "theme", "trailer"] as const)
    if (item.assets[k] === "ok") c[k]++;
  const shows = list.filter((i) => i.media_type === "show");
  return shows.length ? { ...c, seasons: shows.filter(seasonsComplete).length } : c;
}

function fakeJob(title: string, kind = "download") {
  const job: Job = { id: nextJob++, kind, title, lane: "library", status: "running", done: 0, total: 40, detail: "Starting…",
    error: null, counts: { ok: 0, warn: 0, error: 0 }, created_at: Date.now() / 1000, started_at: Date.now() / 1000,
    finished_at: null, result: null, last_log: null };
  jobs.unshift(job);
  emit("job", { ...job });
  const timer = setInterval(() => {
    job.done += 4;
    job.detail = `${job.done} of ${job.total}`;
    job.counts.ok += 3;
    const log = { job_id: job.id, time: new Date().toLocaleTimeString(), level: "ok" as const, message: `${movies[job.done].title}: saved poster.jpg` };
    job.last_log = log;
    emit("log", log);
    if (job.done >= job.total) {
      job.status = "done";
      job.detail = "Finished";
      job.finished_at = Date.now() / 1000;
      clearInterval(timer);
    }
    emit("job", { ...job });
  }, 400);
  return { job };
}

const pending = movies.slice(3, 6).map((item, n) => ({
  id: n + 1, kind: n === 1 ? "trailer" : "theme", item, save_dir: item.path, created_at: Date.now() / 1000,
  candidates: Array.from({ length: 5 }, (_, c) => ({
    title: `${item.title} ${n === 1 ? "Official Trailer" : "Main Theme"} ${c ? `(${["Extended", "Soundtrack", "Suite", "Piano"][c - 1]})` : ""}`.trim(),
    url: `https://www.youtube.com/watch?v=mock${c}`, duration: 120 + c * 30, duration_text: `${2 + Math.floor(c / 2)}:${c % 2 ? "30" : "00"}`,
    uploader: ["Studio Music", "Movieclips", "OST Archive", "Trailers HQ", "Composer"][c], video_id: `mock${c}`,
    thumbnail: art(n * 5 + c),
  })),
}));

const handlers: Record<string, (p: any) => any> = {
  "app.info": info,
  "config.get": () => ({
    ui_settings: { flavor }, active_server: server, plex_url: "http://192.168.1.10:32400", plex_token: "token",
    jellyfin_url: "http://127.0.0.1:8096", jellyfin_api_key: "", tmdb_api_key: "mock-key", tmdb_language: "en",
    mapped_folders: { plex: { "\\\\TOWER\\Media\\movies": "/data/movies", "\\\\TOWER\\Media\\tv": "/data/tv" }, jellyfin: {} },
    library_names: { plex: { movies: "Movies", tv: "TV Shows", music: "Music" }, jellyfin: { movies: "Movies", tv: "Shows", music: "Music" } },
    poster_settings: { output_format: "jpg", logo_format: "png", overwrite: false, download_logos: true },
    youtube_settings: { auth_method: "account", cookie_file: "cookies.txt", browser_for_cookies: "firefox", yt_dlp_cache_dir: "yt-dlp-cache", ffmpeg_location: "", js_runtime_path: "" },
    theme_settings: { fallback_enabled: true, fallback_mode: "ask", overwrite: false, ignore_keywords: ["scene", "clip", "cover", "live"], max_duration_minutes: 5 },
    trailer_settings: { mode: "ask", overwrite: false, ignore_keywords: ["trailer 2", "reaction"], max_duration_minutes: 5 },
    index_settings: { enabled: true, store_file_paths: true }, record_settings: { enabled: true, csv_dir: "" },
    performance: { workers: 6, youtube_workers: 2 },
  }),
  "config.save": (p) => {
    flavor = p.config?.ui_settings?.flavor ?? flavor;
    server = p.config?.active_server ?? server;
    emit("config", info());
    return info();
  },
  "config.test": () => ({ ms: 84, libraries: [
    { name: "Movies", lib_type: "movie", key: "1", item_count: 2395 },
    { name: "TV Shows", lib_type: "show", key: "2", item_count: 590 },
    { name: "Music", lib_type: "music", key: "3", item_count: 120 }] }),
  "fs.check": (p) => ({ exists: !!p.path, is_dir: !!p.path }),
  "library.recent": (p) => ({ items: (p.kind === "tv" ? shows : movies).slice(0, p.limit ?? 30), source: "server" }),
  "library.items": (p) => ({ items: p.kind === "tv" ? shows : movies, synced: movies.length + shows.length }),
  "library.summary": () => ({ items: 188, movies: movies.length, shows: shows.length, assets: {}, total_assets: 900,
    marked_none: 11, coverage: { movie: coverage(movies), show: coverage(shows) } }),
  "library.sync": () => fakeJob("Refreshing library", "sync"),
  "library.scan": () => fakeJob("Scanning local assets", "scan"),
  "assets.download": (p) => fakeJob(p.ids?.length === 1 ? "Artwork · one title" : "Artwork · Movies"),
  "assets.candidates": () => ({ query: "", candidates: pending[0].candidates }),
  "assets.use_url": () => fakeJob("Theme · your pick"),
  "assets.use_image": (p) => fakeJob(`${p.kind} · from TMDB`),
  "assets.mark_none": () => ({ ok: true }),
  "tmdb.test": () => ({ ok: true }),
  "youtube.preview": () => new Promise((_, reject) => setTimeout(() => reject("Previews play in the desktop app."), 600)),
  "server.connect": () => ({ connected: true, error: null }),
  "theme.trim": () => fakeJob("Trim theme · your pick"),
  "theme.restore": () => ({ ok: true }),
  "tmdb.images": (p) => {
    const n = Number(p.id) || 0;
    const langs = ["en", "en", null, "fr", "de", null, "ja", "en"];
    const image = (src: string, i: number, w: number, h: number) => ({
      url: src, thumb: src, width: w, height: h, language: langs[i % langs.length],
      // The first few stand in for MediUX sets, which the engine lists first.
      ...(i < 3 ? { votes: 0, vote_count: 0, source: "mediux", creator: ["willtong93", "MrMagixx", "Pejamas"][i] }
        : { votes: Math.round((8 - i * 0.4) * 10) / 10, vote_count: 20 - i, source: "tmdb" }),
    });
    const logo = (i: number) => svg(800, 310, `<text x='400' y='200' text-anchor='middle' font-family='Georgia, serif' font-size='120' font-weight='700' fill='${HUES[i % HUES.length][0]}'>${WORDS[(n + i) % WORDS.length]}</text>`);
    if (p.season !== undefined) return { tmdb_id: String(5000 + n), images: {
      poster: Array.from({ length: 6 }, (_, i) => image(poster(`Season ${p.season}`, n + i + p.season), i, 1000, 1500)),
      background: [], logo: [],
    } };
    return { tmdb_id: String(5000 + n), images: {
      poster: Array.from({ length: 14 }, (_, i) => image(poster(WORDS[(n + i) % WORDS.length], n + i), i, 2000, 3000)),
      background: Array.from({ length: 9 }, (_, i) => image(art(n + i), i, 3840, 2160)),
      logo: Array.from({ length: 5 }, (_, i) => image(logo(i), i, 800, 310)),
    } };
  },
  "assets.unmark": () => ({ ok: true }),
  "item.get": (p) => {
    const item = [...movies, ...shows].find((i) => i.item_id === p.id) ?? movies[0];
    return { ...item, local_dir: `\\\\TOWER\\Media\\${item.title}`, mapped_dir: null,
      files: Object.fromEntries(Object.entries(item.assets).filter(([, v]) => v === "ok").map(([k]) => [k, `\\\\TOWER\\Media\\${item.title}\\${k}.jpg`])),
      records: {}, has_logo_on_server: true, theme_trim: null,
      seasons: item.media_type === "show" ? Array.from({ length: item.child_count ?? 2 }, (_, n) => ({ number: n + 1, title: `Season ${n + 1}`, poster: poster(`Season ${n + 1}`, n + 3), on_disk: n % 2 === 0 })) : [],
      title_cards: item.media_type === "show" ? { episodes: 24, with_cards: 10 } : null };
  },
  "pending.list": () => ({ items: pending }),
  "pending.resolve": () => fakeJob("Theme · your pick"),
  "pending.mark_none": () => ({ ok: true }),
  "pending.dismiss": () => ({ ok: true }),
  "titlecards.sets": () => ({ sets: [1, 2, 3].map((s) => ({ id: String(s), name: `Set ${s}`, creator: ["willtong93", "eekhoorn", "olivier"][s - 1],
    cards: Array.from({ length: 10 }, (_, n) => ({ id: `${s}${n}`, season: 1, episode: n + 1, url: art(s * 10 + n) })) })) }),
  "titlecards.download": () => fakeJob("Title cards"),
  "jobs.list": () => ({ jobs }),
  "jobs.get": (p) => ({ ...jobs.find((j) => j.id === p.id), logs: [] }),
  "jobs.cancel": () => ({ ok: true }),
  "jobs.clear": () => ({ ok: true }),
  "youtube.account": () => ({ signed_in: account, saved_at: account ? Date.now() / 1000 : null }),
  "youtube.sign_out": () => { account = false; emit("config", info()); return { signed_in: false, saved_at: null }; },
  "youtube.test": () => ({ ok: true, signed_in: account, runtime: "node", message: `YouTube answered · 18 formats${account ? " · signed in" : ""}` }),
};

export async function call(method: string, params: any) {
  await new Promise((r) => setTimeout(r, 60 + Math.random() * 120));
  const handler = handlers[method];
  if (!handler) throw new Error(`mock: ${method}`);
  return handler(params);
}
