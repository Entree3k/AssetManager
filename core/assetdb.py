from __future__ import annotations

import csv
import io
from threading import Lock
from typing import Optional

import requests

from . import paths
from .models import MediaItem

BASE_URL = "https://raw.githubusercontent.com/Entree3k/AssetManagerDB/main"

_FILES = {
    "movie_theme": "movie_themes.csv",
    "tv_theme": "tv_themes.csv",
    "movie_trailer": "movie_trailers.csv",
    "tv_trailer": "tv_trailers.csv",
}

_cache: dict[str, dict[str, str]] = {}
# Parallel sweeps ask for the same table at once; fetch it a single time.
_lock = Lock()


def _load(kind: str) -> dict[str, str]:
    with _lock:
        if kind not in _cache:
            _cache[kind] = _fetch(kind)
        return _cache[kind]


def _fetch(kind: str) -> dict[str, str]:
    filename = _FILES[kind]
    text = ""
    try:
        resp = requests.get(f"{BASE_URL}/{filename}", timeout=15)
        resp.raise_for_status()
        text = resp.text
    except requests.RequestException:
        # Offline fallback: the app's own recorded CSVs, then a legacy root copy.
        for local in (paths.records_dir() / filename, paths.APP_DIR / "records" / filename):
            if local.exists():
                text = local.read_text(encoding="utf-8", errors="replace")
                break

    table: dict[str, str] = {}
    for row in csv.reader(io.StringIO(text)):
        # Row format: TMDB ID, Title, Year, URL (header row filtered by isdigit)
        if len(row) >= 4 and row[0].strip().isdigit() and row[3].strip():
            table[row[0].strip()] = row[3].strip()
    return table


def _lookup(kind: str, item: MediaItem) -> Optional[str]:
    if not item.tmdb_id:
        return None
    return _load(kind).get(str(item.tmdb_id))


def lookup_movie_theme(item: MediaItem) -> Optional[str]:
    return _lookup("movie_theme", item)


def lookup_tv_theme(item: MediaItem) -> Optional[str]:
    return _lookup("tv_theme", item)


def lookup_movie_trailer(item: MediaItem) -> Optional[str]:
    return _lookup("movie_trailer", item)


def lookup_tv_trailer(item: MediaItem) -> Optional[str]:
    return _lookup("tv_trailer", item)


def clear_cache() -> None:
    with _lock:
        _cache.clear()
