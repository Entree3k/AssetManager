"""Record downloaded YouTube URLs into local CSV files.

Every theme/trailer downloaded from a YouTube URL is appended to
movie_themes.csv / tv_themes.csv / movie_trailers.csv / tv_trailers.csv using
the AssetManagerDB row format (TMDB ID, Title, Year, URL), so known-good links
are kept and can be contributed back to the community database.
"""

from __future__ import annotations

import csv
import io
from pathlib import Path
from threading import Lock

from . import paths
from .fileio import atomic_write
from .models import MediaItem

_HEADER = ["TMDB ID", "Title", "Year", "URL"]
# Parallel downloads finish together; serialize the read-modify-write.
_lock = Lock()


def csv_path(cfg: dict, item: MediaItem, kind: str) -> Path:
    """kind: 'theme' | 'trailer'."""
    csv_dir = cfg.get("record_settings", {}).get("csv_dir")
    prefix = "tv" if item.media_type == "show" else "movie"
    folder = Path(csv_dir).expanduser() if csv_dir else paths.records_dir()
    return folder / f"{prefix}_{kind}s.csv"


def _read_rows(path: Path) -> list[list[str]]:
    if not path.exists():
        return []
    try:
        with path.open(newline="", encoding="utf-8", errors="replace") as fh:
            return [row for row in csv.reader(fh) if row]
    except OSError:
        return []


def _write_rows(path: Path, rows: list[list[str]]) -> None:
    stream = io.StringIO(newline="")
    csv.writer(stream).writerows(rows)
    atomic_write(path, stream.getvalue().encode("utf-8"))


def record_url(cfg: dict, item: MediaItem, kind: str, url: str) -> bool:
    """Record this download's URL; returns True if the file changed.

    Appends a new row, or rewrites the existing row when the same item was
    re-downloaded with a different URL (e.g. the first pick was wrong).
    Skipped when recording is disabled, the item has no TMDB ID, or the URL
    is not a web link (native Plex themes).
    """
    if not cfg.get("record_settings", {}).get("enabled", True):
        return False
    if not item.tmdb_id or not url or not url.lower().startswith("http"):
        return False
    path = csv_path(cfg, item, kind)
    new_row = [str(item.tmdb_id), item.title, str(item.year or ""), url]
    with _lock:
        try:
            rows = _read_rows(path)
            for i, row in enumerate(rows):
                if row[0].strip() != str(item.tmdb_id):
                    continue
                if len(row) >= 4 and row[3].strip() == url:
                    return False
                rows[i] = new_row
                _write_rows(path, rows)
                return True
            path.parent.mkdir(parents=True, exist_ok=True)
            if not rows:
                rows.append(_HEADER)
            rows.append(new_row)
            _write_rows(path, rows)
            return True
        except OSError:
            return False
