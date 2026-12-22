"""Build the asset index from files already on disk — no downloading.

Resolves each item's local folder and records every asset file it finds
(poster, background, logo, theme, trailer, season posters) so sweeps skip
items that are already complete. Folders are read in parallel: on a network
share each listing is a round trip, so this is where scans spend their time.
"""

from __future__ import annotations

import os
import re
from typing import Callable, List, Optional

from . import fsutil
from .models import Library, MediaItem
from .parallel import iter_parallel
from .pathmap import PathMapper
from .servers.base import MediaServerClient
from .store import MediaIndex

_IMAGE_EXT = "|".join(e.lstrip(".") for e in fsutil.IMAGE_EXTS)
# "Season 01.jpg", "season01.png", "season01-poster.jpg", "season-specials-poster.jpg"
_SEASON_FILE = re.compile(rf"^season[ ._-]?(\d+|specials)(-poster)?\.({_IMAGE_EXT})$", re.IGNORECASE)
# Every local-asset name Plex or Jellyfin reads, the name this app writes first.
_IMAGE_ASSETS = {
    "poster": ("poster", "folder", "cover", "show", "default"),
    "background": ("background", "fanart", "backdrop", "art"),
    "logo": ("logo", "clearlogo"),
}
# A poster inside a season folder ("Season 01/poster.jpg") is that season's.
_SEASON_FOLDER_POSTERS = ("poster", "folder", "cover")
_TRAILER_DIRS = ("trailers",)


def _first_image(directory: str, lower: dict[str, str], stems) -> str | None:
    for stem in stems:
        for ext in fsutil.IMAGE_EXTS:
            name = lower.get(stem + ext)
            if name:
                return os.path.join(directory, name)
    return None


def _is_trailer(name: str) -> bool:
    stem, ext = os.path.splitext(name.lower())
    return ext in fsutil.TRAILER_EXTS and (stem == "trailer" or stem.endswith("-trailer"))


def _season_number(entry: str) -> int | None:
    if entry.lower() == "specials":
        return 0
    match = fsutil.SEASON_DIR.match(entry)
    return int(match.group(1)) if match else None


def find_assets(item: MediaItem, directory: str) -> dict[str, str]:
    """{asset key: file path} for every asset file present for this item."""
    found: dict[str, str] = {}
    try:
        entries = sorted(os.listdir(directory))
    except OSError:
        return found
    lower = {e.lower(): e for e in entries}

    for key, stems in _IMAGE_ASSETS.items():
        path = _first_image(directory, lower, stems)
        if path:
            found[key] = path
    if "theme.mp3" in lower:
        found["theme"] = os.path.join(directory, lower["theme.mp3"])
    trailer = next((e for e in entries if _is_trailer(e)), None)
    if trailer:
        found["trailer"] = os.path.join(directory, trailer)

    subdirs = [e for e in entries if os.path.isdir(os.path.join(directory, e))]
    if "trailer" not in found:
        # Plex and Jellyfin also take any video inside a "Trailers" folder.
        for entry in subdirs:
            if entry.lower() not in _TRAILER_DIRS:
                continue
            folder = os.path.join(directory, entry)
            try:
                videos = sorted(n for n in os.listdir(folder)
                                if os.path.splitext(n)[1].lower() in fsutil.TRAILER_EXTS)
            except OSError:
                videos = []
            if videos:
                found["trailer"] = os.path.join(folder, videos[0])
                break

    if item.media_type == "show":
        for folder in [directory] + [os.path.join(directory, e) for e in subdirs]:
            try:
                files = sorted(os.listdir(folder))
            except OSError:
                continue
            for name in files:
                match = _SEASON_FILE.match(name)
                if match:
                    number = 0 if match.group(1).lower() == "specials" else int(match.group(1))
                    found.setdefault(f"season{number:02d}", os.path.join(folder, name))
        for entry in subdirs:
            number = _season_number(entry)
            if number is None or f"season{number:02d}" in found:
                continue
            folder = os.path.join(directory, entry)
            try:
                inner = {n.lower(): n for n in os.listdir(folder)}
            except OSError:
                continue
            path = _first_image(folder, inner, _SEASON_FOLDER_POSTERS)
            if path:
                found[f"season{number:02d}"] = path
    return found


def scan_item(item: MediaItem, directory: str, index: MediaIndex) -> tuple[int, int]:
    """Rebuild the item's index entry from what is on disk.

    Records every asset file found and drops recorded assets whose files are
    gone (no-asset markers survive). Returns (assets_found, stale_removed).
    """
    found = find_assets(item, directory)
    for key, path in found.items():
        index.observe_asset(item, key, path, save=False)
    removed = index.prune_assets(item.item_id, found.keys(), save=False)
    return len(found), removed


def _stat(path: str) -> Optional[os.stat_result]:
    try:
        return os.stat(path)
    except OSError:
        return None


def scan_items(items: List[MediaItem], index: MediaIndex, mapper: PathMapper,
               workers: int = 8, log=None,
               progress: Optional[Callable[[int, int], None]] = None,
               cancelled: Optional[Callable[[], bool]] = None) -> tuple[int, int, int]:
    """Returns (items_scanned, assets_found, stale_entries_removed)."""
    log = log or (lambda msg, level="info": None)

    def one(item: MediaItem):
        directory = mapper.local_dir(item.path) if item.path else None
        if not directory:
            return None
        assets = find_assets(item, directory)
        return item, assets, {key: _stat(path) for key, path in assets.items()}

    scanned = found = removed = 0
    missing = 0
    with index.batch():
        # Disk reads (listing and stat-ing, slow on a share) run in parallel;
        # index writes stay on this thread as each folder comes back.
        for result in iter_parallel(items, one, workers, progress, cancelled,
                                    on_error=lambda i, exc: log(f"{i.display}: {exc}", "warn")):
            if result is None:
                missing += 1
                continue
            item, assets, stats = result
            for key, path in assets.items():
                index.observe_asset(item, key, path, save=False, stat=stats[key])
            removed += index.prune_assets(item.item_id, assets.keys(), save=False)
            found += len(assets)
            scanned += 1
    if missing:
        log(f"{missing:,} title folder(s) were not found on this computer — "
            "check path mapping in Settings.", "warn")
    if cancelled and cancelled():
        log("Scan stopped. Finished folders were saved.", "warn")
    return scanned, found, removed


def scan_libraries(server: MediaServerClient, index: MediaIndex, mapper: PathMapper,
                   libraries: List[Library], log=None,
                   progress: Optional[Callable[[int, int], None]] = None,
                   cancelled: Optional[Callable[[], bool]] = None,
                   workers: int = 8) -> tuple[int, int, int]:
    log = log or (lambda msg, level="info": None)
    items: list[MediaItem] = []
    for library in libraries:
        found = server.get_library_items(library)
        log(f"'{library.name}': {len(found):,} title(s) to scan")
        items.extend(found)
    return scan_items(items, index, mapper, workers, log, progress, cancelled)
