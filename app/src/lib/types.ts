export type Server = "plex" | "jellyfin";
export type Flavor = "latte" | "frappe" | "macchiato" | "mocha" | "rosepine" | "rosepine-moon" | "rosepine-dawn";
export type LibraryKind = "movies" | "tv";
export type AssetKind = "poster" | "background" | "logo" | "theme" | "trailer";
export type AssetFlag = "ok" | "none";

export interface AppInfo {
  version: string;
  server: Server;
  configured: boolean;
  connected: boolean;
  /** Why the last connection attempt failed (null when connected or not tried). */
  connection_error: string | null;
  flavor: Flavor;
  data_dir: string;
  ffmpeg: string | null;
  ytdlp: string;
  js_runtime: string;
  youtube_account: boolean;
  /** A TMDB API key is set, so artwork can be chosen from TMDB. */
  tmdb: boolean;
  keychain: boolean;
  pending: number;
  synced_items: number;
}

export interface MediaItem {
  item_id: string;
  title: string;
  media_type: "movie" | "show" | "season" | "artist" | "album";
  year: number | null;
  library: string;
  tmdb_id: string | null;
  imdb_id: string | null;
  summary: string;
  rating: number | null;
  content_rating: string;
  duration_ms: number | null;
  genres: string[];
  child_count: number | null;
  added_at: number | null;
  path: string | null;
  media_file: string | null;
  images: { poster?: string; art?: string; logo?: string };
  assets: Partial<Record<AssetKind, AssetFlag>> & { seasons?: number };
}

export interface Season {
  number: number;
  title: string;
  poster: string | null;
  on_disk: boolean;
}

export interface ItemDetail extends MediaItem {
  local_dir: string | null;
  mapped_dir: string | null;
  files: Record<string, string>;
  records: Record<string, { none: boolean; file_path: string | null; url: string | null; updated_at: string }>;
  has_logo_on_server: boolean;
  seasons: Season[];
  title_cards?: { episodes: number; with_cards: number } | null;
  /** Set while theme.mp3 is a trim this app made; the full song is kept at `path`. */
  theme_trim: ThemeTrim | null;
}

export interface ThemeTrim {
  path: string;
  start: number;
  end: number;
  fade_in: number;
  fade_out: number;
}

export type ArtKind = "poster" | "background" | "logo";

export interface TmdbImage {
  url: string;
  thumb: string;
  width: number;
  height: number;
  language: string | null;
  votes: number;
  vote_count: number;
  /** Where the image comes from; MediUX images also name the set's creator. */
  source?: "tmdb" | "mediux";
  creator?: string;
}

export interface TmdbImages {
  tmdb_id: string;
  images: Record<ArtKind, TmdbImage[]>;
}

export interface Candidate {
  title: string;
  url: string;
  duration: number | null;
  duration_text: string;
  uploader: string;
  video_id: string;
  thumbnail: string;
}

export interface Pending {
  id: number;
  kind: "theme" | "trailer";
  item: MediaItem;
  save_dir: string;
  candidates: Candidate[];
  created_at: number;
}

export interface LogEntry {
  job_id: number;
  time: string;
  level: "info" | "ok" | "warn" | "error" | "debug";
  message: string;
}

export interface Job {
  id: number;
  kind: string;
  title: string;
  lane: "library" | "quick";
  status: "queued" | "running" | "done" | "failed" | "cancelled";
  done: number;
  total: number;
  /** The whole job across its stages; null while it cannot be told. */
  percent?: number | null;
  detail: string;
  error: string | null;
  counts: { ok: number; warn: number; error: number };
  created_at: number;
  started_at: number | null;
  finished_at: number | null;
  result: unknown;
  last_log: LogEntry | null;
  logs?: LogEntry[];
}

export interface Library {
  name: string;
  lib_type: "movie" | "show" | "music";
  key: string;
  item_count: number;
}

export interface Coverage {
  total: number;
  poster: number;
  background: number;
  logo: number;
  theme: number;
  trailer: number;
  /** Shows only: shows with a poster on disk for every season. */
  seasons?: number;
}

export interface Summary {
  items: number;
  movies: number;
  shows: number;
  assets: Record<string, number>;
  total_assets: number;
  marked_none: number;
  coverage: { movie: Coverage; show: Coverage };
}

export interface TitleCardSet {
  id: string;
  name: string;
  creator: string;
  cards: { id: string; season: number; episode: number; url: string }[];
}

// The engine's config.json shape (only what the UI edits is typed precisely).
export interface Config {
  ui_settings: { flavor: Flavor };
  active_server: Server;
  plex_url: string;
  plex_token: string;
  jellyfin_url: string;
  jellyfin_api_key: string;
  tmdb_api_key: string;
  tmdb_language: string;
  mapped_folders: Record<Server, Record<string, string>>;
  library_names: Record<Server, { movies: string; tv: string; music: string }>;
  poster_settings: { output_format: "jpg" | "png"; overwrite: boolean; download_logos: boolean; logo_format: string };
  youtube_settings: {
    auth_method: "none" | "account" | "cookies" | "browser";
    cookie_file: string;
    browser_for_cookies: string;
    yt_dlp_cache_dir: string;
    ffmpeg_location: string;
    js_runtime_path: string;
  };
  theme_settings: {
    fallback_enabled: boolean;
    fallback_mode: "ask" | "auto" | "soundtrack";
    overwrite: boolean;
    ignore_keywords: string[];
    max_duration_minutes: number;
  };
  trailer_settings: {
    mode: "ask" | "auto";
    overwrite: boolean;
    ignore_keywords: string[];
    max_duration_minutes: number;
  };
  index_settings: { enabled: boolean; store_file_paths: boolean };
  record_settings: { enabled: boolean; csv_dir: string };
  performance: { workers: number; youtube_workers: number };
}
