"""Shared flow for YouTube-sourced assets (themes and trailers).

Each asset tries its direct sources first (native server theme, community
database), then falls back to YouTube. In "ask" mode an unresolved item comes
back as a PendingSelection for the user to pick from; sweeps collect these
into the app's "needs your pick" inbox instead of interrupting the run.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Callable, List, Optional

from . import config, urlrecord, youtube
from .models import Library, MediaItem, YouTubeResult
from .parallel import iter_parallel
from .pathmap import PathMapper
from .servers.base import MediaServerClient
from .store import MediaIndex


@dataclass
class PendingSelection:
    item: MediaItem
    save_dir: str
    candidates: List[YouTubeResult]


@dataclass
class AssetResult:
    status: str            # "ok" | "skipped" | "pending" | "failed" | "cancelled"
    message: str = ""
    pending: Optional[PendingSelection] = None


class YouTubeAssetDownloader:
    kind = "asset"                 # index key, also "theme" / "trailer"
    settings_section = ""
    mode_key = "mode"

    def __init__(self, server: MediaServerClient, cfg: dict, index: MediaIndex,
                 mapper: PathMapper, log=None, cancelled=None):
        self.server = server
        self.cfg = cfg
        # Shared YouTube auth merged in — without it downloads get 403'd.
        self.settings = config.youtube_opts(cfg, self.settings_section)
        self.workers = cfg.get("performance", {}).get("youtube_workers", 2)
        self.index = index
        self.mapper = mapper
        self.log = log or (lambda msg, level="info": None)
        self.cancelled = cancelled  # checked mid-download for prompt cancel

    # ------------------------------------------------------- subclass hooks

    def _has_file(self, item: MediaItem, directory: str) -> bool:
        raise NotImplementedError

    def _direct_sources(self, item: MediaItem, directory: str) -> Optional[AssetResult]:
        """Try non-YouTube sources; None when none applies."""
        return None

    def _youtube(self, item: MediaItem, directory: str, mode: str) -> AssetResult:
        raise NotImplementedError

    def _fetch(self, item: MediaItem, directory: str, url: str):
        """Download url into directory; returns the saved path."""
        raise NotImplementedError

    def _fallback_enabled(self) -> bool:
        return True

    # ---------------------------------------------------------------- common

    def mode(self) -> str:
        return self.settings.get(self.mode_key, "ask")

    def _is_cancelled(self) -> bool:
        return bool(self.cancelled and self.cancelled())

    def _search(self, query: str) -> List[YouTubeResult]:
        return youtube.search_youtube(query, 6, self.settings,
                                      self.settings.get("ignore_keywords", []),
                                      self.settings.get("max_duration_minutes", 5))

    def search_candidates(self, item: MediaItem) -> List[YouTubeResult]:
        """YouTube results for the manual picker."""
        return self._search(self.query(item))

    def query(self, item: MediaItem) -> str:
        raise NotImplementedError

    def local_dir(self, item: MediaItem) -> Optional[str]:
        return self.mapper.local_dir(item.path) if item.path else None

    def save_item(self, item: MediaItem, overwrite: Optional[bool] = None,
                  force_picker: bool = False) -> AssetResult:
        overwrite = self.settings.get("overwrite", False) if overwrite is None else overwrite
        if self._is_cancelled():
            return AssetResult("cancelled", "cancelled by user")
        directory = self.local_dir(item)
        if directory is None:
            return AssetResult("failed", f"folder not found locally: "
                                         f"{self.mapper.to_local(item.path) if item.path else '(no path)'}"
                                         " (check path mapping)")
        had = self._has_file(item, directory) or self.index.has_asset(item.item_id, self.kind)
        if not overwrite and not force_picker:
            if self.index.is_marked_none(item.item_id, self.kind):
                return AssetResult("skipped", f"marked as having no {self.kind}")
            if had:
                return AssetResult("skipped", f"{self.kind} already present")

        # Replacing in ask mode: skip the earlier sources and re-pick on
        # YouTube — otherwise a wrong first pick would just come back again.
        redo_ask = overwrite and had and self._fallback_enabled() and self.mode() == "ask"
        if not force_picker and not redo_ask:
            result = self._direct_sources(item, directory)
            if result is not None and result.status in ("ok", "cancelled"):
                return result
            if result is not None:
                self.log(f"{item.display}: {result.message}, trying YouTube", "warn")

        if not force_picker and not self._fallback_enabled():
            return AssetResult("failed", f"no {self.kind} found (YouTube fallback disabled)")
        try:
            return self._youtube(item, directory, "ask" if force_picker else self.mode())
        except youtube.DownloadCancelledError:
            return AssetResult("cancelled", "cancelled by user")
        except Exception as exc:
            return AssetResult("failed", f"YouTube search failed: {exc}")

    def _pending(self, item: MediaItem, directory: str, results: List[YouTubeResult]) -> AssetResult:
        return AssetResult("pending", "waiting for your pick",
                           PendingSelection(item, directory, results))

    def download(self, item: MediaItem, directory: str, url: str, source: str) -> AssetResult:
        try:
            path = self._fetch(item, directory, url)
        except youtube.DownloadCancelledError:
            return AssetResult("cancelled", "cancelled by user")
        except Exception as exc:
            return AssetResult("failed", f"download failed: {exc}")
        self.index.record_asset(item, self.kind, str(path), url=url)
        if urlrecord.record_url(self.cfg, item, self.kind, url):
            self.log(f"{item.display}: URL recorded to "
                     f"{urlrecord.csv_path(self.cfg, item, self.kind).name}")
        return AssetResult("ok", source)

    def process_selection(self, item: MediaItem, save_dir: str, url: str) -> AssetResult:
        """Download after the user picked a result (or pasted a URL)."""
        return self.download(item, save_dir, url, "your pick")

    # ---------------------------------------------------------------- batches

    def save_items(self, items: List[MediaItem], overwrite: Optional[bool] = None,
                   progress: Optional[Callable[[int, int], None]] = None,
                   cancelled: Optional[Callable[[], bool]] = None
                   ) -> tuple[dict, List[PendingSelection]]:
        counts = {"ok": 0, "skipped": 0, "pending": 0, "failed": 0, "cancelled": 0}
        pendings: List[PendingSelection] = []

        def one(item: MediaItem) -> tuple[MediaItem, AssetResult]:
            if cancelled and cancelled():
                return item, AssetResult("cancelled", "cancelled by user")
            return item, self.save_item(item, overwrite)

        def failed(item: MediaItem, exc: Exception) -> None:
            counts["failed"] += 1
            self.log(f"{item.display}: {exc}", "error")

        for item, result in iter_parallel(items, one, self.workers, progress, cancelled, failed):
            counts[result.status] = counts.get(result.status, 0) + 1
            if result.status == "pending" and result.pending:
                pendings.append(result.pending)
                self.log(f"{item.display}: added to your picks")
            elif result.status == "ok":
                self.log(f"{item.display}: {self.kind} saved ({result.message})", "ok")
            elif result.status == "failed":
                self.log(f"{item.display}: {result.message}", "error")
        if cancelled and cancelled():
            self.log("Stopped. Finished items were kept.", "warn")
        return counts, pendings

    def save_library(self, library: Library, overwrite: Optional[bool] = None,
                     progress: Optional[Callable[[int, int], None]] = None,
                     cancelled: Optional[Callable[[], bool]] = None
                     ) -> tuple[dict, List[PendingSelection]]:
        items = self.server.get_library_items(library)
        self.log(f"Checking {len(items):,} title(s) in '{library.name}'…")
        return self.save_items(items, overwrite, progress, cancelled)
