"""config.json load/save with defaults, migrations, and keychain-backed credentials."""

from __future__ import annotations

import copy
import json
import logging
import os
import shutil
import time
from pathlib import Path

from . import credentials, paths

log = logging.getLogger(__name__)

APP_DIR = paths.APP_DIR
LEGACY_CONFIG = APP_DIR / "config" / "config.json"

FLAVORS = ("latte", "frappe", "macchiato", "mocha", "rosepine", "rosepine-moon", "rosepine-dawn")

DEFAULTS: dict = {
    "ui_settings": {"flavor": "mocha"},
    "active_server": "plex",
    "plex_url": "http://127.0.0.1:32400",
    "plex_token": "",
    "jellyfin_url": "http://127.0.0.1:8096",
    "jellyfin_api_key": "",
    # Optional: lets a title's page offer alternative artwork from TMDB.
    "tmdb_api_key": "",
    "tmdb_language": "en",      # ISO 639-1; images in this language are listed first

    # local (host) folder -> folder as the server reports it (e.g. a container path)
    "mapped_folders": {
        "plex": {},
        "jellyfin": {},
    },

    "library_names": {
        "plex": {"movies": "Movies", "tv": "TV Shows", "music": "Music"},
        "jellyfin": {"movies": "Movies", "tv": "TV Shows", "music": "Music"},
    },

    "poster_settings": {
        "output_format": "jpg",     # jpg | png
        "logo_format": "png",       # logos must stay PNG for transparency
        "overwrite": False,
        "download_logos": True,
    },

    # Shared by themes and trailers — YouTube blocks/age-gates anonymous
    # downloads, so both need the same credentials.
    "youtube_settings": {
        "auth_method": "none",      # none | account | cookies | browser
        "cookie_file": "cookies.txt",
        "browser_for_cookies": "firefox",
        "yt_dlp_cache_dir": "yt-dlp-cache",
        "ffmpeg_location": "",      # empty = find ffmpeg on PATH
        "js_runtime_path": "",      # empty = bundled Deno, else deno/node/bun on PATH
    },

    "theme_settings": {
        "fallback_enabled": True,
        "fallback_mode": "ask",     # ask | auto | soundtrack
        "overwrite": False,
        "ignore_keywords": ["scene", "clip", "cover", "live"],
        "max_duration_minutes": 5,
    },

    "trailer_settings": {
        "mode": "ask",              # ask | auto
        "overwrite": False,
        "ignore_keywords": ["trailer 2", "trailer 3", "reaction", "breakdown"],
        "max_duration_minutes": 5,
    },

    "index_settings": {
        "enabled": True,
        "store_file_paths": True,
    },

    "record_settings": {
        "enabled": True,
        "csv_dir": "",   # where the record CSVs are written; empty = <data dir>/records
    },

    "performance": {
        "workers": 6,           # parallel artwork downloads / folder scans
        "youtube_workers": 2,   # parallel YouTube searches + downloads in sweeps
    },
}


def _merge(base: dict, override: dict) -> dict:
    """Deep-merge override onto base; base supplies any missing keys."""
    out = copy.deepcopy(base)
    for key, value in (override or {}).items():
        if isinstance(value, dict) and isinstance(out.get(key), dict):
            out[key] = _merge(out[key], value)
        else:
            out[key] = value
    return out


_YOUTUBE_KEYS = ("auth_method", "cookie_file", "browser_for_cookies", "yt_dlp_cache_dir")


def _migrate(cfg: dict) -> dict:
    # YouTube auth used to live under theme_settings, which left trailers
    # downloading anonymously. Lift any legacy values into youtube_settings.
    theme = cfg.get("theme_settings", {})
    legacy = {k: theme.pop(k) for k in _YOUTUBE_KEYS if k in theme}
    shared = cfg.setdefault("youtube_settings", {})
    for key, value in legacy.items():
        if value and value != DEFAULTS["youtube_settings"].get(key):
            shared[key] = value
    # "./cookies.txt" was relative to the app folder; it is now relative to
    # the data folder, where the migrated copy lives.
    for key in ("cookie_file", "yt_dlp_cache_dir"):
        value = shared.get(key)
        if isinstance(value, str) and value.startswith("./"):
            shared[key] = value[2:]

    # yt-dlp dropped OAuth sign-in; the in-app account sign-in replaces it.
    if shared.get("auth_method") == "oauth2":
        shared["auth_method"] = "account"

    # Light/dark toggle became four Catppuccin flavors.
    ui = cfg.setdefault("ui_settings", {})
    old = ui.pop("theme", None)
    if old is not None:  # only pre-2.0 configs have "theme"
        ui["flavor"] = "latte" if old == "light" else "mocha"
    if ui.get("flavor") not in FLAVORS:
        ui["flavor"] = "mocha"

    cfg.get("index_settings", {}).pop("index_file", None)
    for section in ("theme_settings", "trailer_settings"):
        cfg.get(section, {}).pop("logging_enabled", None)
    return cfg


def youtube_opts(cfg: dict, section: str) -> dict:
    """Settings for a yt-dlp download: the shared auth plus the section's own."""
    opts = {**cfg.get("youtube_settings", {}), **cfg.get(section, {})}
    for key in ("cookie_file", "yt_dlp_cache_dir", "ffmpeg_location", "js_runtime_path"):
        if opts.get(key):
            opts[key] = str(paths.resolve(opts[key]))
    return opts


def _read(path: Path) -> dict | None:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return None
    except (ValueError, OSError) as exc:
        # Keep the broken file instead of silently overwriting it on next save.
        backup = path.with_name(f"{path.name}.bak-{int(time.time())}")
        try:
            shutil.copy2(path, backup)
        except OSError:
            pass
        log.error("config file unreadable (%s); backed up to %s", exc, backup)
        return None


def _migrate_legacy_files() -> dict | None:
    """First run of this version: adopt the old in-app-folder config and files."""
    saved = _read(LEGACY_CONFIG)
    if saved is None:
        return None
    data = paths.data_dir()
    for name in ("cookies.txt",):
        src = APP_DIR / name
        if src.exists() and not (data / name).exists():
            shutil.copy2(src, data / name)
    legacy_records = APP_DIR / "records"
    records = paths.records_dir()
    if legacy_records.is_dir():
        records.mkdir(parents=True, exist_ok=True)
        for csv_file in legacy_records.glob("*.csv"):
            if not (records / csv_file.name).exists():
                shutil.copy2(csv_file, records / csv_file.name)
    return saved


def load() -> dict:
    path = paths.config_file()
    saved = _read(path)
    if saved is None and not path.exists():
        saved = _migrate_legacy_files()
    cfg = _migrate(_merge(DEFAULTS, saved or {}))
    for key in credentials.SECRET_KEYS:
        stored = credentials.get(key)
        if stored:
            cfg[key] = stored
    return cfg


def save(cfg: dict) -> None:
    on_disk = copy.deepcopy(cfg)
    for key in credentials.SECRET_KEYS:
        if credentials.set(key, cfg.get(key, "")):
            on_disk[key] = ""
    path = paths.config_file()
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(on_disk, indent=2), encoding="utf-8")
    os.replace(tmp, path)


def configured(cfg: dict) -> bool:
    key = "jellyfin_api_key" if cfg.get("active_server") == "jellyfin" else "plex_token"
    return bool(cfg.get(key))
